"""Report numbers and text (step 7)."""
import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import Restriction, User, WarningRecord
from app.services.offer_flow import process_offer
from app.services.offer_parser import check_offer
from app.services.reports import DAILY, WEEKLY, build_report, format_report, period_days
from tests.helpers import CHAT, INCOMPLETE, VALID, make_message, run_scenario, tehran, with_price

TEHRAN = ZoneInfo("Asia/Tehran")
THURSDAY = dt.date(2026, 12, 10)


def at(hour, minute=0, day=10):
    """Tehran clock time on Thursday 10 December 2026 (the day the reports are about)."""
    return tehran(hour, minute, day)


def utc(hour, minute=0, day=10):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.timezone.utc)


def report_scenario(steps, extra=None, kind=DAILY, today=THURSDAY):
    """steps: (text, when, user_id). Runs them through the rules, then builds the report."""

    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        for i, (text, when, uid) in enumerate(steps, start=1):
            async with factory() as s:
                await process_offer(s, make_message(text, when, uid, i), check_offer(text), False)
        if extra:
            async with factory() as s:
                await extra(s)
        async with factory() as s:
            data = await build_report(s, CHAT, kind, today, TEHRAN)
        await engine.dispose()
        return data

    return asyncio.run(go())


def test_period_days():
    assert period_days(DAILY, THURSDAY) == (THURSDAY, THURSDAY)
    assert period_days(WEEKLY, THURSDAY) == (dt.date(2026, 12, 4), THURSDAY)


def test_flow_stores_a_machine_readable_reject_code():
    _, stored = run_scenario([
        (INCOMPLETE, tehran(12), 1, False),   # invalid
        (VALID, tehran(12), 2, False),        # accepted
        (VALID, tehran(12), 2, False),        # limit
        (VALID, tehran(3), 3, False),         # outside hours
        (with_price("43000000"), tehran(12, day=9), 2, False),  # accepted another day
        (with_price("43000000"), tehran(12, day=10), 2, False),  # duplicate of the day before
    ])
    assert [o.reject_code for o in stored] == [
        "invalid", None, "limit", "outside_hours", None, "duplicate"
    ]


def test_daily_numbers():
    data = report_scenario([
        (VALID, at(12), 1),                  # accepted
        (VALID, at(13), 1),                  # limit
        (INCOMPLETE, at(14), 2),             # invalid
        (INCOMPLETE, at(15), 2),             # invalid
        (VALID, at(3), 3),                   # outside hours
        (VALID, at(12, day=9), 4),           # yesterday: not in the report
        (VALID, at(12, day=11), 5),          # tomorrow: not in the report
    ])
    assert data.accepted == 1
    assert data.rejected == {"limit": 1, "invalid": 2, "outside_hours": 1}
    assert data.rejected_total == 4
    assert data.active_users == 3
    assert data.top_violators == [("user2", 2), ("user1", 1), ("user3", 1)]


def test_weekly_covers_seven_days_including_today():
    steps = [(VALID, tehran(12, day=d), 100 + d) for d in (3, 4, 10, 11)]
    data = report_scenario(steps, kind=WEEKLY)
    # 3 Dec is 7 days before 10 Dec (outside), 4 Dec and 10 Dec are inside, 11 Dec is the future
    assert data.accepted == 2 and data.start_day == dt.date(2026, 12, 4)


def test_warnings_and_mutes_follow_tehran_midnight_not_utc():
    async def extra(s):
        user = (await s.scalars(__import__("sqlalchemy").select(User))).first()
        for when in (utc(20, 29), utc(20, 30)):  # 23:59 Thursday and 00:00 Friday in Tehran
            s.add(WarningRecord(user_id=user.id, chat_id=CHAT, reason="x", created_at=when))
        s.add(Restriction(user_id=user.id, chat_id=CHAT, until=utc(23), created_at=utc(20, 29)))
        await s.commit()

    data = report_scenario([(VALID, at(12), 1)], extra=extra)
    assert data.warnings == 1 and data.mutes == 1  # only the 23:59 ones belong to Thursday


def test_text_has_jalali_date_numbers_and_top_violators():
    data = report_scenario([
        (VALID, at(12), 1), (INCOMPLETE, at(13), 2), (INCOMPLETE, at(14), 2),
    ])
    text = format_report(data, title="گروه تست")
    assert "📊 گزارش روزانه" in text and "گروه تست" in text
    assert "پنجشنبه 1405/09/19" in text
    assert "پذیرفته‌شده: 1" in text and "ردشده: 2" in text
    assert "قالب نادرست: 2" in text
    assert "1. user2 (2)" in text


def test_weekly_text_shows_a_date_range():
    data = report_scenario([(VALID, at(12), 1)], kind=WEEKLY)
    text = format_report(data)
    assert "گزارش هفتگی" in text and "1405/09/13 تا 1405/09/19" in text


def test_empty_period_still_gives_a_readable_report():
    text = format_report(report_scenario([]))
    assert "پذیرفته‌شده: 0" in text and "بیشترین آفر ردشده" not in text
