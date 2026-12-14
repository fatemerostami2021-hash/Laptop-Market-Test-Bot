"""Profile validation and storage (step 9, service layer)."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import Offer, Profile, User
from app.services import profiles

NOW = dt.datetime(2026, 12, 13, 10, 0, tzinfo=dt.timezone.utc)


def db(body):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            return await body(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def tg(user_id=1, username="seller", name="Seller"):
    return NS(id=user_id, username=username, full_name=name)


# ---- validation ---------------------------------------------------------------------------
def test_names_are_cleaned_and_checked():
    assert profiles.validate_name("  فاطمه   رستمی ") == "فاطمه رستمی"
    for bad in ("", "ف", "x" * 61, "12345", "۰۹۱۲", "visit www.shop.com", "@myid", "t.me/shop"):
        with pytest.raises(ValueError):
            profiles.validate_name(bad)


def test_business_name_is_optional():
    assert profiles.validate_business("فروشگاه لپ‌تاپ نو") == "فروشگاه لپ‌تاپ نو"
    for skip in ("", "   ", "-", profiles.SKIP_TEXT):
        assert profiles.validate_business(skip) is None
    with pytest.raises(ValueError):
        profiles.validate_business("x" * 81)
    with pytest.raises(ValueError):
        profiles.validate_business("buy at http://x.ir")


def test_phone_numbers_become_one_international_format():
    for raw in ("989121234567", "+98 912 123 4567", "00989121234567", "+۹۸۹۱۲۱۲۳۴۵۶۷"):
        assert profiles.normalize_phone(raw) == "+989121234567"
    for bad in ("", "123", "abc", "1" * 16):
        with pytest.raises(ValueError):
            profiles.normalize_phone(bad)


# ---- storage -------------------------------------------------------------------------------
def test_saving_twice_updates_the_same_profile():
    async def body(factory):
        async with factory() as s:
            await profiles.save_profile(s, tg(), "Ali", "+98912", "Shop A", NOW)
        async with factory() as s:
            await profiles.save_profile(s, tg(), "Ali Reza", "+98913", None, NOW)
        async with factory() as s:
            count = await s.scalar(select(func.count()).select_from(Profile))
            profile = await profiles.get_profile(s, 1)
        return count, profile

    count, profile = db(body)
    assert count == 1
    assert (profile.full_name, profile.phone, profile.business_name) == ("Ali Reza", "+98913", None)


def test_unknown_user_has_no_profile():
    async def body(factory):
        async with factory() as s:
            return await profiles.get_profile(s, 999)

    assert db(body) is None


def test_deleting_removes_personal_data_but_keeps_the_user_and_offers():
    async def body(factory):
        async with factory() as s:
            await profiles.save_profile(s, tg(), "Ali", "+98912", None, NOW)
            user = await s.scalar(select(User))
            s.add(Offer(user_id=user.id, chat_id=1, message_id=1, text="x", fields={},
                        is_valid=True, offer_date=NOW.date()))
            await s.commit()
        async with factory() as s:
            removed = await profiles.delete_profile(s, 1)
            again = await profiles.delete_profile(s, 1)
            unknown = await profiles.delete_profile(s, 42)
        async with factory() as s:
            counts = [await s.scalar(select(func.count()).select_from(m)) for m in (Profile, User, Offer)]
        return removed, again, unknown, counts

    removed, again, unknown, counts = db(body)
    assert removed is True and again is False and unknown is False
    assert counts == [0, 1, 1]  # profile gone, user and offer history kept


def test_profile_text_shows_all_fields():
    text = profiles.format_profile(Profile(full_name="Ali", phone="+98912", business_name=None))
    assert "Ali" in text and "+98912" in text and "ثبت نشده" in text
