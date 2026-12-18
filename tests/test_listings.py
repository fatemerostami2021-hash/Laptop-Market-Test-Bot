"""Listing validation, rules and storage (step 10, service layer)."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import GroupSettings, Listing, Offer
from app.services import listings as ls
from app.services.offer_flow import ACCEPTED, DUPLICATE, INVALID, LIMIT, OUTSIDE
from app.services.offer_parser import check_offer
from app.services.offer_store import get_or_create_user
from tests.helpers import CHAT, NOON, tehran

FIELDS = {
    "brand": "Asus", "model": "ZenBook 14", "ram": "16GB", "storage": "512GB SSD",
    "price": 41_000_000, "condition": "نو", "contact": "09131234567",
}


def db(body, **settings):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            s.add(GroupSettings(chat_id=CHAT, **settings))
            await s.commit()
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


async def seller(session, telegram_id=1):
    user = await get_or_create_user(session, NS(id=telegram_id, username=f"u{telegram_id}", full_name="Seller"))
    await session.commit()
    return user


async def check(factory, fields=FIELDS, when=NOON, exempt=False, telegram_id=1):
    async with factory() as s:
        user = await seller(s, telegram_id)
        group = await ls.target_group(s)
        return await ls.check_submission(s, group, user, fields, when, exempt)


async def add_listing(factory, status=ls.PENDING_PAYMENT, day=dt.date(2026, 12, 8), fields=FIELDS, telegram_id=1):
    async with factory() as s:
        user = await seller(s, telegram_id)
        decision = ls.Decision(ACCEPTED, day=day, fingerprint=_fingerprint(fields))
        listing = await ls.create_listing(s, user, CHAT, fields, ["p1"], decision)
        listing.status = status
        await s.commit()
        return listing.id


def _fingerprint(fields):
    from app.services.offer_parser import offer_fingerprint
    return offer_fingerprint(check_offer(ls.fields_to_text(fields)).fields)


# ---- answers ---------------------------------------------------------------------------------------
def test_prices_are_read_from_any_way_of_writing_them():
    for raw in ("45,000,000", "۴۵۰۰۰۰۰۰", "45000000 تومان", "۴۵٬۰۰۰٬۰۰۰"):
        assert ls.parse_price(raw) == 45_000_000
    for bad in ("", "abc", "1000", "99999999999"):
        with pytest.raises(ValueError):
            ls.parse_price(bad)


def test_typed_fields_are_checked():
    assert ls.validate_text_field("model", "  ThinkPad   T14 ") == "ThinkPad T14"
    assert ls.validate_text_field("ram", "24GB") == "24GB"
    for name, bad in [("model", "x"), ("model", "buy at www.x.ir"), ("brand", "@shop"),
                      ("ram", "big"), ("storage", "fast disk"), ("model", "m" * 61)]:
        with pytest.raises(ValueError):
            ls.validate_text_field(name, bad)


def test_contact_is_a_mobile_number_or_a_telegram_id():
    assert ls.validate_contact("۰۹۱۲ ۱۲۳-۴۵۶۷") == "09121234567"
    assert ls.validate_contact("@laptop_shop") == "@laptop_shop"
    for bad in ("123", "hello", ""):
        with pytest.raises(ValueError):
            ls.validate_contact(bad)


def test_the_profile_number_becomes_the_usual_iranian_form():
    assert ls.contact_from_profile("+989177892994") == "09177892994"
    assert ls.contact_from_profile("+4915112345678") == "+4915112345678"


def test_the_form_answers_make_a_valid_offer_text():
    result = check_offer(ls.fields_to_text(FIELDS))
    assert result.is_valid and "قیمت: 41,000,000" in ls.fields_to_text(FIELDS)


# ---- the rules ------------------------------------------------------------------------------------------
def test_a_good_listing_is_accepted_with_a_fingerprint():
    async def body(factory):
        return await check(factory)

    decision = db(body)
    assert decision.status == ACCEPTED and decision.fingerprint and decision.day == dt.date(2026, 12, 8)


def test_invalid_fields_are_refused_with_a_reason():
    async def body(factory):
        return await check(factory, {**FIELDS, "contact": "123"})

    decision = db(body)
    assert decision.status == INVALID
    assert decision.reason and ls.decision_message(decision).startswith("❌")


def test_outside_hours_is_refused():
    async def body(factory):
        return await check(factory, when=tehran(3, 0))

    decision = db(body)
    assert decision.status == OUTSIDE and "10:00" in ls.decision_message(decision)


def test_a_listing_and_a_group_offer_both_count_towards_the_daily_limit():
    async def by_listing(factory):
        await add_listing(factory)
        return await check(factory, {**FIELDS, "price": 39_000_000})

    assert db(by_listing).status == LIMIT

    async def by_group_offer(factory):
        async with factory() as s:
            user = await seller(s)
            s.add(Offer(user_id=user.id, chat_id=CHAT, message_id=1, text="x", fields={}, is_valid=True,
                        offer_date=dt.date(2026, 12, 8)))
            await s.commit()
        return await check(factory)

    assert db(by_group_offer).status == LIMIT


def test_cancelled_and_rejected_listings_do_not_use_the_day():
    async def body(factory):
        await add_listing(factory, status=ls.CANCELLED)
        await add_listing(factory, status=ls.REJECTED)
        return await check(factory)

    assert db(body).status == ACCEPTED


def test_the_same_listing_again_is_a_duplicate():
    async def body(factory):
        await add_listing(factory, day=dt.date(2026, 12, 6))
        return await check(factory)

    decision = db(body, max_offers_per_day=2)
    assert decision.status == DUPLICATE and "7 روز" in ls.decision_message(decision)


def test_another_seller_with_the_same_laptop_is_not_a_duplicate():
    async def body(factory):
        await add_listing(factory, day=dt.date(2026, 12, 6), telegram_id=1)
        return await check(factory, telegram_id=2)

    assert db(body).status == ACCEPTED


def test_admins_are_exempt_from_hours_limit_and_duplicates():
    async def body(factory):
        await add_listing(factory)
        return await check(factory, when=tehran(3, 0), exempt=True)

    assert db(body).status == ACCEPTED


def test_three_unpaid_listings_block_a_fourth():
    async def body(factory):
        for price in (1, 2, 3):
            await add_listing(factory, day=dt.date(2026, 12, 1), fields={**FIELDS, "price": 40_000_000 + price})
        async with factory() as s:
            user = await seller(s)
            return await ls.precheck(s, await ls.target_group(s), user, NOON, exempt=False)

    decision = db(body)
    assert decision.status == ls.OPEN_LIMIT and "3" in ls.decision_message(decision)


# ---- storage -----------------------------------------------------------------------------------------------
def test_photos_are_saved_in_order_and_capped_at_four():
    async def body(factory):
        async with factory() as s:
            user = await seller(s)
            decision = ls.Decision(ACCEPTED, day=dt.date(2026, 12, 8), fingerprint="f")
            listing = await ls.create_listing(s, user, CHAT, FIELDS, [f"p{i}" for i in range(6)], decision)
            listing_id = listing.id
        async with factory() as s:
            row = await s.scalar(select(Listing).where(Listing.id == listing_id))
            await s.refresh(row, ["photos"])
            return row.status, [p.file_id for p in row.photos]

    status, photos = db(body)
    assert status == ls.PENDING_PAYMENT and photos == ["p0", "p1", "p2", "p3"]


def test_my_listings_are_newest_first_and_cancel_is_limited():
    async def body(factory):
        first = await add_listing(factory, day=dt.date(2026, 12, 1), fields={**FIELDS, "price": 40_000_001})
        second = await add_listing(factory, status=ls.PUBLISHED, fields={**FIELDS, "price": 40_000_002})
        async with factory() as s:
            user = await seller(s)
            other = await seller(s, 2)
            rows = await ls.user_listings(s, user.id)
            results = [
                await ls.cancel_listing(s, other.id, first),    # not his listing
                await ls.cancel_listing(s, user.id, second),    # already published
                await ls.cancel_listing(s, user.id, first),     # his, unpaid: allowed
                await ls.cancel_listing(s, user.id, first),     # already cancelled
            ]
        return [r.id for r in rows], results

    ids, results = db(body)
    assert ids[0] > ids[1] and results == [False, False, True, False]
