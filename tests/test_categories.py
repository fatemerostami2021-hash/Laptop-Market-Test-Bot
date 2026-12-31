from app.services import categories as cat
from app.services import listings as ls

PHONE = {"category": "phone", "brand": "Apple", "model": "iPhone 15", "storage": "128GB", "color": "آبی",
         "battery": "۱۰۰٪", "registry": "رجیستر شده", "price": 60_000_000, "condition": "استوک", "contact": "09120000000"}


def test_each_category_has_its_own_questions_and_caption():
    assert cat.field_order(PHONE)[2:6] == ["storage", "color", "battery", "registry"]
    caption = ls.format_caption(PHONE)
    assert caption.startswith("📱 Apple iPhone 15") and "رجیستری" in caption and "رم" not in caption


def test_old_listings_are_laptops():
    assert cat.field_order({"brand": "HP"}) == ls.FIELD_ORDER


def test_accessories_may_be_cheap():
    assert ls.parse_price("450000", 50_000) == 450_000
