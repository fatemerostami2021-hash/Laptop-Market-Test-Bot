"""Listings submitted in the private chat (step 10): validation, rules and storage.

No Telegram calls here. The rules are the same as in the group (format, hours, daily limit,
duplicates) and are applied at submission time.
"""
import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import GroupSettings, Listing, ListingPhoto, Offer, User
from app.services.offer_flow import ACCEPTED, DUPLICATE, INVALID, LIMIT, OUTSIDE, is_within_window
from app.services.offer_parser import check_offer, normalize, offer_fingerprint, validate_field
from app.services.offer_store import count_accepted_offers, find_duplicate

# ---- statuses ---------------------------------------------------------------------------------
PENDING_PAYMENT = "pending_payment"
PENDING_REVIEW = "pending_review"
APPROVED = "approved"  # approved for publishing by step 12
PUBLISHING = "publishing"
PUBLISHED = "published"
REJECTED = "rejected"
CANCELLED = "cancelled"
SOLD = "sold"
EXPIRED = "expired"
# listings that count towards the daily limit, the duplicate check and the open-listings cap
ACTIVE = (PENDING_PAYMENT, PENDING_REVIEW, APPROVED, PUBLISHING, PUBLISHED, SOLD)
STATUS_FA = {
    PENDING_PAYMENT: "⏳ در انتظار پرداخت",
    PENDING_REVIEW: "🔎 در انتظار بررسی مدیر",
    APPROVED: "✅ تأیید شده؛ در انتظار انتشار",
    PUBLISHING: "📣 در حال انتشار",
    PUBLISHED: "✅ منتشر شده",
    REJECTED: "❌ رد شده",
    CANCELLED: "🚫 لغو شده",
    SOLD: "💰 فروخته شد",
    EXPIRED: "⌛ منقضی شد",
}

MAX_PHOTOS = 4
MAX_OPEN_LISTINGS = 3  # listings waiting for payment per seller

from app.services import categories as cat

BRANDS = ["Lenovo", "HP", "Dell", "Asus", "Acer", "Apple", "MSI", "Samsung"]
RAM_OPTIONS = ["4GB", "8GB", "16GB", "32GB", "64GB"]
STORAGE_OPTIONS = ["128GB SSD", "256GB SSD", "512GB SSD", "1TB SSD", "2TB SSD"]
FIELD_ORDER = ["brand", "model", "ram", "storage", "price", "condition", "contact"]
FIELD_LABELS_FA = {
    "brand": "برند", "model": "مدل", "ram": "رم", "storage": "حافظه",
    "price": "قیمت", "condition": "وضعیت", "contact": "تماس",
    **cat.LABELS,
}

PRICE_MIN, PRICE_MAX = 1_000_000, 2_000_000_000  # in toman
_SPAM = ("http", "www.", "t.me", "@")


# ---- validation of each answer ----------------------------------------------------------------------
def _clean(raw: str) -> str:
    return re.sub(r"\s+", " ", raw or "").strip()


def validate_text_field(name: str, raw: str) -> str:
    """For brand, model, ram and storage typed by the seller. Raises ValueError (Persian)."""
    value = _clean(raw)
    limits = {"brand": (2, 30), "model": (2, 60), "ram": (2, 20), "storage": (2, 30)}
    low, high = limits.get(name, (1, 30))
    if not low <= len(value) <= high:
        raise ValueError(f"{FIELD_LABELS_FA[name]} باید بین {low} تا {high} حرف باشد.")
    if any(word in value.lower() for word in _SPAM):
        raise ValueError("لطفاً لینک یا آیدی ننویسید.")
    if name in ("ram", "storage") and not re.search(r"\d", normalize(value)):
        raise ValueError(f"{FIELD_LABELS_FA[name]} باید عدد داشته باشد (مثلاً 16GB).")
    return value


def parse_price(raw: str, minimum: int = PRICE_MIN) -> int:
    """'45,000,000', '۴۵۰۰۰۰۰۰' and '45000000 تومان' all give 45000000 (toman)."""
    digits = re.sub(r"\D", "", normalize(raw or ""))
    if not digits:
        raise ValueError("قیمت را به عدد و به تومان بنویسید (مثلاً 45000000).")
    price = int(digits)
    if not minimum <= price <= PRICE_MAX:
        raise ValueError(f"قیمت باید بین {minimum:,} و {PRICE_MAX:,} تومان باشد.")
    return price


def validate_contact(raw: str) -> str:
    value = re.sub(r"[\s\-]", "", normalize(raw or ""))
    reason = validate_field("contact", value)
    if reason:
        raise ValueError(reason)
    return value


def contact_from_profile(phone: str) -> str:
    """'+989177892994' -> '09177892994' (how Iranians write their mobile number)."""
    return "0" + phone[3:] if phone.startswith("+98") else phone


def fields_to_text(fields: dict) -> str:
    """The same Persian template the group uses, so one parser and one fingerprint serve both."""
    return "\n".join(f"{FIELD_LABELS_FA[k]}: {int(fields[k]):,}" if k == "price" else f"{FIELD_LABELS_FA[k]}: {fields[k]}"
                     for k in cat.field_order(fields))


def format_caption(fields: dict) -> str:
    extra = cat.CATEGORIES[cat.category_of(fields)]
    lines = [f"{extra[1]} {fields['brand']} {fields['model']}"]
    lines += [f"• {FIELD_LABELS_FA[k]}: {fields[k]}" for k in extra[2]]
    lines += [
        f"• وضعیت: {fields['condition']}",
        f"• قیمت: {int(fields['price']):,} تومان",
        f"• تماس: {fields['contact']}",
    ]
    return "\n".join(lines)


# ---- the rules at submission time ----------------------------------------------------------------------
@dataclass
class Decision:
    status: str  # ACCEPTED / INVALID / OUTSIDE / LIMIT / DUPLICATE / "open_limit"
    day: date | None = None
    fingerprint: str | None = None
    reason: str | None = None
    start_hour: int = 10
    end_hour: int = 22
    max_per_day: int = 1
    duplicate_days: int = 7


OPEN_LIMIT = "open_limit"


async def target_group(session: AsyncSession) -> GroupSettings | None:
    """The group whose rules apply. One group is supported for now: the oldest known one."""
    return await session.scalar(select(GroupSettings).order_by(GroupSettings.created_at, GroupSettings.chat_id).limit(1))


async def count_active_listings(session: AsyncSession, user_id: int, chat_id: int, day: date) -> int:
    return await session.scalar(
        select(func.count()).select_from(Listing).where(
            Listing.user_id == user_id, Listing.chat_id == chat_id,
            Listing.offer_date == day, Listing.status.in_(ACTIVE),
        )
    )


async def count_open_listings(session: AsyncSession, user_id: int) -> int:
    return await session.scalar(
        select(func.count()).select_from(Listing)
        .where(Listing.user_id == user_id, Listing.status == PENDING_PAYMENT)
    )


async def find_duplicate_listing(
    session: AsyncSession, user_id: int, chat_id: int, fingerprint: str, day: date, window_days: int
) -> Listing | None:
    if window_days <= 0:
        return None
    return await session.scalar(
        select(Listing).where(
            Listing.user_id == user_id, Listing.chat_id == chat_id,
            Listing.fingerprint == fingerprint, Listing.status.in_(ACTIVE),
            Listing.offer_date > day - timedelta(days=window_days), Listing.offer_date <= day,
        ).limit(1)
    )


def _base(settings: GroupSettings, status: str, **kwargs) -> Decision:
    return Decision(
        status, start_hour=settings.offer_start_hour, end_hour=settings.offer_end_hour,
        max_per_day=settings.max_offers_per_day, duplicate_days=settings.duplicate_window_days, **kwargs,
    )


async def precheck(
    session: AsyncSession, settings: GroupSettings, user: User, when: datetime, exempt: bool
) -> Decision:
    """Before the seller fills in the form: is there any point in starting?"""
    local = when.astimezone(ZoneInfo(settings.timezone))
    day = local.date()
    if exempt:
        return _base(settings, ACCEPTED, day=day)
    if await count_open_listings(session, user.id) >= MAX_OPEN_LISTINGS:
        return _base(settings, OPEN_LIMIT, day=day)
    if not is_within_window(local.hour, settings.offer_start_hour, settings.offer_end_hour):
        return _base(settings, OUTSIDE, day=day)
    used = await count_accepted_offers(session, user.id, settings.chat_id, day)
    used += await count_active_listings(session, user.id, settings.chat_id, day)
    if used >= settings.max_offers_per_day:
        return _base(settings, LIMIT, day=day)
    return _base(settings, ACCEPTED, day=day)


async def check_submission(
    session: AsyncSession, settings: GroupSettings, user: User, fields: dict, when: datetime, exempt: bool
) -> Decision:
    """The full rules, in the same order as in the group: format, hours, daily limit, duplicates."""
    if cat.category_of(fields) == "laptop":  # the group's offer rules describe a laptop
        result = check_offer(fields_to_text(fields))
        if not result.is_valid:
            reasons = list(result.invalid.values()) + [f"{FIELD_LABELS_FA[f]} کم است" for f in result.missing]
            return _base(settings, INVALID, reason=" | ".join(reasons))
        fingerprint = offer_fingerprint(result.fields)
    else:
        text = f"{cat.category_of(fields)}\n{fields_to_text({**fields, 'contact': ''})}"
        fingerprint = hashlib.sha256(normalize(text).lower().encode()).hexdigest()
    pre = await precheck(session, settings, user, when, exempt)
    if pre.status != ACCEPTED:
        return pre
    if not exempt:
        duplicate = await find_duplicate(
            session, user.id, settings.chat_id, fingerprint, pre.day, settings.duplicate_window_days
        ) or await find_duplicate_listing(
            session, user.id, settings.chat_id, fingerprint, pre.day, settings.duplicate_window_days
        )
        if duplicate is not None:
            return _base(settings, DUPLICATE, day=pre.day, fingerprint=fingerprint)
    return _base(settings, ACCEPTED, day=pre.day, fingerprint=fingerprint)


def decision_message(decision: Decision) -> str:
    """What the seller is told when the listing cannot be accepted."""
    texts = {
        OPEN_LIMIT: f"⛔ شما همین الان {MAX_OPEN_LISTINGS} آگهی در انتظار پرداخت دارید. اول یکی را از «📋 آگهی‌های من» لغو یا تکمیل کنید.",
        OUTSIDE: f"⏰ ثبت آگهی فقط از ساعت {decision.start_hour:02d}:00 تا {decision.end_hour:02d}:00 به وقت ایران ممکن است.",
        LIMIT: f"⛔ سقف آگهی روزانه شما پر شده است (حداکثر {decision.max_per_day} آگهی در روز).\nآگهی بعدی از ساعت ۰۰:۰۰ به وقت ایران ممکن است.",
        DUPLICATE: f"♻️ همین آگهی را در {decision.duplicate_days} روز گذشته ثبت کرده‌اید. اگر قیمت یا مشخصات عوض شده، با اطلاعات به‌روز بفرستید.",
        INVALID: "❌ اطلاعات آگهی معتبر نیست: " + (decision.reason or ""),
    }
    return texts[decision.status]


# ---- storage ----------------------------------------------------------------------------------------------
async def create_listing(
    session: AsyncSession, user: User, chat_id: int, fields: dict, photo_ids: list[str], decision: Decision
) -> Listing:
    listing = Listing(
        user_id=user.id, chat_id=chat_id, status=PENDING_PAYMENT, fields=fields,
        fingerprint=decision.fingerprint, offer_date=decision.day,
    )
    listing.photos = [
        ListingPhoto(position=i, file_id=file_id) for i, file_id in enumerate(photo_ids[:MAX_PHOTOS])
    ]
    session.add(listing)
    await session.commit()
    return listing


async def user_listings(session: AsyncSession, user_id: int, limit: int = 5) -> list[Listing]:
    return list((await session.scalars(
        select(Listing).where(Listing.user_id == user_id).order_by(Listing.id.desc()).limit(limit)
    )).all())


async def cancel_listing(session: AsyncSession, user_id: int, listing_id: int) -> bool:
    """A seller can cancel only his own listing, and only before it was paid and reviewed."""
    listing = await session.scalar(
        select(Listing).where(
            Listing.id == listing_id, Listing.user_id == user_id, Listing.status == PENDING_PAYMENT
        )
    )
    if listing is None:
        return False
    listing.status = CANCELLED
    await session.commit()
    return True


def format_listing_line(listing: Listing) -> str:
    f = listing.fields
    return f"#{listing.id}  {f['brand']} {f['model']}  {int(f['price']):,} تومان\n    {STATUS_FA.get(listing.status, listing.status)}"
