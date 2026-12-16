from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

WEEK_NOTE_LENGTH = 2000


class WeekNote(Base):
    """A manager's notes for one week (דגשים לשבוע), shown to everyone on the home screen.

    One row a week, written over by any manager. Empty text means the notes were cleared.
    """

    __tablename__ = "week_note"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(unique=True)
    text: Mapped[str]
    updated_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("EXTRACT(DOW FROM week_start) = 0", name="week_starts_on_sunday"),
        CheckConstraint(f"char_length(text) <= {WEEK_NOTE_LENGTH}", name="text_length"),
    )
