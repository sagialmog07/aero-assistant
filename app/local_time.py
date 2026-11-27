"""Time handling. Moments are stored with a time zone; days are counted in Israel."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

LOCAL_ZONE = ZoneInfo("Asia/Jerusalem")


def has_time_zone(moment: datetime) -> bool:
    """Without a time zone the database would have to guess which moment was meant."""
    return moment.utcoffset() is not None


def start_of_day(day: date) -> datetime:
    """Local midnight at the beginning of `day`."""
    return datetime.combine(day, time.min, tzinfo=LOCAL_ZONE)
