from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import ApprovalStatus, text_enum


class CalendarEvent(Base):
    """A general event from a manager, shown to everyone. It never blocks scheduling."""

    __tablename__ = "calendar_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    description: Mapped[str | None]
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("trim(title) <> ''", name="title_not_blank"),
        CheckConstraint("end_at > start_at", name="ends_after_start"),
    )


class Absence(Base):
    """A personal absence, such as a vacation. Only an approved one blocks scheduling.

    The reason is personal data: only its owner and managers may see it.
    """

    __tablename__ = "absence"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str]
    details: Mapped[str | None]
    status: Mapped[ApprovalStatus] = mapped_column(text_enum(ApprovalStatus, "status"))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stops two managers from deciding the same request at the same moment.
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("trim(reason) <> ''", name="reason_not_blank"),
        CheckConstraint("end_at > start_at", name="ends_after_start"),
        # A pending request has no decision; any other status records who and when.
        CheckConstraint(
            "(status = 'pending' AND decided_by_id IS NULL AND decided_at IS NULL) OR "
            "(status <> 'pending' AND decided_by_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_matches_status",
        ),
    )
