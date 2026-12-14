"""What may be entered for a shift, and turning it into the service calls. The screens'
requests and the agent tools use these, so the limits are written once.

Functions flush but do not commit.
"""

from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.models import (
    PROJECT_NUMBER_LENGTH,
    SHIFT_NOTES_LENGTH,
    VEHICLE_NOTE_LENGTH,
    Employee,
    SequenceType,
    ShiftDemand,
    ShiftType,
    Site,
    Tool,
    Vehicle,
)
from app.services import vehicles as fleet
from app.services.inputs import EmptyIsNone, Moment
from app.services.people.permissions import require_manager
from app.services.rostering import shift_changes, shifts, sites


class UnknownThingError(Exception):
    """A shift type, tool, site or vehicle that does not exist."""


class TimesOutOfOrderError(Exception):
    pass


LOCATION_LENGTH = 100
MAX_CREW = 20
MAX_VEHICLES = 10


def _check_times(report: datetime, takeoff: datetime, landing: datetime, end: datetime) -> None:
    if not report <= takeoff <= landing <= end:
        raise ValueError("times must be report <= takeoff <= landing <= end")
    if report == end:
        raise ValueError("a shift must last some time")


ProjectNumber = Annotated[str, Field(max_length=PROJECT_NUMBER_LENGTH), EmptyIsNone]
ShiftNotes = Annotated[str, Field(max_length=SHIFT_NOTES_LENGTH), EmptyIsNone]
VehicleNote = Annotated[str, Field(max_length=VEHICLE_NOTE_LENGTH), EmptyIsNone]


class VehicleChoice(BaseModel):
    """A saved vehicle, with an optional note for this shift."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    vehicle_id: int
    note: VehicleNote | None = None


class NewShift(BaseModel):
    """With `shift_type_id`, the type fills tool and crew; any given here override it.

    Without it, `tool_id`, `operators` and `technicians` are required. Both counts
    include the lead. At least one vehicle is required.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    shift_type_id: int | None = None
    tool_id: int | None = None
    sequence_type: SequenceType = SequenceType.AIR
    # Not in the weekly plan: everyone certified for the tool is told at once.
    is_scramble: bool = False
    operators: int | None = Field(default=None, ge=1, le=MAX_CREW)
    technicians: int | None = Field(default=None, ge=1, le=MAX_CREW)
    # Either a site, whose name becomes the location, or a location typed by hand.
    site_id: int | None = None
    location: str | None = Field(default=None, min_length=1, max_length=LOCATION_LENGTH)
    report_at: Moment
    # With a site, a time left out is filled from the site's durations.
    takeoff_at: Moment | None = None
    landing_at: Moment | None = None
    end_at: Moment | None = None
    vehicles: list[VehicleChoice] = Field(min_length=1, max_length=MAX_VEHICLES)
    project_number: ProjectNumber | None = None
    notes: ShiftNotes | None = None

    @model_validator(mode="after")
    def _place_and_times(self) -> Self:
        if (self.site_id is None) == (self.location is None):
            raise ValueError("give site_id or location")
        if self.takeoff_at and self.landing_at and self.end_at:
            _check_times(self.report_at, self.takeoff_at, self.landing_at, self.end_at)
        elif self.site_id is None:
            raise ValueError("without a site all the times are required")
        return self


class ChangedShift(BaseModel):
    """Everything the shift form shows. Without `vehicles`, they stay as they are."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version: int
    tool_id: int
    sequence_type: SequenceType | None = None  # left out, it stays
    is_scramble: bool | None = None  # left out, it stays; turned on, it tells everyone
    site_id: int | None = None
    location: str | None = Field(default=None, min_length=1, max_length=LOCATION_LENGTH)
    report_at: Moment
    takeoff_at: Moment
    landing_at: Moment
    end_at: Moment
    operators: int = Field(ge=1, le=MAX_CREW)
    technicians: int = Field(ge=1, le=MAX_CREW)
    project_number: ProjectNumber | None = None
    notes: ShiftNotes | None = None
    vehicles: list[VehicleChoice] | None = Field(
        default=None, min_length=1, max_length=MAX_VEHICLES
    )

    @model_validator(mode="after")
    def _place_and_times(self) -> Self:
        if (self.site_id is None) == (self.location is None):
            raise ValueError("give site_id or location")
        _check_times(self.report_at, self.takeoff_at, self.landing_at, self.end_at)
        return self


class ChangedVehicles(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    vehicles: list[VehicleChoice] = Field(min_length=1, max_length=MAX_VEHICLES)


# Calls


def _found[Row](session: Session, model: type[Row], row_id: int) -> Row:
    row = session.get(model, row_id)
    if row is None:
        raise UnknownThingError
    return row


def _vehicles(session: Session, choices: list[VehicleChoice]) -> list[Vehicle]:
    return [_found(session, Vehicle, choice.vehicle_id) for choice in choices]


def _vehicle_notes(choices: list[VehicleChoice]) -> dict[int, str]:
    return {choice.vehicle_id: choice.note for choice in choices if choice.note}


def create(session: Session, manager: Employee, body: NewShift) -> ShiftDemand:
    require_manager(manager)
    shift_type = None
    if body.shift_type_id is not None:
        shift_type = _found(session, ShiftType, body.shift_type_id)
    vehicles = _vehicles(session, body.vehicles)
    tool = None if body.tool_id is None else _found(session, Tool, body.tool_id)
    site = None if body.site_id is None else _found(session, Site, body.site_id)
    takeoff_at, landing_at, end_at = body.takeoff_at, body.landing_at, body.end_at
    if site is not None:
        times = sites.default_times(
            site, body.report_at, takeoff_at=takeoff_at, landing_at=landing_at, end_at=end_at
        )
        takeoff_at, landing_at, end_at = times.takeoff_at, times.landing_at, times.end_at
    assert takeoff_at and landing_at and end_at  # without a site NewShift requires them
    if not body.report_at <= takeoff_at <= landing_at <= end_at or body.report_at == end_at:
        # Only possible when some times were given and the others filled from the site.
        raise TimesOutOfOrderError
    return shifts.create_shift(
        session,
        manager,
        location=body.location or "",
        site=site,
        report_at=body.report_at,
        takeoff_at=takeoff_at,
        landing_at=landing_at,
        end_at=end_at,
        shift_type=shift_type,
        tool=tool,
        sequence_type=body.sequence_type,
        is_scramble=body.is_scramble,
        operators=body.operators,
        technicians=body.technicians,
        vehicles=vehicles,
        vehicle_notes=_vehicle_notes(body.vehicles),
        project_number=body.project_number,
        notes=body.notes,
    )


def change(
    session: Session, manager: Employee, shift: ShiftDemand, body: ChangedShift
) -> shift_changes.ChangeResult:
    """The caller has checked `body.version`."""
    require_manager(manager)
    details = shift_changes.Details(
        **body.model_dump(exclude={"version", "tool_id", "site_id", "location", "vehicles"}),
        tool=_found(session, Tool, body.tool_id),
        location=body.location or "",
        site=None if body.site_id is None else _found(session, Site, body.site_id),
    )
    vehicles = None if body.vehicles is None else _vehicles(session, body.vehicles)
    if vehicles is not None:
        fleet.lock_for_use(session, vehicles)  # before the shift lock
    result = shift_changes.change_shift(session, manager, shift, details)
    if vehicles is not None:
        assert body.vehicles is not None
        notes = _vehicle_notes(body.vehicles)
        shift_changes.replace_vehicles(session, manager, shift, vehicles, notes)
    return result


def set_vehicles(
    session: Session, manager: Employee, shift: ShiftDemand, choices: list[VehicleChoice]
) -> None:
    require_manager(manager)
    vehicles = _vehicles(session, choices)
    shift_changes.replace_vehicles(session, manager, shift, vehicles, _vehicle_notes(choices))
