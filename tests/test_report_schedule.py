"""Sending reports on time and only once (step 7)."""
import asyncio
import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, ReportLog
from app.services.report_schedule import due_kinds, run_due_reports
from tests.helpers import CHAT, tehran

TEHRAN_TZ = dt.timezone(dt.timedelta(hours=3, minutes=30))


def local(hour, minute=0, day=10):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=TEHRAN_TZ)


def test_nothing_is_due_before_the_report_hour():
    assert due_kinds(local(22, 59), 23) == []


def test_daily_is_due_from_the_report_hour_on():
    assert due_kinds(local(23, 0), 23) == ["daily"]
    assert due_kinds(local(23, 59), 23) == ["daily"]


def test_weekly_is_added_on_fridays_only():
    assert due_kinds(local(23, 0, day=11), 23) == ["daily", "weekly"]  # 11 Dec 2026 is a Friday
    assert due_kinds(local(23, 0, day=10), 23) == ["daily"]


def scenario(body, settings_rows=({},)):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            for i, changes in enumerate(settings_rows):
                s.add(GroupSettings(chat_id=CHAT - i, **changes))
            await s.commit()
        sent = []

        async def send(chat_id, text):
            sent.append((chat_id, text))
            return 1

        try:
            return await body(factory, send, sent)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_a_report_is_sent_once_and_never_twice():
    async def body(factory, send, sent):
        assert await run_discard(factory, send, tehran(22, 59, day=10)) == 0   # too early
        assert await run_discard(factory, send, tehran(23, 0, day=10)) == 1    # on time
        assert await run_discard(factory, send, tehran(23, 30, day=10)) == 0   # already sent
        assert await run_discard(factory, send, tehran(23, 0, day=11)) == 2    # Friday: daily + weekly
        assert [t.split("\n")[0] for _, t in sent] == [
            "📊 گزارش روزانه", "📊 گزارش روزانه", "📊 گزارش هفتگی"
        ]

    scenario(body)


async def run_discard(factory, send, when):
    return await run_due_reports(factory, send, when)


def test_disabled_groups_get_no_reports():
    async def body(factory, send, sent):
        assert await run_due_reports(factory, send, tehran(23, 5)) == 0

    scenario(body, settings_rows=({"reports_enabled": False},))


def test_report_hour_comes_from_settings():
    async def body(factory, send, sent):
        assert await run_due_reports(factory, send, tehran(20, 30)) == 0
        assert await run_due_reports(factory, send, tehran(21, 0)) == 1

    scenario(body, settings_rows=({"report_hour": 21},))


def test_each_group_is_handled_separately():
    async def body(factory, send, sent):
        assert await run_due_reports(factory, send, tehran(23, 5)) == 2
        assert {chat for chat, _ in sent} == {CHAT, CHAT - 1}

    scenario(body, settings_rows=({}, {}))


def test_another_bot_copy_cannot_send_the_same_report_again():
    async def body(factory, send, sent):
        async with factory() as s:  # the other copy already wrote the log entry
            s.add(ReportLog(chat_id=CHAT, kind="daily", period_end=dt.date(2026, 12, 10)))
            await s.commit()
        assert await run_due_reports(factory, send, tehran(23, 5, day=10)) == 0
        assert sent == []

    scenario(body)


def test_a_failing_send_is_logged_once_and_not_retried_every_minute():
    async def body(factory, send, sent):
        async def broken(chat_id, text):
            raise RuntimeError("telegram is down")

        assert await run_due_reports(factory, broken, tehran(23, 5)) == 1
        assert await run_due_reports(factory, send, tehran(23, 6)) == 0  # not sent again
        async with factory() as s:
            entry = (await s.scalars(select(ReportLog))).one()
        assert entry.delivered == 0

    scenario(body)
