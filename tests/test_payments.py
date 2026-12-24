"""Manual payment attempt history and moderation of marketplace listings (step 11)."""
import asyncio
import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import AdminAction, GroupSettings, Listing, ListingPayment, ListingPhoto, User
from app.services import payments
from app.services import admin_settings

CHAT = -1001234567890
SELLER = 123456
ADMIN = 654321


def run(body):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add(GroupSettings(
                chat_id=CHAT, listing_fee_toman=250_000,
                listing_payment_instructions="راهنمای پرداخت آزمایشی",
            ))
            seller = User(telegram_id=SELLER, username="seller", full_name="Seller")
            session.add(seller)
            await session.flush()
            listing = Listing(
                user_id=seller.id, chat_id=CHAT, status=payments.PENDING_PAYMENT,
                fields={"brand": "Lenovo", "model": "T14", "ram": "16GB", "storage": "512GB SSD",
                        "price": 45_000_000, "condition": "استوک", "contact": "@seller"},
                fingerprint="a" * 64, offer_date=dt.date(2026, 12, 8),
                photos=[ListingPhoto(position=0, file_id="listing-photo")],
            )
            session.add(listing)
            await session.commit()
            listing_id, user_id = listing.id, seller.id
        try:
            await body(factory, listing_id, user_id)
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_receipt_submission_moves_listing_to_review_and_approval_is_audited():
    async def body(factory, listing_id, user_id):
        async with factory() as session:
            receipt = await payments.submit_receipt(session, listing_id, user_id, "receipt-file-id", "TX-123")
            assert receipt is not None
            assert receipt.note == "TX-123"
        async with factory() as session:
            listing, pending = await payments.review_details(session, listing_id)
            assert listing.status == payments.PENDING_REVIEW
            assert pending.receipt_file_id == "receipt-file-id"
        async with factory() as session:
            result = await payments.review_payment(
                session, listing_id, ADMIN, "Admin", approve=True
            )
            assert result is not None
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            receipt = await session.scalar(select(ListingPayment).where(ListingPayment.listing_id == listing_id))
            action = await session.scalar(select(AdminAction).where(AdminAction.action == "payment_approve"))
            assert listing.status == payments.APPROVED
            assert receipt.status == "approved" and receipt.reviewed_by == ADMIN
            assert action.detail == f"listing #{listing_id}: approved for publication"

    run(body)


def test_rejection_reason_is_saved_and_a_new_attempt_keeps_old_receipt_history():
    async def body(factory, listing_id, user_id):
        async with factory() as session:
            await payments.submit_receipt(session, listing_id, user_id, "first-receipt")
        async with factory() as session:
            result = await payments.review_payment(
                session, listing_id, ADMIN, "Admin", approve=False, reason="رسید خوانا نیست"
            )
            assert result is not None
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            assert listing.status == payments.REJECTED
            assert listing.reject_reason == "رسید خوانا نیست"
            assert await payments.resubmit_rejected(session, listing_id, user_id)
        async with factory() as session:
            second = await payments.submit_receipt(session, listing_id, user_id, "second-receipt")
            assert second is not None
        async with factory() as session:
            receipts = list((await session.scalars(
                select(ListingPayment).where(ListingPayment.listing_id == listing_id)
                .order_by(ListingPayment.id)
            )).all())
            listing = await session.get(Listing, listing_id)
            assert [r.receipt_file_id for r in receipts] == ["first-receipt", "second-receipt"]
            assert [r.status for r in receipts] == ["rejected", "pending"]
            assert listing.status == payments.PENDING_REVIEW

    run(body)


def test_only_owner_can_submit_or_resubmit_a_receipt():
    async def body(factory, listing_id, user_id):
        async with factory() as session:
            assert await payments.submit_receipt(session, listing_id, user_id + 1, "receipt") is None
            assert await payments.resubmit_rejected(session, listing_id, user_id + 1) is False
            try:
                await payments.submit_receipt(session, listing_id, user_id, "receipt", "1234 5678 9012 3456")
            except ValueError as error:
                assert "شماره کارت" in str(error)
            else:
                raise AssertionError("a card-like number must not be stored as a tracking note")

    run(body)


def test_zero_fee_listing_skips_receipt_but_can_be_reviewed():
    async def body(factory, listing_id, user_id):
        async with factory() as session:
            settings = await session.get(GroupSettings, CHAT)
            settings.listing_fee_toman = 0
            await session.commit()
        async with factory() as session:
            assert await payments.queue_without_payment(session, listing_id)
        async with factory() as session:
            result = await payments.review_payment(session, listing_id, ADMIN, "Admin", approve=True)
            assert result is not None
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            assert listing.status == payments.APPROVED
            assert await session.scalar(select(ListingPayment)) is None

    run(body)


def test_review_reminder_is_sent_once_after_24_hours():
    async def body(factory, listing_id, user_id):
        old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=25)
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            listing.status = payments.PENDING_REVIEW
            listing.created_at = old
            session.add(ListingPayment(
                listing_id=listing_id, receipt_file_id="old-receipt", status="pending", submitted_at=old,
            ))
            await session.commit()
        async with factory() as session:
            assert await payments.due_reminders(session) == [listing_id]
            assert await payments.mark_reminded(session, listing_id)
        async with factory() as session:
            assert await payments.due_reminders(session) == []

    run(body)


def test_payment_settings_accept_long_text_and_do_not_put_instructions_in_audit():
    async def body(factory, listing_id, user_id):
        instruction = "راهنمای کارت‌به‌کارت آزمایشی با چند واژه"
        assert admin_settings.parse_value("listing_payment_instructions", instruction) == instruction
        assert admin_settings.parse_value("listing_payment_instructions", "-") == ""
        assert admin_settings.parse_value("listing_fee_toman", "250000") == 250000
        async with factory() as session:
            await admin_settings.apply_change(
                session, CHAT, ADMIN, "Admin", "listing_payment_instructions", instruction
            )
        async with factory() as session:
            action = await session.scalar(select(AdminAction).where(AdminAction.action == "set"))
            assert action.detail == "listing_payment_instructions: updated"

    run(body)

