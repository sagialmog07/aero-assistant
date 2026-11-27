from sqlalchemy import CheckConstraint, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import Platform, text_enum


class ShiftType(Base):
    """A saved set of requirements, such as "netz", that fills in a new shift.

    It is a template: a shift created from it gets its own copy of these values, so
    editing the type later never changes shifts that already exist.
    """

    __tablename__ = "shift_type"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column()
    platform: Mapped[Platform] = mapped_column(text_enum(Platform, "platform"))
    # Both counts include the lead: the shift manager and the technical lead.
    operators_required: Mapped[int]
    technicians_required: Mapped[int]
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        Index("uq_shift_type_name_lower", func.lower(name), unique=True),
        CheckConstraint("trim(name) <> ''", name="name_not_blank"),
        # Every shift has a shift manager and a technical lead, so neither can be zero.
        CheckConstraint("operators_required >= 1", name="operators_required_at_least_one"),
        CheckConstraint("technicians_required >= 1", name="technicians_required_at_least_one"),
    )
