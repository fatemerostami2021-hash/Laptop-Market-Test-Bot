"""The command menu is shown to admins only (step 8 follow-up)."""
import asyncio
from types import SimpleNamespace as NS

from aiogram.types import BotCommandScopeAllChatAdministrators, BotCommandScopeChat
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot import commands
from app.bot.handlers import reports
from app.db.base import Base
from app.db.models import GroupSettings
from tests.helpers import CHAT


class FakeBot:
    def __init__(self, admins=(7, 9), bots=(555,), unreachable=()):
        self.admins = [NS(user=NS(id=i, is_bot=False)) for i in admins]
        self.admins += [NS(user=NS(id=i, is_bot=True)) for i in bots]
        self.unreachable = set(unreachable)  # admins who never started the bot
        self.menus = []

    async def get_chat_administrators(self, chat_id):
        return self.admins

    async def set_my_commands(self, commands_list, scope=None):
        if isinstance(scope, BotCommandScopeChat) and scope.chat_id in self.unreachable:
            raise RuntimeError("chat not found")
        self.menus.append((commands_list, scope))

    async def get_chat_member(self, chat_id, user_id):
        return NS(status="administrator" if user_id in (7, 9) else "member")


def with_db(body):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            s.add(GroupSettings(chat_id=CHAT))
            await s.commit()
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_the_menu_lists_every_admin_command():
    names = {c.command for c in commands.ADMIN_COMMANDS}
    assert names == {"settings", "set", "history", "warnings", "unmute", "user", "report", "weekly", "help"}
    assert all(len(c.description) <= 256 for c in commands.ADMIN_COMMANDS)


def test_startup_sets_the_menu_for_group_admins_and_each_human_admin():
    async def body(factory):
        bot = FakeBot()
        done = await commands.sync_commands(bot, factory)
        scopes = [type(scope) for _, scope in bot.menus]
        assert scopes.count(BotCommandScopeAllChatAdministrators) == 1
        private = sorted(scope.chat_id for _, scope in bot.menus if isinstance(scope, BotCommandScopeChat))
        assert private == [7, 9] and done == 2  # the bot among the admins is skipped

    with_db(body)


def test_an_admin_who_never_started_the_bot_does_not_stop_the_others():
    async def body(factory):
        bot = FakeBot(unreachable=(7,))
        done = await commands.sync_commands(bot, factory)
        private = [s.chat_id for _, s in bot.menus if isinstance(s, BotCommandScopeChat)]
        assert private == [9] and done == 1

    with_db(body)


def test_start_gives_the_menu_to_admins_but_not_to_members(monkeypatch):
    async def body(factory):
        monkeypatch.setattr(reports, "SessionLocal", factory)
        for user_id, expected in ((7, 1), (8, 0)):
            bot = FakeBot()
            answers = []

            class Msg:
                chat = NS(type="private", id=user_id)
                from_user = NS(id=user_id)

                async def answer(self, text, **kwargs):
                    answers.append(text)

            msg = Msg()
            msg.bot = bot
            await reports.on_start(msg)
            assert answers  # the greeting is always sent
            assert len(bot.menus) == expected

    with_db(body)
