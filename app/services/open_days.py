"""The "open days" figure: days of a week with no constraint at all."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from app.local_time import start_of_day
from app.models import EmployeeConstraint

# Python numbers Monday as 0, so Friday is 4, Saturday 5 and Sunday 6.
SUNDAY = 6
WEEKEND = {4, 5}


@dataclass(frozen=True)
class OpenDays:
    weekdays: int  # Sunday to Thursday
    weekend: int  # Friday and Saturday


def open_days(week_start: date, constraints: Iterable[EmployeeConstraint]) -> OpenDays:
    """Count the days of the week starting on `week_start` (a Sunday) left fully free.

    `constraints` are one employee's that count (see `counted_entries`). Those outside
    the week are ignored.
    """
    if week_start.weekday() != SUNDAY:
        raise ValueError("a week starts on Sunday")
    periods = [(c.start_at, c.end_at) for c in constraints]

    weekdays = weekend = 0
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        begins, ends = start_of_day(day), start_of_day(day + timedelta(days=1))
        # Strict comparisons: ending exactly at midnight does not touch the next day.
        if any(start < ends and end > begins for start, end in periods):
            continue
        if day.weekday() in WEEKEND:
            weekend += 1
        else:
            weekdays += 1
    return OpenDays(weekdays=weekdays, weekend=weekend)
