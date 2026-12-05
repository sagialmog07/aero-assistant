from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import Platform, text_enum

TOOL_NAME_LENGTH = 20
# "#" and six hex digits, as a color picker gives it.
COLOR_PATTERN = "^#[0-9a-f]{6}$"


class Tool(Base):
    """What a shift flies with, such as 2C. Managers define them, each with its color."""

    __tablename__ = "tool"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column()
    color: Mapped[str]  # lower case, as COLOR_PATTERN
    # Set on the two tools that shifts and certifications still name by their old
    # platform value. Goes away once they point at the tool instead.
    legacy_platform: Mapped[Platform | None] = mapped_column(
        text_enum(Platform, "legacy_platform"), unique=True
    )
    # Set when the tool is no longer used. Cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint(
            f"trim(name) <> '' AND char_length(name) <= {TOOL_NAME_LENGTH}", name="name_text"
        ),
        CheckConstraint(f"color ~ '{COLOR_PATTERN}'", name="color_is_hex"),
        CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name="retirement_records_who_and_when",
        ),
        # A retired tool's name may be used again.
        Index(
            "uq_tool_name_lower_in_use",
            func.lower(name),
            unique=True,
            postgresql_where=text("retired_at IS NULL"),
        ),
    )
