"""The command menu Telegram shows when someone types "/" (and behind the Menu button).

Telegram only lists a bot's commands if the bot registers them, per "scope":
- everyone, in private chats: the seller commands;
- group admins, in groups: the admin commands;
- each admin, in the private chat with the bot: seller commands plus admin commands.
Members never see the admin commands, so they cannot even tell they exist.
"""
import logging

from aiogram.types import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
)
from sqlalchemy import select

from app.db.models import GroupSettings

log = logging.getLogger(__name__)

# for everyone in private chats
USER_COMMANDS = [
    BotCommand(command="start", description="شروع و منوی اصلی"),
    BotCommand(command="newlisting", description="ثبت آگهی جدید"),
    BotCommand(command="mylistings", description="آگهی‌های من"),
    BotCommand(command="profile", description="پروفایل من"),
    BotCommand(command="mypanel", description="پنل وب من"),
    BotCommand(command="register", description="ثبت‌نام یا ویرایش اطلاعات"),
    BotCommand(command="deleteprofile", description="پاک کردن اطلاعات من"),
    BotCommand(command="help", description="راهنما"),
    BotCommand(command="cancel", description="لغو کار در حال انجام"),
]

# for admins
ADMIN_COMMANDS = [
    BotCommand(command="settings", description="نمایش تنظیمات گروه"),
    BotCommand(command="set", description="تغییر یک تنظیم: /set نام مقدار"),
    BotCommand(command="history", description="۱۰ تغییر آخر"),
    BotCommand(command="warnings", description="اخطارهای یک کاربر"),
    BotCommand(command="unmute", description="برداشتن سکوت یک کاربر"),
    BotCommand(command="user", description="پروفایل یک فروشنده"),
    BotCommand(command="payments", description="آگهی‌های منتظر بررسی"),
    BotCommand(command="publish", description="تلاش برای انتشار آگهی‌های تأییدشده"),
    BotCommand(command="linkchannel", description="اتصال کانال انتشار با فوروارد یک پست"),
    BotCommand(command="report", description="گزارش امروز"),
    BotCommand(command="weekly", description="گزارش ۷ روز اخیر"),
    BotCommand(command="help", description="راهنمای دستورها"),
]


# an admin's private chat shows both lists: start, profile, ... then the admin commands
_USER = {c.command: c for c in USER_COMMANDS}
ADMIN_PRIVATE_COMMANDS = [_USER["start"], _USER["newlisting"], _USER["mylistings"], _USER["profile"], _USER["help"]] + [
    c for c in ADMIN_COMMANDS if c.command != "help"
]


async def set_private_menu(bot, user_id: int) -> bool:
    """Show the seller and admin commands in the private chat with this admin."""
    try:
        await bot.set_my_commands(ADMIN_PRIVATE_COMMANDS, scope=BotCommandScopeChat(chat_id=user_id))
        return True
    except Exception:
        # normally: the admin never pressed Start, so the private chat does not exist yet
        log.info("could not set the command menu for %s", user_id)
        return False


async def sync_commands(bot, session_factory) -> int:
    """At start-up: seller menu for everyone, admin menu in groups, and in each known admin's chat."""
    try:
        await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    except Exception:
        log.exception("could not set the command menu for private chats")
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
