import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from app.config import BOT_TOKEN

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()


@dp.message(Command("ping"))
async def ping(message: Message):
    await message.reply("pong ✅")


@dp.message()
async def log_all(message: Message):
    user_id = message.from_user.id if message.from_user else None
    logging.info("chat=%s user=%s text=%s", message.chat.id, user_id, message.text)


async def main():
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
