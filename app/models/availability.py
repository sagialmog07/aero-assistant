"""What an employee tells the system about their week: constraints and preferences."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class EmployeeConstraint(Base):
    """A continuous period in which an employee cannot be scheduled.

    It runs from `start_at` to `end_at` without a break, even over several days.
    The reason is personal data: only its owner and managers may see it.
    """

    __tablename__ = "employee_constraint"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str]
    details: Mapped[str | None]
    # The owner or a manager. A manager's entry counts even if the owner never submits.
    last_edited_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ends_after_start"),
        CheckConstraint("trim(reason) <> ''", name="reason_not_blank"),
    )


class DayPreference(Base):
    """A day the employee would like to work. Soft: the scheduler may ignore it."""

    __tablename__ = "day_preference"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    day: Mapped[date]
    note: Mapped[str | None]
    last_edited_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (UniqueConstraint("employee_id", "day"),)
