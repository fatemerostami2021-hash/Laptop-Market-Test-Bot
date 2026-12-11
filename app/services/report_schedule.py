"""Sending the daily and weekly reports on time, exactly once."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import GroupSettings, ReportLog
from app.services.reports import DAILY, WEEKLY, build_report, format_report

log = logging.getLogger(__name__)

FRIDAY = 4  # Python's weekday(); Friday ends the Iranian week

SendFn = Callable[[int, str], Awaitable[int]]  # (chat_id, text) -> how many admins got it


def due_kinds(local_now: datetime, report_hour: int) -> list[str]:
    """Which reports should have been sent by now today (before checking the log)."""
    if local_now.hour < report_hour:
        return []
    kinds = [DAILY]
    if local_now.weekday() == FRIDAY:
        kinds.append(WEEKLY)
    return kinds


async def run_due_reports(session_factory, send: SendFn, now_utc: datetime | None = None) -> int:
    """Send every report that is due and not sent yet. Returns how many were sent."""
    now_utc = now_utc or datetime.now(timezone.utc)
    sent = 0
    async with session_factory() as session:
        groups = (
            await session.scalars(select(GroupSettings).where(GroupSettings.reports_enabled))
        ).all()

    for settings in groups:
        tz = ZoneInfo(settings.timezone)
        local = now_utc.astimezone(tz)
        for kind in due_kinds(local, settings.report_hour):
            async with session_factory() as session:
                # write the log first: the unique key makes a second attempt (or a second
                # bot copy) fail, so an admin never receives the same report twice
                session.add(ReportLog(chat_id=settings.chat_id, kind=kind, period_end=local.date()))
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    continue  # already sent

                report = await build_report(session, settings.chat_id, kind, local.date(), tz)
                text = format_report(report)
            delivered = 0
            try:
                delivered = await send(settings.chat_id, text)
            except Exception:
                log.exception("could not send the %s report of chat %s", kind, settings.chat_id)
            async with session_factory() as session:
                entry = await session.scalar(
                    select(ReportLog).where(
                        ReportLog.chat_id == settings.chat_id,
                        ReportLog.kind == kind,
                        ReportLog.period_end == local.date(),
                    )
                )
                entry.delivered = delivered
                await session.commit()
            sent += 1
    return sent


async def send_report_to_admins(bot, chat_id: int, text: str) -> int:
    """DM the report to every human admin of the group who has started the bot."""
    try:
        title = (await bot.get_chat(chat_id)).title
        admins = await bot.get_chat_administrators(chat_id)
    except Exception:
        log.exception("could not read the group %s", chat_id)
        return 0
    if title:
        text = text.replace("\n", f"\n{title}\n", 1)  # the title goes under the first line
    delivered = 0
    for admin in admins:
        if admin.user.is_bot:
            continue
        try:
            await bot.send_message(admin.user.id, text)
            delivered += 1
        except Exception:
            # usually: the admin never pressed Start in the private chat with the bot
            log.info("report not delivered to admin %s", admin.user.id)
    return delivered


async def report_loop(bot, session_factory, interval_seconds: int = 60) -> None:
    async def send(chat_id: int, text: str) -> int:
        return await send_report_to_admins(bot, chat_id, text)

    while True:
        try:
            await run_due_reports(session_factory, send)
        except Exception:
            log.exception("report loop failed; it will try again")
        await asyncio.sleep(interval_seconds)
