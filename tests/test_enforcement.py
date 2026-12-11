"""Warnings and mutes in the database (step 6, service layer)."""
import asyncio
import datetime as dt

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, Restriction, WarningRecord
from app.services.enforcement import apply_penalty
from app.services.offer_flow import INVALID, OfferOutcome, process_offer
from app.services.offer_parser import check_offer
from tests.helpers import CHAT, INCOMPLETE, NOON, make_message

NOW = dt.datetime(2026, 12, 9, 10, 0, tzinfo=dt.timezone.utc)


def scenario(coro_fn, settings_changes=None):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if settings_changes:
            async with factory() as s:
                s.add(GroupSettings(chat_id=CHAT, **settings_changes))
                await s.commit()
        try:
            return await coro_fn(factory)
        finally:
            await engine.dispose()

    return asyncio.run(run())


async def violation(factory, user_id=1, mid=1, chat_id=CHAT) -> OfferOutcome:
    """The user sends an incomplete offer: process_offer saves it and returns the outcome."""
    async with factory() as s:
        msg = make_message(INCOMPLETE, NOON, user_id, mid)
        msg.chat.id = chat_id
        out = await process_offer(s, msg, check_offer(INCOMPLETE), is_admin=False)
    assert out.status == INVALID
    return out


def test_first_warning_does_not_mute():
    async def go(factory):
        out = await violation(factory)
        async with factory() as s:
            return await apply_penalty(s, out, NOW)

    penalty = scenario(go)
    assert penalty.warning_count == 1 and penalty.restricted_until is None


def test_third_warning_mutes_and_restarts_the_counter():
    async def go(factory):
        results = []
        for mid in range(1, 5):
            out = await violation(factory, mid=mid)
            async with factory() as s:
                results.append(await apply_penalty(s, out, NOW))
        async with factory() as s:
            total = await s.scalar(select(func.count()).select_from(WarningRecord))
            active = await s.scalar(
                select(func.count()).select_from(WarningRecord).where(WarningRecord.active.is_(True))
            )
            restrictions = (await s.scalars(select(Restriction))).all()
        return results, total, active, restrictions

    results, total, active, restrictions = scenario(go)
    assert [r.warning_count for r in results] == [1, 2, 3, 1]  # the 4th starts again from 1
    assert results[2].restricted_until == NOW + dt.timedelta(hours=24)
    assert total == 4 and active == 1  # history is kept, only the new warning is active
    assert len(restrictions) == 1


def test_mute_hours_and_max_warnings_come_from_settings():
    async def go(factory):
        outs = []
        for mid in (1, 2):
            out = await violation(factory, mid=mid)
            async with factory() as s:
                outs.append(await apply_penalty(s, out, NOW))
        return outs

    first, second = scenario(go, {"max_warnings": 2, "mute_hours": 6})
    assert first.restricted_until is None
    assert second.restricted_until == NOW + dt.timedelta(hours=6)


def test_warnings_are_counted_per_user_and_per_group():
    async def go(factory):
        counts = []
        for user_id, chat_id, mid in [(1, CHAT, 1), (2, CHAT, 2), (1, CHAT - 1, 3)]:
            out = await violation(factory, user_id, mid, chat_id)
            async with factory() as s:
                counts.append((await apply_penalty(s, out, NOW)).warning_count)
        return counts

    assert scenario(go) == [1, 1, 1]


def test_a_penalty_without_a_saved_offer_is_refused():
    async def go(factory):
        async with factory() as s:
            await apply_penalty(s, OfferOutcome("invalid"))

    with pytest.raises(ValueError):
        scenario(go)
