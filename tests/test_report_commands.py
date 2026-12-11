"""/start, /report and /weekly (step 7), with fake messages."""
import asyncio
from types import SimpleNamespace as NS

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot.handlers import reports
from app.db.base import Base
from app.db.models import GroupSettings
from tests.helpers import CHAT, NOON


class FakeBot:
    def __init__(self, fail_dm=False, member_status="administrator"):
        self.fail_dm = fail_dm
        self.member_status = member_status
        self.dms = []

    async def send_message(self, chat_id, text):
        if self.fail_dm:
            raise RuntimeError("user never pressed Start")
        self.dms.append((chat_id, text))

    async def me(self):
        return NS(username="test_bot")

    async def get_chat_member(self, chat_id, user_id):
        return NS(status=self.member_status)


class FakeMessage:
    def __init__(self, bot, chat_type="supergroup", user_id=7):
        self.bot = bot
        self.chat = NS(id=CHAT if chat_type != "private" else user_id, type=chat_type)
        self.from_user = NS(id=user_id)
        self.date = NOON
        self.replies = []
        self.answers = []

    async def reply(self, text, **kwargs):
        self.replies.append(text)

    async def answer(self, text, **kwargs):
        self.answers.append(text)


def run(body, monkeypatch, admin=True, groups=1):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            for i in range(groups):
                s.add(GroupSettings(chat_id=CHAT - i))
            await s.commit()

        async def fake_is_admin(message):
            return admin

        monkeypatch.setattr(reports, "SessionLocal", factory)
        monkeypatch.setattr(reports, "is_chat_admin", fake_is_admin)
        try:
            await body()
        finally:
            await engine.dispose()

    asyncio.run(go())


def command(name):
    return NS(command=name)


def test_admin_gets_the_daily_report_privately(monkeypatch):
    async def body():
        bot = FakeBot()
        msg = FakeMessage(bot)
        await reports.on_report(msg, command("report"))
        assert len(bot.dms) == 1 and bot.dms[0][0] == 7
        assert "گزارش روزانه" in bot.dms[0][1]
        assert "چت خصوصی" in msg.replies[0] and "گزارش روزانه" not in msg.replies[0]

    run(body, monkeypatch)


def test_weekly_command_sends_the_weekly_report(monkeypatch):
    async def body():
        bot = FakeBot()
        await reports.on_report(FakeMessage(bot), command("weekly"))
        assert "گزارش هفتگی" in bot.dms[0][1]

    run(body, monkeypatch)


def test_members_get_no_report_and_no_answer(monkeypatch):
    async def body():
        bot = FakeBot()
        msg = FakeMessage(bot)
        await reports.on_report(msg, command("report"))
        assert bot.dms == [] and msg.replies == [] and msg.answers == []

    run(body, monkeypatch, admin=False)


def test_admin_who_never_started_the_bot_gets_a_link(monkeypatch):
    async def body():
        msg = FakeMessage(FakeBot(fail_dm=True))
        await reports.on_report(msg, command("report"))
        assert "https://t.me/test_bot?start=report" in msg.replies[0]

    run(body, monkeypatch)


def test_private_chat_uses_the_only_known_group(monkeypatch):
    async def body():
        msg = FakeMessage(FakeBot(), chat_type="private")
        await reports.on_report(msg, command("report"))
        assert "گزارش روزانه" in msg.answers[0]

    run(body, monkeypatch)


def test_private_chat_with_several_groups_asks_for_the_group_command(monkeypatch):
    async def body():
        msg = FakeMessage(FakeBot(), chat_type="private")
        await reports.on_report(msg, command("report"))
        assert "داخل گروه" in msg.answers[0]

    run(body, monkeypatch, groups=2)


def test_private_chat_of_a_non_admin_gets_no_report(monkeypatch):
    async def body():
        msg = FakeMessage(FakeBot(member_status="member"), chat_type="private")
        await reports.on_report(msg, command("report"))
        assert "داخل گروه" in msg.answers[0]

    run(body, monkeypatch)


def test_start_greets_only_in_private_chats(monkeypatch):
    async def body():
        private, group = FakeMessage(FakeBot(), "private"), FakeMessage(FakeBot())
        await reports.on_start(private)
        await reports.on_start(group)
        assert "گزارش" in private.answers[0] and group.answers == []

    run(body, monkeypatch)
