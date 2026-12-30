"""/start, /help and the buttons of the main menu (private chat).

Registered BEFORE the profile router, so a menu button pressed in the middle of the
registration is a menu action and never ends up saved as somebody's name.
"""
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot import keyboards as kb
from app.bot.admin import is_admin_of_any_known_group, resolve_admin_chat, send_to_admin
from app.bot.commands import set_private_menu
from app.bot.handlers import admin_commands, listing, profile, reports
from app.db.session import SessionLocal
from app.services import profiles

router = Router()
log = logging.getLogger(__name__)
PRIVATE = F.chat.type == "private"

SELLER_HELP = (
    "ℹ️ راهنما\n\n"
    "1️⃣ «📝 ثبت‌نام / ویرایش»: نام و شماره تماس خود را ثبت کنید (فقط مدیران می‌بینند).\n"
    "2️⃣ «👤 پروفایل من»: اطلاعات‌تان را ببینید، ویرایش کنید یا پاک کنید.\n"
    "3️⃣ «➕ ثبت آگهی»: برند، مدل، رم، حافظه، قیمت، وضعیت و تماس را با دکمه‌ها وارد کنید و ۱ تا ۴ عکس بفرستید.\n"
    "4️⃣ «📋 آگهی‌های من»: وضعیت آگهی‌ها را ببینید و آگهی پرداخت‌نشده را لغو کنید.\n"
    "هزینه درج را با عکس رسید خصوصی می‌فرستید؛ مدیرها آگهی و پرداخت را بررسی می‌کنند.\n"
    "پس از تأیید، آگهی برای انتشار در کانال آماده می‌شود.\n\n"
    "5️⃣ «🗂 پنل من»: صفحهٔ وب اختصاصی شما با آگهی‌ها و آمارتان.\n\n"
    "هر وقت وسط کاری ماندید، «❌ انصراف» را بزنید."
)


async def build_help(message: Message) -> str:
    text = SELLER_HELP
    if await is_admin_of_any_known_group(message.bot, message.from_user.id, SessionLocal):
        text += "\n\n" + admin_commands.HELP
    return text


# ---------------------------------------------------------------- /start
@router.message(CommandStart(), PRIVATE)
async def on_start(message: Message, state: FSMContext):
    await state.clear()
    user = message.from_user
    is_admin = await is_admin_of_any_known_group(message.bot, user.id, SessionLocal)
    async with SessionLocal() as session:
        profile_row = await profiles.get_profile(session, user.id)

    if profile_row is None:
        text = (
            f"سلام {user.full_name}! 👋\nبه ربات بازارچه لپ‌تاپ خوش آمدید.\n\n"
            "برای ثبت آگهی ابتدا ثبت‌نام کنید: روی «📝 ثبت‌نام / ویرایش» بزنید."
        )
    else:
        text = f"خوش آمدید {profile_row.full_name} 🌟\nاز منوی پایین استفاده کنید."
    if is_admin:
        text += (
            "\n\n🛠 شما مدیر گروه هستید: گزارش‌های روزانه و هفتگی همین‌جا می‌آید و دستورهای مدیریتی "
            "در دکمه «Menu» هست."
        )
        await set_private_menu(message.bot, user.id)  # the admin commands in the Menu button
    await message.answer(text, reply_markup=kb.main_menu(is_admin))


# ---------------------------------------------------------------- /help
@router.message(Command("help"))
async def on_help(message: Message):
    if message.from_user is None:
        return
    if message.chat.type == "private":
        await message.answer(await build_help(message), reply_markup=await profile.menu_for(message))
        return
    # in a group only admins get an answer, privately (members must not even learn the commands)
    if await resolve_admin_chat(message, SessionLocal) is not None:
        await send_to_admin(message, admin_commands.HELP)


# ---------------------------------------------------------------- the main menu buttons
@router.message(F.text == kb.BTN_PROFILE, PRIVATE)
async def on_profile_button(message: Message, state: FSMContext):
    await state.clear()
    await profile.show_profile(message)


@router.message(F.text == kb.BTN_REGISTER, PRIVATE)
async def on_register_button(message: Message, state: FSMContext):
    await profile.start_registration(message, state)


@router.message(F.text == kb.BTN_HELP, PRIVATE)
async def on_help_button(message: Message, state: FSMContext):
    await state.clear()
    await on_help(message)


@router.message(F.text == kb.BTN_SETTINGS, PRIVATE)
async def on_settings_button(message: Message, state: FSMContext):
    await state.clear()
    await admin_commands.on_settings(message)  # answers only to admins


@router.message(F.text == kb.BTN_REPORT, PRIVATE)
async def on_report_button(message: Message, state: FSMContext):
    await state.clear()
    await reports.on_report(message, CommandObject(command="report"))


@router.message(F.text == kb.BTN_NEW_LISTING, PRIVATE)
async def on_new_listing_button(message: Message, state: FSMContext):
    await listing.start_listing(message, state)


@router.message(F.text == kb.BTN_MY_LISTINGS, PRIVATE)
async def on_my_listings_button(message: Message, state: FSMContext):
    await state.clear()
    await listing.show_my_listings(message)
