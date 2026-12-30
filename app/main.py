import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from app.services import activity
from app.bot.handlers import seller
from app.services.notify import notify_loop
from aiogram.filters import Command
from aiogram.types import Message

from app.bot.commands import sync_commands
from app.bot.handlers import admin_commands, listing, menu, offers, payments, profile, reports
from app.config import BOT_TOKEN
from app.db.session import SessionLocal
from app.services.report_schedule import report_loop

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()


@dp.message(Command("ping"))
async def ping(message: Message):
    await message.reply("pong ✅")


# order matters: the first router with a matching handler wins, and the offers router
# matches every text message, so the command handlers must be registered before it
dp.message.outer_middleware(activity.track)
dp.callback_query.outer_middleware(activity.track)
dp.include_router(reports.router)
dp.include_router(admin_commands.router)
dp.include_router(menu.router)
dp.include_router(seller.router)
dp.include_router(profile.router)
dp.include_router(listing.router)
dp.include_router(payments.router)
dp.include_router(offers.router)


async def main():
    bot = Bot(token=BOT_TOKEN)
    try:
        await sync_commands(bot, SessionLocal)  # the "/" menu, for admins only
    except Exception:
        logging.exception("could not register the command menu; the bot still works")
    scheduler = asyncio.create_task(report_loop(bot, SessionLocal))
    payment_reminders = asyncio.create_task(payments.payment_reminder_loop(bot, SessionLocal))
    notices = asyncio.create_task(notify_loop(bot, SessionLocal))
    try:
        await dp.start_polling(bot)
    finally:
        for task in (scheduler, payment_reminders, notices):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


if __name__ == "__main__":
    asyncio.run(main())
