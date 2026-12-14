"""Seller registration and profile in the private chat (step 9).

Flow: consent -> name -> phone (Telegram's own "share my number" button) -> business name.
Everything here works in private chats only; in groups these handlers never react.
"""
import logging
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot import keyboards as kb
from app.db.session import SessionLocal
from app.services import profiles

router = Router()
log = logging.getLogger(__name__)
PRIVATE = F.chat.type == "private"


class Registration(StatesGroup):
    name = State()
    phone = State()
    business = State()


CONSENT_TEXT = (
    "📝 ثبت‌نام فروشنده\n\n"
    "برای ثبت آگهی باید خودتان را معرفی کنید. این اطلاعات را می‌گیرم: نام، شماره تماس (با دکمه خود تلگرام) "
    "و نام فروشگاه (اختیاری).\n\n"
    "• فقط مدیران گروه می‌توانند این اطلاعات را ببینند و در کانال منتشر نمی‌شود.\n"
    "• هر زمان از بخش «👤 پروفایل من» می‌توانید آن را پاک کنید.\n"
    "• در هر مرحله با «❌ انصراف» از ثبت‌نام خارج می‌شوید."
)


def inline(*buttons: tuple[str, str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in buttons]]
    )


async def menu_for(message: Message):
    return await kb.main_menu_for(message.bot, message.from_user.id, SessionLocal)


# ---------------------------------------------------------------- shared actions (also used by the menu)
async def start_registration(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        CONSENT_TEXT, reply_markup=inline(("✅ قبول دارم و ادامه", "reg:ok"), ("❌ انصراف", "reg:no"))
    )


async def cancel_flow(message: Message, state: FSMContext) -> None:
    if await state.get_state() is None:
        await message.answer("کار در حال انجامی وجود ندارد.", reply_markup=await menu_for(message))
        return
    await state.clear()
    await message.answer("لغو شد. چیزی ذخیره نشد.", reply_markup=await menu_for(message))


async def show_profile(message: Message) -> None:
    async with SessionLocal() as session:
        profile = await profiles.get_profile(session, message.from_user.id)
    if profile is None:
        await message.answer(
            "هنوز ثبت‌نام نکرده‌اید.", reply_markup=inline(("📝 شروع ثبت‌نام", "reg:start"))
        )
        return
    await message.answer(
        profiles.format_profile(profile),
        reply_markup=inline(("✏️ ویرایش اطلاعات", "reg:start"), ("🗑 پاک کردن اطلاعات", "del:ask")),
    )


# ---------------------------------------------------------------- commands and buttons
@router.message(Command("cancel"), PRIVATE)
@router.message(F.text == kb.BTN_CANCEL, PRIVATE)
async def on_cancel(message: Message, state: FSMContext):
    await cancel_flow(message, state)


@router.message(Command("register"), PRIVATE)
async def on_register(message: Message, state: FSMContext):
    await start_registration(message, state)


@router.callback_query(F.data == "reg:start")
async def on_register_button(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await start_registration(callback.message, state)


@router.callback_query(F.data == "reg:no")
async def on_decline(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.answer(
        "باشد. هر وقت خواستید «📝 ثبت‌نام / ویرایش» را بزنید.",
        reply_markup=await kb.main_menu_for(callback.bot, callback.from_user.id, SessionLocal),
    )


@router.callback_query(F.data == "reg:ok")
async def on_consent(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(Registration.name)
    await state.update_data(consented_at=datetime.now(timezone.utc).isoformat())
    await callback.message.answer(
        "مرحله ۱ از ۳ — نام\nنام و نام خانوادگی خود را بنویسید:", reply_markup=kb.cancel_keyboard()
    )


# ---------------------------------------------------------------- the three steps
@router.message(Registration.name, F.text, PRIVATE)
async def on_name(message: Message, state: FSMContext):
    try:
        name = profiles.validate_name(message.text)
    except ValueError as error:
        await message.answer(f"❌ {error}\nدوباره بنویسید:")
        return
    await state.update_data(full_name=name)
    await state.set_state(Registration.phone)
    await message.answer(
        "مرحله ۲ از ۳ — شماره تماس\nشماره را با دکمه «📱 ارسال شماره من» بفرستید. فقط شماره‌ای که با آن "
        "در تلگرام هستید پذیرفته می‌شود (تایپ دستی ممکن نیست).\n"
        "اگر دکمه را نمی‌بینید، روی آیکون کیبورد (چهارخانه) کنار کادر پیام بزنید.",
        reply_markup=kb.phone_keyboard(),
    )


@router.message(Registration.phone, F.contact, PRIVATE)
async def on_contact(message: Message, state: FSMContext):
    contact = message.contact
    if contact.user_id != message.from_user.id:
        await message.answer("❌ این شماره مال شما نیست. فقط شماره خودتان را با دکمه بفرستید.")
        return
    try:
        phone = profiles.normalize_phone(contact.phone_number)
    except ValueError as error:
        await message.answer(f"❌ {error}")
        return
    await state.update_data(phone=phone)
    await state.set_state(Registration.business)
    await message.answer(
        "مرحله ۳ از ۳ — فروشگاه\nنام فروشگاه یا کسب‌وکار را بنویسید (اختیاری):",
        reply_markup=kb.business_keyboard(),
    )


@router.message(Registration.phone, PRIVATE)
async def on_phone_not_a_contact(message: Message):
    await message.answer("لطفاً فقط با دکمه «📱 ارسال شماره من» شماره را بفرستید، یا «❌ انصراف» را بزنید.")


@router.message(Registration.business, F.text, PRIVATE)
async def on_business(message: Message, state: FSMContext):
    try:
        business = profiles.validate_business(message.text)
    except ValueError as error:
        await message.answer(f"❌ {error}\nدوباره بنویسید:")
        return
    data = await state.get_data()
    async with SessionLocal() as session:
        profile = await profiles.save_profile(
            session, message.from_user, data["full_name"], data["phone"], business,
            datetime.fromisoformat(data["consented_at"]),
        )
        text = profiles.format_profile(profile)
    await state.clear()
    await message.answer(
        "✅ ثبت‌نام کامل شد.\n\n" + text + "\n\nثبت آگهی در به‌روزرسانی بعدی از همین‌جا اضافه می‌شود.",
        reply_markup=await menu_for(message),
    )


# ---------------------------------------------------------------- /profile and deleting your own data
@router.message(Command("profile"), PRIVATE)
async def on_profile(message: Message):
    await show_profile(message)


async def ask_delete(message: Message) -> None:
    await message.answer(
        "⚠️ نام و شماره تماس شما برای همیشه پاک می‌شود. (سابقه اخطارها و آفرها برای مدیریت گروه می‌ماند.)",
        reply_markup=inline(("🗑 پاک کن", "del:ok"), ("↩️ انصراف", "del:no")),
    )


@router.message(Command("deleteprofile"), PRIVATE)
async def on_delete_profile(message: Message):
    await ask_delete(message)


@router.callback_query(F.data == "del:ask")
async def on_delete_button(callback: CallbackQuery):
    await callback.answer()
    await ask_delete(callback.message)


@router.callback_query(F.data == "del:ok")
async def on_delete_confirmed(callback: CallbackQuery):
    async with SessionLocal() as session:
        removed = await profiles.delete_profile(session, callback.from_user.id)
    await callback.answer()
    await callback.message.answer(
        "✅ پروفایل شما پاک شد." if removed else "پروفایلی برای پاک کردن نبود.",
        reply_markup=await kb.main_menu_for(callback.bot, callback.from_user.id, SessionLocal),
    )


@router.callback_query(F.data == "del:no")
async def on_delete_cancelled(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer("باشد، چیزی پاک نشد.")
