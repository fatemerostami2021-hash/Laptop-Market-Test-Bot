"""Viewing and changing group settings from Telegram (step 8).

Only names in EDITABLE can be changed, and every value is validated. The timezone is
deliberately NOT editable: it moves the day boundary of every rule.
"""
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import jdatetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdminAction, GroupSettings
from app.services.offer_parser import normalize
from app.services.offer_store import get_or_create_settings

CONFIRM_TTL_SECONDS = 300


@dataclass(frozen=True)
class SettingSpec:
    kind: str  # "int" or "bool"
    label: str  # Persian description
    minimum: int = 0
    maximum: int = 0
    max_length: int = 0


EDITABLE: dict[str, SettingSpec] = {
    "max_offers_per_day": SettingSpec("int", "حداکثر آفر هر کاربر در روز", 1, 20),
    "offer_start_hour": SettingSpec("int", "ساعت شروع ارسال آفر (به وقت ایران)", 0, 24),
    "offer_end_hour": SettingSpec("int", "ساعت پایان ارسال آفر (برابر شروع = بدون محدودیت)", 0, 24),
    "duplicate_window_days": SettingSpec("int", "بازه تشخیص آفر تکراری به روز (۰ = خاموش)", 0, 60),
    "max_warnings": SettingSpec("int", "تعداد اخطار تا سکوت", 1, 10),
    "mute_hours": SettingSpec("int", "مدت سکوت به ساعت", 1, 720),
    "exempt_admins": SettingSpec("bool", "معافیت مدیران از قوانین"),
    "enforce_rules": SettingSpec("bool", "حذف واقعی پیام‌ها (خاموش = حالت مشاهده)"),
    "reports_enabled": SettingSpec("bool", "گزارش خودکار برای مدیران"),
    "report_hour": SettingSpec("int", "ساعت گزارش خودکار (به وقت ایران)", 0, 23),
    "listing_fee_toman": SettingSpec("int", "هزینه درج هر آگهی به تومان (۰ = رایگان)", 0, 2_000_000_000),
    "listing_payment_instructions": SettingSpec(
        "text", "راهنمای پرداخت؛ برای پاک کردن مقدار «-» بفرستید", max_length=1000
    ),
    "listing_channel_id": SettingSpec("int", "شناسه کانال انتشار (عدد منفی؛ برای پاک کردن ۰)", -9_999_999_999_999, 0),
}

_TRUE = {"on", "true", "yes", "1", "روشن", "بله", "فعال"}
_FALSE = {"off", "false", "no", "0", "خاموش", "نه", "خیر", "غیرفعال"}


def parse_value(name: str, raw: str):
    """Turn what the admin typed into a valid value, or raise ValueError with a Persian reason."""
    spec = EDITABLE[name]
    if spec.kind == "text":
        value = raw.strip()
        if value in {"-", "پاک", "خالی"}:
            return ""
        if not value:
            raise ValueError("متن راهنما خالی است؛ برای پاک کردن آن «-» بفرستید.")
        if len(value) > spec.max_length:
            raise ValueError(f"متن حداکثر {spec.max_length} نویسه باشد.")
        return value
    text = normalize(raw).strip().casefold()
    if spec.kind == "bool":
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValueError("مقدار باید on یا off باشد (روشن / خاموش).")
    try:
        number = int(text)
    except ValueError:
        raise ValueError("مقدار باید یک عدد صحیح باشد.") from None
    if name == "listing_channel_id" and number == 0:
        return None
    if not spec.minimum <= number <= spec.maximum:
        raise ValueError(f"مقدار باید بین {spec.minimum} و {spec.maximum} باشد.")
    return number


def show(value) -> str:
    if isinstance(value, bool):
        return "روشن" if value else "خاموش"
    if isinstance(value, str):
        return "تنظیم شده" if value else "تنظیم نشده"
    return str(value)


def needs_confirmation(name: str, value) -> bool:
    """Turning on real deletion is the one change that must be confirmed with a button."""
    return name == "enforce_rules" and value is True


def format_settings(settings: GroupSettings) -> str:
    lines = ["⚙️ تنظیمات گروه", "برای تغییر: /set نام مقدار     مثال: /set max_offers_per_day 2", ""]
    for name, spec in EDITABLE.items():
        value = show(getattr(settings, name))
        lines.append(f"{name} = {value}")
        lines.append(f"    {spec.label}")
    return "\n".join(lines)


def format_names() -> str:
    return "، ".join(EDITABLE)


@dataclass
class ChangeResult:
    name: str
    old: object
    new: object


async def apply_change(
    session: AsyncSession, chat_id: int, admin_id: int, admin_name: str | None, name: str, value
) -> ChangeResult:
    """Write one setting and one audit row in the same transaction."""
    if name not in EDITABLE:
        raise ValueError("unknown setting")
    settings = await get_or_create_settings(session, chat_id)
    old = getattr(settings, name)
    setattr(settings, name, value)
    session.add(
        AdminAction(
            chat_id=chat_id, admin_id=admin_id, admin_name=admin_name, action="set",
        detail=(f"{name}: updated" if isinstance(value, str) or isinstance(old, str)
                else f"{name}: {show(old)} -> {show(value)}"),
        )
    )
    await session.commit()
    return ChangeResult(name, old, value)


# ---- confirmation of dangerous changes -------------------------------------------------
@dataclass
class PendingChange:
    chat_id: int
    admin_id: int
    name: str
    value: object
    expires_at: float


_pending: dict[str, PendingChange] = {}


def create_pending(chat_id: int, admin_id: int, name: str, value, now: float | None = None) -> str:
    now = time.time() if now is None else now
    for token in [t for t, p in _pending.items() if p.expires_at < now]:
        del _pending[token]  # forget old requests
    token = secrets.token_hex(6)
    _pending[token] = PendingChange(chat_id, admin_id, name, value, now + CONFIRM_TTL_SECONDS)
    return token


def take_pending(token: str, admin_id: int, now: float | None = None) -> tuple[str, PendingChange | None]:
    """Returns (state, change). state: ok / missing / expired / not_yours. Only "ok" consumes it."""
    now = time.time() if now is None else now
    pending = _pending.get(token)
    if pending is None:
        return "missing", None
    if pending.expires_at < now:
        del _pending[token]
        return "expired", None
    if pending.admin_id != admin_id:
        return "not_yours", None
    del _pending[token]
    return "ok", pending


def drop_pending(token: str, admin_id: int) -> bool:
    pending = _pending.get(token)
    if pending is None or pending.admin_id != admin_id:
        return False
    del _pending[token]
    return True


# ---- history ------------------------------------------------------------------------------
def jalali_datetime(moment: datetime, tz_name: str = "Asia/Tehran") -> str:
    if moment.tzinfo is None:  # SQLite returns naive values; they are UTC
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(ZoneInfo(tz_name))
    return jdatetime.datetime.fromgregorian(datetime=local).strftime("%Y/%m/%d %H:%M")


async def format_history(session: AsyncSession, chat_id: int, limit: int = 10) -> str:
    rows = (
        await session.scalars(
            select(AdminAction).where(AdminAction.chat_id == chat_id)
            .order_by(AdminAction.id.desc()).limit(limit)
        )
    ).all()
    if not rows:
        return "هنوز هیچ تغییری ثبت نشده است."
    lines = [f"🕘 {len(rows)} تغییر آخر"]
    for row in rows:
        who = row.admin_name or str(row.admin_id)
        lines.append(f"{jalali_datetime(row.created_at)}  {who}\n    {row.detail}")
    return "\n".join(lines)
