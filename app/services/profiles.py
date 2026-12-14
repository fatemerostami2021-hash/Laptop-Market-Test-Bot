"""Seller profiles (step 9): validation and storage. No Telegram calls here."""
import re
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Profile, User
from app.services.offer_parser import normalize
from app.services.offer_store import get_or_create_user

NAME_MIN, NAME_MAX = 2, 60
BUSINESS_MAX = 80
SKIP_TEXT = "بدون نام فروشگاه"
_SPAM_WORDS = ("http", "www.", "t.me", "@")


def _clean(raw: str) -> str:
    return re.sub(r"\s+", " ", raw or "").strip()


def validate_name(raw: str) -> str:
    name = _clean(raw)
    if not NAME_MIN <= len(name) <= NAME_MAX:
        raise ValueError(f"نام باید بین {NAME_MIN} تا {NAME_MAX} حرف باشد.")
    if re.fullmatch(r"[\d\s]+", normalize(name)):
        raise ValueError("نام نمی‌تواند فقط عدد باشد.")
    if any(word in name.lower() for word in _SPAM_WORDS):
        raise ValueError("لطفاً فقط نام خود را بنویسید، بدون لینک و آیدی.")
    return name


def validate_business(raw: str) -> str | None:
    business = _clean(raw)
    if business in ("", SKIP_TEXT, "-"):
        return None
    if len(business) > BUSINESS_MAX:
        raise ValueError(f"نام فروشگاه حداکثر {BUSINESS_MAX} حرف باشد.")
    if any(word in business.lower() for word in _SPAM_WORDS):
        raise ValueError("نام فروشگاه نباید لینک یا آیدی داشته باشد.")
    return business


def normalize_phone(raw: str) -> str:
    """'+98 912 123 4567', '00989121234567' and '989121234567' all become '+989121234567'."""
    digits = re.sub(r"\D", "", normalize(raw or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    if not 8 <= len(digits) <= 15:  # E.164 allows at most 15 digits
        raise ValueError("شماره تلفن معتبر نیست.")
    return "+" + digits


async def get_profile(session: AsyncSession, telegram_id: int) -> Profile | None:
    return await session.scalar(
        select(Profile).join(User, User.id == Profile.user_id).where(User.telegram_id == telegram_id)
    )


async def save_profile(
    session: AsyncSession, tg_user, full_name: str, phone: str,
    business_name: str | None, consented_at: datetime,
) -> Profile:
    """Create the profile, or overwrite it when the user registers again."""
    user = await get_or_create_user(session, tg_user)
    profile = await session.scalar(select(Profile).where(Profile.user_id == user.id))
    if profile is None:
        profile = Profile(user_id=user.id)
        session.add(profile)
    profile.full_name = full_name
    profile.phone = phone
    profile.business_name = business_name
    profile.consented_at = consented_at
    await session.commit()
    return profile


async def delete_profile(session: AsyncSession, telegram_id: int) -> bool:
    """Remove the personal data. The user row stays, so moderation history is not lost."""
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        return False
    result = await session.execute(delete(Profile).where(Profile.user_id == user.id))
    await session.commit()
    return bool(result.rowcount)


def format_profile(profile: Profile) -> str:
    lines = [
        "👤 پروفایل",
        f"• نام: {profile.full_name}",
        f"• شماره تماس: {profile.phone}",
        f"• فروشگاه: {profile.business_name or 'ثبت نشده'}",
    ]
    return "\n".join(lines)
