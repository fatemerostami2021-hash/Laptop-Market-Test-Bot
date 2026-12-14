"""The registration conversation and the /user admin command (step 9), with fake Telegram objects."""
import asyncio
from types import SimpleNamespace as NS

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ReplyKeyboardMarkup
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot import keyboards as kb
from app.bot.handlers import admin_commands, profile, reports
from app.db.base import Base
from app.db.models import AdminAction, GroupSettings, Profile
from app.services import profiles
from tests.helpers import CHAT, NOON

USER, ADMIN = 100, 7


class Chat:
    """One private conversation with the bot: a fake message factory plus the FSM state."""

    def __init__(self, user_id=USER, storage=None):
        self.user_id = user_id
        self.state = FSMContext(
            storage=storage or MemoryStorage(),
            key=StorageKey(bot_id=1, chat_id=user_id, user_id=user_id),
        )
        self.sent = []  # (text, reply_markup) of everything the bot said

    def message(self, text=None, contact=None, chat_type="private"):
        chat = self
        outer = NS(
            text=text, contact=contact, date=NOON, bot=FakeBot(),
            chat=NS(type=chat_type, id=self.user_id),
            from_user=NS(id=self.user_id, username="seller", full_name="Seller Name"),
        )

        async def answer(reply_text, reply_markup=None, **kwargs):
            chat.sent.append((reply_text, reply_markup))

        outer.answer = answer
        return outer

    def callback(self, data):
        chat = self
        msg = self.message()
        outer = NS(data=data, from_user=msg.from_user, message=msg, bot=msg.bot, alerts=[])

        async def answer(text=None, show_alert=False):
            outer.alerts.append(text)

        outer.answer = answer
        return outer

    @property
    def last(self):
        return self.sent[-1][0]

    @property
    def last_markup(self):
        return self.sent[-1][1]


class FakeBot:
    def __init__(self, admins=(ADMIN,)):
        self.admins = set(admins)
        self.dms = []

    async def get_chat_member(self, chat_id, user_id):
        return NS(status="administrator" if user_id in self.admins else "member")

    async def send_message(self, chat_id, text, reply_markup=None):
        self.dms.append((chat_id, text))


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
        for module in (profile, reports, admin_commands):
            monkeypatch.setattr(module, "SessionLocal", factory)
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


async def register(chat, name="فاطمه رستمی", phone="989121234567", business="فروشگاه لپ‌تاپ"):
    await profile.on_register(chat.message("/register"), chat.state)
    await profile.on_consent(chat.callback("reg:ok"), chat.state)
    await profile.on_name(chat.message(name), chat.state)
    await profile.on_contact(chat.message(contact=NS(user_id=chat.user_id, phone_number=phone)), chat.state)
    await profile.on_business(chat.message(business), chat.state)


async def stored(factory):
    async with factory() as s:
        return await profiles.get_profile(s, USER)


# ---- the happy path -------------------------------------------------------------------------
def test_full_registration_saves_a_clean_profile(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_register(chat.message("/register"), chat.state)
        assert "فقط مدیران" in chat.last and len(chat.last_markup.inline_keyboard[0]) == 2

        await profile.on_consent(chat.callback("reg:ok"), chat.state)
        assert "مرحله ۱ از ۳" in chat.last
        assert chat.last_markup.keyboard[0][0].text == kb.BTN_CANCEL
        assert await chat.state.get_state() == profile.Registration.name.state
        await profile.on_name(chat.message("  فاطمه   رستمی "), chat.state)
        assert "مرحله ۲ از ۳" in chat.last and "آیکون کیبورد" in chat.last
        assert chat.last_markup.is_persistent  # the button must not fold away
        button = chat.last_markup.keyboard[0][0]
        assert button.request_contact is True  # Telegram's own share-my-number button
        assert chat.last_markup.keyboard[1][0].text == kb.BTN_CANCEL

        await profile.on_contact(chat.message(contact=NS(user_id=USER, phone_number="989121234567")), chat.state)
        await profile.on_business(chat.message("فروشگاه لپ‌تاپ نو"), chat.state)
        saved = await stored(factory)
        assert (saved.full_name, saved.phone, saved.business_name) == (
            "فاطمه رستمی", "+989121234567", "فروشگاه لپ‌تاپ نو")
        assert saved.consented_at is not None
        assert "ثبت‌نام کامل شد" in chat.last
        menu = chat.last_markup  # back to the persistent main menu
        assert isinstance(menu, ReplyKeyboardMarkup) and menu.is_persistent
        assert kb.BTN_PROFILE in [b.text for row in menu.keyboard for b in row]
        assert await chat.state.get_state() is None

    run(body, monkeypatch)


def test_the_business_name_can_be_skipped(monkeypatch):
    async def body(factory):
        await register(Chat(), business=profiles.SKIP_TEXT)
        assert (await stored(factory)).business_name is None

    run(body, monkeypatch)


# ---- bad input -----------------------------------------------------------------------------------
def test_a_bad_name_keeps_the_user_on_the_same_step(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_consent(chat.callback("reg:ok"), chat.state)
        for bad in ("12345", "ف", "t.me/shop"):
            await profile.on_name(chat.message(bad), chat.state)
            assert chat.last.startswith("❌")
            assert await chat.state.get_state() == profile.Registration.name.state
        assert await stored(factory) is None

    run(body, monkeypatch)


def test_only_your_own_contact_is_accepted(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_consent(chat.callback("reg:ok"), chat.state)
        await profile.on_name(chat.message("فاطمه"), chat.state)
        await profile.on_contact(chat.message(contact=NS(user_id=555, phone_number="989120000000")), chat.state)
        assert "مال شما نیست" in chat.last
        assert await chat.state.get_state() == profile.Registration.phone.state
        await profile.on_phone_not_a_contact(chat.message("09121234567"))  # typing a number is refused
        assert "دکمه" in chat.last

    run(body, monkeypatch)


# ---- leaving the flow --------------------------------------------------------------------------------
def test_cancel_stops_the_flow_and_nothing_is_saved(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_consent(chat.callback("reg:ok"), chat.state)
        await profile.on_name(chat.message("فاطمه"), chat.state)
        await profile.on_cancel(chat.message("/cancel"), chat.state)
        assert "لغو شد" in chat.last and await chat.state.get_state() is None
        assert await stored(factory) is None
        await profile.on_cancel(chat.message("/cancel"), chat.state)
        assert "در حال انجامی وجود ندارد" in chat.last

    run(body, monkeypatch)


def test_declining_the_consent_saves_nothing(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_register(chat.message("/register"), chat.state)
        await profile.on_decline(chat.callback("reg:no"), chat.state)
        assert await chat.state.get_state() is None and await stored(factory) is None

    run(body, monkeypatch)


def test_registering_again_replaces_the_old_data(monkeypatch):
    async def body(factory):
        chat = Chat()
        await register(chat)
        await register(chat, name="فاطمه جدید", phone="989130000000", business=profiles.SKIP_TEXT)
        async with factory() as s:
            assert await s.scalar(select(func.count()).select_from(Profile)) == 1
        saved = await stored(factory)
        assert (saved.full_name, saved.phone, saved.business_name) == ("فاطمه جدید", "+989130000000", None)

    run(body, monkeypatch)


# ---- /profile, /deleteprofile, /start ---------------------------------------------------------------------
def test_profile_shows_the_data_or_invites_to_register(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_profile(chat.message("/profile"))
        assert "هنوز ثبت‌نام نکرده‌اید" in chat.last
        await register(chat)
        await profile.on_profile(chat.message("/profile"))
        assert "+989121234567" in chat.last
        buttons = [b.callback_data for b in chat.last_markup.inline_keyboard[0]]
        assert buttons == ["reg:start", "del:ask"]  # edit and delete are buttons, not commands to type

    run(body, monkeypatch)


def test_deleting_the_profile_needs_a_confirmation(monkeypatch):
    async def body(factory):
        chat = Chat()
        await register(chat)
        await profile.on_delete_button(chat.callback("del:ask"))  # the button on the profile card
        assert "برای همیشه پاک می‌شود" in chat.last
        await profile.on_delete_cancelled(chat.callback("del:no"))
        assert await stored(factory) is not None
        await profile.on_delete_confirmed(chat.callback("del:ok"))
        assert "پاک شد" in chat.last and await stored(factory) is None

    run(body, monkeypatch)


def test_the_register_button_opens_the_consent(monkeypatch):
    async def body(factory):
        chat = Chat()
        await profile.on_register_button(chat.callback("reg:start"), chat.state)
        assert "فقط مدیران" in chat.last

    run(body, monkeypatch)


# ---- /user for admins -------------------------------------------------------------------------------------
class AdminMessage:
    def __init__(self, bot, user_id=ADMIN, chat_type="supergroup"):
        self.bot = bot
        self.from_user = NS(id=user_id, full_name=f"user{user_id}")
        self.chat = NS(id=CHAT if chat_type != "private" else user_id, type=chat_type)
        self.reply_to_message = None
        self.deleted = False
        self.replies = []

    async def delete(self):
        self.deleted = True

    async def reply(self, text, **kwargs):
        self.replies.append(text)

    async def answer(self, text, **kwargs):
        self.replies.append(text)


def test_an_admin_can_read_a_profile_and_the_access_is_logged(monkeypatch):
    async def body(factory):
        await register(Chat())
        bot = FakeBot()
        await admin_commands.on_user(AdminMessage(bot), NS(command="user", args="@seller"))
        assert "+989121234567" in bot.dms[0][1]
        async with factory() as s:
            action = (await s.scalars(select(AdminAction))).one()
        assert action.action == "view_profile" and action.admin_id == ADMIN

    run(body, monkeypatch)


def test_members_cannot_read_profiles(monkeypatch):
    async def body(factory):
        await register(Chat())
        bot = FakeBot()
        msg = AdminMessage(bot, user_id=8)
        await admin_commands.on_user(msg, NS(command="user", args="@seller"))
        assert bot.dms == [] and msg.replies == []
        async with factory() as s:
            assert (await s.scalars(select(AdminAction))).all() == []

    run(body, monkeypatch)


def test_unknown_or_unregistered_users_are_explained(monkeypatch):
    async def body(factory):
        bot = FakeBot()
        await admin_commands.on_user(AdminMessage(bot), NS(command="user", args="@nobody"))
        assert "پیدا نشد" in bot.dms[0][1]
        async with factory() as s:  # a user who posted an offer but never registered
            from app.services.offer_store import get_or_create_user
            await get_or_create_user(s, NS(id=300, username="lurker", full_name="L"))
            await s.commit()
        await admin_commands.on_user(AdminMessage(bot), NS(command="user", args="@lurker"))
        assert "ثبت‌نام نکرده" in bot.dms[1][1]

    run(body, monkeypatch)
