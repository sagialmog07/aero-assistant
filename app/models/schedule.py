from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import text_enum


class Algorithm(StrEnum):
    GREEDY = "greedy"  # runs from before D30
    EXACT = "exact"


class ScheduleRun(Base):
    """One press of "run scheduler": what ran, with which seed, and what stayed missing.

    A record of the past that is written once and never edited, so it has no version
    column. The assignments it made are ordinary rows that a manager may change.
    """

    __tablename__ = "schedule_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(index=True)
    # Decides every tie: the same input and seed give the same roster.
    seed: Mapped[int] = mapped_column(BigInteger)
    algorithm: Mapped[Algorithm] = mapped_column(text_enum(Algorithm, "algorithm"))
    run_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    filled_count: Mapped[int]
    missing_count: Mapped[int]
    timed_out: Mapped[bool]
    # The positions left empty, as they were at the time: shift, position, reason and the
    # ids of the people who could be asked.
    missing: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    __table_args__ = (
        # In Postgres, day of week 0 is Sunday.
        CheckConstraint("EXTRACT(DOW FROM week_start) = 0", name="week_starts_on_sunday"),
        CheckConstraint("seed >= 0", name="seed_not_negative"),
        CheckConstraint("filled_count >= 0", name="filled_count_not_negative"),
        CheckConstraint("missing_count >= 0", name="missing_count_not_negative"),
    )
