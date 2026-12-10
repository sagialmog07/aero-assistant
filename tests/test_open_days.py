from datetime import UTC, date, datetime, timedelta

import pytest

from app.local_time import LOCAL_ZONE
from app.models import EmployeeConstraint
from app.services.planning.open_days import OpenDays, open_days

SUNDAY = date(2027, 1, 3)


def local(day: int, hour: int = 0, minute: int = 0, month: int = 1) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=LOCAL_ZONE)


def busy(start: datetime, end: datetime) -> EmployeeConstraint:
    return EmployeeConstraint(start_at=start, end_at=end)


def test_week_without_constraints_is_fully_open() -> None:
    assert open_days(SUNDAY, []) == OpenDays(weekdays=5, weekend=2)


def test_a_partial_day_is_not_open() -> None:
    assert open_days(SUNDAY, [busy(local(4, 12), local(4, 14))]) == OpenDays(4, 2)


def test_two_constraints_on_one_day_remove_it_once() -> None:
    periods = [busy(local(4, 8), local(4, 9)), busy(local(4, 12), local(4, 14))]

    assert open_days(SUNDAY, periods) == OpenDays(4, 2)


def test_a_constraint_over_several_days_is_continuous() -> None:
    # Monday noon to Wednesday 14:00 removes Monday, Tuesday and Wednesday.
    assert open_days(SUNDAY, [busy(local(4, 12), local(6, 14))]) == OpenDays(2, 2)


def test_crossing_midnight_removes_both_days() -> None:
    assert open_days(SUNDAY, [busy(local(4, 23), local(5, 1))]) == OpenDays(3, 2)


def test_ending_at_midnight_keeps_the_next_day_open() -> None:
    assert open_days(SUNDAY, [busy(local(4, 20), local(5))]) == OpenDays(4, 2)


def test_friday_and_saturday_are_the_weekend() -> None:
    assert open_days(SUNDAY, [busy(local(8, 10), local(9, 10))]) == OpenDays(5, 0)


def test_constraints_outside_the_week_are_ignored() -> None:
    periods = [busy(local(2, 10), local(3)), busy(local(10), local(11))]

    assert open_days(SUNDAY, periods) == OpenDays(5, 2)


def test_days_follow_israel_time() -> None:
    # Sunday 22:30 UTC is already Monday 00:30 in Israel.
    start = datetime(2027, 1, 3, 22, 30, tzinfo=UTC)

    assert open_days(SUNDAY, [busy(start, start + timedelta(hours=1))]) == OpenDays(4, 2)


def test_daylight_saving_week() -> None:
    # Clocks move forward on Friday 26 March 2027.
    period = busy(local(26, 22, month=3), local(27, month=3))

    assert open_days(date(2027, 3, 21), [period]) == OpenDays(5, 1)


def test_week_must_start_on_sunday() -> None:
    with pytest.raises(ValueError):
        open_days(date(2027, 1, 4), [])
