"""Daily and weekly reports: numbers about offers, warnings and mutes of one group."""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import jdatetime
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Offer, Restriction, User, WarningRecord
from app.services.offer_flow import DUPLICATE, INVALID, LIMIT, OUTSIDE

DAILY = "daily"
WEEKLY = "weekly"

WEEKDAYS_FA = {  # Python's weekday(): Monday = 0
    0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنجشنبه",
    4: "جمعه", 5: "شنبه", 6: "یکشنبه",
}
REJECT_LABELS = {
    INVALID: "قالب نادرست",
    OUTSIDE: "خارج از ساعت مجاز",
    LIMIT: "سقف آفر روزانه",
    DUPLICATE: "آفر تکراری",
}


@dataclass
class ReportData:
    kind: str
    start_day: date
    end_day: date
    accepted: int = 0
    rejected: dict[str, int] = field(default_factory=dict)  # reject code -> count
    active_users: int = 0
    warnings: int = 0
    mutes: int = 0
    top_violators: list[tuple[str, int]] = field(default_factory=list)

    @property
    def rejected_total(self) -> int:
        return sum(self.rejected.values())


def period_days(kind: str, today: date) -> tuple[date, date]:
    """Daily = today. Weekly = the last 7 days including today (Saturday to Friday on a Friday)."""
    if kind == WEEKLY:
        return today - timedelta(days=6), today
    return today, today


def _utc_range(start_day: date, end_day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[start of start_day, start of the day after end_day) in the group's timezone, as UTC."""
    start = datetime.combine(start_day, time.min, tzinfo=tz)
    end = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


async def build_report(
    session: AsyncSession, chat_id: int, kind: str, today: date, tz: ZoneInfo
) -> ReportData:
    start_day, end_day = period_days(kind, today)
    start_utc, end_utc = _utc_range(start_day, end_day, tz)
    data = ReportData(kind, start_day, end_day)

    in_period = (
        Offer.chat_id == chat_id,
        Offer.offer_date >= start_day,
        Offer.offer_date <= end_day,
    )
    rows = await session.execute(
        select(Offer.is_valid, Offer.reject_code, func.count()).where(*in_period)
        .group_by(Offer.is_valid, Offer.reject_code)
    )
    for is_valid, code, n in rows:
        if is_valid:
            data.accepted += n
        else:
            key = code or "unknown"  # offers saved before reasons had a code
            data.rejected[key] = data.rejected.get(key, 0) + n

    data.active_users = await session.scalar(
        select(func.count(func.distinct(Offer.user_id))).where(*in_period)
    )
    data.warnings = await session.scalar(
        select(func.count()).select_from(WarningRecord).where(
            WarningRecord.chat_id == chat_id,
            WarningRecord.created_at >= start_utc,
            WarningRecord.created_at < end_utc,
        )
    )
    data.mutes = await session.scalar(
        select(func.count()).select_from(Restriction).where(
            Restriction.chat_id == chat_id,
            Restriction.created_at >= start_utc,
            Restriction.created_at < end_utc,
        )
    )

    top = await session.execute(
        select(User, func.count().label("n"))
        .join(Offer, Offer.user_id == User.id)
        .where(*in_period, Offer.is_valid.is_(False))
        .group_by(User.id)
        .order_by(func.count().desc(), User.id)
        .limit(3)
    )
    for user, n in top:
        name = f"@{user.username}" if user.username else (user.full_name or str(user.telegram_id))
        data.top_violators.append((name, n))
    return data


def jalali(day: date) -> str:
    return jdatetime.date.fromgregorian(date=day).strftime("%Y/%m/%d")


def format_report(data: ReportData, title: str | None = None) -> str:
    kind_fa = "هفتگی" if data.kind == WEEKLY else "روزانه"
    if data.start_day == data.end_day:
        when = f"{WEEKDAYS_FA[data.end_day.weekday()]} {jalali(data.end_day)}"
    else:
        when = f"{jalali(data.start_day)} تا {jalali(data.end_day)}"

    lines = [f"📊 گزارش {kind_fa}"]
    if title:
        lines.append(title)
    lines += [f"{when} (به وقت ایران)", "", "آفرها",
              f"• پذیرفته‌شده: {data.accepted}",
              f"• ردشده: {data.rejected_total}"]
    for code, n in sorted(data.rejected.items(), key=lambda kv: -kv[1]):
        lines.append(f"    ◦ {REJECT_LABELS.get(code, 'نامشخص')}: {n}")
    lines += [f"• کاربران فعال: {data.active_users}", "", "مدیریت",
              f"• اخطار صادرشده: {data.warnings}",
              f"• سکوت موقت: {data.mutes}"]
    if data.top_violators:
        lines += ["", "بیشترین آفر ردشده"]
        lines += [f"{i}. {name} ({n})" for i, (name, n) in enumerate(data.top_violators, 1)]
    return "\n".join(lines)
