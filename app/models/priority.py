from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, SmallInteger, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.naming import conv

from app.db import Base
from app.models.common import text_enum
from app.models.tool import Tool


class PriorityKind(StrEnum):
    """The same values as the scheduler's kinds (`app/scheduler/problem.py`)."""

    PERSON_ON_SHIFT = "person_on_shift"
    PERSON_NOT_ON_DAY = "person_not_on_day"
    CERTIFIED_ON_SHIFT = "certified_on_shift"
    NOT_DAYS_IN_A_ROW = "not_days_in_a_row"


MAX_CERTIFIED_COUNT = 10

# Each kind fills exactly its own fields; the rest stay empty.
_FIELDS_MATCH_KIND = (
    "(kind = 'person_on_shift' AND employee_id IS NOT NULL"
    " AND shift_demand_id IS NOT NULL AND day IS NULL AND certification_tool_id IS NULL"
    " AND count IS NULL)"
    " OR (kind = 'person_not_on_day' AND employee_id IS NOT NULL AND day IS NOT NULL"
    " AND shift_demand_id IS NULL AND certification_tool_id IS NULL AND count IS NULL)"
    " OR (kind = 'certified_on_shift' AND shift_demand_id IS NOT NULL"
    f" AND certification_tool_id IS NOT NULL AND count BETWEEN 1 AND {MAX_CERTIFIED_COUNT}"
    " AND employee_id IS NULL AND day IS NULL)"
    " OR (kind = 'not_days_in_a_row' AND employee_id IS NOT NULL"
    " AND shift_demand_id IS NULL"
    " AND day IS NULL AND certification_tool_id IS NULL AND count IS NULL)"
)


class SchedulePriority(Base):
    """A coordinator's wish for one week, used by the scheduler at step 2 (D17, D18).

    Only added and deleted, never edited, so it has no version column: there is nothing a
    stale form could overwrite.
    """

    __tablename__ = "schedule_priority"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date]
    kind: Mapped[PriorityKind] = mapped_column(text_enum(PriorityKind, "priority_kind"))
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    # A shift's priorities go with it when old shifts are removed.
    shift_demand_id: Mapped[int | None] = mapped_column(
        ForeignKey("shift_demand.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date | None]
    certification_tool_id: Mapped[int | None] = mapped_column(ForeignKey("tool.id"))
    certification_tool: Mapped[Tool | None] = relationship(lazy="selectin")
    count: Mapped[int | None] = mapped_column(SmallInteger)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # The same wish twice is refused; empty fields count as equal here.
        UniqueConstraint(
            "week_start",
            "kind",
            "employee_id",
            "shift_demand_id",
            "day",
            "certification_tool_id",
            # Named by hand: the usual name, from all six columns, is too long for Postgres.
            name=conv("uq_schedule_priority_same_wish"),
            postgresql_nulls_not_distinct=True,
        ),
        # In Postgres, day of week 0 is Sunday.
        CheckConstraint("EXTRACT(DOW FROM week_start) = 0", name="week_starts_on_sunday"),
        CheckConstraint(
            "day IS NULL OR (day >= week_start AND day < week_start + 7)", name="day_in_week"
        ),
        CheckConstraint(_FIELDS_MATCH_KIND, name="fields_match_kind"),
    )
