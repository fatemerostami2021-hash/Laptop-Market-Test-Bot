"""Shared pieces for the rule tests: fake messages and an in-memory database."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, Offer
from app.services.offer_flow import process_offer
from app.services.offer_parser import check_offer

VALID = """برند: Lenovo
مدل: T14
رم: 16GB
حافظه: 512GB SSD
قیمت: 45000000
وضعیت: استوک
تماس: 09121234567"""
INCOMPLETE = "برند: Lenovo\nمدل: T14\nقیمت: 45000000"
CHAT = -100123

UTC = dt.timezone.utc


def tehran(hour: int, minute: int = 0, day: int = 8) -> dt.datetime:
    """A Telegram message time given in Tehran clock time (Iran is UTC+3:30 all year)."""
    local = dt.datetime(2026, 12, day, hour, minute)
    return (local - dt.timedelta(hours=3, minutes=30)).replace(tzinfo=UTC)


def with_price(price: str, text: str = VALID) -> str:
    """The same offer with another price (so it is NOT a duplicate)."""
    return text.replace("قیمت: 45000000", f"قیمت: {price}")


NOON = tehran(12)  # inside the default window 10:00-22:00


def make_message(text, when, user_id=1, mid=1):
    return NS(
        from_user=NS(id=user_id, username=None, full_name=f"user{user_id}"),
        chat=NS(id=CHAT), message_id=mid, text=text, date=when,
    )


def run_scenario(steps, settings_changes=None):
    """steps: list of (text, datetime, user_id, is_admin). Returns (statuses, stored offers)."""

    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if settings_changes:
            async with factory() as s:
                s.add(GroupSettings(chat_id=CHAT, **settings_changes))
                await s.commit()
        statuses = []
        for i, (text, when, uid, admin) in enumerate(steps, start=1):
            async with factory() as s:
                out = await process_offer(
                    s, make_message(text, when, uid, i), check_offer(text), admin
                )
                statuses.append(out.status)
        async with factory() as s:
            stored = (await s.scalars(select(Offer))).all()
        await engine.dispose()
        return statuses, stored

    return asyncio.run(scenario())
