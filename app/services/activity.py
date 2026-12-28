"""Bot activity for the panel. Only the kind of step is kept, never what a person typed."""
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db.models import (ActivityEvent, Listing, ListingPayment, Offer, Profile, User,
                           WarningRecord)
from app.db.session import SessionLocal

log = logging.getLogger(__name__)


def describe(event) -> list[tuple[str, int, str]]:
    """(kind, telegram_id, name) for each thing worth showing in this update."""
    def row(kind, person):
        return (kind[:64], person.id, (person.username or person.first_name or "")[:64])

    if getattr(event, "new_chat_members", None):
        return [row("join", p) for p in event.new_chat_members]
    if getattr(event, "left_chat_member", None):
        return [row("leave", event.left_chat_member)]
    person = event.from_user
    if getattr(event, "data", None):
        return [row("button:" + event.data.split(":")[0], person)]
    if event.chat.type != "private":
        return []
    text = event.text or ""
    if text.startswith("/"):
        return [row(text.split()[0].split("@")[0], person)]
    if text and not text[0].isalnum() and len(text) <= 30:  # a menu button
        return [row(text, person)]
    return []


async def track(handler, event, data):
    try:
        rows = describe(event)
        if rows:
            async with SessionLocal() as session:
                session.add_all(ActivityEvent(kind=k, telegram_id=i, name=n) for k, i, n in rows)
                await session.commit()
    except Exception:  # the panel's log must never stop the bot
        log.warning("could not record activity", exc_info=True)
    return await handler(event, data)


async def overview(session) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=7)
    items = [(r.created_at, r.kind, r.name) for r in (await session.scalars(
        select(ActivityEvent).order_by(ActivityEvent.id.desc()).limit(60))).all()]
    for model, column, kind in ((Profile, Profile.created_at, "registered"), (Listing, Listing.created_at, "listing"),
                                (Offer, Offer.created_at, "offer"), (WarningRecord, WarningRecord.created_at, "warning"),
                                (ListingPayment, ListingPayment.submitted_at, "receipt")):
        times = (await session.scalars(select(column).order_by(column.desc()).limit(30))).all()
        items += [(t, kind, "") for t in times]
    items = sorted(((t if t.tzinfo else t.replace(tzinfo=timezone.utc), k, n) for t, k, n in items), reverse=True)
    recent = (await session.scalars(select(ActivityEvent.created_at).where(ActivityEvent.created_at >= since))).all()
    per_day = Counter(t.date().isoformat() for t in recent)
    days = [(since + timedelta(days=i)).date().isoformat() for i in range(1, 8)]

    async def count(model):
        return await session.scalar(select(func.count()).select_from(model)) or 0

    starters = await session.scalar(select(func.count(func.distinct(ActivityEvent.telegram_id)))
                                    .where(ActivityEvent.kind == "/start")) or 0
    return {"counts": {"users": await count(User), "starters": starters, "registered": await count(Profile),
                       "listings": await count(Listing), "offers": await count(Offer)},
            "daily": [{"date": d, "count": per_day[d]} for d in days],
            "events": [{"at": t.isoformat(), "kind": k, "name": n} for t, k, n in items[:60]]}
