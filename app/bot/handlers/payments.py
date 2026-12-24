"""Private receipt submission and group-admin review (manual payment, step 11)."""
import asyncio
import logging
import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.bot.admin import is_admin_of, resolve_admin_chat
from app.db.models import GroupSettings, Listing, User
from app.db.session import SessionLocal
from app.services import payments as pay
from app.services import publishing
from app.services.listings import APPROVED, format_caption, format_listing_line
from app.services.offer_store import get_or_create_settings, get_or_create_user
from app.services.offer_parser import normalize

router = Router()
log = logging.getLogger(__name__)
PRIVATE = F.chat.type == "private"


class ReceiptForm(StatesGroup):
    photo = State()
    note = State()


class RejectForm(StatesGroup):
    reason = State()


def buttons(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
        for row in rows
    ])


def review_keyboard(listing_id: int, paid: bool = True) -> InlineKeyboardMarkup:
    approve_text = "✅ تأیید پرداخت و آگهی" if paid else "✅ تأیید آگهی"
    return buttons([[(approve_text, f"pay:approve:{listing_id}")],
                    [("❌ رد با دلیل", f"pay:reject:{listing_id}")]])


async def send_listing_photos(bot, admin_id: int, photo_ids: list[str], caption: str) -> None:
    """Telegram albums need at least two items; send a single listing photo directly."""
    if not photo_ids:
        await bot.send_message(admin_id, caption)
    elif len(photo_ids) == 1:
        await bot.send_photo(admin_id, photo_ids[0], caption=caption)
    else:
        await bot.send_media_group(
            admin_id,
            [InputMediaPhoto(media=fid, caption=caption if i == 0 else None)
             for i, fid in enumerate(photo_ids)],
        )


async def notify_reviewers(bot, listing_id: int, session_factory=SessionLocal) -> int:
    """Send the listing and receipt only to group admins' private chats."""
    async with session_factory() as session:
        details = await pay.review_details(session, listing_id)
        if details is None:
            return 0
        listing, payment = details
        chat_id = listing.chat_id
        photo_ids = [photo.file_id for photo in listing.photos]
        caption = format_caption(listing.fields) + f"\n\nآگهی #{listing.id} — بررسی مدیر"
        seller = await session.get(User, listing.user_id)
        seller_id = seller.telegram_id if seller else None
        note = payment.note if payment else None
        receipt_id = payment.receipt_file_id if payment else None

    try:
        members = await bot.get_chat_administrators(chat_id)
    except Exception:
        log.exception("could not list group admins for private payment review")
        return 0

    delivered = 0
    for member in members:
        admin = member.user
        if admin.is_bot:
            continue
        try:
            await send_listing_photos(bot, admin.id, photo_ids, caption)
            if receipt_id:
                receipt_caption = f"🧾 رسید آگهی #{listing_id}"
                if note:
                    receipt_caption += f"\nشناسه پیگیری: {note}"
                await bot.send_photo(admin.id, receipt_id, caption=receipt_caption,
                                     reply_markup=review_keyboard(listing_id, paid=bool(receipt_id)))
            else:
                await bot.send_message(admin.id, f"آگهی #{listing_id} بدون هزینه است.",
                                       reply_markup=review_keyboard(listing_id, paid=bool(receipt_id)))
            delivered += 1
        except Exception:
            # Private messages may be unavailable until the admin presses Start.
            log.info("could not deliver private listing review to admin %s", admin.id)
    return delivered


async def payment_reminder_loop(bot, session_factory=SessionLocal) -> None:
    """Once per hour, privately remind admins about reviews waiting at least 24 hours."""
    while True:
        try:
            async with session_factory() as session:
                listing_ids = await pay.due_reminders(session)
            for listing_id in listing_ids:
                async with session_factory() as session:
                    listing = await session.get(Listing, listing_id)
                    chat_id = listing.chat_id if listing else None
                if chat_id is None:
                    continue
                try:
                    members = await bot.get_chat_administrators(chat_id)
                except Exception:
                    log.exception("could not find admins for a pending-payment reminder")
                    continue
                delivered = 0
                for member in members:
                    if member.user.is_bot:
                        continue
                    try:
                        await bot.send_message(
                            member.user.id,
                            f"⏰ یادآوری: آگهی #{listing_id} بیش از ۲۴ ساعت در انتظار بررسی است.\n"
                            "برای دیدن آگهی و رسید، دستور /payments را بزنید.",
                        )
                        delivered += 1
                    except Exception:
                        log.info("could not send private review reminder to admin %s", member.user.id)
                if delivered:
                    async with session_factory() as session:
                        await pay.mark_reminded(session, listing_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("payment review reminder cycle failed")
        await asyncio.sleep(3600)


@router.callback_query(F.data.startswith("pay:receipt:"), F.message.chat.type == "private")
async def start_receipt(callback: CallbackQuery, state: FSMContext):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        user = await get_or_create_user(session, callback.from_user)
        listing = await pay.listing_for_user(session, listing_id, user.id)
        settings = await session.get(GroupSettings, listing.chat_id) if listing else None
        await session.commit()
    if listing is None or listing.status != pay.PENDING_PAYMENT:
        await callback.answer("این آگهی در انتظار پرداخت نیست یا متعلق به شما نیست.", show_alert=True)
        return
    if settings is None or settings.listing_fee_toman <= 0:
        await callback.answer("برای این آگهی پرداخت لازم نیست.", show_alert=True)
        return
    await state.clear()
    await state.update_data(listing_id=listing_id)
    await state.set_state(ReceiptForm.photo)
    await callback.answer()
    await callback.message.answer(
        f"{pay.payment_instructions(settings)}\n\nحالا عکس رسید را به‌صورت عکس ارسال کنید (نه فایل). برای خروج /cancel را بزنید."
    )


@router.message(ReceiptForm.photo, F.photo, PRIVATE)
async def receive_receipt(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.update_data(receipt_file_id=message.photo[-1].file_id)
    await state.set_state(ReceiptForm.note)
    await message.answer(
        "رسید دریافت شد. اگر شناسه پیگیری دارید آن را بفرستید؛ در غیر این صورت دکمه را بزنید.",
        reply_markup=buttons([[("بدون شناسه پیگیری", f"pay:no-note:{data['listing_id']}")]]),
    )


async def finish_receipt(bot, user, state: FSMContext, note: str | None) -> str:
    data = await state.get_data()
    listing_id = data.get("listing_id")
    receipt_file_id = data.get("receipt_file_id")
    if not listing_id or not receipt_file_id:
        await state.clear()
        return "فرایند رسید کامل نبود. از «آگهی‌های من» دوباره شروع کنید."
    async with SessionLocal() as session:
        db_user = await get_or_create_user(session, user)
        payment = await pay.submit_receipt(session, listing_id, db_user.id, receipt_file_id, note)
        await session.commit()
    await state.clear()
    if payment is None:
        return "این آگهی دیگر در انتظار پرداخت نیست. وضعیتش را در «آگهی‌های من» ببینید."
    await notify_reviewers(bot, listing_id)
    return f"✅ رسید آگهی #{listing_id} برای بررسی مدیران فرستاده شد. پس از بررسی به شما خبر می‌دهیم."


@router.message(ReceiptForm.note, F.text, PRIVATE)
async def receive_note(message: Message, state: FSMContext):
    note = message.text.strip()
    if len(note) > 300:
        await message.answer("شناسه پیگیری حداکثر ۳۰۰ نویسه باشد. دوباره بفرستید یا دکمه «بدون شناسه» را بزنید.")
        return
    digits = re.sub(r"\D", "", normalize(note))
    if 13 <= len(digits) <= 19:
        await message.answer("شماره کارت نفرستید؛ فقط شناسه پیگیری را بنویسید یا دکمه «بدون شناسه» را بزنید.")
        return
    result = await finish_receipt(message.bot, message.from_user, state, note)
    await message.answer(result)


@router.message(ReceiptForm.note, PRIVATE)
async def receipt_note_needs_text(message: Message):
    await message.answer("شناسه پیگیری را به‌صورت متن بفرستید یا دکمه «بدون شناسه پیگیری» را بزنید.")


@router.callback_query(F.data.startswith("pay:no-note:"), F.message.chat.type == "private")
async def receipt_without_note(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    expected = f"pay:no-note:{data.get('listing_id')}"
    if callback.data != expected or await state.get_state() != ReceiptForm.note.state:
        await callback.answer("این دکمه دیگر معتبر نیست.", show_alert=True)
        return
    result = await finish_receipt(callback.bot, callback.from_user, state, None)
    await callback.answer()
    await callback.message.answer(result)


@router.message(ReceiptForm.photo, PRIVATE)
async def receipt_needs_photo(message: Message):
    await message.answer("لطفاً رسید را به‌صورت عکس بفرستید، نه فایل یا متن.")


@router.message(RejectForm.reason, F.text, PRIVATE)
async def reject_with_reason(message: Message, state: FSMContext):
    data = await state.get_data()
    reason = message.text.strip()
    if len(reason) < 3 or len(reason) > 1000:
        await message.answer("دلیل رد باید بین ۳ تا ۱۰۰۰ نویسه باشد. دوباره بنویسید:")
        return
    listing_id = data.get("listing_id")
    chat_id = data.get("group_id")
    if not await is_admin_of(message.bot, chat_id, message.from_user.id):
        await state.clear()
        await message.answer("دسترسی مدیریتی شما تغییر کرده است؛ رد انجام نشد.")
        return
    async with SessionLocal() as session:
        result = await pay.review_payment(
            session, listing_id, message.from_user.id, message.from_user.full_name,
            approve=False, reason=reason,
        )
        seller = await session.scalar(
            select(User).join(Listing, Listing.user_id == User.id).where(Listing.id == listing_id)
        )
        seller_id = seller.telegram_id if seller else None
    await state.clear()
    if result is None:
        await message.answer("این آگهی قبلاً بررسی شده یا دیگر در صف نیست.")
        return
    if seller_id:
        try:
            await message.bot.send_message(
                seller_id, f"❌ آگهی #{listing_id} رد شد.\nدلیل: {reason}\nبرای اصلاح، از «آگهی‌های من» ارسال دوباره را بزنید."
            )
        except Exception:
            log.info("could not notify seller about rejected listing %s", listing_id)
    await message.answer(f"❌ آگهی #{listing_id} رد شد؛ دلیل برای فروشنده ارسال شد.")


@router.message(Command("payments"))
async def list_pending_payments(message: Message):
    from app.bot.admin import send_to_admin

    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        rows = await pay.pending_reviews(session)
        rows = [row for row in rows if row.chat_id == chat_id]
    if not rows:
        await send_to_admin(message, "✅ آگهی‌ای در انتظار بررسی نیست.")
        return
    shown = rows[:10]
    summary = "📥 آگهی‌های منتظر بررسی\n\n" + "\n\n".join(format_listing_line(row) for row in shown)
    keyboard = buttons([[(f"🔎 بررسی آگهی #{row.id}", f"pay:review:{row.id}")] for row in shown])
    await send_to_admin(message, summary, keyboard)


@router.callback_query(F.data.startswith("pay:review:"), F.message.chat.type == "private")
async def open_review(callback: CallbackQuery):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        details = await pay.review_details(session, listing_id)
    if details is None:
        await callback.answer("این آگهی دیگر در صف بررسی نیست.", show_alert=True)
        return
    listing, _ = details
    if not await is_admin_of(callback.bot, listing.chat_id, callback.from_user.id):
        await callback.answer("فقط مدیران گروه می‌توانند بررسی کنند.", show_alert=True)
        return
    await callback.answer()
    await deliver_review_to_admin(callback.bot, callback.from_user.id, listing_id)


async def deliver_review_to_admin(bot, admin_id: int, listing_id: int) -> bool:
    async with SessionLocal() as session:
        details = await pay.review_details(session, listing_id)
        if details is None:
            return False
        listing, payment = details
        await session.refresh(listing, ["photos"])
        photos = [p.file_id for p in listing.photos]
        caption = format_caption(listing.fields) + f"\n\nآگهی #{listing.id} — بررسی مدیر"
        note = payment.note if payment else None
        receipt = payment.receipt_file_id if payment else None
    try:
        await send_listing_photos(bot, admin_id, photos, caption)
        if receipt:
            receipt_caption = f"🧾 رسید آگهی #{listing_id}"
            if note:
                receipt_caption += f"\nشناسه پیگیری: {note}"
            await bot.send_photo(admin_id, receipt, caption=receipt_caption,
                                 reply_markup=review_keyboard(listing_id, paid=bool(receipt)))
        else:
            await bot.send_message(admin_id, f"آگهی #{listing_id} بدون هزینه است.",
                                   reply_markup=review_keyboard(listing_id, paid=bool(receipt)))
        return True
    except Exception:
        log.exception("could not send private review details for listing %s", listing_id)
        await bot.send_message(admin_id, "نتوانستم عکس‌های بررسی را بفرستم. دوباره /payments را بزنید.")
        return False


async def load_review_for_admin(callback: CallbackQuery, listing_id: int):
    async with SessionLocal() as session:
        details = await pay.review_details(session, listing_id)
    if details is None:
        await callback.answer("این آگهی دیگر در صف بررسی نیست.", show_alert=True)
        return None
    listing, _ = details
    if not await is_admin_of(callback.bot, listing.chat_id, callback.from_user.id):
        await callback.answer("فقط مدیران گروه می‌توانند بررسی کنند.", show_alert=True)
        return None
    return listing


@router.callback_query(F.data.startswith("pay:approve:"), F.message.chat.type == "private")
async def approve_listing(callback: CallbackQuery):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    listing = await load_review_for_admin(callback, listing_id)
    if listing is None:
        return
    async with SessionLocal() as session:
        result = await pay.review_payment(
            session, listing_id, callback.from_user.id, callback.from_user.full_name, approve=True
        )
        seller = await session.scalar(
            select(User).join(Listing, Listing.user_id == User.id).where(Listing.id == listing_id)
        )
        seller_id = seller.telegram_id if seller else None
    await callback.answer()
    if result is None:
        await callback.message.answer("این آگهی قبلاً بررسی شده است.")
        return
    state, detail = await publishing.publish_listing(callback.bot, SessionLocal, listing_id)
    if state == "published":
        admin_text = f"✅ پرداخت و آگهی #{listing_id} تأیید و در کانال منتشر شد."
        seller_text = f"✅ آگهی #{listing_id} تأیید و منتشر شد."
    else:
        admin_text = f"✅ آگهی #{listing_id} تأیید شد.\n{detail or 'برای انتشار دستور /publish را بزنید.'}"
        seller_text = f"✅ آگهی #{listing_id} تأیید شد و در صف انتشار است."
    await callback.message.answer(admin_text)
    if seller_id:
        try:
            await callback.bot.send_message(seller_id, seller_text)
        except Exception:
            log.info("could not notify seller about approved listing %s", listing_id)


@router.message(Command("publish"))
async def publish_approved(message: Message):
    """Admins can retry approved listings after fixing channel configuration/API errors."""
    from app.bot.admin import send_to_admin

    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    async with SessionLocal() as session:
        ids = list((await session.scalars(
            select(Listing.id).where(Listing.chat_id == chat_id, Listing.status == APPROVED)
            .order_by(Listing.id).limit(10)
        )).all())
    if not ids:
        await send_to_admin(message, "✅ آگهی تأییدشده‌ای در صف انتشار نیست.")
        return
    results = []
    for listing_id in ids:
        state, detail = await publishing.publish_listing(message.bot, SessionLocal, listing_id)
        results.append(f"#{listing_id}: {'منتشر شد' if state == 'published' else (detail or state)}")
    await send_to_admin(message, "📣 نتیجه انتشار\n" + "\n".join(results))


@router.message(Command("linkchannel"), PRIVATE)
async def link_listing_channel(message: Message):
    """Link a channel by forwarding one of its posts, without asking the admin for its numeric ID."""
    from app.bot.admin import send_to_admin
    from app.services import admin_settings as cfg

    chat_id = await resolve_admin_chat(message, SessionLocal)
    if chat_id is None:
        return
    forwarded = message if message.forward_origin else message.reply_to_message
    origin = getattr(forwarded, "forward_origin", None) if forwarded else None
    channel = getattr(origin, "chat", None)
    if channel is None:
        await send_to_admin(
            message,
            "یک پیام از کانال مقصد را به همین چت خصوصی فوروارد کنید؛ سپس روی همان پیام ریپلای کنید و /linkchannel را بزنید.\n"
            "ابتدا ربات را در کانال ادمین کنید و اجازه انتشار پست بدهید.",
        )
        return
    if channel.type != "channel":
        await send_to_admin(message, "پیام فورواردشده از کانال نیست؛ یک پست کانال مقصد را فوروارد کنید.")
        return
    try:
        bot_user = await message.bot.get_me()
        member = await message.bot.get_chat_member(channel.id, bot_user.id)
    except Exception:
        await send_to_admin(message, "کانال برای ربات در دسترس نیست. ربات را ادمین کنید و دوباره امتحان کنید.")
        return
    can_post = member.status == "creator" or (
        member.status == "administrator" and bool(getattr(member, "can_post_messages", False))
    )
    if not can_post:
        await send_to_admin(message, "ربات باید در کانال ادمین و دارای اجازه انتشار پست باشد.")
        return
    async with SessionLocal() as session:
        result = await cfg.apply_change(
            session, chat_id, message.from_user.id, message.from_user.full_name,
            "listing_channel_id", channel.id,
        )
    await send_to_admin(message, f"✅ کانال «{channel.title}» برای انتشار وصل شد (شناسه {channel.id}).")


@router.callback_query(F.data.startswith("pay:reject:"), F.message.chat.type == "private")
async def begin_rejection(callback: CallbackQuery, state: FSMContext):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    listing = await load_review_for_admin(callback, listing_id)
    if listing is None:
        return
    await state.clear()
    await state.update_data(listing_id=listing_id, group_id=listing.chat_id)
    await state.set_state(RejectForm.reason)
    await callback.answer()
    await callback.message.answer(f"دلیل رد آگهی #{listing_id} را بنویسید (۳ تا ۱۰۰۰ نویسه):")


@router.callback_query(F.data.startswith("pay:resubmit:"), F.message.chat.type == "private")
async def resubmit_listing(callback: CallbackQuery):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        user = await get_or_create_user(session, callback.from_user)
        ok = await pay.resubmit_rejected(session, listing_id, user.id)
        listing = await pay.listing_for_user(session, listing_id, user.id) if ok else None
        settings = await session.get(GroupSettings, listing.chat_id) if listing else None
    await callback.answer()
    if not ok or listing is None:
        await callback.message.answer("این آگهی برای ارسال دوباره آماده نیست.")
        return
    if settings is None or settings.listing_fee_toman <= 0:
        async with SessionLocal() as session:
            queued = await pay.queue_without_payment(session, listing_id)
        if queued:
            await notify_reviewers(callback.bot, listing_id)
        await callback.message.answer(
            f"✅ آگهی #{listing_id} دوباره ارسال شد و برای بررسی مدیران رفت. هزینه درج صفر است."
        )
        return
    await callback.message.answer(
        f"آگهی #{listing_id} برای ارسال دوباره آماده شد.\n\n{pay.payment_instructions(settings)}",
        reply_markup=buttons([[("📷 ارسال عکس رسید", f"pay:receipt:{listing_id}")]]),
    )

