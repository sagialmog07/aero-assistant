from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# An employee may ask for more shifts than their contract, but not more than one a day.
MAX_DESIRED_SHIFTS = 7

# In Postgres, day of week 0 is Sunday.
_STARTS_ON_SUNDAY = "EXTRACT(DOW FROM week_start) = 0"


class WeekDeadline(Base):
    """Until when employees may edit their entries for one week. Set by a manager."""

    __tablename__ = "week_deadline"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(unique=True)
    edit_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (CheckConstraint(_STARTS_ON_SUNDAY, name="week_starts_on_sunday"),)


class WeeklySubmission(Base):
    """One employee's week: whether they pressed "send", and how many shifts they want.

    The employee's number and a manager's are kept apart, so that the manager's stands
    if the employee does not submit.
    """

    __tablename__ = "weekly_submission"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    week_start: Mapped[date]
    desired_shifts: Mapped[int | None]
    manager_desired_shifts: Mapped[int | None]
    # Empty until the employee presses "send".
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        UniqueConstraint("employee_id", "week_start"),
        CheckConstraint(_STARTS_ON_SUNDAY, name="week_starts_on_sunday"),
        CheckConstraint("desired_shifts >= 0", name="desired_shifts_not_negative"),
        CheckConstraint(f"desired_shifts <= {MAX_DESIRED_SHIFTS}", name="desired_shifts_at_most_7"),
        CheckConstraint("manager_desired_shifts >= 0", name="manager_desired_shifts_not_negative"),
    )
