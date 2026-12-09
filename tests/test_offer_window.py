"""Allowed hours rule (step 4)."""
from app.services.offer_flow import ACCEPTED, INVALID, LIMIT, OUTSIDE, is_within_window
from tests.helpers import INCOMPLETE, NOON, VALID, run_scenario, tehran


# ---- the pure function -------------------------------------------------------
def test_normal_window_includes_start_and_excludes_end():
    assert not is_within_window(9, 10, 22)
    assert is_within_window(10, 10, 22)
    assert is_within_window(21, 10, 22)
    assert not is_within_window(22, 10, 22)


def test_window_across_midnight():
    assert is_within_window(23, 22, 6)
    assert is_within_window(2, 22, 6)
    assert not is_within_window(12, 22, 6)


def test_equal_hours_means_always_open():
    assert all(is_within_window(h, 0, 0) for h in range(24))


def test_end_hour_24_is_open_until_midnight():
    assert is_within_window(23, 0, 24)


# ---- the rule inside the flow ------------------------------------------------
def test_boundaries_in_tehran_time():
    statuses, _ = run_scenario([
        (VALID, tehran(9, 59), 1, False),
        (VALID, tehran(10, 0), 2, False),
        (VALID, tehran(21, 59), 3, False),
        (VALID, tehran(22, 0), 4, False),
    ])
    assert statuses == [OUTSIDE, ACCEPTED, ACCEPTED, OUTSIDE]


def test_utc_clock_is_not_used():
    # 07:00 UTC is 10:30 in Tehran (inside); 19:00 UTC is 22:30 in Tehran (outside)
    import datetime as dt
    inside = dt.datetime(2026, 12, 8, 7, 0, tzinfo=dt.timezone.utc)
    outside = dt.datetime(2026, 12, 8, 19, 0, tzinfo=dt.timezone.utc)
    statuses, _ = run_scenario([(VALID, inside, 1, False), (VALID, outside, 2, False)])
    assert statuses == [ACCEPTED, OUTSIDE]


def test_offer_outside_hours_does_not_use_up_the_day():
    statuses, stored = run_scenario([
        (VALID, tehran(9, 0), 1, False),
        (VALID, NOON, 1, False),
    ])
    assert statuses == [OUTSIDE, ACCEPTED]
    assert stored[0].is_valid is False and "خارج از ساعت" in stored[0].reject_reason


def test_format_is_checked_before_hours():
    statuses, _ = run_scenario([(INCOMPLETE, tehran(3, 0), 1, False)])
    assert statuses == [INVALID]


def test_hours_are_checked_before_the_daily_limit():
    statuses, _ = run_scenario([
        (VALID, NOON, 1, False),          # accepted, quota used
        (VALID, tehran(23, 0), 1, False), # outside hours AND over the limit: hours win
    ])
    assert statuses == [ACCEPTED, OUTSIDE]


def test_admins_are_exempt_from_the_window_by_default():
    statuses, _ = run_scenario([(VALID, tehran(3, 0), 1, True)])
    assert statuses == [ACCEPTED]


def test_admin_exemption_off_means_admin_also_obeys_the_window():
    statuses, _ = run_scenario(
        [(VALID, tehran(3, 0), 1, True)], settings_changes={"exempt_admins": False}
    )
    assert statuses == [OUTSIDE]


def test_hours_come_from_settings():
    statuses, _ = run_scenario(
        [(VALID, tehran(7, 59), 1, False), (VALID, tehran(8, 0), 2, False),
         (VALID, tehran(20, 0), 3, False)],
        settings_changes={"offer_start_hour": 8, "offer_end_hour": 20},
    )
    assert statuses == [OUTSIDE, ACCEPTED, OUTSIDE]
