from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

MAX_SITE_MINUTES = 24 * 60


def _duration_check(column: str) -> CheckConstraint:
    return CheckConstraint(f"{column} BETWEEN 0 AND {MAX_SITE_MINUTES}", name=f"{column}_in_range")


class Site(Base):
    """A place the department works from, and how long each part of a shift there takes.

    The durations fill in a new shift's times. Each shift keeps its own times, which a
    manager may change (a day with traffic).
    """

    __tablename__ = "site"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column()
    # From arriving at the office to takeoff: the drive and setting up the equipment.
    to_takeoff_minutes: Mapped[int]
    flight_minutes: Mapped[int]
    # From landing to the end of the shift: packing up and the drive back.
    to_end_minutes: Mapped[int]
    # Set when the site is no longer used. It cannot be chosen for a shift, and stays on
    # the shifts that already have it. Cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("trim(name) <> ''", name="name_not_blank"),
        _duration_check("to_takeoff_minutes"),
        _duration_check("flight_minutes"),
        _duration_check("to_end_minutes"),
        CheckConstraint(
            "to_takeoff_minutes + flight_minutes + to_end_minutes > 0", name="takes_some_time"
        ),
        CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name="retirement_records_who_and_when",
        ),
        # A retired site's name may be used again.
        Index(
            "uq_site_name_lower_in_use",
            func.lower(name),
            unique=True,
            postgresql_where=text("retired_at IS NULL"),
        ),
    )
