from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import JobRole, text_enum

OFFICE_PROJECT_LENGTH = 20
MAX_OFFICE_HEADCOUNT = 20
OFFICE_NO_OVERLAP_CONSTRAINT = "ex_office_assignment_no_overlap"
# Raised by a trigger when office work overlaps a shift of the same person, either way.
OFFICE_SHIFT_OVERLAP_CONSTRAINT = "ex_office_shift_no_overlap"


class OfficeDuty(Base):
    """Office work the department needs on one day (עובדי משרד): a role, a number of people
    and hours, 09:00 to 18:00 unless the manager changed them (D39).

    It is staffed by hand like a shift, but it is not a shift: it has no tool, site or
    vehicle, and the automatic run does not fill it. It counts as busy time for the run.
    """

    __tablename__ = "office_duty"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_role: Mapped[JobRole] = mapped_column(text_enum(JobRole, "job_role"))
    headcount: Mapped[int]
    project_number: Mapped[str | None]
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint(
            f"headcount >= 1 AND headcount <= {MAX_OFFICE_HEADCOUNT}", name="headcount_in_range"
        ),
        CheckConstraint(
            f"char_length(project_number) <= {OFFICE_PROJECT_LENGTH} "
            "AND trim(project_number) <> ''",
            name="project_number_text",
        ),
        CheckConstraint(
            "end_at > start_at AND end_at - start_at <= interval '24 hours'",
            name="hours_in_order",
        ),
        # Lets an assignment's copy of the hours be a foreign key.
        UniqueConstraint("id", "start_at", "end_at", name="uq_office_duty_hours"),
    )


class OfficeAssignment(Base):
    """A person on an office duty. The hours are copied from the duty, because the database can
    only compare columns of one table; a foreign key keeps the copy true, and a change to the
    duty's hours is copied here (and refused if it would make an overlap).
    """

    __tablename__ = "office_assignment"

    id: Mapped[int] = mapped_column(primary_key=True)
    office_duty_id: Mapped[int]
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        ForeignKeyConstraint(
            ["office_duty_id", "start_at", "end_at"],
            ["office_duty.id", "office_duty.start_at", "office_duty.end_at"],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        UniqueConstraint("office_duty_id", "employee_id"),
        # One person is never in two office duties at once. Back to back is fine.
        ExcludeConstraint(
            ("employee_id", "="),
            (func.tstzrange(start_at, end_at), "&&"),
            using="gist",
            name=OFFICE_NO_OVERLAP_CONSTRAINT,
        ),
    )
