from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ContractShortfallApproval(Base):
    """A manager's tick, "seen and approved", for one person below their contract in a week.

    It records what the manager saw (the contract and the person's assignments then) and
    counts only while both are still the same (see `services/planning/shortfalls.py`). Ticking again
    replaces it and unticking deletes it. It is never edited by a form, so it has no
    version column; the tick request carries what was seen instead.
    """

    __tablename__ = "contract_shortfall_approval"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date]
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    contract: Mapped[int]
    # The ids of the person's assignments in the week, sorted. Not foreign keys: a removed
    # assignment must stay listed, so that the tick stops matching.
    assignment_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    approved_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("week_start", "employee_id"),
        # In Postgres, day of week 0 is Sunday.
        CheckConstraint("EXTRACT(DOW FROM week_start) = 0", name="week_starts_on_sunday"),
        CheckConstraint("contract > 0", name="contract_positive"),
    )
