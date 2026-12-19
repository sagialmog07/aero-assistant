from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import JobRole, SequenceType, text_enum
from app.models.tool import Tool
from app.models.vehicle import VehicleLicense

# The lead is always the first position: shift manager or technical lead.
LEAD_POSITION = 1

PROJECT_NUMBER_LENGTH = 20
SHIFT_NOTES_LENGTH = 300
# The manager's description of why a shift was cancelled (D34).
CANCEL_NOTE_LENGTH = 100
VEHICLE_NOTE_LENGTH = 200


def _text_check(column: str, length: int) -> CheckConstraint:
    """Free text that may be left empty, but then as no value at all."""
    return CheckConstraint(
        f"char_length({column}) <= {length} AND trim({column}) <> ''", name=f"{column}_text"
    )


class JointMission(Base):
    """A mission with two tools, entered as one shift per tool."""

    __tablename__ = "joint_mission"

    id: Mapped[int] = mapped_column(primary_key=True)


class ShiftDemand(Base):
    """One shift a client asked for. Its crew size is the number of roster slots."""

    __tablename__ = "shift_demand"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Only records which type filled in the shift. The values below are the shift's own
    # copy, and deleting the type keeps the shift.
    shift_type_id: Mapped[int | None] = mapped_column(
        ForeignKey("shift_type.id", ondelete="SET NULL")
    )
    tool_id: Mapped[int] = mapped_column(ForeignKey("tool.id"), index=True)
    # Loaded with the shift: every screen shows its name and color.
    tool: Mapped[Tool] = relationship(lazy="selectin")
    sequence_type: Mapped[SequenceType] = mapped_column(
        text_enum(SequenceType, "sequence_type"), server_default=SequenceType.AIR.value
    )
    joint_mission_id: Mapped[int | None] = mapped_column(
        ForeignKey("joint_mission.id", ondelete="SET NULL")
    )
    # The site, if one was chosen. `location` then holds its name.
    site_id: Mapped[int | None] = mapped_column(ForeignKey("site.id"), index=True)
    location: Mapped[str]
    project_number: Mapped[str | None]
    # Shown to the whole crew, such as what to sign for before leaving.
    notes: Mapped[str | None]
    # Stored with a time zone, as full dates, so a shift may cross midnight.
    report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    takeoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    landing_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # A cancelled shift is kept, because its workers may be owed compensation that
    # depends on how long before the report time it was cancelled.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    # What the manager called it (ביטול 12, ביטול 24 or other) and why, for the weekly recap
    # (D34). Empty on shifts cancelled before these existed.
    cancel_kind: Mapped[str | None]
    cancel_note: Mapped[str | None]
    # A manager may take a cancelled shift off the weekly plan. It is hidden, not
    # deleted, so who was on it and when it was cancelled are still known.
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    # A shift that was not in the weekly plan and came up suddenly: everyone certified for
    # the tool is told at once, and the coordinator rings the people who are free.
    is_scramble: Mapped[bool] = mapped_column(default=False, server_default=false())
    # A shift added after its week was published starts as a draft (טיוטה): only managers see
    # it and nobody is told about it, until a manager adds it to the plan (`confirm_draft`).
    draft_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    draft_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    vehicles: Mapped[list["ShiftVehicle"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ShiftVehicle.id"
    )
    slots: Mapped[list["RosterSlot"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(RosterSlot.job_role, RosterSlot.position)",
    )

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        # One shift per tool, so the two shifts of a mission fly different ones.
        UniqueConstraint("joint_mission_id", "tool_id"),
        # Lets an assignment's copy of the times be a foreign key (see assignment.py).
        UniqueConstraint("id", "report_at", "end_at"),
        CheckConstraint("trim(location) <> ''", name="location_not_blank"),
        _text_check("project_number", PROJECT_NUMBER_LENGTH),
        _text_check("notes", SHIFT_NOTES_LENGTH),
        CheckConstraint(
            "(cancelled_at IS NULL) = (cancelled_by_id IS NULL)",
            name="cancellation_records_who_and_when",
        ),
        CheckConstraint(
            "(hidden_at IS NULL) = (hidden_by_id IS NULL)", name="hiding_records_who_and_when"
        ),
        CheckConstraint(
            "(draft_at IS NULL) = (draft_by_id IS NULL)", name="draft_records_who_and_when"
        ),
        # A scramble is announced at once, so it is never held back as a draft.
        CheckConstraint("NOT (is_scramble AND draft_at IS NOT NULL)", name="scramble_is_not_draft"),
        CheckConstraint(
            "cancel_kind IS NULL OR cancelled_at IS NOT NULL", name="cancel_kind_only_if_cancelled"
        ),
        CheckConstraint(
            "(cancel_kind IS NULL) = (cancel_note IS NULL)", name="cancel_kind_and_note_together"
        ),
        CheckConstraint(
            "cancel_kind IN ('within_12', 'within_24', 'cancelled')", name="cancel_kind_known"
        ),
        _text_check("cancel_note", CANCEL_NOTE_LENGTH),
        CheckConstraint(
            "hidden_at IS NULL OR cancelled_at IS NOT NULL", name="only_cancelled_hidden"
        ),
        CheckConstraint(
            "report_at <= takeoff_at AND takeoff_at <= landing_at "
            "AND landing_at <= end_at AND report_at < end_at",
            name="times_in_order",
        ),
    )


class ShiftVehicle(Base):
    """A vehicle a shift needs. Which saved vehicle it is can be chosen later."""

    __tablename__ = "shift_vehicle"

    id: Mapped[int] = mapped_column(primary_key=True)
    shift_demand_id: Mapped[int] = mapped_column(ForeignKey("shift_demand.id", ondelete="CASCADE"))
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle.id"))
    license_required: Mapped[VehicleLicense] = mapped_column(
        text_enum(VehicleLicense, "license_required")
    )
    # For this shift only, such as "connect the operating trailer".
    note: Mapped[str | None]
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    # Rows with no vehicle chosen yet are not counted as duplicates of each other.
    __table_args__ = (
        UniqueConstraint("shift_demand_id", "vehicle_id"),
        _text_check("note", VEHICLE_NOTE_LENGTH),
    )


class RosterSlot(Base):
    """One position in a shift's crew, such as "technician 2". Filled by an assignment."""

    __tablename__ = "roster_slot"

    id: Mapped[int] = mapped_column(primary_key=True)
    shift_demand_id: Mapped[int] = mapped_column(ForeignKey("shift_demand.id", ondelete="CASCADE"))
    job_role: Mapped[JobRole] = mapped_column(text_enum(JobRole, "job_role"))
    position: Mapped[int]

    __table_args__ = (
        UniqueConstraint("shift_demand_id", "job_role", "position"),
        # Lets an assignment's copy of the slot be a foreign key.
        UniqueConstraint("id", "shift_demand_id", "job_role", "position"),
        CheckConstraint("position >= 1", name="position_at_least_one"),
    )


class CancelledAssignment(Base):
    """Who was on a shift when it was cancelled: the record behind their compensation.

    The assignment itself is removed, so the person is free for other shifts. How early
    the shift was cancelled is the shift's `report_at` minus its `cancelled_at`.
    """

    __tablename__ = "cancelled_assignment"

    id: Mapped[int] = mapped_column(primary_key=True)
    # No cascade: a shift with this record cannot be deleted, so the record stays.
    shift_demand_id: Mapped[int] = mapped_column(ForeignKey("shift_demand.id"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    job_role: Mapped[JobRole] = mapped_column(text_enum(JobRole, "job_role"))
    position: Mapped[int]

    __table_args__ = (
        UniqueConstraint("shift_demand_id", "job_role", "position"),
        CheckConstraint("position >= 1", name="position_at_least_one"),
    )
