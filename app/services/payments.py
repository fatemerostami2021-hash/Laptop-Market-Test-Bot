"""Manual payment receipts and private admin review for marketplace listings (step 11)."""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdminAction, GroupSettings, Listing, ListingPayment
from app.services.offer_parser import normalize

PENDING_PAYMENT = "pending_payment"
PENDING_REVIEW = "pending_review"
APPROVED = "approved"  # step 12 publishes approved listings
REJECTED = "rejected"


async def listing_for_user(session: AsyncSession, listing_id: int, user_id: int) -> Listing | None:
    return await session.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.user_id == user_id)
    )


async def queue_without_payment(session: AsyncSession, listing_id: int) -> bool:
    """A zero fee skips receipt collection but still requires content review."""
    listing = await session.scalar(
        select(Listing).where(Listing.id == listing_id)
        .options(selectinload(Listing.payments)).with_for_update()
    )
    if listing is None or listing.status != PENDING_PAYMENT:
        return False
    listing.status = PENDING_REVIEW
    listing.review_reminded_at = None
    await session.commit()
    return True


async def submit_receipt(
    session: AsyncSession, listing_id: int, user_id: int, file_id: str, note: str | None = None
) -> ListingPayment | None:
    note = (note or "").strip()
    if note:
        digits = re.sub(r"\D", "", normalize(note))
        if 13 <= len(digits) <= 19:
            raise ValueError("شماره کارت را نفرستید؛ فقط شناسه پیگیری را بنویسید.")
    listing = await session.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.user_id == user_id).with_for_update()
    )
    if listing is None or listing.status != PENDING_PAYMENT:
        return None
    payment = ListingPayment(
        listing_id=listing.id, receipt_file_id=file_id, note=note[:300] or None,
        status="pending",
    )
    listing.status = PENDING_REVIEW
    listing.reject_reason = None
    listing.review_reminded_at = None
    session.add(payment)
    await session.flush()
    await session.commit()
    return payment


async def pending_reviews(session: AsyncSession, limit: int = 20) -> list[Listing]:
    return list((await session.scalars(
        select(Listing)
        .where(Listing.status == PENDING_REVIEW)
        .options(selectinload(Listing.payments), selectinload(Listing.photos))
        .order_by(Listing.id)
        .limit(limit)
    )).all())


async def review_details(session: AsyncSession, listing_id: int) -> tuple[Listing, ListingPayment | None] | None:
    listing = await session.scalar(
        select(Listing)
        .where(Listing.id == listing_id)
        .options(selectinload(Listing.payments), selectinload(Listing.photos))
    )
    if listing is None or listing.status != PENDING_REVIEW:
        return None
    payment = next((p for p in reversed(listing.payments) if p.status == "pending"), None)
    return listing, payment


async def review_payment(
    session: AsyncSession,
    listing_id: int,
    admin_id: int,
    admin_name: str | None,
    *,
    approve: bool,
    reason: str | None = None,
) -> tuple[Listing, ListingPayment | None] | None:
    listing = await session.scalar(
        select(Listing)
        .where(Listing.id == listing_id)
        .options(selectinload(Listing.payments))
        .with_for_update()
    )
    if listing is None or listing.status != PENDING_REVIEW:
        return None
    payment = next((p for p in reversed(listing.payments) if p.status == "pending"), None)
    settings = await session.get(GroupSettings, listing.chat_id)
    if payment is None and (settings is None or settings.listing_fee_toman > 0):
        return None

    now = datetime.now(timezone.utc)
    listing.status = APPROVED if approve else REJECTED
    listing.reject_reason = None if approve else (reason or "رسید یا اطلاعات پرداخت نیاز به اصلاح دارد.")[:1000]
    if payment is not None:
        payment.status = "approved" if approve else "rejected"
        payment.reject_reason = None if approve else listing.reject_reason
        payment.reviewed_by = admin_id
        payment.reviewed_at = now
    session.add(AdminAction(
        chat_id=listing.chat_id,
        admin_id=admin_id,
        admin_name=admin_name,
        action="payment_approve" if approve else "payment_reject",
        detail=(f"listing #{listing.id}: approved for publication" if approve
                else f"listing #{listing.id}: rejected; reason: {listing.reject_reason}"),
    ))
    await session.commit()
    return listing, payment


async def resubmit_rejected(session: AsyncSession, listing_id: int, user_id: int) -> bool:
    listing = await session.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.user_id == user_id).with_for_update()
    )
    if listing is None or listing.status != REJECTED:
        return False
    listing.status = PENDING_PAYMENT
    listing.reject_reason = None
    listing.review_reminded_at = None
    await session.commit()
    return True


async def due_reminders(session: AsyncSession, now: datetime | None = None) -> list[int]:
    """Listings waiting for review for at least 24 hours with no reminder yet."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    rows = (await session.scalars(
        select(Listing).where(
            Listing.status == PENDING_REVIEW,
            Listing.created_at <= cutoff,
            Listing.review_reminded_at.is_(None),
        ).options(selectinload(Listing.payments)).order_by(Listing.id).limit(100)
    )).all()
    due = []
    for listing in rows:
        pending = next((p for p in reversed(listing.payments) if p.status == "pending"), None)
        submitted_at = pending.submitted_at if pending else None
        if submitted_at is not None and submitted_at.tzinfo is None:
            # SQLite drops timezone info; stored timestamps are UTC in tests and PostgreSQL.
            submitted_at = submitted_at.replace(tzinfo=timezone.utc)
        if pending is None or (pending.reminded_at is None and submitted_at <= cutoff):
            due.append(listing.id)
    return due


async def mark_reminded(session: AsyncSession, listing_id: int, now: datetime | None = None) -> bool:
    listing = await session.scalar(
        select(Listing).where(Listing.id == listing_id)
        .options(selectinload(Listing.payments)).with_for_update()
    )
    if listing is None or listing.status != PENDING_REVIEW:
        return False
    payment = next((p for p in reversed(listing.payments) if p.status == "pending"), None)
    if payment is not None and payment.reminded_at is not None:
        return False
    moment = now or datetime.now(timezone.utc)
    listing.review_reminded_at = moment
    if payment is not None:
        payment.reminded_at = moment
    await session.commit()
    return True


def payment_instructions(settings: GroupSettings) -> str:
    amount = f"{settings.listing_fee_toman:,} تومان"
    instructions = settings.listing_payment_instructions.strip()
    return (
        f"💳 هزینه ثبت آگهی: {amount}\n\n"
        f"{instructions or 'راهنمای پرداخت هنوز توسط مدیر تنظیم نشده است. لطفاً از مدیر پیگیری کنید.'}\n\n"
        "پس از پرداخت، دکمه «ارسال عکس رسید» را بزنید. رسید را فقط در همین گفت‌وگوی خصوصی بفرستید."
    )

