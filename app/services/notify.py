"""Tells the admin on Telegram, within seconds, what people are doing with the bot.

NOTIFY in .env: all (default), important (no /start messages) or off.
NOTIFY_BOT_TOKEN: send the notices through a second bot instead of this one.
"""
import asyncio
import logging
import os

from aiogram import Bot
from sqlalchemy import func, select

from app.db.models import ActivityEvent, Listing, Profile
from app.services.categories import CATEGORIES, category_of

log = logging.getLogger(__name__)
MODELS = (ActivityEvent, Profile, Listing)


def message_for(row, level: str) -> str | None:
    if isinstance(row, Profile):
        return f"📝 ثبت‌نام جدید: {row.full_name}"
    if isinstance(row, Listing):
        fields = row.fields
        return f"{CATEGORIES[category_of(fields)][1]} آگهی جدید #{row.id}: {fields.get('brand', '')} {fields.get('model', '')}"
    who = f"@{row.name}" if row.name else str(row.telegram_id)
    if row.kind == "/start" and level == "all":
        return f"🚀 استارت ربات: {who}"
    if row.kind == "join":
        return f"👥 عضو جدید گروه: {who}"
    return None


async def latest_ids(session) -> dict:
    return {m: await session.scalar(select(func.max(m.id))) or 0 for m in MODELS}


async def collect(session, seen: dict, level: str) -> list[str]:
    texts = []
    for model in MODELS:
        rows = (await session.scalars(
            select(model).where(model.id > seen[model]).order_by(model.id).limit(20))).all()
        for row in rows:
            seen[model] = row.id
            if text := message_for(row, level):
                texts.append(text)
    return texts


async def notify_loop(bot, session_factory):
    level = os.getenv("NOTIFY", "all")
    admin = os.getenv("PANEL_ADMIN_TELEGRAM_ID", "")
    if level == "off" or not admin.isdigit():
        return
    token = os.getenv("NOTIFY_BOT_TOKEN", "")
    if token:
        try:
            bot = Bot(token)  # only sends, so whatever else uses that bot keeps working
        except Exception:
            log.warning("NOTIFY_BOT_TOKEN is not a valid token; using the main bot")
    seen = None
    while True:
        try:
            async with session_factory() as session:
                if seen is None:  # only report what happens from now on
                    seen = await latest_ids(session)
                texts = await collect(session, seen, level)
            if texts:  # one message per round, so a busy minute does not flood the phone
                await bot.send_message(int(admin), "\n".join(texts)[:4000])
        except Exception:
            log.warning("could not send the activity notice", exc_info=True)
        await asyncio.sleep(5)
