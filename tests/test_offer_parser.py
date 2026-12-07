from app.services.offer_parser import check_offer

VALID = """برند: Lenovo
مدل: ThinkPad T14 Gen 3
رم: 16GB
حافظه: 512GB SSD
قیمت: 45,000,000
وضعیت: استوک
تماس: 09121234567"""


def test_valid_offer():
    r = check_offer(VALID)
    assert r.is_offer and r.is_valid


def test_normal_chat_is_not_offer():
    assert not check_offer("سلام، کسی لپتاپ دارد؟").is_offer
    assert not check_offer("قیمت: چنده؟").is_offer  # only one label
    assert not check_offer(None).is_offer


def test_missing_fields():
    r = check_offer("برند: Lenovo\nمدل: T14\nقیمت: 45000000")
    assert r.is_offer and not r.is_valid
    assert set(r.missing) == {"ram", "storage", "condition", "contact"}


def test_empty_value_counts_as_missing():
    r = check_offer(VALID.replace("رم: 16GB", "رم:"))
    assert "ram" in r.missing


def test_persian_digits_and_arabic_letters():
    text = VALID.replace("09121234567", "۰۹۱۲۱۲۳۴۵۶۷").replace("استوک", "استوك")
    assert check_offer(text).is_valid


def test_invalid_condition_price_contact():
    text = VALID.replace("استوک", "خوب").replace("45,000,000", "توافقی").replace(
        "09121234567", "123"
    )
    r = check_offer(text)
    assert set(r.invalid) == {"condition", "price", "contact"}


def test_telegram_id_as_contact():
    assert check_offer(VALID.replace("09121234567", "@laptop_seller")).is_valid


def test_bullets_and_emoji_prefix():
    text = "\n".join("🔹 " + line for line in VALID.splitlines())
    assert check_offer(text).is_valid
