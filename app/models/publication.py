from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

_STARTS_ON_SUNDAY = "EXTRACT(DOW FROM week_start) = 0"


class RosterPublication(Base):
    """One "publish" press: marks a week's roster as visible to employees.

    Upserted on every publish, so there is at most one record per week. What each press
    published is kept in `RosterPublicationVersion`.
    """

    __tablename__ = "roster_publication"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(unique=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (CheckConstraint(_STARTS_ON_SUNDAY, name="week_starts_on_sunday"),)


class RosterPublicationVersion(Base):
    """What one "publish" press showed. Written once and never edited, so that anyone can
    later look back at a week as it was published, also after it was changed.
    """

    __tablename__ = "roster_publication_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date]
    number: Mapped[int]  # 1 for the week's first publish, then 2, 3, ...
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    # The week's latest scheduler run at the time, which holds the seed. Empty if the
    # week was filled by hand only.
    schedule_run_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_run.id"))
    # The week's shifts and who was on them, by id (see services/planning/publication.py).
    roster: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    __table_args__ = (
        UniqueConstraint("week_start", "number"),
        CheckConstraint(_STARTS_ON_SUNDAY, name="week_starts_on_sunday"),
        CheckConstraint("number >= 1", name="number_positive"),
    )
