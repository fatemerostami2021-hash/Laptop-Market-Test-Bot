import asyncio
import html
import logging

from aiogram import F, Router
from aiogram.types import ChatPermissions, Message

from app.db.session import SessionLocal
from app.services.enforcement import PenaltyResult, apply_penalty
from app.services.offer_flow import (
    ACCEPTED,
    DUPLICATE,
    LIMIT,
    OUTSIDE,
    OfferOutcome,
    process_offer,
)
from app.services.offer_parser import FIELD_NAMES_FA, OfferCheck, check_offer

router = Router()
log = logging.getLogger(__name__)

NOTICE_TTL_SECONDS = 120  # warning notices delete themselves so the group stays clean
_background_tasks: set[asyncio.Task] = set()


# ---------------------------------------------------------------- helpers
async def is_chat_admin(message: Message) -> bool:
    if message.from_user is None:
        return False
    try:
        member = await message.bot.get_chat_member(message.chat.id, message.from_user.id)
    except Exception:
        log.exception("could not read the member status")
        return False
    return member.status in ("creator", "administrator")


def format_problems(result: OfferCheck) -> str:
    lines = ["❌ آفر نامعتبر است."]
    if result.missing:
        names = "، ".join(FIELD_NAMES_FA[f] for f in result.missing)
        lines.append(f"فیلدهای کم: {names}")
    for name, reason in result.invalid.items():
        lines.append(f"{FIELD_NAMES_FA[name]}: {reason}")
    return "\n".join(lines)


def user_message(outcome: OfferOutcome, result: OfferCheck) -> str:
    """The explanation the user sees for each outcome."""
    if outcome.status == ACCEPTED:
        return "✅ آفر معتبر است."
    if outcome.status == OUTSIDE:
        return (
            f"⏰ ارسال آفر فقط از ساعت {outcome.start_hour:02d}:00 تا "
            f"{outcome.end_hour:02d}:00 به وقت ایران مجاز است."
        )
    if outcome.status == DUPLICATE:
        return (
            f"♻️ این آفر تکراری است؛ آفر مشابهی از شما در {outcome.duplicate_days} روز گذشته "
            "ثبت شده است.\nاگر قیمت یا مشخصات عوض شده، آفر جدید را با اطلاعات به‌روز بفرستید."
        )
    if outcome.status == LIMIT:
        return (
            f"⛔ سقف آفر روزانه شما پر شده است (حداکثر {outcome.max_per_day} آفر در روز).\n"
            "آفر بعدی از ساعت ۰۰:۰۰ به وقت ایران مجاز است."
        )
    return format_problems(result)


def delete_later(notice: Message, seconds: int) -> None:
    async def job():
        await asyncio.sleep(seconds)
        try:
            await notice.delete()
        except Exception:
            pass  # already deleted by an admin, or no permission: nothing to do

    task = asyncio.create_task(job())
    _background_tasks.add(task)  # keep a reference, otherwise the task can be garbage collected
    task.add_done_callback(_background_tasks.discard)


async def try_delete(message: Message) -> bool:
    try:
        await message.delete()
        return True
    except Exception:
        log.exception("could not delete the message (does the bot have the delete right?)")
        return False


async def try_mute(message: Message, penalty: PenaltyResult) -> bool:
    try:
        await message.bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=message.from_user.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=penalty.restricted_until,
        )
        return True
    except Exception:
        # typical reasons: the group is not a supergroup, or the user is an admin/owner
        log.exception("could not mute the user")
        return False


def build_notice(
    message: Message, text: str, penalty: PenaltyResult, deleted: bool, muted: bool
) -> str:
    parts = [message.from_user.mention_html(), html.escape(text)]
    parts.append(
        "🗑 پیام شما حذف شد." if deleted else "⚠️ ربات اجازه حذف پیام را ندارد."
    )
    parts.append(f"⚠️ اخطار {penalty.warning_count} از {penalty.max_warnings}.")
    if penalty.restricted_until is not None:
        if muted:
            parts.append(
                f"🔇 به دلیل {penalty.max_warnings} اخطار، تا {penalty.mute_hours} ساعت "
                "امکان ارسال پیام ندارید."
            )
        else:
            parts.append("🔇 سقف اخطار پر شد، ولی ربات نتوانست کاربر را محدود کند.")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- the handler
@router.message(F.text)
async def on_text(message: Message):
    user_id = message.from_user.id if message.from_user else None
    log.info("chat=%s user=%s text=%s", message.chat.id, user_id, message.text)

    result = check_offer(message.text)
    if not result.is_offer:
        return  # normal chat message, ignore

    # if the database is down the bot must still answer, using the format check only
    outcome = OfferOutcome(ACCEPTED if result.is_valid else "invalid")
    if message.from_user is not None:
        try:
            is_admin = await is_chat_admin(message)
            async with SessionLocal() as session:
                outcome = await process_offer(session, message, result, is_admin)
        except Exception:
            log.exception("could not process the offer with the database")

    text = user_message(outcome, result)
    if outcome.status == ACCEPTED:
        await message.reply(text)
        return

    # moderation only in groups, never for exempt admins, and only when the offer was
    # saved: with no record we cannot count warnings, so we do nothing destructive
    in_group = message.chat.type in ("group", "supergroup")
    if not in_group or outcome.exempt or outcome.offer_id is None:
        await message.reply(text)
        return

    if not outcome.enforce_rules:
        await message.reply(
            "🔍 حالت مشاهده (چیزی حذف نشد): طبق قوانین این پیام حذف و یک اخطار ثبت می‌شد.\n"
            + text
        )
        return

    try:
        async with SessionLocal() as session:
            penalty = await apply_penalty(session, outcome)
    except Exception:
        log.exception("could not record the warning; nothing was deleted")
        await message.reply(text)
        return

    deleted = await try_delete(message)
    muted = await try_mute(message, penalty) if penalty.restricted_until else False

    notice_text = build_notice(message, text, penalty, deleted, muted)
    if deleted:
        # the original message is gone, so a reply to it would fail: send a normal message
        notice = await message.answer(notice_text, parse_mode="HTML")
    else:
        notice = await message.reply(notice_text, parse_mode="HTML")
    delete_later(notice, NOTICE_TTL_SECONDS)
