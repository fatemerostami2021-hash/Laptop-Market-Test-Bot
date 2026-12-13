"""Settings and moderation lookups behind the admin commands (step 8, service layer)."""
import asyncio
import datetime as dt

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import AdminAction, GroupSettings, User, WarningRecord
from app.services import admin_moderation as mod
from app.services import admin_settings as cfg
from tests.helpers import CHAT


@pytest.fixture(autouse=True)
def clean_pending():
    cfg._pending.clear()
    yield
    cfg._pending.clear()


def db(body):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


# ---- parsing --------------------------------------------------------------------------
def test_every_editable_name_is_a_real_column_and_timezone_is_not_editable():
    assert all(hasattr(GroupSettings, name) for name in cfg.EDITABLE)
    assert "timezone" not in cfg.EDITABLE and "chat_id" not in cfg.EDITABLE


def test_numbers_are_checked_against_their_range():
    assert cfg.parse_value("max_offers_per_day", "2") == 2
    assert cfg.parse_value("max_offers_per_day", "۵") == 5  # Persian digits
    for bad in ("0", "21", "-1", "two", "1.5", ""):
        with pytest.raises(ValueError):
            cfg.parse_value("max_offers_per_day", bad)
    assert cfg.parse_value("offer_end_hour", "24") == 24
    with pytest.raises(ValueError):
        cfg.parse_value("report_hour", "24")  # a report hour is 0 to 23
    assert cfg.parse_value("duplicate_window_days", "0") == 0  # 0 turns the check off


def test_booleans_accept_english_and_persian_words():
    assert all(cfg.parse_value("exempt_admins", w) is True for w in ("on", "TRUE", "1", "روشن"))
    assert all(cfg.parse_value("exempt_admins", w) is False for w in ("off", "false", "0", "خاموش"))
    with pytest.raises(ValueError):
        cfg.parse_value("exempt_admins", "maybe")


def test_only_turning_on_enforcement_needs_confirmation():
    assert cfg.needs_confirmation("enforce_rules", True)
    assert not cfg.needs_confirmation("enforce_rules", False)
    assert not cfg.needs_confirmation("max_warnings", 5)


# ---- applying and history -------------------------------------------------------------
def test_apply_change_writes_the_setting_and_an_audit_row():
    async def body(factory):
        async with factory() as s:
            result = await cfg.apply_change(s, CHAT, 7, "Admin One", "max_offers_per_day", 3)
        async with factory() as s:
            settings = await s.get(GroupSettings, CHAT)
            actions = (await s.scalars(select(AdminAction))).all()
            history = await cfg.format_history(s, CHAT)
        return result, settings, actions, history

    result, settings, actions, history = db(body)
    assert (result.old, result.new) == (1, 3) and settings.max_offers_per_day == 3
    assert len(actions) == 1 and actions[0].detail == "max_offers_per_day: 1 -> 3"
    assert "Admin One" in history and "max_offers_per_day: 1 -> 3" in history


def test_unknown_names_are_refused_even_if_called_directly():
    async def body(factory):
        async with factory() as s:
            await cfg.apply_change(s, CHAT, 7, None, "timezone", "UTC")

    with pytest.raises(ValueError):
        db(body)


def test_empty_history_has_a_message():
    async def body(factory):
        async with factory() as s:
            return await cfg.format_history(s, CHAT)

    assert "هیچ تغییری" in db(body)


def test_settings_text_lists_every_name_with_its_value():
    text = cfg.format_settings(GroupSettings(
        chat_id=CHAT, max_offers_per_day=1, offer_start_hour=10, offer_end_hour=22,
        duplicate_window_days=7, max_warnings=3, mute_hours=24, exempt_admins=True,
        enforce_rules=False, reports_enabled=True, report_hour=23,
    ))
    assert all(name in text for name in cfg.EDITABLE)
    assert "enforce_rules = خاموش" in text and "max_offers_per_day = 1" in text


# ---- confirmation tokens ----------------------------------------------------------------
def test_a_confirmation_works_once_and_only_for_the_admin_who_asked():
    token = cfg.create_pending(CHAT, 7, "enforce_rules", True, now=1000)
    assert cfg.take_pending(token, 8, now=1001)[0] == "not_yours"  # someone else: not consumed
    state, pending = cfg.take_pending(token, 7, now=1002)
    assert state == "ok" and pending.name == "enforce_rules" and pending.value is True
    assert cfg.take_pending(token, 7, now=1003)[0] == "missing"  # already used


def test_a_confirmation_expires_after_five_minutes():
    token = cfg.create_pending(CHAT, 7, "enforce_rules", True, now=1000)
    assert cfg.take_pending(token, 7, now=1000 + cfg.CONFIRM_TTL_SECONDS + 1)[0] == "expired"
    assert cfg.take_pending(token, 7, now=1001)[0] == "missing"


def test_cancel_removes_the_request_but_only_for_its_owner():
    token = cfg.create_pending(CHAT, 7, "enforce_rules", True)
    assert not cfg.drop_pending(token, 8)
    assert cfg.drop_pending(token, 7)
    assert cfg.take_pending(token, 7)[0] == "missing"


# ---- finding users, warnings, unmute -----------------------------------------------------
async def seed_user(factory, telegram_id=100, username="Seller", active=2, inactive=1):
    async with factory() as s:
        user = User(telegram_id=telegram_id, username=username, full_name="Seller Name")
        s.add(user)
        await s.flush()
        for i in range(active + inactive):
            s.add(WarningRecord(
                user_id=user.id, chat_id=CHAT, reason=f"reason {i}", active=i >= inactive,
                created_at=dt.datetime(2026, 12, 10, 12, i, tzinfo=dt.timezone.utc),
            ))
        await s.commit()
        return user.id


def test_find_user_by_reply_username_or_numeric_id():
    async def body(factory):
        await seed_user(factory)
        async with factory() as s:
            return [
                await mod.find_user(s, None, 100),
                await mod.find_user(s, "@seller", None),   # case-insensitive
                await mod.find_user(s, "seller", None),
                await mod.find_user(s, "100", None),
                await mod.find_user(s, "@nobody", None),
                await mod.find_user(s, None, None),
            ]

    found = db(body)
    assert [u is not None for u in found] == [True, True, True, True, False, False]


def test_warning_summary_counts_and_text():
    async def body(factory):
        await seed_user(factory)
        async with factory() as s:
            user = await mod.find_user(s, "@seller", None)
            return await mod.warning_summary(s, CHAT, user)

    summary = db(body)
    assert (summary.active, summary.total, summary.mutes) == (2, 3, 0)
    text = mod.format_summary(summary, max_warnings=3)
    assert "@Seller" in text and "اخطار فعال: 2 از 3" in text and "reason 2" in text


def test_unmute_clears_active_warnings_and_is_logged():
    async def body(factory):
        await seed_user(factory)
        async with factory() as s:
            user = await mod.find_user(s, "@seller", None)
            cleared = await mod.record_unmute(s, CHAT, 7, "Admin One", user)
        async with factory() as s:
            active = (await s.scalars(select(WarningRecord).where(WarningRecord.active.is_(True)))).all()
            actions = (await s.scalars(select(AdminAction))).all()
        return cleared, active, actions

    cleared, active, actions = db(body)
    assert cleared == 2 and active == []
    assert actions[0].action == "unmute" and "@Seller" in actions[0].detail
