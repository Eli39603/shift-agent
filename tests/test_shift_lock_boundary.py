import datetime as dt

import core


def test_exact_48_hour_lock_boundary():
    week = dt.date(2026, 12, 20)
    start = core.shift_start(week, "tue", "morning")
    boundary = start - dt.timedelta(hours=48)
    second = dt.timedelta(seconds=1)

    assert not core.is_locked(
        week, "tue", "morning", boundary - second
    )
    assert not core.is_locked(
        week, "tue", "morning", boundary
    )
    assert core.is_locked(
        week, "tue", "morning", boundary + second
    )
