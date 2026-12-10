"""What an employee tells the system about their week: constraints and preferences.

A manager's entry must stand when its owner changes it and then does not submit. So an
owner never overwrites a manager's entry: the row is kept, marked
`replaced_by_owner`, and the owner's new version (if any) is a second row that points
to it with `replaces_id`. `app/services/planning/constraints.py` decides which rows count.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _flag() -> Mapped[bool]:
    return mapped_column(default=False, server_default=false())


def _only_managers_entries_are_replaced() -> CheckConstraint:
    # An owner changes or deletes their own rows directly.
    return CheckConstraint(
        "set_by_manager OR NOT replaced_by_owner", name="only_manager_entries_replaced"
    )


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
    last_edited_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    # A manager's entry counts even if the owner never submits.
    set_by_manager: Mapped[bool] = _flag()
    replaced_by_owner: Mapped[bool] = _flag()
    replaces_id: Mapped[int | None] = mapped_column(
        ForeignKey("employee_constraint.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ends_after_start"),
        CheckConstraint("trim(reason) <> ''", name="reason_not_blank"),
        _only_managers_entries_are_replaced(),
    )


class DayPreference(Base):
    """A day the employee would like to work. Soft: the scheduler may ignore it."""

    __tablename__ = "day_preference"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    day: Mapped[date]
    note: Mapped[str | None]
    last_edited_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    set_by_manager: Mapped[bool] = _flag()
    replaced_by_owner: Mapped[bool] = _flag()
    replaces_id: Mapped[int | None] = mapped_column(
        ForeignKey("day_preference.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        # One preference per day, not counting a manager's row that the owner replaced.
        Index(
            "uq_day_preference_employee_id_day",
            "employee_id",
            "day",
            unique=True,
            postgresql_where=text("NOT replaced_by_owner"),
        ),
        _only_managers_entries_are_replaced(),
    )
