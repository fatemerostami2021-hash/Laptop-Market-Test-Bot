"""Saving offers and users to the database."""
from zoneinfo import ZoneInfo

from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Offer, User
from app.services.offer_parser import FIELD_NAMES_FA, OfferCheck

TEHRAN = ZoneInfo("Asia/Tehran")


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
    return user


async def save_offer(session: AsyncSession, message: Message, result: OfferCheck) -> Offer | None:
    if message.from_user is None:
        return None  # anonymous admin / channel post: nothing to attribute

    user = await get_or_create_user(session, message.from_user)
    await session.flush()  # makes sure user.id exists

    offer = Offer(
        user_id=user.id,
        chat_id=message.chat.id,
        message_id=message.message_id,
        text=message.text or "",
        fields=result.fields,
        is_valid=result.is_valid,
        reject_reason=build_reject_reason(result),
        offer_date=message.date.astimezone(TEHRAN).date(),
    )
    session.add(offer)
    await session.commit()
    return offer
