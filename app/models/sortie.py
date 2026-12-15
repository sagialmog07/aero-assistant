from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

SORTIE_TEXT_LENGTH = 40
# No flight lasts longer. Catches a landing typed on the wrong day.
MAX_SORTIE_HOURS = 24
ANTENNA_TYPES = ("MR", "LR")
NO_AIRCRAFT_OVERLAP_CONSTRAINT = "ex_sortie_aircraft_no_overlap"


def _text(column: str) -> CheckConstraint:
    return CheckConstraint(
        f"trim({column}) <> '' AND char_length({column}) <= {SORTIE_TEXT_LENGTH}",
        name=f"{column}_text",
    )


class Sortie(Base):
    """One flight of one aircraft in one shift (תיעוד גיחה), written by the crew (D36).

    The weekly recap adds these up: flights per shift, hours per aircraft and per person.
    A shift that was cancelled has none, and cannot get one.
    """

    __tablename__ = "sortie"

    id: Mapped[int] = mapped_column(primary_key=True)
    # No cascade: the nightly cleanup removes a shift's sorties first, then the shift.
    shift_demand_id: Mapped[int] = mapped_column(ForeignKey("shift_demand.id"), index=True)
    aircraft_id: Mapped[int] = mapped_column(ForeignKey("aircraft.id"), index=True)
    # The shift manager, the pilot (operator) and the technician. The writer fills in the
    # one that is theirs, so one of the last two may be empty.
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"), index=True)
    technician_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"), index=True)
    # Who took off and who landed (operators). The recap counts them per person.
    takeoff_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    landing_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    # סוג מטע"ד and its מס"ד
    payload_type: Mapped[str]
    payload_serial: Mapped[str]
    takeoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    landing_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # מס"ד ישל"ט
    gcs_serial: Mapped[str]
    # MR or LR
    antenna_type: Mapped[str]
    antenna_serial: Mapped[str]
    created_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        _text("payload_type"),
        _text("payload_serial"),
        _text("gcs_serial"),
        _text("antenna_serial"),
        CheckConstraint("antenna_type IN ('MR', 'LR')", name="antenna_type_known"),
        CheckConstraint(
            f"landing_at > takeoff_at "
            f"AND landing_at - takeoff_at <= interval '{MAX_SORTIE_HOURS} hours'",
            name="landing_after_takeoff",
        ),
        CheckConstraint(
            "operator_id IS NOT NULL OR technician_id IS NOT NULL", name="has_a_writer"
        ),
        # One aircraft cannot be in the air twice at the same time. Back to back is fine.
        ExcludeConstraint(
            ("aircraft_id", "="),
            (func.tstzrange(takeoff_at, landing_at), "&&"),
            using="gist",
            name=NO_AIRCRAFT_OVERLAP_CONSTRAINT,
        ),
    )
