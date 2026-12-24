"""Publishing reviewed listings to the configured Telegram channel (step 12)."""
import logging
from datetime import datetime, timezone

from aiogram.types import InputMediaPhoto
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import GroupSettings, Listing
from app.services.listings import APPROVED, PUBLISHED, format_caption

log = logging.getLogger(__name__)
PUBLISHING = "publishing"


async def publish_listing(bot, session_factory, listing_id: int) -> tuple[str, str | None]:
    """Publish an approved listing once. Returns (state, optional explanation).

    The durable `publishing` state prevents a second worker from posting concurrently. If the
    process dies during Telegram's request, an admin must inspect the channel before retrying;
    the Bot API has no idempotency key and retrying an ambiguous request could duplicate a post.
    """
    async with session_factory() as session:
        listing = await session.scalar(
            select(Listing).where(Listing.id == listing_id)
            .options(selectinload(Listing.photos)).with_for_update()
        )
        if listing is None:
            return "missing", "آگهی پیدا نشد."
        if listing.status == PUBLISHED:
            return "published", None
        if listing.status == PUBLISHING:
            return "uncertain", "وضعیت انتشار نامشخص است؛ کانال را بررسی کنید تا پست تکراری نشود."
        if listing.status != APPROVED:
            return "not_ready", "این آگهی هنوز تأیید نشده است."
        settings = await session.get(GroupSettings, listing.chat_id)
        channel_id = settings.listing_channel_id if settings else None
        if channel_id is None:
            return "unconfigured", "شناسه کانال تنظیم نشده است؛ مدیر باید /set listing_channel_id را تنظیم کند."
        photos = [photo.file_id for photo in listing.photos]
        if not photos:
            return "invalid", "برای این آگهی عکسی ثبت نشده است؛ انتشار انجام نشد."
        listing.status = PUBLISHING
        listing.publication_error = None
        await session.commit()
        caption = format_caption(listing.fields) + f"\n\nآگهی #{listing.id}"

    try:
        if len(photos) == 1:
            sent = [await bot.send_photo(channel_id, photos[0], caption=caption)]
        else:
            sent = await bot.send_media_group(
                channel_id,
                [InputMediaPhoto(media=file_id, caption=caption if i == 0 else None)
                 for i, file_id in enumerate(photos)],
            )
    except Exception as error:  # no private content or Telegram response is copied to logs
        log.error("listing %s publishing failed (%s)", listing_id, type(error).__name__)
        async with session_factory() as session:
            listing = await session.get(Listing, listing_id)
            if listing and listing.status == PUBLISHING:
                listing.status = APPROVED
                listing.publication_error = f"خطای انتشار ({type(error).__name__})"
                await session.commit()
        return "failed", "ارسال به کانال انجام نشد؛ آگهی در صف انتشار ماند."

    async with session_factory() as session:
        listing = await session.get(Listing, listing_id)
        if listing is None or listing.status != PUBLISHING:
            return "uncertain", "پیام ارسال شد اما وضعیت دیتابیس تغییر کرده؛ کانال را بررسی کنید."
        listing.channel_message_ids = [message.message_id for message in sent]
        listing.status = PUBLISHED
        listing.published_at = datetime.now(timezone.utc)
        listing.publication_error = None
        await session.commit()
    return "published", None


async def mark_sold(bot, session_factory, listing_id: int, user_id: int) -> tuple[bool, str]:
    """Edit the channel post first, then persist sold status; only the owner may close it."""
    async with session_factory() as session:
        listing = await session.scalar(
            select(Listing).where(Listing.id == listing_id, Listing.user_id == user_id)
            .with_for_update()
        )
        if listing is None or listing.status != PUBLISHED or not listing.channel_message_ids:
            return False, "این آگهی منتشرشده و قابل بستن نیست."
        settings = await session.get(GroupSettings, listing.chat_id)
        channel_id = settings.listing_channel_id if settings else None
        if channel_id is None:
            return False, "کانال انتشار تنظیم نشده است؛ آگهی تغییر نکرد."
        message_id = listing.channel_message_ids[0]
        caption = format_caption(listing.fields) + f"\n\n💰 آگهی #{listing.id} — فروخته شد"
        try:
            await bot.edit_message_caption(
                chat_id=channel_id, message_id=message_id, caption=caption
            )
        except Exception as error:
            log.error("listing %s sold edit failed (%s)", listing_id, type(error).__name__)
            return False, "ویرایش پست کانال ناموفق بود؛ وضعیت آگهی تغییر نکرد."
        listing.status = "sold"
        await session.commit()
    return True, "آگهی فروخته‌شده ثبت شد و پست کانال ویرایش شد."
