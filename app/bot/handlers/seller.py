from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.keyboards import BTN_PANEL
from app.services.seller import make_link

router = Router()


# the website's "seller" button opens t.me/<bot>?start=panel
@router.message(CommandStart(deep_link=True, magic=F.args == "panel"), F.chat.type == "private")
@router.message(Command("mypanel"), F.chat.type == "private")
@router.message(F.text == BTN_PANEL, F.chat.type == "private")
async def my_panel(message: Message):
    button = InlineKeyboardButton(text="🗂 پنل من | My panel", url=make_link(message.from_user.id))
    await message.answer(
        "صفحهٔ اختصاصی شما (۷ روز معتبر است؛ لینک را به کسی ندهید):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))
