"""The "open days" figure: days of a week with no constraint or absence at all."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from app.local_time import start_of_day

# Python numbers Monday as 0, so Friday is 4, Saturday 5 and Sunday 6.
SUNDAY = 6
WEEKEND = {4, 5}


class Period(Protocol):
    """A constraint or an absence: anything with a start and an end."""

    @property
    def start_at(self) -> datetime: ...

    @property
    def end_at(self) -> datetime: ...


@dataclass(frozen=True)
class OpenDays:
    weekdays: int  # Sunday to Thursday
    weekend: int  # Friday and Saturday


def open_days(week_start: date, busy: Iterable[Period]) -> OpenDays:
    """Count the days of the week starting on `week_start` (a Sunday) left fully free.

    `busy` holds one employee's constraints that count (see `counted_entries`) and
    approved absences. Those outside the week are ignored.
    """
    if week_start.weekday() != SUNDAY:
        raise ValueError("a week starts on Sunday")
    periods = [(period.start_at, period.end_at) for period in busy]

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
