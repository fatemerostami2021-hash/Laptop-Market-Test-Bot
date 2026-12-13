import logging

from aiogram.types import Message
from sqlalchemy import select

from app.db.models import GroupSettings

log = logging.getLogger(__name__)

ADMIN_STATUSES = ("creator", "administrator")


async def is_chat_admin(message: Message) -> bool:
    """True for the owner and the administrators of the chat the message was sent in."""
    if message.from_user is None:
        return False
    try:
        member = await message.bot.get_chat_member(message.chat.id, message.from_user.id)
    except Exception:
        log.exception("could not read the member status")
        return False
    return member.status in ADMIN_STATUSES


async def is_admin_of(bot, chat_id: int, user_id: int) -> bool:
    """Is this user (still) an admin of that chat? Used when a button is pressed."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except Exception:
        return False
    return member.status in ADMIN_STATUSES


async def is_admin_of_any_known_group(bot, user_id: int, session_factory) -> bool:
    async with session_factory() as session:
        chat_ids = (await session.scalars(select(GroupSettings.chat_id))).all()
    for chat_id in chat_ids:
        if await is_admin_of(bot, chat_id, user_id):
            return True
    return False


async def find_group_for_private_chat(message: Message, session_factory) -> int | None:
    """In a private chat: the only known group, if the sender is an admin there."""
    async with session_factory() as session:
        chat_ids = (await session.scalars(select(GroupSettings.chat_id))).all()
    if len(chat_ids) != 1:
        return None
    try:
        member = await message.bot.get_chat_member(chat_ids[0], message.from_user.id)
    except Exception:
        return None
    return chat_ids[0] if member.status in ADMIN_STATUSES else None


async def resolve_admin_chat(message: Message, session_factory) -> int | None:
    """The group an admin command is about, or None when the sender may not use it.

    In a group: the sender must be an admin of that group. In a private chat: the bot must
    know exactly one group and the sender must be an admin there.
    """
    if message.from_user is None:
        return None
    if message.chat.type == "private":
        return await find_group_for_private_chat(message, session_factory)
    if not await is_chat_admin(message):
        return None
    return message.chat.id


async def send_to_admin(message: Message, text: str, reply_markup=None) -> bool:
    """Answer an admin privately. In a group the command message is removed to keep it clean."""
    if message.chat.type == "private":
        await message.answer(text, reply_markup=reply_markup)
        return True
    delivered = True
    try:
        await message.bot.send_message(message.from_user.id, text, reply_markup=reply_markup)
    except Exception:
        # the admin never pressed Start in the private chat, so the bot may not write first
        delivered = False
        username = (await message.bot.me()).username
        await message.reply(
            "برای دریافت پاسخ، اول ربات را در چت خصوصی Start کنید:\n"
            f"https://t.me/{username}?start=admin\nبعد دوباره دستور را بزنید."
        )
    if delivered:
        try:
            await message.delete()
        except Exception:
            pass  # no delete right: harmless
    return delivered
