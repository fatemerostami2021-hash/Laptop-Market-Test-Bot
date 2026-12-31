"""Submitting a listing in the private chat (step 10): a guided form with buttons, then 1-4 photos.

Unfinished forms live in memory (FSM): a restart simply asks the seller to begin again. A listing
is written to the database only when the seller confirms the summary.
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
    InputMediaPhoto,
    Message,
)

from app.bot import keyboards as kb
from app.bot.admin import is_admin_of
from app.db.session import SessionLocal
from app.services import categories as cat
from app.services import listings as ls
from app.services import publishing
from app.services import profiles
from app.services.offer_flow import ACCEPTED
from app.services.offer_store import get_or_create_user
from app.services.payments import payment_instructions, queue_without_payment

router = Router()
log = logging.getLogger(__name__)
PRIVATE = F.chat.type == "private"


class NewListing(StatesGroup):
    choosing = State()  # waiting for a button
    typed = State()     # waiting for a typed answer
    photos = State()
    confirm = State()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def buttons(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows]
    )


def chunk(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


async def main_menu(bot, user_id: int):
    return await kb.main_menu_for(bot, user_id, SessionLocal)


# ---------------------------------------------------------------- starting
async def start_listing(message: Message, state: FSMContext) -> None:
    """Called from the menu button or /newlisting. message.from_user is the seller."""
    await state.clear()
    tg_user = message.from_user
    async with SessionLocal() as session:
        profile = await profiles.get_profile(session, tg_user.id)
        settings = await ls.target_group(session)
        if profile is None or settings is None:
            problem = "profile" if profile is None else "group"
        else:
            problem = None
            user = await get_or_create_user(session, tg_user)
            exempt = settings.exempt_admins and await is_admin_of(message.bot, settings.chat_id, tg_user.id)
            pre = await ls.precheck(session, settings, user, utcnow(), exempt)
            await session.commit()
    if problem == "profile":
        await message.answer(
            "برای ثبت آگهی ابتدا ثبت‌نام کنید.", reply_markup=buttons([[("📝 شروع ثبت‌نام", "reg:start")]])
        )
        return
    if problem == "group":
        await message.answer("ربات هنوز به گروهی وصل نشده است. به مدیر خبر بدهید.")
        return
    if pre.status != ACCEPTED:
        await message.answer(ls.decision_message(pre), reply_markup=await main_menu(message.bot, tg_user.id))
        return
    await state.update_data(fields={}, photos=[], last_group=None)
    await message.answer(
        "📝 ثبت آگهی جدید\nدر هر مرحله می‌توانید با «❌ انصراف» خارج شوید.", reply_markup=kb.cancel_keyboard()
    )
    await ask_category(message, state)


async def ask_category(message: Message, state: FSMContext) -> None:
    await state.set_state(NewListing.choosing)
    await state.update_data(field="category")
    rows = chunk([(f"{v[1]} {v[0]}", f"lb:category:{k}") for k, v in cat.CATEGORIES.items()], 2)
    await message.answer("چه چیزی می‌فروشید؟", reply_markup=buttons(rows))


# ---------------------------------------------------------------- asking one field
def step_title(field: str, fields: dict) -> str:
    order = cat.field_order(fields)
    return f"مرحله {order.index(field) + 1} از {len(order) + 1} — {ls.FIELD_LABELS_FA[field]}\n"


def choices(field: str, fields: dict) -> list[str] | None:
    category = cat.category_of(fields)
    if field == "brand":
        return cat.CATEGORIES[category][3]
    if field == "storage" and category != "laptop":
        return cat.PHONE_STORAGE
    return CHOICES.get(field)


CHOICES = {
    **cat.CHOICES,
    "ram": ls.RAM_OPTIONS,
    "storage": ls.STORAGE_OPTIONS,
}
TYPED_PROMPTS = {
    "brand": "نام برند را بنویسید:",
    "model": "مدل را بنویسید (مثلاً ThinkPad T14 Gen 3):",
    "ram": "مقدار رم را بنویسید (مثلاً 24GB):",
    "storage": "حافظه را بنویسید (مثلاً 512GB SSD):",
    "price": "قیمت را به تومان و فقط با عدد بنویسید (مثلاً 45000000):",
    "contact": "شماره موبایل (مثل 09121234567) یا آیدی تلگرام (مثل @shop_id) را بنویسید:",
}


def typed_prompt(field: str, fields: dict) -> str:
    if field == "model" and cat.category_of(fields) != "laptop":
        return "مدل یا نام کالا را بنویسید:"
    return TYPED_PROMPTS.get(field, f"{ls.FIELD_LABELS_FA[field]} را بنویسید:")


async def ask_field(message: Message, state: FSMContext, field: str, user_id: int) -> None:
    fields = (await state.get_data())["fields"]
    title = step_title(field, fields)
    options = choices(field, fields)
    if options:
        rows = chunk([(o, f"lb:{field}:{i}") for i, o in enumerate(options)], 2 if field != "ram" else 3)
        rows.append([("✍️ سایر", f"lb:{field}:other")])
        await state.set_state(NewListing.choosing)
        await state.update_data(field=field)
        await message.answer(title + "یکی را انتخاب کنید:", reply_markup=buttons(rows))
    elif field == "condition":
        await state.set_state(NewListing.choosing)
        await state.update_data(field=field)
        await message.answer(title, reply_markup=buttons([[("🆕 نو", "lb:condition:new"), ("♻️ استوک", "lb:condition:used")]]))
    elif field == "contact":
        await state.set_state(NewListing.choosing)
        await state.update_data(field=field)
        await message.answer(
            title + "خریدار با کدام شماره یا آیدی تماس بگیرد؟",
            reply_markup=buttons([[("📞 شماره پروفایل من", "lb:contact:profile")], [("✍️ شماره یا آیدی دیگر", "lb:contact:other")]]),
        )
    else:  # model, price, color, size, compatibility: always typed
        await state.set_state(NewListing.typed)
        await state.update_data(field=field)
        await message.answer(title + typed_prompt(field, fields))


async def next_step(message: Message, state: FSMContext, user_id: int) -> None:
    fields = (await state.get_data())["fields"]
    for field in cat.field_order(fields):
        if field not in fields:
            await ask_field(message, state, field, user_id)
            return
    await state.set_state(NewListing.photos)
    await message.answer(
        f"مرحله {len(cat.field_order(fields)) + 1} از {len(cat.field_order(fields)) + 1} — عکس‌ها\nبین ۱ تا {ls.MAX_PHOTOS} عکس از کالا بفرستید "
        "(به‌صورت عکس، نه فایل). می‌توانید چند عکس را یک‌جا بفرستید. وقتی تمام شد، «✅ تمام شد، ادامه» را بزنید.",
        reply_markup=kb.photos_keyboard(),
    )


async def store_field(state: FSMContext, field: str, value) -> None:
    fields = dict((await state.get_data())["fields"])
    fields[field] = value
    await state.update_data(fields=fields)


# ---------------------------------------------------------------- button answers
@router.callback_query(F.data.startswith("lb:"), NewListing.choosing)
async def on_choice(callback: CallbackQuery, state: FSMContext):
    _, field, value = callback.data.split(":", 2)
    if field != (await state.get_data()).get("field"):
        await callback.answer("این دکمه قدیمی است.", show_alert=True)
        return
    await callback.answer()
    user_id = callback.from_user.id
    message = callback.message  # the bot's own message: only used to send the next prompt

    if field == "category":
        await store_field(state, "category", value)
        await next_step(message, state, user_id)
        return
    if value == "other":
        await state.set_state(NewListing.typed)
        await message.answer(typed_prompt(field, (await state.get_data())["fields"]))
        return
    if field == "condition":
        await store_field(state, field, "نو" if value == "new" else "استوک")
    elif field == "contact":  # "profile"
        async with SessionLocal() as session:
            profile = await profiles.get_profile(session, user_id)
        if profile is None:
            await message.answer("پروفایل پیدا نشد. اول ثبت‌نام کنید.")
            await state.clear()
            return
        await store_field(state, field, ls.contact_from_profile(profile.phone))
    else:
        fields = (await state.get_data())["fields"]
        await store_field(state, field, choices(field, fields)[int(value)])
    await next_step(message, state, user_id)


# ---------------------------------------------------------------- typed answers
@router.message(NewListing.typed, F.text, PRIVATE)
async def on_typed(message: Message, state: FSMContext):
    field = (await state.get_data())["field"]
    try:
        if field == "price":
            # accessories are far cheaper than devices
            fields = (await state.get_data())["fields"]
            minimum = 50_000 if cat.category_of(fields) == "accessory" else ls.PRICE_MIN
            value = ls.parse_price(message.text, minimum)
        elif field == "contact":
            value = ls.validate_contact(message.text)
        else:
            value = ls.validate_text_field(field, message.text)
    except ValueError as error:
        await message.answer(f"❌ {error}\nدوباره بنویسید:")
        return
    await store_field(state, field, value)
    await next_step(message, state, message.from_user.id)


# ---------------------------------------------------------------- photos
@router.message(NewListing.photos, F.photo, PRIVATE)
async def on_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = list(data.get("photos", []))
    file_id = message.photo[-1].file_id  # the largest size of this picture
    group = message.media_group_id
    first_of_album = group is not None and group != data.get("last_group")
    if file_id in photos:
        return
    if len(photos) >= ls.MAX_PHOTOS:
        if group is None or first_of_album:
            await message.answer(f"حداکثر {ls.MAX_PHOTOS} عکس مجاز است. عکس اضافه نادیده گرفته شد.")
        await state.update_data(last_group=group)
        return
    photos.append(file_id)
    await state.update_data(photos=photos, last_group=group)
    if group is None:
        await message.answer(f"✅ عکس {len(photos)} از {ls.MAX_PHOTOS} دریافت شد.")
    elif first_of_album:
        # photos of one album arrive as separate messages: answer once, count at the end
        await message.answer("📷 عکس‌ها دریافت می‌شوند. وقتی همه را فرستادید «✅ تمام شد، ادامه» را بزنید.")


@router.message(NewListing.photos, F.text == kb.BTN_PHOTOS_RESET, PRIVATE)
async def on_photos_reset(message: Message, state: FSMContext):
    await state.update_data(photos=[], last_group=None)
    await message.answer("عکس‌ها حذف شد. دوباره بفرستید.")


@router.message(NewListing.photos, F.text == kb.BTN_PHOTOS_DONE, PRIVATE)
async def on_photos_done(message: Message, state: FSMContext):
    photos = (await state.get_data()).get("photos", [])
    if not photos:
        await message.answer("حداقل یک عکس لازم است.")
        return
    await show_summary(message, state, message.from_user.id)


@router.message(NewListing.photos, PRIVATE)
async def on_photos_other(message: Message):
    await message.answer(
        "لطفاً عکس را به‌صورت «عکس» بفرستید (نه فایل یا متن). برای ادامه «✅ تمام شد، ادامه» را بزنید."
    )


async def show_summary(message: Message, state: FSMContext, user_id: int) -> None:
    data = await state.get_data()
    caption = ls.format_caption(data["fields"]) + f"\n\n📷 {len(data['photos'])} عکس"
    media = [
        InputMediaPhoto(media=file_id, caption=caption if i == 0 else None)
        for i, file_id in enumerate(data["photos"])
    ]
    await message.answer_media_group(media)
    await state.set_state(NewListing.confirm)
    await message.answer(
        "همه‌چیز را بررسی کنید. با تأیید، آگهی ثبت می‌شود.",
        reply_markup=buttons([[("✅ تأیید و ثبت", "lb:ok")], [("🔁 از نو", "lb:restart"), ("❌ لغو", "lb:cancel")]]),
    )


# ---------------------------------------------------------------- confirm
@router.callback_query(F.data == "lb:ok", NewListing.confirm)
async def on_confirm(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    tg_user, message = callback.from_user, callback.message
    async with SessionLocal() as session:
        settings = await ls.target_group(session)
        user = await get_or_create_user(session, tg_user)
        exempt = settings.exempt_admins and await is_admin_of(callback.bot, settings.chat_id, tg_user.id)
        # the rules are checked again: time passes while a seller fills in the form
        decision = await ls.check_submission(session, settings, user, data["fields"], utcnow(), exempt)
        listing = None
        if decision.status == ACCEPTED:
            listing = await ls.create_listing(session, user, settings.chat_id, data["fields"], data["photos"], decision)
        else:
            await session.commit()
    await state.clear()
    menu = await main_menu(callback.bot, tg_user.id)
    if listing is None:
        await message.answer(ls.decision_message(decision), reply_markup=menu)
        return
    from app.bot.handlers.payments import notify_reviewers

    if settings.listing_fee_toman <= 0:
        async with SessionLocal() as session:
            queued = await queue_without_payment(session, listing.id)
        if queued:
            await notify_reviewers(message.bot, listing.id, SessionLocal)
        await message.answer(
            f"✅ آگهی #{listing.id} ثبت شد. هزینه درج صفر است؛ آگهی برای بررسی مدیران فرستاده شد.",
            reply_markup=menu,
        )
    else:
        await message.answer(
            f"✅ آگهی #{listing.id} ثبت شد.\n\n{payment_instructions(settings)}",
            reply_markup=menu,
            # Inline payment button is sent as a separate message below for compatibility
        )
        await message.answer(
            "برای ارسال رسید، دکمه زیر را بزنید:",
            reply_markup=buttons([[ ("📷 ارسال عکس رسید", f"pay:receipt:{listing.id}") ]]),
        )


@router.callback_query(F.data == "lb:restart", NewListing.confirm)
async def on_restart(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.update_data(fields={}, photos=[], last_group=None)
    await callback.message.answer("از نو شروع می‌کنیم.", reply_markup=kb.cancel_keyboard())
    await ask_category(callback.message, state)


@router.callback_query(F.data == "lb:cancel", NewListing.confirm)
async def on_listing_cancel(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.answer("لغو شد. چیزی ثبت نشد.", reply_markup=await main_menu(callback.bot, callback.from_user.id))


@router.callback_query(F.data.startswith("lb:"))
async def on_stale_button(callback: CallbackQuery):
    await callback.answer("این فرم تمام شده است. از «➕ ثبت آگهی» دوباره شروع کنید.", show_alert=True)


# ---------------------------------------------------------------- my listings
async def show_my_listings(message: Message) -> None:
    async with SessionLocal() as session:
        user = await get_or_create_user(session, message.from_user)
        rows = await ls.user_listings(session, user.id)
        await session.commit()
    if not rows:
        await message.answer("هنوز آگهی ثبت نکرده‌اید. «➕ ثبت آگهی» را بزنید.")
        return
    text = "📋 آگهی‌های من\n\n" + "\n\n".join(ls.format_listing_line(r) for r in rows)
    for row in rows:
        if row.reject_reason and row.status == ls.REJECTED:
            text += f"\nعلت رد آگهی #{row.id}: {row.reject_reason}"
    actions = []
    for row in rows:
        if row.status == ls.PENDING_PAYMENT:
            actions.append([("📷 ارسال رسید", f"pay:receipt:{row.id}"), (f"❌ لغو #{row.id}", f"ml:cancel:{row.id}")])
        elif row.status == ls.REJECTED:
            actions.append([(f"🔁 اصلاح و ارسال دوباره #{row.id}", f"pay:resubmit:{row.id}")])
        elif row.status == ls.PUBLISHED:
            actions.append([(f"💰 فروخته شد #{row.id}", f"ml:sold:{row.id}")])
    await message.answer(text, reply_markup=buttons(actions) if actions else None)


@router.message(Command("newlisting"), PRIVATE)
async def on_new_listing_command(message: Message, state: FSMContext):
    await start_listing(message, state)


@router.message(Command("mylistings"), PRIVATE)
async def on_my_listings_command(message: Message):
    await show_my_listings(message)


@router.callback_query(F.data.startswith("ml:cancel:"))
async def on_cancel_listing(callback: CallbackQuery):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        user = await get_or_create_user(session, callback.from_user)
        cancelled = await ls.cancel_listing(session, user.id, listing_id)
        await session.commit()
    await callback.answer()
    await callback.message.answer(
        f"🚫 آگهی #{listing_id} لغو شد." if cancelled else "این آگهی را نمی‌شود لغو کرد (قبلاً لغو یا بررسی شده است)."
    )


@router.callback_query(F.data.startswith("ml:sold:"), F.message.chat.type == "private")
async def on_mark_sold(callback: CallbackQuery):
    listing_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        db_user = await get_or_create_user(session, callback.from_user)
        user_id = db_user.id
        await session.commit()
    ok, detail = await publishing.mark_sold(callback.bot, SessionLocal, listing_id, user_id)
    await callback.answer("انجام شد" if ok else "انجام نشد", show_alert=not ok)
    await callback.message.answer(("✅ " if ok else "❌ ") + detail)
