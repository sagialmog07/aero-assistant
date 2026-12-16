from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import JobRole, text_enum

NO_OVERLAP_CONSTRAINT = "ex_assignment_no_overlap"
# Two shifts at once, or a shift at the same time as office work (a trigger, D39). Code that
# turns an overlap into a refusal must treat both alike.
OVERLAP_CONSTRAINTS = (NO_OVERLAP_CONSTRAINT, "ex_office_shift_no_overlap")


class Assignment(Base):
    """A person in one roster slot. A slot without an assignment is "missing".

    The shift's times and the slot's role and position are copied here, because the
    database can only compare columns of the same table. Foreign keys keep the copy
    true: it must match the slot and shift, and a change to the shift's times is copied
    here automatically (and rejected if it would create an overlap).

    Shared lead: on a two-tool mission, a manager may approve one person to lead
    both shifts. The second assignment points to the first with `shared_with_id` and is
    the only kind of row the overlap rule skips. The database guarantees that it has
    the same person, times and role as the first, that both are position 1, and that
    the first is an ordinary assignment, so it is still checked for overlaps. That the
    two shifts belong to one mission is checked in `app/services/rostering/missions.py`.
    """

    __tablename__ = "assignment"

    id: Mapped[int] = mapped_column(primary_key=True)
    roster_slot_id: Mapped[int] = mapped_column(unique=True)  # one person per slot
    shift_demand_id: Mapped[int]
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    job_role: Mapped[JobRole] = mapped_column(text_enum(JobRole, "job_role"))
    position: Mapped[int]

    shared_with_id: Mapped[int | None] = mapped_column(unique=True)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Computed by the database. Together they make a shared row point only at an
    # ordinary one: `target_is_shared` is always false and must equal the target's
    # `is_shared`. Without this, two shared rows could point at each other.
    is_shared: Mapped[bool] = mapped_column(Computed("shared_with_id IS NOT NULL", persisted=True))
    target_is_shared: Mapped[bool] = mapped_column(Computed("false", persisted=True))

    # The company pays for a room, so the person can make two shifts close together (לינה).
    # Set by a manager, usually before publishing; shown next to the name and in the recap.
    lodging: Mapped[bool] = mapped_column(default=False, server_default=false())

    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        ForeignKeyConstraint(
            ["roster_slot_id", "shift_demand_id", "job_role", "position"],
            [
                "roster_slot.id",
                "roster_slot.shift_demand_id",
                "roster_slot.job_role",
                "roster_slot.position",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["shift_demand_id", "start_at", "end_at"],
            ["shift_demand.id", "shift_demand.report_at", "shift_demand.end_at"],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        # The columns a shared row must have in common with the one it points at.
        UniqueConstraint(
            "id",
            "employee_id",
            "start_at",
            "end_at",
            "job_role",
            "position",
            "is_shared",
            # Named by hand: the automatic name would exceed Postgres's 63 characters.
            name="uq_assignment_shareable",
        ),
        # Removing the first assignment removes the shared one. Changing its person or
        # times is rejected while a shared one depends on it.
        ForeignKeyConstraint(
            [
                "shared_with_id",
                "employee_id",
                "start_at",
                "end_at",
                "job_role",
                "position",
                "target_is_shared",
            ],
            [
                "assignment.id",
                "assignment.employee_id",
                "assignment.start_at",
                "assignment.end_at",
                "assignment.job_role",
                "assignment.position",
                "assignment.is_shared",
            ],
            ondelete="CASCADE",
        ),
        # Only a lead may be shared. Nobody is ever "operator 2" on two shifts at once.
        CheckConstraint("shared_with_id IS NULL OR position = 1", name="only_leads_shared"),
        # A shared assignment always records who approved it and when.
        CheckConstraint(
            "(shared_with_id IS NULL AND approved_by_id IS NULL AND approved_at IS NULL) OR "
            "(shared_with_id IS NOT NULL AND approved_by_id IS NOT NULL "
            "AND approved_at IS NOT NULL)",
            name="shared_needs_approval",
        ),
        # No two rows may have the same employee and overlapping time ranges. A range
        # includes its start and not its end, so back-to-back shifts are allowed.
        # Needs the btree_gist extension, which the migration creates.
        ExcludeConstraint(
            ("employee_id", "="),
            (func.tstzrange(start_at, end_at), "&&"),
            using="gist",
            where=text("shared_with_id IS NULL"),
            name=NO_OVERLAP_CONSTRAINT,
        ),
    )
