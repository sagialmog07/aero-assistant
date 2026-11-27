from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, func
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

NO_OVERLAP_CONSTRAINT = "ex_assignment_no_overlap"


class Assignment(Base):
    """A person in one roster slot. A slot without an assignment is "missing".

    The shift and its times are copied here because the database can only compare
    columns of the same table when it rejects overlaps. Foreign keys keep the copy
    true: it must match the slot's shift, and a change to the shift's times is copied
    here automatically (and rejected if it would create an overlap).
    """

    __tablename__ = "assignment"

    id: Mapped[int] = mapped_column(primary_key=True)
    roster_slot_id: Mapped[int] = mapped_column(unique=True)  # one person per slot
    shift_demand_id: Mapped[int]
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        ForeignKeyConstraint(
            ["roster_slot_id", "shift_demand_id"],
            ["roster_slot.id", "roster_slot.shift_demand_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["shift_demand_id", "start_at", "end_at"],
            ["shift_demand.id", "shift_demand.report_at", "shift_demand.end_at"],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        # No two rows may have the same employee and overlapping time ranges. A range
        # includes its start and not its end, so back-to-back shifts are allowed.
        # Needs the btree_gist extension, which the migration creates.
        ExcludeConstraint(
            ("employee_id", "="),
            (func.tstzrange(start_at, end_at), "&&"),
            using="gist",
            name=NO_OVERLAP_CONSTRAINT,
        ),
    )
