import logging

from aiogram.types import Message

log = logging.getLogger(__name__)


async def is_chat_admin(message: Message) -> bool:
    """True for the owner and the administrators of the chat the message was sent in."""
    if message.from_user is None:
        return False
    try:
        member = await message.bot.get_chat_member(message.chat.id, message.from_user.id)
    except Exception:
        log.exception("could not read the member status")
        return False
    return member.status in ("creator", "administrator")
