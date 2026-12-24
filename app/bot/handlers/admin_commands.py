"""Admin commands (step 8): /help /settings /set /history /warnings /unmute.

Every command is for admins only. Members get no answer at all, so they cannot even tell the
commands exist. Answers go to the admin privately; in the group only the command is removed.
"""
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.admin import is_admin_of, resolve_admin_chat, send_to_admin
from app.db.session import SessionLocal
from app.db.models import AdminAction
from app.services import admin_moderation as moderation
from app.services import profiles
from app.services import admin_settings as cfg
from app.services.offer_store import get_or_create_settings

router = Router()
log = logging.getLogger(__name__)

HELP = (
    "🛠 دستورهای مدیران\n\n"
    "/settings   نمایش تنظیمات گروه\n"
    "/set نام مقدار   تغییر یک تنظیم (مثال: /set max_offers_per_day 2)\n"
    "/history   ۱۰ تغییر آخر تنظیمات و سکوت‌ها\n"
    "/warnings @نام   اخطارهای یک کاربر (یا روی پیام او ریپلای کنید)\n"
    "/unmute @نام   برداشتن سکوت و پاک کردن اخطارهای فعال\n"
    "/user @نام   پروفایل و شماره تماس یک فروشنده (دسترسی ثبت می‌شود)\n"
    "/payments   آگهی‌های منتظر بررسی پرداخت یا محتوا\n"
    "/publish   تلاش دوباره برای انتشار آگهی‌های تأییدشده\n"
    "/linkchannel   اتصال کانال با فوروارد کردن یک پست در خصوصی\n"
    "/report   گزارش امروز     /weekly   گزارش ۷ روز اخیر"
)


# ---------------------------------------------------------------- simple commands
@router.message(Command("settings"))
async def on_settings(message: Message):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        settings = await get_or_create_settings(session, chat_id)
        await session.commit()
        text = cfg.format_settings(settings)
    await send_to_admin(message, text)


@router.message(Command("history"))
async def on_history(message: Message):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        text = await cfg.format_history(session, chat_id)
    await send_to_admin(message, text)


# ---------------------------------------------------------------- /set
def confirm_keyboard(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ تأیید و روشن کن", callback_data=f"cfm:{token}"),
            InlineKeyboardButton(text="❌ لغو", callback_data=f"cxl:{token}"),
        ]]
    )


@router.message(Command("set"))
async def on_set(message: Message, command: CommandObject):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    parts = (command.args or "").split(maxsplit=1)
    if len(parts) != 2:
        await send_to_admin(message, "روش استفاده: /set نام مقدار\nمثال: /set max_offers_per_day 2\n"
                            "برای متن چندکلمه‌ای، کل متن بعد از نام تنظیم ذخیره می‌شود.\n\n"
                            f"نام‌های مجاز: {cfg.format_names()}")
        return
    name, raw = parts[0].lower(), parts[1]
    if name not in cfg.EDITABLE:
        await send_to_admin(message, f"تنظیمی با نام {name} وجود ندارد.\nنام‌های مجاز: {cfg.format_names()}")
        return
    if name == "listing_payment_instructions" and message.chat.type != "private":
        await send_to_admin(message, "برای جلوگیری از نمایش راهنمای پرداخت در گروه، این تنظیم را فقط در چت خصوصی ربات تغییر دهید.")
        return
    try:
        value = cfg.parse_value(name, raw)
    except ValueError as error:
        await send_to_admin(message, f"❌ {name}: {error}")
        return

    admin = message.from_user
    if cfg.needs_confirmation(name, value):
        async with SessionLocal() as session:
            settings = await get_or_create_settings(session, chat_id)
            await session.commit()
            warnings, hours = settings.max_warnings, settings.mute_hours
        token = cfg.create_pending(chat_id, admin.id, name, value)
        sent = await send_to_admin(
            message,
            "⚠️ با روشن شدن enforce_rules ربات آفرهای ردشده را حذف می‌کند، برای هر کدام یک اخطار ثبت "
            f"می‌کند و بعد از {warnings} اخطار کاربر را {hours} ساعت ساکت می‌کند.\n"
            "فقط اگر مطمئن هستید تأیید کنید. این درخواست ۵ دقیقه معتبر است.",
            confirm_keyboard(token),
        )
        if not sent:
            cfg.drop_pending(token, admin.id)
        return

    async with SessionLocal() as session:
        result = await cfg.apply_change(session, chat_id, admin.id, admin.full_name, name, value)
    if result.old == result.new:
        await send_to_admin(message, f"ℹ️ {name} از قبل {cfg.show(result.new)} بود.")
    else:
        await send_to_admin(message, f"✅ {name}: {cfg.show(result.old)} ← {cfg.show(result.new)}")


@router.callback_query(F.data.startswith("cfm:"))
async def on_confirm(callback: CallbackQuery):
    state, pending = cfg.take_pending(callback.data[4:], callback.from_user.id)
    if state != "ok":
        texts = {
            "missing": "این درخواست دیگر معتبر نیست.",
            "expired": "این درخواست منقضی شد. دستور را دوباره بزنید.",
            "not_yours": "این درخواست برای شما نیست.",
        }
        await callback.answer(texts[state], show_alert=True)
        return
    if not await is_admin_of(callback.bot, pending.chat_id, callback.from_user.id):
        await callback.answer("شما دیگر مدیر این گروه نیستید.", show_alert=True)
        return
    async with SessionLocal() as session:
        result = await cfg.apply_change(
            session, pending.chat_id, callback.from_user.id, callback.from_user.full_name,
            pending.name, pending.value,
        )
    await callback.answer()
    await edit_or_ignore(callback, f"✅ {result.name}: {cfg.show(result.old)} ← {cfg.show(result.new)}")


@router.callback_query(F.data.startswith("cxl:"))
async def on_cancel(callback: CallbackQuery):
    if cfg.drop_pending(callback.data[4:], callback.from_user.id):
        await callback.answer()
        await edit_or_ignore(callback, "❌ لغو شد. چیزی تغییر نکرد.")
    else:
        await callback.answer("این درخواست دیگر معتبر نیست.", show_alert=True)


async def edit_or_ignore(callback: CallbackQuery, text: str) -> None:
    try:
        await callback.message.edit_text(text)
    except Exception:
        log.info("could not edit the confirmation message")


# ---------------------------------------------------------------- /warnings and /unmute
async def target_user(message: Message, command: CommandObject, session):
    reply = message.reply_to_message
    reply_id = reply.from_user.id if reply is not None and reply.from_user else None
    return await moderation.find_user(session, (command.args or "").strip() or None, reply_id)


NOT_FOUND = "❌ کاربر پیدا نشد. فقط کاربرانی که حداقل یک آفر فرستاده‌اند شناخته می‌شوند.\nروش استفاده: /warnings @نام یا ریپلای روی پیام او."


@router.message(Command("warnings"))
async def on_warnings(message: Message, command: CommandObject):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        user = await target_user(message, command, session)
        if user is None:
            text = NOT_FOUND
        else:
            settings = await get_or_create_settings(session, chat_id)
            await session.commit()
            summary = await moderation.warning_summary(session, chat_id, user)
            text = moderation.format_summary(summary, settings.max_warnings)
    await send_to_admin(message, text)


async def default_permissions(bot, chat_id: int) -> ChatPermissions:
    """The group's own default permissions: that is what an unmuted member should have."""
    try:
        permissions = (await bot.get_chat(chat_id)).permissions
        if permissions is not None:
            return permissions
    except Exception:
        log.exception("could not read the group's default permissions")
    return ChatPermissions(
        can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
        can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True,
        can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True,
    )


@router.message(Command("unmute"))
async def on_unmute(message: Message, command: CommandObject):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        user = await target_user(message, command, session)
    if user is None:
        await send_to_admin(message, NOT_FOUND.replace("/warnings", "/unmute"))
        return
    try:
        permissions = await default_permissions(message.bot, chat_id)
        await message.bot.restrict_chat_member(
            chat_id=chat_id, user_id=user.telegram_id, permissions=permissions
        )
    except Exception:
        log.exception("could not lift the mute")
        # nothing is written: the database must not claim something Telegram did not do
        await send_to_admin(message, "❌ ربات نتوانست سکوت را بردارد (آیا اجازه Ban users را دارد و گروه سوپرگروه است؟).")
        return
    async with SessionLocal() as session:
        cleared = await moderation.record_unmute(
            session, chat_id, message.from_user.id, message.from_user.full_name, user
        )
    await send_to_admin(
        message,
        f"🔓 سکوت {moderation.user_label(user)} برداشته شد.\nاخطارهای فعال پاک‌شده: {cleared}",
    )


@router.message(Command("user"))
async def on_user(message: Message, command: CommandObject):
    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        user = await target_user(message, command, session)
        profile = await profiles.get_profile(session, user.telegram_id) if user else None
        if user is None:
            text = NOT_FOUND.replace("/warnings", "/user")
        elif profile is None:
            text = f"{moderation.user_label(user)} هنوز ثبت‌نام نکرده است."
        else:
            text = profiles.format_profile(profile)
            # personal data was read: leave a trace of who looked at whose profile
            session.add(AdminAction(
                chat_id=chat_id, admin_id=message.from_user.id, admin_name=message.from_user.full_name,
                action="view_profile", detail=f"viewed the profile of {moderation.user_label(user)}",
            ))
            await session.commit()
    await send_to_admin(message, text)
