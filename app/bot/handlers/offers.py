import logging

from aiogram import F, Router
from aiogram.types import Message

from app.services.offer_parser import FIELD_NAMES_FA, check_offer

router = Router()
log = logging.getLogger(__name__)


@router.message(F.text)
async def on_text(message: Message):
    user_id = message.from_user.id if message.from_user else None
    log.info("chat=%s user=%s text=%s", message.chat.id, user_id, message.text)

    result = check_offer(message.text)
    if not result.is_offer:
        return  # normal chat message, ignore

    if result.is_valid:
        await message.reply("✅ آفر معتبر است.")
        return

    lines = ["❌ آفر نامعتبر است."]
    if result.missing:
        names = "، ".join(FIELD_NAMES_FA[f] for f in result.missing)
        lines.append(f"فیلدهای کم: {names}")
    for name, reason in result.invalid.items():
        lines.append(f"{FIELD_NAMES_FA[name]}: {reason}")
    await message.reply("\n".join(lines))
