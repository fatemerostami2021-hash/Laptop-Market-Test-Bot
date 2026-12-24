"""Duplicate offer rule (step 5)."""
from app.services.offer_flow import ACCEPTED, DUPLICATE, LIMIT, OUTSIDE
from app.services.offer_parser import check_offer, offer_fingerprint
from tests.helpers import NOON, VALID, run_scenario, tehran, with_price


def fp(text: str) -> str:
    """Return the normalized offer fingerprint for a text sample."""
    return offer_fingerprint(check_offer(text).fields)


# ---- the fingerprint -----------------------------------------------------------
def test_same_offer_written_differently_has_the_same_fingerprint():
    other = """برند: LENOVO
مدل: t14
رم: 16 gb
حافظه: 512 gb ssd
قیمت: ۴۵٬۰۰۰٬۰۰۰
وضعیت: استاک
تماس: 09350000000"""
    assert fp(VALID) == fp(other)


def test_contact_is_not_part_of_the_fingerprint():
    assert fp(VALID) == fp(VALID.replace("09121234567", "@another_phone"))


def test_different_price_model_or_condition_changes_the_fingerprint():
    assert fp(VALID) != fp(with_price("46000000"))
    assert fp(VALID) != fp(VALID.replace("مدل: T14", "مدل: T15"))
    assert fp(VALID) != fp(VALID.replace("وضعیت: استوک", "وضعیت: نو"))


# ---- the rule inside the flow --------------------------------------------------
def test_same_offer_on_a_later_day_is_a_duplicate():
    statuses, stored = run_scenario([
        (VALID, tehran(12, day=1), 1, False),
        (VALID, tehran(12, day=2), 1, False),
    ])
    assert statuses == [ACCEPTED, DUPLICATE]
    assert "تکراری" in stored[1].reject_reason


def test_changed_offer_on_a_later_day_is_accepted():
    statuses, _ = run_scenario([
        (VALID, tehran(12, day=1), 1, False),
        (with_price("44000000"), tehran(12, day=2), 1, False),
    ])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_the_same_offer_from_another_user_is_not_a_duplicate():
    statuses, _ = run_scenario([(VALID, NOON, 1, False), (VALID, NOON, 2, False)])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_window_is_the_last_n_days_including_today():
    # default 7 days: day 1 is still inside the window on day 7, but not on day 8
    statuses, _ = run_scenario([
        (VALID, tehran(12, day=1), 1, False),
        (VALID, tehran(12, day=7), 1, False),
        (VALID, tehran(12, day=8), 1, False),
    ])
    assert statuses == [ACCEPTED, DUPLICATE, ACCEPTED]


def test_window_comes_from_settings_and_zero_turns_the_check_off():
    two_days = run_scenario(
        [(VALID, tehran(12, day=1), 1, False), (VALID, tehran(12, day=2), 1, False),
         (VALID, tehran(12, day=3), 1, False)],
        settings_changes={"duplicate_window_days": 2},
    )[0]
    assert two_days == [ACCEPTED, DUPLICATE, ACCEPTED]
    off = run_scenario(
        [(VALID, tehran(12, day=1), 1, False), (VALID, tehran(12, day=2), 1, False)],
        settings_changes={"duplicate_window_days": 0},
    )[0]
    assert off == [ACCEPTED, ACCEPTED]


def test_daily_limit_is_checked_before_duplicate():
    # same day, limit 1: the user hears "limit", not "duplicate"
    statuses, _ = run_scenario([(VALID, NOON, 1, False), (VALID, NOON, 1, False)])
    assert statuses == [ACCEPTED, LIMIT]


def test_same_day_duplicate_is_caught_when_the_limit_allows_two():
    statuses, _ = run_scenario(
        [(VALID, NOON, 1, False), (VALID, NOON, 1, False), (with_price("47000000"), NOON, 1, False)],
        settings_changes={"max_offers_per_day": 2},
    )
    assert statuses == [ACCEPTED, DUPLICATE, ACCEPTED]


def test_a_rejected_duplicate_does_not_use_up_the_day():
    statuses, _ = run_scenario([
        (VALID, tehran(12, day=1), 1, False),
        (VALID, tehran(12, day=2), 1, False),                # duplicate
        (with_price("48000000"), tehran(13, day=2), 1, False),  # new offer, quota is still free
    ])
    assert statuses == [ACCEPTED, DUPLICATE, ACCEPTED]


def test_only_accepted_offers_count_as_the_original():
    # the first one was rejected (outside hours), so the second is not a duplicate of it
    statuses, _ = run_scenario([
        (VALID, tehran(3, 0), 1, False),
        (VALID, NOON, 1, False),
    ])
    assert statuses == [OUTSIDE, ACCEPTED]


def test_admins_are_exempt_from_the_duplicate_rule():
    statuses, _ = run_scenario([
        (VALID, tehran(12, day=1), 1, True),
        (VALID, tehran(12, day=2), 1, True),
    ])
    assert statuses == [ACCEPTED, ACCEPTED]
