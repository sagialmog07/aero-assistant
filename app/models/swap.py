from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

SWAP_NOTE_LENGTH = 200

OPEN = "open"
APPROVED = "approved"
WITHDRAWN = "withdrawn"
EXPIRED = "expired"
SWAP_STATUSES = (OPEN, APPROVED, WITHDRAWN, EXPIRED)


class SwapRequest(Base):
    """A worker asks to be replaced on one position of a shift (D28).

    Whoever is qualified for the position may volunteer, and a general manager picks one.
    The request points at the position, not at the assignment: the assignment is deleted
    when the manager swaps the two people, and the request must outlive it.
    At most one request per position is open at a time.
    """

    __tablename__ = "swap_request"

    id: Mapped[int] = mapped_column(primary_key=True)
    shift_demand_id: Mapped[int] = mapped_column(
        ForeignKey("shift_demand.id", ondelete="CASCADE"), index=True
    )
    roster_slot_id: Mapped[int] = mapped_column(ForeignKey("roster_slot.id", ondelete="CASCADE"))
    requester_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    # The replacement the requester has in mind. A hint: the manager still chooses.
    suggested_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    note: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default=OPEN)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who stepped in, for an approved request.
    replacement_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))

    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'approved', 'withdrawn', 'expired')", name="swap_status_known"
        ),
        # Open exactly while it has no closing time.
        CheckConstraint("(status = 'open') = (closed_at IS NULL)", name="swap_open_not_closed"),
        # An approved request records who replaced and who approved, and nothing else does.
        CheckConstraint(
            "(status = 'approved') = (replacement_id IS NOT NULL AND approved_by_id IS NOT NULL)",
            name="swap_approval_recorded",
        ),
        CheckConstraint("requester_id <> suggested_id", name="swap_not_self"),
        CheckConstraint(
            f"char_length(note) <= {SWAP_NOTE_LENGTH} AND trim(note) <> ''", name="note_text"
        ),
        Index(
            "uq_swap_request_one_open",
            "roster_slot_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )


class SwapVolunteer(Base):
    """Someone who said they can take the position."""

    __tablename__ = "swap_volunteer"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("swap_request.id", ondelete="CASCADE"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("request_id", "employee_id"),)
