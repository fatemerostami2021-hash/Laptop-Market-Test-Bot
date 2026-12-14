"""The command menu Telegram shows when someone types "/".

Telegram only lists a bot's commands if the bot registers them. They are registered for admins
only: group admins see them in groups, and each admin also sees them in the private chat with
the bot. Ordinary members see no menu, so they cannot even tell these commands exist.
"""
import logging

from aiogram.types import BotCommand, BotCommandScopeAllChatAdministrators, BotCommandScopeChat
from sqlalchemy import select

from app.db.models import GroupSettings

log = logging.getLogger(__name__)

ADMIN_COMMANDS = [
    BotCommand(command="settings", description="نمایش تنظیمات گروه"),
    BotCommand(command="set", description="تغییر یک تنظیم: /set نام مقدار"),
    BotCommand(command="history", description="۱۰ تغییر آخر"),
    BotCommand(command="warnings", description="اخطارهای یک کاربر"),
    BotCommand(command="unmute", description="برداشتن سکوت یک کاربر"),
    BotCommand(command="user", description="پروفایل یک فروشنده"),
    BotCommand(command="report", description="گزارش امروز"),
    BotCommand(command="weekly", description="گزارش ۷ روز اخیر"),
    BotCommand(command="help", description="راهنمای دستورها"),
]


async def set_private_menu(bot, user_id: int) -> bool:
    """Show the admin commands in the private chat with this admin."""
    try:
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=user_id))
        return True
    except Exception:
        # normally: the admin never pressed Start, so the private chat does not exist yet
        log.info("could not set the command menu for %s", user_id)
        return False


async def sync_commands(bot, session_factory) -> int:
    """At start-up: menu for admins in groups, and in the private chat of every known admin."""
    try:
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeAllChatAdministrators())
    except Exception:
        log.exception("could not set the command menu for group admins")
    async with session_factory() as session:
        chat_ids = (await session.scalars(select(GroupSettings.chat_id))).all()
    done = 0
    for chat_id in chat_ids:
        try:
            admins = await bot.get_chat_administrators(chat_id)
        except Exception:
            log.info("could not read the admins of %s", chat_id)
            continue
        for admin in admins:
            if admin.user.is_bot:
                continue
            if await set_private_menu(bot, admin.user.id):
                done += 1
    return done
