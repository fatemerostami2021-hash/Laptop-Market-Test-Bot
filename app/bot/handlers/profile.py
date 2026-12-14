"""Seller registration in the private chat (step 9).

Flow: consent -> name -> phone (Telegram's own "share my number" button) -> business name.
Everything here works in private chats only; in groups these handlers never react.
"""
import logging
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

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
    "برای ثبت آفر باید خودتان را معرفی کنید. این اطلاعات را می‌گیرم: نام، شماره تماس (با دکمه خود تلگرام) "
    "و نام فروشگاه (اختیاری).\n\n"
    "• فقط مدیران گروه می‌توانند این اطلاعات را ببینند و در کانال منتشر نمی‌شود.\n"
    "• هر زمان با /deleteprofile آن را پاک می‌کنید.\n"
    "• برای انصراف در هر مرحله /cancel بزنید."
)


def inline(*buttons: tuple[str, str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in buttons]]
    )


async def ask_consent(message: Message) -> None:
    await message.answer(
        CONSENT_TEXT, reply_markup=inline(("✅ قبول دارم و ادامه", "reg:ok"), ("❌ انصراف", "reg:no"))
    )


async def prompt_registration_if_needed(message: Message) -> None:
    """Called from /start: greet a registered seller, or invite a new one to register."""
    async with SessionLocal() as session:
        profile = await profiles.get_profile(session, message.from_user.id)
    if profile is None:
        await message.answer(
            "برای ثبت آفر ابتدا باید ثبت‌نام کنید.", reply_markup=inline(("📝 ثبت‌نام", "reg:start"))
        )
    else:
        await message.answer(f"خوش آمدید {profile.full_name} 🌟\nپروفایل شما: /profile")


# ---------------------------------------------------------------- cancel and entry points
@router.message(Command("cancel"), PRIVATE)
async def on_cancel(message: Message, state: FSMContext):
    if await state.get_state() is None:
        await message.answer("کار در حال انجامی وجود ندارد.", reply_markup=ReplyKeyboardRemove())
        return
    await state.clear()
    await message.answer("لغو شد. چیزی ذخیره نشد.", reply_markup=ReplyKeyboardRemove())


@router.message(Command("register"), PRIVATE)
async def on_register(message: Message, state: FSMContext):
    await state.clear()
    await ask_consent(message)


@router.callback_query(F.data == "reg:start")
async def on_register_button(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await ask_consent(callback.message)


@router.callback_query(F.data == "reg:no")
async def on_decline(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.answer("باشد. هر وقت خواستید /register را بزنید.")


@router.callback_query(F.data == "reg:ok")
async def on_consent(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(Registration.name)
    await state.update_data(consented_at=datetime.now(timezone.utc).isoformat())
    await callback.message.answer("نام و نام خانوادگی خود را بنویسید:")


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
        "حالا شماره تماس را با دکمه زیر بفرستید. فقط شماره‌ای که با آن در تلگرام هستید پذیرفته می‌شود "
        "(تایپ دستی ممکن نیست).",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="📱 ارسال شماره من", request_contact=True)]],
            resize_keyboard=True, one_time_keyboard=True,
        ),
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
        "نام فروشگاه یا کسب‌وکار را بنویسید (اختیاری):",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=profiles.SKIP_TEXT)]], resize_keyboard=True, one_time_keyboard=True
        ),
    )


@router.message(Registration.phone, PRIVATE)
async def on_phone_not_a_contact(message: Message):
    await message.answer("لطفاً فقط با دکمه «📱 ارسال شماره من» شماره را بفرستید. برای انصراف /cancel بزنید.")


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
    await message.answer("✅ ثبت‌نام کامل شد.\n\n" + text, reply_markup=ReplyKeyboardRemove())


# ---------------------------------------------------------------- see and delete your own data
@router.message(Command("profile"), PRIVATE)
async def on_profile(message: Message):
    async with SessionLocal() as session:
        profile = await profiles.get_profile(session, message.from_user.id)
    if profile is None:
        await message.answer("هنوز ثبت‌نام نکرده‌اید.", reply_markup=inline(("📝 ثبت‌نام", "reg:start")))
        return
    await message.answer(profiles.format_profile(profile) + "\n\nویرایش: /register    پاک کردن: /deleteprofile")


@router.message(Command("deleteprofile"), PRIVATE)
async def on_delete_profile(message: Message):
    await message.answer(
        "⚠️ نام و شماره تماس شما برای همیشه پاک می‌شود. (سابقه اخطارها و آفرها برای مدیریت گروه می‌ماند.)",
        reply_markup=inline(("🗑 پاک کن", "del:ok"), ("↩️ انصراف", "del:no")),
    )


@router.callback_query(F.data == "del:ok")
async def on_delete_confirmed(callback: CallbackQuery):
    async with SessionLocal() as session:
        removed = await profiles.delete_profile(session, callback.from_user.id)
    await callback.answer()
    await callback.message.answer("✅ پروفایل شما پاک شد." if removed else "پروفایلی برای پاک کردن نبود.")


@router.callback_query(F.data == "del:no")
async def on_delete_cancelled(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer("باشد، چیزی پاک نشد.")
