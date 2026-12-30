"""Buttons of the private chat: the persistent main menu and the buttons of the registration steps.

Plain buttons send their label as an ordinary text message, so handlers match on these labels.
"""
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from app.bot.admin import is_admin_of_any_known_group
from app.services.profiles import SKIP_TEXT

BTN_NEW_LISTING = "➕ ثبت آگهی"
BTN_MY_LISTINGS = "📋 آگهی‌های من"
BTN_PROFILE = "👤 پروفایل من"
BTN_REGISTER = "📝 ثبت‌نام / ویرایش"
BTN_HELP = "ℹ️ راهنما"
BTN_PANEL = "🗂 پنل من"
BTN_SETTINGS = "⚙️ تنظیمات گروه"
BTN_REPORT = "📊 گزارش امروز"
BTN_CANCEL = "❌ انصراف"
BTN_SHARE = "📱 ارسال شماره من"
BTN_SKIP = SKIP_TEXT
BTN_PHOTOS_DONE = "✅ تمام شد، ادامه"
BTN_PHOTOS_RESET = "🗑 حذف عکس‌ها"

MENU_LABELS = {
    BTN_NEW_LISTING, BTN_MY_LISTINGS, BTN_PROFILE, BTN_REGISTER, BTN_HELP, BTN_SETTINGS, BTN_REPORT, BTN_CANCEL, BTN_PANEL,
}


def _keyboard(rows: list[list[KeyboardButton]], persistent: bool = True) -> ReplyKeyboardMarkup:
    # persistent: the keyboard stays open instead of folding behind the small keyboard icon
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=persistent)


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """The menu that stays at the bottom of the chat. Admins get one extra row."""
    rows = [
        [KeyboardButton(text=BTN_NEW_LISTING), KeyboardButton(text=BTN_MY_LISTINGS)],
        [KeyboardButton(text=BTN_PROFILE), KeyboardButton(text=BTN_REGISTER)],
        [KeyboardButton(text=BTN_PANEL), KeyboardButton(text=BTN_HELP)],
    ]
    if is_admin:
        rows.append([KeyboardButton(text=BTN_SETTINGS), KeyboardButton(text=BTN_REPORT)])
    return _keyboard(rows)


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return _keyboard([[KeyboardButton(text=BTN_CANCEL)]])


def phone_keyboard() -> ReplyKeyboardMarkup:
    return _keyboard([[KeyboardButton(text=BTN_SHARE, request_contact=True)], [KeyboardButton(text=BTN_CANCEL)]])


def business_keyboard() -> ReplyKeyboardMarkup:
    return _keyboard([[KeyboardButton(text=BTN_SKIP)], [KeyboardButton(text=BTN_CANCEL)]])


def photos_keyboard() -> ReplyKeyboardMarkup:
    return _keyboard([
        [KeyboardButton(text=BTN_PHOTOS_DONE), KeyboardButton(text=BTN_PHOTOS_RESET)],
        [KeyboardButton(text=BTN_CANCEL)],
    ])


async def main_menu_for(bot, user_id: int, session_factory) -> ReplyKeyboardMarkup:
    """The main menu that fits this user (admins see the extra row)."""
    try:
        is_admin = await is_admin_of_any_known_group(bot, user_id, session_factory)
    except Exception:
        is_admin = False
    return main_menu(is_admin)
