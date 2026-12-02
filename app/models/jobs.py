from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Job(Base):
    """Work to do at a certain time (D8). A finished job is deleted; one that failed too
    often stays, marked, for a person to look at.
    """

    __tablename__ = "job"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # At most one waiting job per key, so planning the same thing again moves it.
    key: Mapped[str | None] = mapped_column(unique=True)
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("trim(kind) <> ''", name="kind_not_blank"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index("ix_job_due", "run_at", postgresql_where=text("failed_at IS NULL")),
    )


class Notification(Base):
    """One message in a person's inbox. It holds a kind and values; the screens write the
    Hebrew sentence. Never a constraint's or absence's reason (D9).
    """

    __tablename__ = "notification"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    kind: Mapped[str]
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("trim(kind) <> ''", name="kind_not_blank"),
        Index("ix_notification_inbox", "employee_id", "id"),
    )
