"""Database helpers for users, group settings and offers."""
from datetime import date, timedelta

from aiogram.types import Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import GroupSettings, Offer, User
from app.services.offer_parser import FIELD_NAMES_FA, OfferCheck


def build_reject_reason(result: OfferCheck) -> str | None:
    parts = []
    if result.missing:
        parts.append("کم: " + "، ".join(FIELD_NAMES_FA[f] for f in result.missing))
    for name, reason in result.invalid.items():
        parts.append(f"{FIELD_NAMES_FA[name]}: {reason}")
    return " | ".join(parts) or None


async def get_or_create_user(session: AsyncSession, tg_user) -> User:
    user = await session.scalar(select(User).where(User.telegram_id == tg_user.id))
    if user is None:
        user = User(telegram_id=tg_user.id)
        session.add(user)
    user.username = tg_user.username
    user.full_name = tg_user.full_name
    await session.flush()  # makes sure user.id exists
    return user


async def get_or_create_settings(session: AsyncSession, chat_id: int) -> GroupSettings:
    """Every group gets one settings row, created with the defaults on first use."""
    settings = await session.get(GroupSettings, chat_id)
    if settings is None:
        settings = GroupSettings(chat_id=chat_id)
        session.add(settings)
        await session.flush()
    return settings


async def count_accepted_offers(
    session: AsyncSession, user_id: int, chat_id: int, day: date
) -> int:
    """How many accepted offers this user already has in this group on this day."""
    return await session.scalar(
        select(func.count())
        .select_from(Offer)
        .where(
            Offer.user_id == user_id,
            Offer.chat_id == chat_id,
            Offer.offer_date == day,
            Offer.is_valid.is_(True),
        )
    )


async def find_duplicate(
    session: AsyncSession,
    user_id: int,
    chat_id: int,
    fingerprint: str,
    day: date,
    window_days: int,
) -> Offer | None:
    """An accepted offer of the same user with the same fingerprint in the last N days."""
    if window_days <= 0:
        return None  # the check is turned off
    return await session.scalar(
        select(Offer)
        .where(
            Offer.user_id == user_id,
            Offer.chat_id == chat_id,
            Offer.fingerprint == fingerprint,
            Offer.is_valid.is_(True),
            Offer.offer_date > day - timedelta(days=window_days),
            Offer.offer_date <= day,
        )
        .order_by(Offer.id)
        .limit(1)
    )


async def save_offer(
    session: AsyncSession,
    user: User,
    message: Message,
    result: OfferCheck,
    *,
    accepted: bool,
    reject_reason: str | None,
    day: date,
    fingerprint: str | None = None,
    reject_code: str | None = None,
) -> Offer:
    """is_valid means "accepted": it passed the format check AND every rule."""
    offer = Offer(
        user_id=user.id,
        chat_id=message.chat.id,
        message_id=message.message_id,
        text=message.text or "",
        fields=result.fields,
        is_valid=accepted,
        reject_reason=reject_reason,
        reject_code=reject_code,
        fingerprint=fingerprint,
        offer_date=day,
    )
    session.add(offer)
    await session.commit()
    return offer
