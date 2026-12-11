"""Safety net for the tests: they must never touch the real bot or the real database.

The environment variables are set BEFORE the app is imported. load_dotenv does not override
variables that already exist, so even a real .env file cannot redirect the tests.
"""
import os

os.environ.setdefault("BOT_TOKEN", "1234567890:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
