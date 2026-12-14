"""Report commands. Reports are private: they go to the admin who asked, never to the group."""
import logging
from zoneinfo import ZoneInfo

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from app.bot.admin import find_group_for_private_chat, is_admin_of_any_known_group, is_chat_admin
from app.db.session import SessionLocal
from app.services.offer_store import get_or_create_settings
from app.services.reports import DAILY, WEEKLY, build_report, format_report

router = Router()
log = logging.getLogger(__name__)


@router.message(Command("report", "weekly"))
async def on_report(message: Message, command: CommandObject):
    if message.from_user is None:
        return
    kind = WEEKLY if command.command == "weekly" else DAILY

    if message.chat.type == "private":
        chat_id = await find_group_for_private_chat(message, SessionLocal)
        if chat_id is None:
            # only an admin learns why it did not work; for anyone else the command does not exist
            if await is_admin_of_any_known_group(message.bot, message.from_user.id, SessionLocal):
                await message.answer("این دستور را داخل گروه (به‌عنوان مدیر) بزنید.")
            return
    else:
        if not await is_chat_admin(message):
            return  # members get no answer: the commands are for admins only
        chat_id = message.chat.id

    try:
        async with SessionLocal() as session:
            settings = await get_or_create_settings(session, chat_id)
            tz = ZoneInfo(settings.timezone)
            today = message.date.astimezone(tz).date()
            data = await build_report(session, chat_id, kind, today, tz)
            await session.commit()  # get_or_create_settings may have added the settings row
    except Exception:
        log.exception("could not build the report")
        await message.answer("ساخت گزارش با خطا روبه‌رو شد. بعداً دوباره امتحان کنید.")
        return
    text = format_report(data)

    if message.chat.type == "private":
        await message.answer(text)
        return

    try:
        await message.bot.send_message(message.from_user.id, text)
    except Exception:
        # the admin never pressed Start in the private chat, so the bot may not write first
        username = (await message.bot.me()).username
        await message.reply(
            "برای دریافت گزارش، اول ربات را در چت خصوصی Start کنید:\n"
            f"https://t.me/{username}?start=report\nبعد دوباره دستور را بزنید."
        )
        return
    await message.reply("📬 گزارش برای شما در چت خصوصی ارسال شد.")
