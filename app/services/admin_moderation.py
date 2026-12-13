"""Looking up a user's warnings and lifting a mute (step 8)."""
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdminAction, Restriction, User, WarningRecord
from app.services.admin_settings import jalali_datetime


async def find_user(session: AsyncSession, ref: str | None, reply_telegram_id: int | None) -> User | None:
    """The user an admin means: a replied-to message, @username, or a numeric Telegram id."""
    if reply_telegram_id is not None:
        return await session.scalar(select(User).where(User.telegram_id == reply_telegram_id))
    if not ref:
        return None
    ref = ref.strip()
    if ref.lstrip("-").isdigit():
        return await session.scalar(select(User).where(User.telegram_id == int(ref)))
    return await session.scalar(
        select(User).where(func.lower(User.username) == ref.lstrip("@").lower())
    )


def user_label(user: User) -> str:
    return f"@{user.username}" if user.username else (user.full_name or str(user.telegram_id))


@dataclass
class WarningSummary:
    label: str
    active: int
    total: int
    mutes: int
    last_reasons: list[str]


async def warning_summary(session: AsyncSession, chat_id: int, user: User) -> WarningSummary:
    mine = (WarningRecord.user_id == user.id, WarningRecord.chat_id == chat_id)
    total = await session.scalar(select(func.count()).select_from(WarningRecord).where(*mine))
    active = await session.scalar(
        select(func.count()).select_from(WarningRecord).where(*mine, WarningRecord.active.is_(True))
    )
    mutes = await session.scalar(
        select(func.count()).select_from(Restriction)
        .where(Restriction.user_id == user.id, Restriction.chat_id == chat_id)
    )
    rows = (
        await session.scalars(
            select(WarningRecord).where(*mine).order_by(WarningRecord.id.desc()).limit(5)
        )
    ).all()
    reasons = [f"{jalali_datetime(r.created_at)}  {r.reason}" for r in rows]
    return WarningSummary(user_label(user), active, total, mutes, reasons)


def format_summary(summary: WarningSummary, max_warnings: int) -> str:
    lines = [
        f"👤 {summary.label}",
        f"• اخطار فعال: {summary.active} از {max_warnings}",
        f"• کل اخطارها: {summary.total}",
        f"• تعداد سکوت‌ها: {summary.mutes}",
    ]
    if summary.last_reasons:
        lines += ["", "آخرین اخطارها"] + [f"    {r}" for r in summary.last_reasons]
    return "\n".join(lines)


async def record_unmute(
    session: AsyncSession, chat_id: int, admin_id: int, admin_name: str | None, user: User
) -> int:
    """After Telegram lifted the mute: the user starts again with no active warnings."""
    cleared = (
        await session.execute(
            update(WarningRecord)
            .where(WarningRecord.user_id == user.id, WarningRecord.chat_id == chat_id,
                   WarningRecord.active.is_(True))
            .values(active=False)
        )
    ).rowcount or 0
    session.add(
        AdminAction(
            chat_id=chat_id, admin_id=admin_id, admin_name=admin_name, action="unmute",
            detail=f"unmute {user_label(user)} (active warnings cleared: {cleared})",
        )
    )
    await session.commit()
    return cleared
