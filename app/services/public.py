"""What anyone with the link may see: real counts and steps, with nothing that identifies a person."""
import re
from datetime import date

from sqlalchemy import func, select

from app.db.models import Listing, ListingPhoto
from app.services.activity import overview
from app.services.categories import CATEGORIES, category_of, specs
from app.services.stats import build_stats


PUBLIC_PHOTOS = ("pending_payment", "pending_review", "approved", "published", "sold")


def mask(name: str) -> str:
    return f"{name[:2]}***" if name else ""


def clean(value) -> str:
    """Free text typed by a user: cut it short and drop phone numbers, handles and links."""
    text = re.sub(r"(https?://\S+|@\w+|(?:\d[\s-]?){7,})", "***", str(value or ""))
    return text[:30]


async def public_view(session, today: date, days: int) -> dict:
    result = await overview(session)
    for event in result["events"]:
        event["name"] = mask(event["name"])
    rows = (await session.scalars(select(Listing).order_by(Listing.id.desc()).limit(30))).all()
    photos = dict((await session.execute(
        select(ListingPhoto.listing_id, func.count()).group_by(ListingPhoto.listing_id))).all())
    result["listings"] = [
        {"id": r.id, "status": r.status, "created_at": r.created_at, "brand": clean(r.fields.get("brand")),
         "model": clean(r.fields.get("model")), "price": r.fields.get("price", 0),
         "category": category_of(r.fields), "specs": clean(specs(r.fields)),
         "condition": clean(r.fields.get("condition")),
         "details": {key: clean(r.fields.get(key)) for key in CATEGORIES[category_of(r.fields)][2]},
         # rejected and cancelled listings show no photos
         "photo_count": photos.get(r.id, 0) if r.status in PUBLIC_PHOTOS else 0} for r in rows]
    result["stats"] = await build_stats(session, today, days)
    result["stats"]["brands"] = [(clean(brand), n) for brand, n in result["stats"]["brands"]]
    return result
