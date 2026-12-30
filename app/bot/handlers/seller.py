from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.services.seller import make_link

router = Router()


@router.message(Command("mypanel"), F.chat.type == "private")
async def my_panel(message: Message):
    button = InlineKeyboardButton(text="🗂 پنل من | My panel", url=make_link(message.from_user.id))
    await message.answer(
        "صفحهٔ اختصاصی شما (۷ روز معتبر است؛ لینک را به کسی ندهید):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))
