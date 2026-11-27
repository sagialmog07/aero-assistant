"""Time handling. Moments are stored with a time zone; days are counted in Israel."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

LOCAL_ZONE = ZoneInfo("Asia/Jerusalem")


def has_time_zone(moment: datetime) -> bool:
    """Without a time zone the database would have to guess which moment was meant."""
    return moment.utcoffset() is not None


def start_of_day(day: date) -> datetime:
    """Local midnight at the beginning of `day`."""
    return datetime.combine(day, time.min, tzinfo=LOCAL_ZONE)


def now() -> datetime:
    """The current moment. Code that depends on "now" calls this, so tests can fix it."""
    return datetime.now(UTC)


def today() -> date:
    return now().astimezone(LOCAL_ZONE).date()


def week_start_of(day: date) -> date:
    """The Sunday that begins the week of `day`."""
    # Python numbers Monday as 0, so Sunday is 6 and begins a new week.
    return day - timedelta(days=(day.weekday() + 1) % 7)


def weeks_touched(start_at: datetime, end_at: datetime) -> list[date]:
    """The start dates of every week that a period overlaps."""
    # A period ending exactly at midnight does not touch the following day.
    last_moment = end_at.astimezone(UTC) - timedelta(microseconds=1)
    week = week_start_of(start_at.astimezone(LOCAL_ZONE).date())
    last = week_start_of(last_moment.astimezone(LOCAL_ZONE).date())
    weeks = []
    while week <= last:
        weeks.append(week)
        week += timedelta(days=7)
    return weeks
