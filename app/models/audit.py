from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuditEntry(Base):
    """One sensitive action: who did it, when, to what, and the values before and after.

    Append-only. Database triggers (see the migration) refuse every change, and refuse
    deletion until the entry is two years old.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # The database's own clock, so the app cannot choose when something "happened".
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Empty means a command run on the server.
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    action: Mapped[str]
    subject_type: Mapped[str]
    # No foreign key: the entry must outlive what it describes (a rejected sign-up is deleted).
    subject_id: Mapped[int | None]
    # A readable name that stays after the record is gone, such as a username or a date.
    subject_name: Mapped[str | None]
    # Never passwords, and never free text such as the reason for an absence.
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))

    __table_args__ = (
        CheckConstraint("trim(action) <> ''", name="action_not_blank"),
        CheckConstraint("trim(subject_type) <> ''", name="subject_type_not_blank"),
    )
