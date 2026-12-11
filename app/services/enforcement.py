"""Warnings and temporary mutes (step 6). Database only, no Telegram calls here."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Restriction, WarningRecord
from app.services.offer_flow import OfferOutcome


@dataclass
class PenaltyResult:
    warning_count: int
    max_warnings: int
    restricted_until: datetime | None  # set only when this warning triggered a mute
    mute_hours: int


async def apply_penalty(
    session: AsyncSession, outcome: OfferOutcome, now: datetime | None = None
) -> PenaltyResult:
    """Give the user one warning; at max_warnings decide a mute and restart the counter."""
    if outcome.offer_id is None or outcome.user_id is None or outcome.chat_id is None:
        raise ValueError("a penalty needs a saved offer")  # never punish without a record
    now = now or datetime.now(timezone.utc)

    session.add(
        WarningRecord(
            user_id=outcome.user_id,
            chat_id=outcome.chat_id,
            offer_id=outcome.offer_id,
            reason=outcome.reason or outcome.status,
        )
    )
    await session.flush()

    active = (WarningRecord.user_id == outcome.user_id) & (
        WarningRecord.chat_id == outcome.chat_id
    ) & WarningRecord.active.is_(True)
    count = await session.scalar(select(func.count()).select_from(WarningRecord).where(active))

    restricted_until = None
    if count >= outcome.max_warnings:
        restricted_until = now + timedelta(hours=outcome.mute_hours)
        session.add(
            Restriction(user_id=outcome.user_id, chat_id=outcome.chat_id, until=restricted_until)
        )
        # switch the warnings off instead of deleting them: the history stays for reports
        await session.execute(update(WarningRecord).where(active).values(active=False))

    await session.commit()
    return PenaltyResult(count, outcome.max_warnings, restricted_until, outcome.mute_hours)
