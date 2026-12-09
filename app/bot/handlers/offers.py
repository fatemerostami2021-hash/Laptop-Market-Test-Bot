import logging

from aiogram import F, Router
from aiogram.types import Message

from app.db.session import SessionLocal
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

    if outcome.status == ACCEPTED:
        await message.reply("✅ آفر معتبر است.")
    elif outcome.status == OUTSIDE:
        await message.reply(
            f"⏰ ارسال آفر فقط از ساعت {outcome.start_hour:02d}:00 تا "
            f"{outcome.end_hour:02d}:00 به وقت ایران مجاز است."
        )
    elif outcome.status == DUPLICATE:
        await message.reply(
            f"♻️ این آفر تکراری است؛ آفر مشابهی از شما در {outcome.duplicate_days} روز گذشته ثبت شده است.\n"
            "اگر قیمت یا مشخصات عوض شده، آفر جدید را با اطلاعات به‌روز بفرستید."
        )
    elif outcome.status == LIMIT:
        await message.reply(
            f"⛔ سقف آفر روزانه شما پر شده است (حداکثر {outcome.max_per_day} آفر در روز).\n"
            "آفر بعدی از ساعت ۰۰:۰۰ به وقت ایران مجاز است."
        )
    else:
        await message.reply(format_problems(result))
