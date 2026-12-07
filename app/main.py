import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from app.bot.handlers import offers
from app.config import BOT_TOKEN

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()


@dp.message(Command("ping"))
async def ping(message: Message):
    await message.reply("pong ✅")


dp.include_router(offers.router)


async def main():
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
