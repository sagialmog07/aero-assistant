"""Rosters a manager kept to compare and apply later (D23)."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

DRAFT_NAME_LENGTH = 60
DRAFT_NOTE_LENGTH = 500


class RosterDraft(Base):
    """One week's coming shifts and who was on each position. Written once, never edited.

    The positions are kept as JSON, like a published version: a draft is a copy of a
    moment, and a position that has since gone must still be listed when it is applied.
    """

    __tablename__ = "roster_draft"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date]
    name: Mapped[str] = mapped_column()
    note: Mapped[str | None]
    created_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # See `services/planning/drafts.py` for what one entry holds.
    entries: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint("EXTRACT(DOW FROM week_start) = 0", name="week_starts_on_sunday"),
        CheckConstraint(
            f"trim(name) <> '' AND char_length(name) <= {DRAFT_NAME_LENGTH}", name="name_text"
        ),
        CheckConstraint(
            f"trim(note) <> '' AND char_length(note) <= {DRAFT_NOTE_LENGTH}", name="note_text"
        ),
        Index("uq_roster_draft_week_name", "week_start", func.lower(name), unique=True),
    )
