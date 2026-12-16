from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

TAIL_NUMBER_LENGTH = 20


class Aircraft(Base):
    """One physical aircraft, of one tool (type), told apart by its tail number.

    Several aircraft share a type, such as 2C, and each has its own tail number, so its
    flights and its maintenance can be followed one by one.
    """

    __tablename__ = "aircraft"

    id: Mapped[int] = mapped_column(primary_key=True)
    tool_id: Mapped[int] = mapped_column(ForeignKey("tool.id"), index=True)
    tail_number: Mapped[str] = mapped_column()
    # Set when the aircraft leaves service. It stays in every record it appears in, and its
    # tail number is not given to another aircraft. Cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    # Whether it can fly now (שמיש). A manager switches it off for a fault and on again. It is
    # for information: it blocks nothing, unlike retiring.
    serviceable: Mapped[bool] = mapped_column(default=True, server_default=true())
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint(
            f"trim(tail_number) <> '' AND char_length(tail_number) <= {TAIL_NUMBER_LENGTH}",
            name="tail_number_text",
        ),
        CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name="retirement_records_who_and_when",
        ),
        # A tail number belongs to one aircraft for good, retired or not.
        Index("uq_aircraft_tail_number_lower", func.lower(tail_number), unique=True),
    )
