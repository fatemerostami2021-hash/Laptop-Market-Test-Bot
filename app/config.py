import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
PANEL_USERNAME = os.getenv("PANEL_USERNAME")
PANEL_PASSWORD_HASH = os.getenv("PANEL_PASSWORD_HASH")
PANEL_SESSION_SECRET = os.getenv("PANEL_SESSION_SECRET")
PANEL_ADMIN_TELEGRAM_ID = os.getenv("PANEL_ADMIN_TELEGRAM_ID")
PANEL_COOKIE_SECURE = os.getenv("PANEL_COOKIE_SECURE", "false").casefold() in {"1", "true", "yes", "on"}
PANEL_ALLOWED_HOSTS = [host.strip() for host in os.getenv(
    "PANEL_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver"
).split(",") if host.strip()]

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN در فایل .env تنظیم نشده است")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL در فایل .env تنظیم نشده است")
