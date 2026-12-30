"""The command menus: sellers see seller commands, admins also see admin commands."""
import asyncio
from types import SimpleNamespace as NS

from aiogram.types import (
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot import commands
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

    def menu_for(self, scope_type, chat_id=None):
        for commands_list, scope in self.menus:
            if isinstance(scope, scope_type) and (chat_id is None or scope.chat_id == chat_id):
                return [c.command for c in commands_list]
        return None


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


def test_command_lists_are_valid_for_telegram():
    for command_list in (commands.USER_COMMANDS, commands.ADMIN_COMMANDS, commands.ADMIN_PRIVATE_COMMANDS):
        names = [c.command for c in command_list]
        assert len(names) == len(set(names)) and len(names) <= 100
        assert all(c.command == c.command.lower() and 1 <= len(c.description) <= 256 for c in command_list)


def test_sellers_get_only_seller_commands_and_admins_get_both():
    seller = {c.command for c in commands.USER_COMMANDS}
    admin_only = {c.command for c in commands.ADMIN_COMMANDS}
    assert seller == {
        "start", "newlisting", "mylistings", "profile", "mypanel", "register", "deleteprofile", "help", "cancel",
    }
    assert {"settings", "set", "history", "warnings", "unmute", "user", "payments", "publish", "linkchannel", "report", "weekly", "help"} == admin_only
    private_admin = {c.command for c in commands.ADMIN_PRIVATE_COMMANDS}
    assert {"start", "newlisting", "mylistings", "profile", "help", "settings", "unmute", "user", "payments", "publish", "linkchannel"} <= private_admin
    assert not private_admin & {"register", "deleteprofile", "cancel"}  # kept short: the menu buttons cover them


def test_startup_registers_every_scope():
    async def body(factory):
        bot = FakeBot()
        done = await commands.sync_commands(bot, factory)
        assert bot.menu_for(BotCommandScopeAllPrivateChats) == [c.command for c in commands.USER_COMMANDS]
        assert bot.menu_for(BotCommandScopeAllChatAdministrators) == [c.command for c in commands.ADMIN_COMMANDS]
        for admin_id in (7, 9):
            assert bot.menu_for(BotCommandScopeChat, admin_id) == [c.command for c in commands.ADMIN_PRIVATE_COMMANDS]
        assert done == 2  # the bot among the admins is skipped

    with_db(body)


def test_an_admin_who_never_started_the_bot_does_not_stop_the_others():
    async def body(factory):
        bot = FakeBot(unreachable=(7,))
        done = await commands.sync_commands(bot, factory)
        assert bot.menu_for(BotCommandScopeChat, 7) is None
        assert bot.menu_for(BotCommandScopeChat, 9) is not None and done == 1

    with_db(body)
