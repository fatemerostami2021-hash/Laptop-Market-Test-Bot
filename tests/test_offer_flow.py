"""Daily limit rule (step 3)."""
from app.services.offer_flow import ACCEPTED, INVALID, LIMIT
from tests.helpers import INCOMPLETE, NOON, VALID, run_scenario, tehran, with_price

# the window is opened for the whole day so only the daily limit is being tested
ALL_DAY = {"offer_start_hour": 0, "offer_end_hour": 24}


def test_second_valid_offer_same_day_hits_the_limit():
    statuses, stored = run_scenario([(VALID, NOON, 1, False), (VALID, NOON, 1, False)])
    assert statuses == [ACCEPTED, LIMIT]
    assert [o.is_valid for o in stored] == [True, False]


def test_invalid_offer_does_not_use_up_the_day():
    statuses, _ = run_scenario([(INCOMPLETE, NOON, 1, False), (VALID, NOON, 1, False)])
    assert statuses == [INVALID, ACCEPTED]


def test_limit_resets_at_midnight_tehran_time_not_utc():
    # 23:59 and 00:00 Tehran time: different days, even though it is the same UTC day
    statuses, _ = run_scenario(
        [(VALID, tehran(23, 59), 1, False), (with_price("46000000"), tehran(0, 0, day=9), 1, False)],
        settings_changes=ALL_DAY,
    )
    assert statuses == [ACCEPTED, ACCEPTED]


def test_each_user_has_their_own_limit():
    statuses, _ = run_scenario([(VALID, NOON, 1, False), (VALID, NOON, 2, False)])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_admins_are_exempt_by_default():
    statuses, _ = run_scenario([(VALID, NOON, 1, True), (VALID, NOON, 1, True)])
    assert statuses == [ACCEPTED, ACCEPTED]


def test_admin_exemption_can_be_turned_off_in_settings():
    statuses, _ = run_scenario(
        [(VALID, NOON, 1, True), (VALID, NOON, 1, True)],
        settings_changes={"exempt_admins": False},
    )
    assert statuses == [ACCEPTED, LIMIT]


def test_limit_value_comes_from_settings():
    statuses, _ = run_scenario(
        [(with_price(p), NOON, 1, False) for p in ("41000000", "42000000", "43000000")],
        settings_changes={"max_offers_per_day": 2},
    )
    assert statuses == [ACCEPTED, ACCEPTED, LIMIT]
