"""The Telegram side of step 6, tested with fake messages (no real Telegram, no real database)."""
import asyncio
import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot.handlers import offers
from app.db.base import Base
from app.db.models import GroupSettings, Restriction, WarningRecord
from tests.helpers import CHAT, INCOMPLETE, NOON, VALID


class FakeNotice:
    async def delete(self):
        pass


class FakeBot:
    def __init__(self, fail_mute=False):
        self.fail_mute = fail_mute
        self.mutes = []

    async def restrict_chat_member(self, **kwargs):
        if self.fail_mute:
            raise RuntimeError("not a supergroup")
        self.mutes.append(kwargs)


class FakeUser:
    def __init__(self, user_id):
        self.id = user_id
        self.username = None
        self.full_name = f"user{user_id}"

    def mention_html(self):
        return f'<a href="tg://user?id={self.id}">{self.full_name}</a>'


class FakeMessage:
    def __init__(self, text, mid, bot, chat_type="supergroup", user_id=1, fail_delete=False):
        self.text = text
        self.message_id = mid
        self.date = NOON
        self.chat = type("Chat", (), {"id": CHAT, "type": chat_type})()
        self.from_user = FakeUser(user_id)
        self.bot = bot
        self.fail_delete = fail_delete
        self.deleted = False
        self.replies = []
        self.answers = []

    async def delete(self):
        if self.fail_delete:
            raise RuntimeError("no delete right")
        self.deleted = True

    async def reply(self, text, **kwargs):
        self.replies.append(text)
        return FakeNotice()

    async def answer(self, text, **kwargs):
        self.answers.append(text)
        return FakeNotice()


def run_handler(test_body, monkeypatch, settings_changes=None, admin=False, session_factory=None):
    """Prepares an in-memory database, patches the handler's dependencies, runs test_body."""

    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            s.add(GroupSettings(chat_id=CHAT, **(settings_changes or {})))
            await s.commit()

        scheduled = []

        async def fake_is_admin(message):
            return admin

        monkeypatch.setattr(offers, "SessionLocal", session_factory or factory)
        monkeypatch.setattr(offers, "is_chat_admin", fake_is_admin)
        monkeypatch.setattr(offers, "delete_later", lambda notice, seconds: scheduled.append(seconds))
        try:
            return await test_body(factory, scheduled)
        finally:
            await engine.dispose()

    return asyncio.run(go())


async def count(factory, model, *where):
    async with factory() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


ENFORCE = {"enforce_rules": True}


def test_observation_mode_only_explains_and_deletes_nothing(monkeypatch):
    async def body(factory, scheduled):
        bot = FakeBot()
        msg = FakeMessage(INCOMPLETE, 1, bot)
        await offers.on_text(msg)
        assert not msg.deleted and bot.mutes == []
        assert "حالت مشاهده" in msg.replies[0] and "فیلدهای کم" in msg.replies[0]
        assert await count(factory, WarningRecord) == 0

    run_handler(body, monkeypatch)  # enforce_rules is off by default


def test_enforcement_deletes_warns_and_sends_a_self_deleting_notice(monkeypatch):
    async def body(factory, scheduled):
        msg = FakeMessage(INCOMPLETE, 1, FakeBot())
        await offers.on_text(msg)
        assert msg.deleted
        assert msg.replies == [] and len(msg.answers) == 1  # not a reply: the original is gone
        assert "اخطار 1 از 3" in msg.answers[0] and "حذف شد" in msg.answers[0]
        assert "tg://user?id=1" in msg.answers[0]
        assert scheduled == [offers.NOTICE_TTL_SECONDS]
        assert await count(factory, WarningRecord) == 1

    run_handler(body, monkeypatch, ENFORCE)


def test_third_warning_mutes_the_user(monkeypatch):
    async def body(factory, scheduled):
        bot = FakeBot()
        msgs = [FakeMessage(INCOMPLETE, mid, bot) for mid in (1, 2, 3)]
        for m in msgs:
            await offers.on_text(m)
        assert len(bot.mutes) == 1
        mute = bot.mutes[0]
        assert mute["user_id"] == 1 and mute["permissions"].can_send_messages is False
        assert mute["until_date"] > dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=23)
        assert "24 ساعت" in msgs[2].answers[0]
        assert await count(factory, Restriction) == 1
        assert await count(factory, WarningRecord, WarningRecord.active.is_(True)) == 0

    run_handler(body, monkeypatch, ENFORCE)


def test_limit_violations_are_punished_too(monkeypatch):
    async def body(factory, scheduled):
        bot = FakeBot()
        first, second = FakeMessage(VALID, 1, bot), FakeMessage(VALID, 2, bot)
        await offers.on_text(first)
        await offers.on_text(second)
        assert not first.deleted and "✅" in first.replies[0]  # accepted offers are never touched
        assert second.deleted and "سقف آفر روزانه" in second.answers[0]

    run_handler(body, monkeypatch, ENFORCE)


def test_exempt_admin_is_never_punished(monkeypatch):
    async def body(factory, scheduled):
        msg = FakeMessage(INCOMPLETE, 1, FakeBot())
        await offers.on_text(msg)
        assert not msg.deleted and await count(factory, WarningRecord) == 0
        assert "فیلدهای کم" in msg.replies[0] and "اخطار" not in msg.replies[0]

    run_handler(body, monkeypatch, ENFORCE, admin=True)


def test_private_chat_is_never_moderated(monkeypatch):
    async def body(factory, scheduled):
        msg = FakeMessage(INCOMPLETE, 1, FakeBot(), chat_type="private")
        await offers.on_text(msg)
        assert not msg.deleted and await count(factory, WarningRecord) == 0

    run_handler(body, monkeypatch, ENFORCE)


def test_if_the_bot_cannot_delete_the_notice_says_so_and_replies(monkeypatch):
    async def body(factory, scheduled):
        msg = FakeMessage(INCOMPLETE, 1, FakeBot(), fail_delete=True)
        await offers.on_text(msg)
        assert msg.answers == [] and "اجازه حذف پیام را ندارد" in msg.replies[0]
        assert await count(factory, WarningRecord) == 1  # the warning is still recorded

    run_handler(body, monkeypatch, ENFORCE)


def test_if_muting_fails_the_notice_does_not_claim_a_mute(monkeypatch):
    async def body(factory, scheduled):
        bot = FakeBot(fail_mute=True)
        msgs = [FakeMessage(INCOMPLETE, mid, bot) for mid in (1, 2, 3)]
        for m in msgs:
            await offers.on_text(m)
        assert "نتوانست" in msgs[2].answers[0]
        assert "امکان ارسال پیام ندارید" not in msgs[2].answers[0]

    run_handler(body, monkeypatch, ENFORCE)


def test_when_the_database_fails_nothing_is_deleted(monkeypatch):
    def broken_session():
        raise RuntimeError("database is down")

    async def body(factory, scheduled):
        msg = FakeMessage(INCOMPLETE, 1, FakeBot())
        await offers.on_text(msg)
        assert not msg.deleted and "فیلدهای کم" in msg.replies[0]

    run_handler(body, monkeypatch, ENFORCE, session_factory=broken_session)
