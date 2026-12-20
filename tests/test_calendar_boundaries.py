import datetime as dt

import core


def test_week_across_new_year():
    assert core.parse_week("2027-01-01") == dt.date(2026, 12, 27)
    assert core.parse_week("2027-01-03") == dt.date(2027, 1, 3)

    week = dt.date(2026, 12, 27)
    assert core.day_date(week, "sat") == dt.date(2027, 1, 2)
