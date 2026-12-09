"""Times read from the database must give real durations, also across a clock change.

Python subtracts two times of one named zone by the wall clock, so a database set to Israel
time would make an 11-hour rest over the spring change count as 12.
"""

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.scheduler.problem import Period
from app.scheduler.rules import rested


def test_a_database_in_israel_time_cannot_hide_a_short_rest(session: Session) -> None:
    # Israel moves its clocks forward on 2027-03-26 at 02:00.
    session.execute(text("SET LOCAL TIME ZONE 'Asia/Jerusalem'"))

    start, end, next_start, next_end = session.execute(
        text(
            "SELECT timestamptz '2027-03-25 12:00+02', timestamptz '2027-03-25 20:00+02',"
            " timestamptz '2027-03-26 08:00+03', timestamptz '2027-03-26 16:00+03'"
        )
    ).one()

    assert next_start - end == timedelta(hours=11)
    assert not rested(Period(next_start, next_end), Period(start, end))
