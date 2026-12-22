from datetime import UTC, date, datetime

from backroom.services.sla import DEFAULT_HOURS, Calendar, add_minutes, minutes_between, validate_hours

MNL = Calendar("Asia/Manila", DEFAULT_HOURS, {date(2026, 12, 25)})


def mnl(y, mo, d, h, mi=0):
    from zoneinfo import ZoneInfo

    return datetime(y, mo, d, h, mi, tzinfo=ZoneInfo("Asia/Manila")).astimezone(UTC)


def test_add_within_day():
    assert add_minutes(mnl(2026, 12, 22, 9), 60, MNL) == mnl(2026, 12, 22, 10)


def test_add_rolls_overnight():
    # 16:30 Tue + 1h -> 30 min Tue, 30 min Wed from 08:00
    assert add_minutes(mnl(2026, 12, 22, 16, 30), 60, MNL) == mnl(2026, 12, 23, 8, 30)


def test_add_skips_weekend_and_holiday():
    # Thu 24 Dec 16:00 + 2h: 1h Thu, Fri 25 is a holiday, weekend, Mon 28 08:00 + 1h
    assert add_minutes(mnl(2026, 12, 24, 16), 120, MNL) == mnl(2026, 12, 28, 9)


def test_start_outside_hours_waits_for_opening():
    assert add_minutes(mnl(2026, 12, 26, 11), 30, MNL) == mnl(2026, 12, 28, 8, 30)  # Saturday
    assert add_minutes(mnl(2026, 12, 22, 6), 30, MNL) == mnl(2026, 12, 22, 8, 30)


def test_24x7():
    t = datetime(2026, 12, 22, 23, 0, tzinfo=UTC)
    assert add_minutes(t, 90, None) == datetime(2026, 12, 23, 0, 30, tzinfo=UTC)


def test_minutes_between_counts_only_working_time():
    assert minutes_between(mnl(2026, 12, 22, 16), mnl(2026, 12, 23, 9), MNL) == 120
    assert minutes_between(mnl(2026, 12, 24, 16), mnl(2026, 12, 28, 9), MNL) == 120
    assert minutes_between(mnl(2026, 12, 23, 9), mnl(2026, 12, 22, 9), MNL) == 0


def test_round_trip():
    start = mnl(2026, 12, 21, 13, 17)
    for m in (1, 59, 480, 481, 2400):
        assert minutes_between(start, add_minutes(start, m, MNL), MNL) == m


def test_validate_hours():
    assert validate_hours(DEFAULT_HOURS) is None
    assert validate_hours({"mon": [["17:00", "08:00"]]})
    assert validate_hours({"mon": [["08:00", "12:00"], ["11:00", "13:00"]]})
    assert validate_hours({"funday": []})
