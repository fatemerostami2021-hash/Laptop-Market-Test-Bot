"""Numbers for the panel's analytics page. Days are the group's calendar days (offer_date)."""
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import select

from app.db.models import Listing, Offer


async def build_stats(session, today: date, days: int) -> dict:
    start = today - timedelta(days=days - 1)
    listings = (await session.execute(
        select(Listing.offer_date, Listing.status, Listing.fields)
        .where(Listing.offer_date.between(start, today)))).all()
    offers = (await session.execute(
        select(Offer.offer_date, Offer.is_valid, Offer.reject_code)
        .where(Offer.offer_date.between(start, today)))).all()
    per_listing = Counter(row.offer_date for row in listings)
    per_offer = Counter(row.offer_date for row in offers)
    daily = [start + timedelta(days=i) for i in range(days)]
    return {
        "totals": {
            "listings": len(listings),
            "sold": sum(row.status == "sold" for row in listings),
            "sold_value": sum(int(row.fields.get("price", 0)) for row in listings if row.status == "sold"),
            "offers": len(offers),
            "rejected_offers": sum(not row.is_valid for row in offers),
        },
        "daily": [{"date": d.isoformat(), "listings": per_listing[d], "offers": per_offer[d]} for d in daily],
        "brands": Counter(row.fields.get("brand", "—") for row in listings).most_common(5),
        "categories": Counter(row.fields.get("category", "laptop") for row in listings).most_common(),
        "reasons": Counter(row.reject_code or "unknown" for row in offers if not row.is_valid).most_common(),
    }
