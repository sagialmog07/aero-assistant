"""Input types shared by requests.

Lists that keep growing come in pages: `limit` rows, starting after the row `after_id`.

Python accepts dates from year 1 to 9999. At either end, adding a day or converting to
Israel time overflows, so requests accept only years a roster could really use.
"""

from datetime import date
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator, AwareDatetime

FIRST_YEAR = 2000
LAST_YEAR = 2100

Limit = Annotated[int, Query(ge=1, le=100)]
AfterId = Annotated[int | None, Query(ge=1)]


def _in_range[Value: date](value: Value) -> Value:
    # `datetime` is a kind of `date`, so one check covers both.
    if not FIRST_YEAR <= value.year <= LAST_YEAR:
        raise ValueError(f"the year must be between {FIRST_YEAR} and {LAST_YEAR}")
    return value


# AwareDatetime refuses a time without a time zone: the moment would be ambiguous.
Moment = Annotated[AwareDatetime, AfterValidator(_in_range)]
Day = Annotated[date, AfterValidator(_in_range)]


def _or_none(value: str) -> str | None:
    return value.strip() or None


# Text that may be left empty: stored as no value. Give the length with `Field`.
EmptyIsNone = AfterValidator(_or_none)
