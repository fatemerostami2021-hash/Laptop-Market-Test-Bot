"""Configure panel credentials locally without exposing secrets in chat or shell history."""
import asyncio
import secrets
from getpass import getpass
from pathlib import Path

from dotenv import set_key
from sqlalchemy import select

from app.admin_web.passwords import make_password_hash
from app.db.models import Listing, User
from app.db.session import SessionLocal


async def find_listing_owner(listing_id: int):
    async with SessionLocal() as session:
        return await session.scalar(
            select(User).join(Listing, Listing.user_id == User.id)
            .where(Listing.id == listing_id)
        )


async def configure() -> int:
    print("Configure the admin panel in .env (secret values will not be displayed)\n")
    panel_username = input("Panel username: ").strip()
    if not panel_username or len(panel_username) > 100:
        print("Username must be between 1 and 100 characters.")
        return 1

    first = getpass("Panel password (input is hidden): ")
    second = getpass("Repeat panel password (input is hidden): ")
    if len(first) < 12 or first != second:
        print("Passwords must match and be at least 12 characters long.")
        return 1

    raw_id = input("Your listing ID to identify your Telegram account [3]: ").strip() or "3"
    try:
        listing_id = int(raw_id)
    except ValueError:
        print("Listing ID must be a number.")
        return 1

    owner = await find_listing_owner(listing_id)
    if owner is None:
        print("Listing not found. The admin Telegram ID was not configured.")
        return 1
    identity = f"{owner.full_name or 'No name'}"
    if owner.username:
        identity += f" (@{owner.username})"
    print(f"\nTelegram account found: {identity} — ID {owner.telegram_id}")
    if input("Is this your Telegram account? [y/N]: ").strip().casefold() not in {"y", "yes"}:
        print("Setup cancelled. Nothing was saved to .env.")
        return 1

    project_root = Path(__file__).resolve().parents[2]
    env_path = project_root / ".env"
    values = {
        "PANEL_USERNAME": panel_username,
        "PANEL_PASSWORD_HASH": make_password_hash(first),
        "PANEL_SESSION_SECRET": secrets.token_urlsafe(48),
        "PANEL_ADMIN_TELEGRAM_ID": str(owner.telegram_id),
        "PANEL_COOKIE_SECURE": "false",
        "PANEL_ALLOWED_HOSTS": "localhost,127.0.0.1",
    }
    for key, value in values.items():
        set_key(str(env_path), key, value, quote_mode="always")
    print("\nPanel settings were saved to .env. Secret values were not displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(configure()))
