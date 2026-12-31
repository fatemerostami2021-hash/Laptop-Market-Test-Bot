"""A seller's own page: a signed link from the bot opens it, and it shows only their data."""
import os

from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import select

from app.services.categories import specs
from app.db.models import Listing, ListingPhoto, Profile, User

MAX_AGE = 7 * 24 * 3600


def _signer() -> URLSafeTimedSerializer:
    secret = os.getenv("PANEL_SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("PANEL_SESSION_SECRET is missing")
    return URLSafeTimedSerializer(secret, salt="seller-page")


def make_link(telegram_id: int) -> str:
    base = os.getenv("PUBLIC_URL", "https://laptop-market-panel.vercel.app").rstrip("/")
    # after the # so the token never reaches server logs
    return f"{base}/#seller={_signer().dumps(telegram_id)}"


def read_token(token: str) -> int | None:
    try:
        return int(_signer().loads(token, max_age=MAX_AGE))
    except (BadData, ValueError, TypeError):
        return None


async def seller_view(session, telegram_id: int) -> dict | None:
    row = (await session.execute(
        select(User, Profile).join(Profile, Profile.user_id == User.id)
        .where(User.telegram_id == telegram_id))).first()
    if row is None:  # never registered, or deleted their profile
        return None
    user, profile = row
    listings = (await session.scalars(
        select(Listing).where(Listing.user_id == user.id).order_by(Listing.id.desc()).limit(50))).all()
    with_photo = set((await session.scalars(select(ListingPhoto.listing_id).where(
        ListingPhoto.listing_id.in_([item.id for item in listings])))).all())
    return {
        "name": profile.full_name, "shop": profile.business_name,
        "listings": [{"id": item.id, "status": item.status, "created_at": item.created_at,
                      "has_photo": item.id in with_photo, "specs": specs(item.fields), **{
                          key: item.fields.get(key, "") for key in ("brand", "model", "price", "ram", "storage")}}
                     for item in listings],
    }
