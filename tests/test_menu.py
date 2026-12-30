"""/start, /help and the main menu buttons of the private chat."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommandScopeChat
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot import keyboards as kb
from app.bot.handlers import admin_commands, menu, profile, reports
from app.db.base import Base
from app.db.models import GroupSettings
from app.services import profiles
from tests.helpers import CHAT, NOON

SELLER, ADMIN = 100, 7


class FakeBot:
    def __init__(self, admins=(ADMIN,)):
        self.admins = set(admins)
        self.menus = []
        self.dms = []

    async def get_chat_member(self, chat_id, user_id):
        return NS(status="administrator" if user_id in self.admins else "member")

    async def set_my_commands(self, commands_list, scope=None):
        self.menus.append((commands_list, scope))

    async def send_message(self, chat_id, text, reply_markup=None):
        self.dms.append((chat_id, text))

    async def me(self):
        return NS(username="test_bot")


class Conversation:
    def __init__(self, user_id, bot=None, chat_type="private"):
        self.user_id = user_id
        self.bot = bot or FakeBot()
        self.chat_type = chat_type
        self.state = FSMContext(
            storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=user_id, user_id=user_id)
        )
        self.sent = []

    def message(self, text=None):
        talk = self
        msg = NS(
            text=text, date=NOON, bot=self.bot, reply_to_message=None,
            chat=NS(type=self.chat_type, id=self.user_id if self.chat_type == "private" else CHAT),
            from_user=NS(id=self.user_id, username="u", full_name="Fatemeh"),
        )

        async def answer(reply_text, reply_markup=None, **kwargs):
            talk.sent.append((reply_text, reply_markup))

        msg.answer = answer
        msg.reply = answer

        async def delete():
            pass

        msg.delete = delete
        return msg

    @property
    def last(self):
        return self.sent[-1][0]

    @property
    def last_markup(self):
        return self.sent[-1][1]


def labels(markup):
    return [button.text for row in markup.keyboard for button in row]


def run(body, monkeypatch, with_group=True):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if with_group:
            async with factory() as s:
                s.add(GroupSettings(chat_id=CHAT))
                await s.commit()
        for module in (menu, profile, reports, admin_commands):
            monkeypatch.setattr(module, "SessionLocal", factory)
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


# ---- the keyboards ------------------------------------------------------------------------------
def test_the_main_menu_is_persistent_and_only_admins_get_the_extra_row():
    seller, admin = kb.main_menu(False), kb.main_menu(True)
    assert seller.is_persistent and seller.resize_keyboard
    assert labels(seller) == [
        kb.BTN_NEW_LISTING, kb.BTN_MY_LISTINGS, kb.BTN_PROFILE, kb.BTN_REGISTER, kb.BTN_PANEL, kb.BTN_HELP,
    ]
    assert kb.BTN_SETTINGS in labels(admin) and kb.BTN_REPORT in labels(admin)


# ---- /start ---------------------------------------------------------------------------------------
def test_a_new_seller_is_invited_to_register(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        await menu.on_start(talk.message("/start"), talk.state)
        assert "ثبت‌نام" in talk.last and "مدیر گروه" not in talk.last  # no admin talk for a seller
        assert kb.BTN_SETTINGS not in labels(talk.last_markup)
        assert talk.bot.menus == []  # sellers use the default menu, nothing is set for them

    run(body, monkeypatch)


def test_a_registered_seller_is_greeted_by_name(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        async with factory() as s:
            await profiles.save_profile(
                s, NS(id=SELLER, username="u", full_name="Fatemeh"), "فاطمه رستمی", "+98912", None,
                dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc),
            )
        await menu.on_start(talk.message("/start"), talk.state)
        assert "خوش آمدید فاطمه رستمی" in talk.last

    run(body, monkeypatch)


def test_an_admin_gets_the_extra_menu_row_and_the_command_menu(monkeypatch):
    async def body(factory):
        talk = Conversation(ADMIN)
        await menu.on_start(talk.message("/start"), talk.state)
        assert "مدیر گروه" in talk.last and kb.BTN_SETTINGS in labels(talk.last_markup)
        commands_list, scope = talk.bot.menus[0]
        assert isinstance(scope, BotCommandScopeChat) and scope.chat_id == ADMIN
        assert "settings" in [c.command for c in commands_list]

    run(body, monkeypatch)


def test_start_clears_an_unfinished_registration(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        await talk.state.set_state(profile.Registration.name)
        await menu.on_start(talk.message("/start"), talk.state)
        assert await talk.state.get_state() is None

    run(body, monkeypatch)


# ---- /help ----------------------------------------------------------------------------------------
def test_sellers_get_the_seller_help_and_admins_get_the_admin_help_too(monkeypatch):
    async def body(factory):
        seller, admin = Conversation(SELLER), Conversation(ADMIN)
        await menu.on_help(seller.message("/help"))
        await menu.on_help(admin.message("/help"))
        assert "ثبت‌نام" in seller.last and "/settings" not in seller.last
        assert "ثبت‌نام" in admin.last and "/settings" in admin.last

    run(body, monkeypatch)


def test_help_in_a_group_is_answered_to_admins_privately_and_ignored_for_members(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        member = Conversation(SELLER, bot, chat_type="supergroup")
        await menu.on_help(member.message("/help"))
        assert bot.dms == [] and member.sent == []
        admin = Conversation(ADMIN, bot, chat_type="supergroup")
        await menu.on_help(admin.message("/help"))
        assert bot.dms and "/settings" in bot.dms[0][1]

    run(body, monkeypatch)


# ---- the buttons ------------------------------------------------------------------------------------
def test_pressing_a_menu_button_in_the_middle_of_registration_is_not_saved_as_a_name(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        await talk.state.set_state(profile.Registration.name)
        await menu.on_profile_button(talk.message(kb.BTN_PROFILE), talk.state)
        assert await talk.state.get_state() is None  # the registration was left
        assert "هنوز ثبت‌نام نکرده‌اید" in talk.last

    run(body, monkeypatch)


def test_the_register_and_help_buttons_work(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        await menu.on_register_button(talk.message(kb.BTN_REGISTER), talk.state)
        assert "فقط مدیران" in talk.last
        await menu.on_help_button(talk.message(kb.BTN_HELP), talk.state)
        assert "راهنما" in talk.last

    run(body, monkeypatch)


def test_the_cancel_button_leaves_the_flow_and_brings_the_menu_back(monkeypatch):
    async def body(factory):
        talk = Conversation(SELLER)
        await talk.state.set_state(profile.Registration.phone)
        await profile.on_cancel(talk.message(kb.BTN_CANCEL), talk.state)
        assert "لغو شد" in talk.last and kb.BTN_PROFILE in labels(talk.last_markup)
        assert await talk.state.get_state() is None

    run(body, monkeypatch)


def test_admin_buttons_answer_admins_only(monkeypatch):
    async def body(factory):
        admin, seller = Conversation(ADMIN), Conversation(SELLER)
        await menu.on_settings_button(admin.message(kb.BTN_SETTINGS), admin.state)
        await menu.on_settings_button(seller.message(kb.BTN_SETTINGS), seller.state)
        assert "max_offers_per_day" in admin.last and seller.sent == []
        await menu.on_report_button(admin.message(kb.BTN_REPORT), admin.state)
        await menu.on_report_button(seller.message(kb.BTN_REPORT), seller.state)
        assert "گزارش روزانه" in admin.last and seller.sent == []

    run(body, monkeypatch)
