import asyncio
import datetime as dt
from types import SimpleNamespace as NS

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, Offer
from app.services.offer_flow import ACCEPTED, INVALID, LIMIT, process_offer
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

# Iran is UTC+3:30 all year: 20:29 UTC is 23:59 in Tehran, 20:30 UTC is 00:00 of the NEXT day
BEFORE_MIDNIGHT = dt.datetime(2026, 12, 7, 20, 29, tzinfo=dt.timezone.utc)
AFTER_MIDNIGHT = dt.datetime(2026, 12, 7, 20, 30, tzinfo=dt.timezone.utc)


def make_message(text, when, user_id=1, mid=1):
    return NS(
        from_user=NS(id=user_id, username=None, full_name=f"user{user_id}"),
        chat=NS(id=CHAT), message_id=mid, text=text, date=when,
    )


def run_scenario(steps, settings_changes=None):
    """steps: list of (text, datetime, user_id, is_admin). Returns the list of outcome statuses."""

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


def test_second_valid_offer_same_day_hits_the_limit():
    statuses, stored = run_scenario([
        (VALID, BEFORE_MIDNIGHT, 1, False),
        (VALID, BEFORE_MIDNIGHT, 1, False),
    ])
    assert statuses == [ACCEPTED, LIMIT]
    assert [o.is_valid for o in stored] == [True, False]


def test_invalid_offer_does_not_use_up_the_day():
    statuses, _ = run_scenario([
        (INCOMPLETE, BEFORE_MIDNIGHT, 1, False),
        (VALID, BEFORE_MIDNIGHT, 1, False),
    ])
    assert statuses == [INVALID, ACCEPTED]


def test_limit_resets_at_midnight_tehran_time_not_utc():
    statuses, _ = run_scenario([
        (VALID, BEFORE_MIDNIGHT, 1, False),
        (VALID, AFTER_MIDNIGHT, 1, False),
    ])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_each_user_has_their_own_limit():
    statuses, _ = run_scenario([
        (VALID, BEFORE_MIDNIGHT, 1, False),
        (VALID, BEFORE_MIDNIGHT, 2, False),
    ])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_admins_are_exempt_by_default():
    statuses, _ = run_scenario([
        (VALID, BEFORE_MIDNIGHT, 1, True),
        (VALID, BEFORE_MIDNIGHT, 1, True),
    ])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_admin_exemption_can_be_turned_off_in_settings():
    statuses, _ = run_scenario(
        [(VALID, BEFORE_MIDNIGHT, 1, True), (VALID, BEFORE_MIDNIGHT, 1, True)],
        settings_changes={"exempt_admins": False},
    )
    assert statuses == [ACCEPTED, LIMIT]


def test_limit_value_comes_from_settings():
    statuses, _ = run_scenario(
        [(VALID, BEFORE_MIDNIGHT, 1, False)] * 3,
        settings_changes={"max_offers_per_day": 2},
    )
    assert statuses == [ACCEPTED, ACCEPTED, LIMIT]
