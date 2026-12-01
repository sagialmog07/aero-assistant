from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

_STARTS_ON_SUNDAY = "EXTRACT(DOW FROM week_start) = 0"


class RosterPublication(Base):
    """One "publish" press: marks a week's roster as visible to employees.

    Upserted on every publish, so there is at most one record per week.
    """

    __tablename__ = "roster_publication"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(unique=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (CheckConstraint(_STARTS_ON_SUNDAY, name="week_starts_on_sunday"),)
