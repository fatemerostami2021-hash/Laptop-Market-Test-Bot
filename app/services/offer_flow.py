"""Applies the group rules to one offer message and stores the result."""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.offer_parser import OfferCheck
from app.services.offer_store import (
    build_reject_reason,
    count_accepted_offers,
    get_or_create_settings,
    get_or_create_user,
    save_offer,
)

ACCEPTED = "accepted"
INVALID = "invalid"  # failed the format check
LIMIT = "limit"      # format is fine but the daily limit is used up


@dataclass
class OfferOutcome:
    status: str
    max_per_day: int = 1


async def process_offer(
    session: AsyncSession, message, result: OfferCheck, is_admin: bool
) -> OfferOutcome:
    settings = await get_or_create_settings(session, message.chat.id)
    user = await get_or_create_user(session, message.from_user)
    # "one offer per day" counts calendar days in the group's timezone (Iran), not UTC
    day = message.date.astimezone(ZoneInfo(settings.timezone)).date()
    exempt = is_admin and settings.exempt_admins

    if not result.is_valid:
        await save_offer(
            session, user, message, result,
            accepted=False, reject_reason=build_reject_reason(result), day=day,
        )
        return OfferOutcome(INVALID, settings.max_offers_per_day)

    if not exempt:
        used = await count_accepted_offers(session, user.id, message.chat.id, day)
        if used >= settings.max_offers_per_day:
            await save_offer(
                session, user, message, result,
                accepted=False,
                reject_reason=f"سقف آفر روزانه ({settings.max_offers_per_day}) پر شده",
                day=day,
            )
            return OfferOutcome(LIMIT, settings.max_offers_per_day)

    await save_offer(session, user, message, result, accepted=True, reject_reason=None, day=day)
    return OfferOutcome(ACCEPTED, settings.max_offers_per_day)
