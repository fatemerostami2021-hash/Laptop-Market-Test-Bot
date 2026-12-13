"""The admin commands as the bot sees them (step 8), with fake Telegram objects."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot.handlers import admin_commands as handlers
from app.db.base import Base
from app.db.models import AdminAction, GroupSettings, User, WarningRecord
from app.services import admin_settings as cfg
from tests.helpers import CHAT, NOON

ADMIN, MEMBER, OTHER_ADMIN = 7, 8, 9


@pytest.fixture(autouse=True)
def clean_pending():
    cfg._pending.clear()
    yield
    cfg._pending.clear()


class FakeBot:
    def __init__(self, admins=(ADMIN, OTHER_ADMIN), fail_dm=False, fail_restrict=False):
        self.admins = set(admins)
        self.fail_dm = fail_dm
        self.fail_restrict = fail_restrict
        self.dms = []         # (user_id, text, reply_markup)
        self.restricted = []  # kwargs of restrict_chat_member

    async def get_chat_member(self, chat_id, user_id):
        return NS(status="administrator" if user_id in self.admins else "member")

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fail_dm:
            raise RuntimeError("user never pressed Start")
        self.dms.append((chat_id, text, reply_markup))

    async def me(self):
        return NS(username="test_bot")

    async def get_chat(self, chat_id):
        return NS(permissions=NS(tag="group-default"))

    async def restrict_chat_member(self, **kwargs):
        if self.fail_restrict:
            raise RuntimeError("not allowed")
        self.restricted.append(kwargs)


class FakeMessage:
    def __init__(self, bot, user_id=ADMIN, chat_type="supergroup", reply_to=None):
        self.bot = bot
        self.from_user = NS(id=user_id, full_name=f"user{user_id}")
        self.chat = NS(id=CHAT if chat_type != "private" else user_id, type=chat_type)
        self.date = NOON
        self.reply_to_message = NS(from_user=NS(id=reply_to)) if reply_to else None
        self.deleted = False
        self.replies = []
        self.answers = []  # (text, reply_markup)

    async def delete(self):
        self.deleted = True

    async def reply(self, text, **kwargs):
        self.replies.append(text)

    async def answer(self, text, reply_markup=None, **kwargs):
        self.answers.append((text, reply_markup))


class FakeCallback:
    def __init__(self, bot, data, user_id=ADMIN):
        self.bot = bot
        self.data = data
        self.from_user = NS(id=user_id, full_name=f"user{user_id}")
        self.alerts = []
        self.edits = []
        outer = self

        class Msg:
            async def edit_text(self, text):
                outer.edits.append(text)

        self.message = Msg()

    async def answer(self, text=None, show_alert=False):
        self.alerts.append(text)


def cmd(args=None, name="x"):
    return NS(command=name, args=args)


def run(body, monkeypatch, groups=1):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            for i in range(groups):
                s.add(GroupSettings(chat_id=CHAT - i))
            await s.commit()
        monkeypatch.setattr(handlers, "SessionLocal", factory)
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


async def settings_of(factory):
    async with factory() as s:
        return await s.get(GroupSettings, CHAT)


# ---- who may use the commands ------------------------------------------------------------
def test_members_get_no_answer_and_their_message_stays(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        for handler, args in ((handlers.on_settings, None), (handlers.on_set, "max_warnings 5")):
            msg = FakeMessage(bot, MEMBER)
            await (handler(msg) if args is None else handler(msg, cmd(args)))
            assert bot.dms == [] and msg.replies == [] and not msg.deleted
        assert (await settings_of(factory)).max_warnings == 3

    run(body, monkeypatch)


def test_settings_go_to_the_admin_privately_and_the_command_is_removed(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        msg = FakeMessage(bot)
        await handlers.on_settings(msg)
        assert bot.dms[0][0] == ADMIN and "max_offers_per_day = 1" in bot.dms[0][1]
        assert msg.deleted and msg.replies == []

    run(body, monkeypatch)


def test_an_admin_who_never_started_the_bot_gets_a_start_link(monkeypatch):
    async def body(factory):
        msg = FakeMessage(FakeBot(fail_dm=True))
        await handlers.on_settings(msg)
        assert "https://t.me/test_bot?start=admin" in msg.replies[0]
        assert not msg.deleted

    run(body, monkeypatch)


def test_private_chat_works_with_one_group_and_not_with_two(monkeypatch):
    async def one(factory):
        msg = FakeMessage(FakeBot(), chat_type="private")
        await handlers.on_settings(msg)
        assert "max_offers_per_day" in msg.answers[0][0]

    run(one, monkeypatch)

    async def two(factory):
        msg = FakeMessage(FakeBot(), chat_type="private")
        await handlers.on_settings(msg)
        assert msg.answers == []  # which group? the command must be used inside the group

    run(two, monkeypatch, groups=2)


def test_help_is_for_admins_only(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_help(FakeMessage(bot, MEMBER))
        assert bot.dms == []
        await handlers.on_help(FakeMessage(bot))
        assert "/settings" in bot.dms[0][1] and "/unmute" in bot.dms[0][1]

    run(body, monkeypatch)


# ---- /set ----------------------------------------------------------------------------------
def test_set_changes_a_value_and_reports_old_and_new(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("max_offers_per_day 2"))
        assert "✅ max_offers_per_day: 1 ← 2" in bot.dms[0][1]
        assert (await settings_of(factory)).max_offers_per_day == 2
        async with factory() as s:
            assert (await s.scalars(select(AdminAction))).one().admin_id == ADMIN
        await handlers.on_set(FakeMessage(bot), cmd("max_offers_per_day 2"))
        assert "از قبل" in bot.dms[1][1]  # nothing changed, and it says so

    run(body, monkeypatch)


def test_set_refuses_bad_input_and_changes_nothing(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        for args in ("max_offers_per_day 0", "max_offers_per_day abc", "timezone UTC",
                     "nonsense 1", "max_warnings", "a b c", None):
            await handlers.on_set(FakeMessage(bot), cmd(args))
        assert len(bot.dms) == 7
        assert "بین 1 و 20" in bot.dms[0][1] and "عدد صحیح" in bot.dms[1][1]
        assert "نام‌های مجاز" in bot.dms[2][1] and "روش استفاده" in bot.dms[6][1]
        settings = await settings_of(factory)
        assert (settings.max_offers_per_day, settings.timezone) == (1, "Asia/Tehran")
        async with factory() as s:
            assert (await s.scalars(select(AdminAction))).all() == []

    run(body, monkeypatch)


def test_turning_on_enforcement_needs_a_button_press(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("enforce_rules on"))
        _, text, markup = bot.dms[0]
        assert "حذف" in text and markup is not None
        assert (await settings_of(factory)).enforce_rules is False  # not yet
        confirm, cancel = markup.inline_keyboard[0]

        callback = FakeCallback(bot, confirm.callback_data)
        await handlers.on_confirm(callback)
        assert (await settings_of(factory)).enforce_rules is True
        assert "enforce_rules: خاموش ← روشن" in callback.edits[0]

        again = FakeCallback(bot, confirm.callback_data)  # the same button twice
        await handlers.on_confirm(again)
        assert "معتبر نیست" in again.alerts[0]

    run(body, monkeypatch)


def test_cancel_and_someone_elses_button_change_nothing(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("enforce_rules on"))
        confirm, cancel = bot.dms[0][2].inline_keyboard[0]

        stranger = FakeCallback(bot, confirm.callback_data, user_id=OTHER_ADMIN)
        await handlers.on_confirm(stranger)
        assert "برای شما نیست" in stranger.alerts[0]
        assert (await settings_of(factory)).enforce_rules is False

        mine = FakeCallback(bot, cancel.callback_data)
        await handlers.on_cancel(mine)
        assert "لغو شد" in mine.edits[0]
        late = FakeCallback(bot, confirm.callback_data)
        await handlers.on_confirm(late)
        assert (await settings_of(factory)).enforce_rules is False

    run(body, monkeypatch)


def test_a_demoted_admin_cannot_confirm(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("enforce_rules on"))
        confirm, _ = bot.dms[0][2].inline_keyboard[0]
        bot.admins.discard(ADMIN)  # removed from the admins before pressing the button
        callback = FakeCallback(bot, confirm.callback_data)
        await handlers.on_confirm(callback)
        assert "دیگر مدیر" in callback.alerts[0]
        assert (await settings_of(factory)).enforce_rules is False

    run(body, monkeypatch)


def test_turning_enforcement_off_needs_no_confirmation(monkeypatch):
    async def body(factory):
        async with factory() as s:
            (await s.get(GroupSettings, CHAT)).enforce_rules = True
            await s.commit()
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("enforce_rules off"))
        assert (await settings_of(factory)).enforce_rules is False
        assert bot.dms[0][2] is None

    run(body, monkeypatch)


def test_no_confirmation_is_left_behind_when_the_message_cannot_be_sent(monkeypatch):
    async def body(factory):
        msg = FakeMessage(FakeBot(fail_dm=True))
        await handlers.on_set(msg, cmd("enforce_rules on"))
        assert cfg._pending == {} and "start=admin" in msg.replies[0]

    run(body, monkeypatch)


def test_history_lists_the_changes(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await handlers.on_set(FakeMessage(bot), cmd("mute_hours 12"))
        await handlers.on_history(FakeMessage(bot))
        assert "mute_hours: 24 -> 12" in bot.dms[-1][1]

    run(body, monkeypatch)


# ---- /warnings and /unmute -------------------------------------------------------------------
async def seed(factory):
    async with factory() as s:
        user = User(telegram_id=100, username="seller", full_name="Seller")
        s.add(user)
        await s.flush()
        for i in range(2):
            s.add(WarningRecord(user_id=user.id, chat_id=CHAT, reason="r", created_at=NOON))
        await s.commit()


def test_warnings_by_username_by_reply_and_unknown(monkeypatch):
    async def body(factory):
        await seed(factory)
        bot = FakeBot()
        await handlers.on_warnings(FakeMessage(bot), cmd("@seller"))
        await handlers.on_warnings(FakeMessage(bot, reply_to=100), cmd(None))
        await handlers.on_warnings(FakeMessage(bot), cmd("@nobody"))
        assert "اخطار فعال: 2 از 3" in bot.dms[0][1] and "اخطار فعال: 2 از 3" in bot.dms[1][1]
        assert "پیدا نشد" in bot.dms[2][1]

    run(body, monkeypatch)


def test_unmute_lifts_the_restriction_and_clears_warnings(monkeypatch):
    async def body(factory):
        await seed(factory)
        bot = FakeBot()
        await handlers.on_unmute(FakeMessage(bot), cmd("@seller"))
        assert bot.restricted[0]["user_id"] == 100
        assert bot.restricted[0]["permissions"].tag == "group-default"  # the group's own defaults
        assert "برداشته شد" in bot.dms[0][1] and "پاک‌شده: 2" in bot.dms[0][1]
        async with factory() as s:
            active = (await s.scalars(select(WarningRecord).where(WarningRecord.active.is_(True)))).all()
            assert active == [] and (await s.scalars(select(AdminAction))).one().action == "unmute"

    run(body, monkeypatch)


def test_if_telegram_refuses_the_database_is_not_changed(monkeypatch):
    async def body(factory):
        await seed(factory)
        bot = FakeBot(fail_restrict=True)
        await handlers.on_unmute(FakeMessage(bot), cmd("@seller"))
        assert "نتوانست" in bot.dms[0][1]
        async with factory() as s:
            active = (await s.scalars(select(WarningRecord).where(WarningRecord.active.is_(True)))).all()
            assert len(active) == 2 and (await s.scalars(select(AdminAction))).all() == []

    run(body, monkeypatch)
