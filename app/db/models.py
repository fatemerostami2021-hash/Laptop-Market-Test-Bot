from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    full_name: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    offers: Mapped[list["Offer"]] = relationship(back_populates="user")


class Offer(Base):
    __tablename__ = "offers"
    __table_args__ = (Index("ix_offers_user_date", "user_id", "offer_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    is_valid: Mapped[bool] = mapped_column(Boolean)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    # machine-readable reason for reports: invalid / outside_hours / limit / duplicate
    reject_code: Mapped[str | None] = mapped_column(String(32))
    # hash of (brand, model, ram, storage, price, condition): used to find duplicate offers
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    # the calendar day in the group's timezone (Asia/Tehran), used for "one offer per day"
    offer_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="offers")


class GroupSettings(Base):
    __tablename__ = "group_settings"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Tehran")
    offer_start_hour: Mapped[int] = mapped_column(Integer, default=10)
    offer_end_hour: Mapped[int] = mapped_column(Integer, default=22)
    max_offers_per_day: Mapped[int] = mapped_column(Integer, default=1)
    max_warnings: Mapped[int] = mapped_column(Integer, default=3)
    # admins are exempt from the offer rules (set to false to test the rules with an admin account)
    # an identical offer from the same user is rejected for this many days (0 = check turned off)
    duplicate_window_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    exempt_admins: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # false = observation mode: the bot only says what it WOULD do and deletes nothing
    enforce_rules: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # scheduled reports: sent privately to the group's admins after this hour (Iran time)
    reports_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    report_hour: Mapped[int] = mapped_column(Integer, default=23, server_default="23")
    # how long a user is muted after reaching max_warnings
    mute_hours: Mapped[int] = mapped_column(Integer, default=24, server_default="24")
    # Manual per-listing payment. Keep seller-submitted receipts separate from settings.
    listing_fee_toman: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    listing_payment_instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    # New destination channel; configured by an admin with /set listing_channel_id.
    listing_channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class WarningRecord(Base):
    """One warning given to a user for a rejected offer."""

    __tablename__ = "warnings"
    __table_args__ = (Index("ix_warnings_user_chat_active", "user_id", "chat_id", "active"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id"))
    reason: Mapped[str] = mapped_column(Text)
    # active warnings are the ones that count towards the limit; they are switched off
    # (not deleted) when the user gets muted, so the history stays for reports
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Restriction(Base):
    """A temporary mute that was given to a user."""

    __tablename__ = "restrictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ReportLog(Base):
    """Which scheduled report was already sent, so a restart never sends it twice."""

    __tablename__ = "report_log"
    __table_args__ = (UniqueConstraint("chat_id", "kind", "period_end", name="uq_report_once"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(16))  # daily / weekly
    period_end: Mapped[date] = mapped_column(Date)  # the last day covered (group's timezone)
    delivered: Mapped[int] = mapped_column(Integer, default=0)  # how many admins received it
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AdminAction(Base):
    """Audit trail: every change an admin makes through the bot commands."""

    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    admin_id: Mapped[int] = mapped_column(BigInteger)  # the admin's Telegram id
    admin_name: Mapped[str | None] = mapped_column(String(256))
    action: Mapped[str] = mapped_column(String(32))  # set / unmute
    detail: Mapped[str] = mapped_column(Text)  # e.g. "max_offers_per_day: 1 -> 2"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Profile(Base):
    """What a seller told the bot about themselves (private chat). Visible to admins only."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))  # international format, taken from Telegram
    business_name: Mapped[str | None] = mapped_column(String(120))
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship()


class Listing(Base):
    """An advertisement submitted by a seller in the private chat (step 10)."""

    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)  # the group whose rules apply
    # pending_payment -> pending_review -> approved -> publishing -> published; other terminal states
    status: Mapped[str] = mapped_column(String(20), index=True)
    fields: Mapped[dict] = mapped_column(JSON)  # brand, model, ram, storage, price, condition, contact
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    offer_date: Mapped[date] = mapped_column(Date)  # the day in the group's timezone
    reject_reason: Mapped[str | None] = mapped_column(Text)
    review_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    channel_message_ids: Mapped[list[int] | None] = mapped_column(JSON)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publication_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    photos: Mapped[list["ListingPhoto"]] = relationship(
        back_populates="listing", order_by="ListingPhoto.position", cascade="all, delete-orphan"
    )
    payments: Mapped[list["ListingPayment"]] = relationship(
        back_populates="listing", order_by="ListingPayment.id", cascade="all, delete-orphan"
    )


class ListingPhoto(Base):
    """Only Telegram's file_id is stored, never the picture itself."""

    __tablename__ = "listing_photos"
    __table_args__ = (UniqueConstraint("listing_id", "position", name="uq_listing_photo_position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"))
    position: Mapped[int] = mapped_column(Integer)
    file_id: Mapped[str] = mapped_column(String(256))

    listing: Mapped["Listing"] = relationship(back_populates="photos")


class ListingPayment(Base):
    """One submitted receipt per attempt; previous rejected receipts remain auditable."""

    __tablename__ = "listing_payments"
    __table_args__ = (Index("ix_listing_payments_listing_status", "listing_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"))
    receipt_file_id: Mapped[str] = mapped_column(String(256))
    note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    reject_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    listing: Mapped["Listing"] = relationship(back_populates="payments")


class ActivityEvent(Base):
    """One step somebody took with the bot, shown live in the panel."""

    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True)
