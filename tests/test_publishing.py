"""Publishing and closing a listing in the configured channel."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, Listing, ListingPhoto, User
from app.services import publishing
from app.services import admin_settings
from app.services.listings import APPROVED, PUBLISHED

CHAT, SELLER = -1001234567890, 123456
FIELDS = {
    "brand": "Lenovo", "model": "T14", "ram": "16GB", "storage": "512GB SSD",
    "price": 45_000_000, "condition": "استوک", "contact": "@seller",
}


class FakeBot:
    def __init__(self):
        self.sent = []
        self.edited = []
        self.fail_send = False

    async def send_photo(self, chat_id, photo, caption):
        if self.fail_send:
            raise RuntimeError("network failure")
        self.sent.append((chat_id, [photo], caption))
        return NS(message_id=501)

    async def send_media_group(self, chat_id, media):
        if self.fail_send:
            raise RuntimeError("network failure")
        self.sent.append((chat_id, media, None))
        return [NS(message_id=501), NS(message_id=502)]

    async def edit_message_caption(self, **kwargs):
        self.edited.append(kwargs)


def run(body, *, photo_count=1, channel_id=-10099887766):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add(GroupSettings(chat_id=CHAT, listing_channel_id=channel_id))
            seller = User(telegram_id=SELLER, username="seller", full_name="Seller")
            session.add(seller)
            await session.flush()
            listing = Listing(
                user_id=seller.id, chat_id=CHAT, status=APPROVED, fields=FIELDS,
                fingerprint="a" * 64, offer_date=dt.date(2026, 12, 8),
                photos=[ListingPhoto(position=i, file_id=f"photo-{i}") for i in range(photo_count)],
            )
            session.add(listing)
            await session.commit()
            listing_id, user_id = listing.id, seller.id
        try:
            return await body(factory, listing_id, user_id)
        finally:
            await engine.dispose()
    return asyncio.run(scenario())


def test_approved_listing_posts_photo_and_stores_channel_message_id():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        assert await publishing.publish_listing(bot, factory, listing_id) == ("published", None)
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            assert listing.status == PUBLISHED
            assert listing.channel_message_ids == [501]
            assert listing.published_at is not None
        assert bot.sent[0][0] == -10099887766
        assert "Lenovo T14" in bot.sent[0][2]
    run(body)


def test_album_is_sent_with_caption_only_on_first_photo():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        await publishing.publish_listing(bot, factory, listing_id)
        assert bot.sent[0][1][0].caption and bot.sent[0][1][1].caption is None
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            assert listing.channel_message_ids == [501, 502]
    run(body, photo_count=2)


def test_failed_send_returns_listing_to_approved_so_admin_can_retry():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        bot.fail_send = True
        state, detail = await publishing.publish_listing(bot, factory, listing_id)
        assert state == "failed" and "صف انتشار" in detail
        async with factory() as session:
            listing = await session.get(Listing, listing_id)
            assert listing.status == APPROVED
            assert listing.publication_error
    run(body)


def test_seller_can_mark_own_post_sold_and_bot_edits_channel_caption():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        await publishing.publish_listing(bot, factory, listing_id)
        assert await publishing.mark_sold(bot, factory, listing_id, user_id) == (
            True, "آگهی فروخته‌شده ثبت شد و پست کانال ویرایش شد."
        )
        assert bot.edited[0]["chat_id"] == -10099887766
        assert bot.edited[0]["message_id"] == 501
        assert "فروخته شد" in bot.edited[0]["caption"]
        async with factory() as session:
            assert (await session.get(Listing, listing_id)).status == "sold"
    run(body)


def test_other_seller_cannot_close_a_listing():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        await publishing.publish_listing(bot, factory, listing_id)
        ok, _ = await publishing.mark_sold(bot, factory, listing_id, user_id + 1)
        assert not ok and bot.edited == []
        async with factory() as session:
            assert (await session.get(Listing, listing_id)).status == PUBLISHED
    run(body)


def test_missing_channel_keeps_approved_listing_queued():
    async def body(factory, listing_id, user_id):
        bot = FakeBot()
        state, _ = await publishing.publish_listing(bot, factory, listing_id)
        assert state == "unconfigured" and not bot.sent
        async with factory() as session:
            assert (await session.get(Listing, listing_id)).status == APPROVED
    run(body, channel_id=None)


def test_channel_id_setting_accepts_telegram_id_and_zero_clears_it():
    assert admin_settings.parse_value("listing_channel_id", "-10099887766") == -10099887766
    assert admin_settings.parse_value("listing_channel_id", "0") is None
    try:
        admin_settings.parse_value("listing_channel_id", "12345")
    except ValueError:
        pass
    else:
        raise AssertionError("a positive id cannot be a Telegram channel id")
