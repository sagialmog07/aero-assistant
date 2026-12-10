"""Client shifts: creating them, the week's list with its "חסר" positions, changing,
cancelling and deleting them. General managers only: employees see shifts only in a
published roster.
"""

from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day, EmptyIsNone, Moment
from app.api.rostering.shifts.common import (
    find_shift,
    not_found,
)
from app.api.rostering.shifts.shapes import (
    ChangeOut,
    FreeForPositionOut,
    FreePersonOut,
    PersonToAskOut,
    ShiftOut,
    break_out,
    conflict_out,
    in_israel,
    shifts_out,
)
from app.models import (
    PROJECT_NUMBER_LENGTH,
    SHIFT_NOTES_LENGTH,
    VEHICLE_NOTE_LENGTH,
    Employee,
    SequenceType,
    ShiftType,
    Site,
    Tool,
    Vehicle,
)
from app.services import tools
from app.services import vehicles as fleet
from app.services.rostering import (
    assignments,
    available,
    shift_changes,
    shifts,
    sites,
)

router = APIRouter()

LOCATION_LENGTH = 100
MAX_CREW = 20
MAX_VEHICLES = 10


# Request bodies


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


def _vehicles(database: Session, choices: list[VehicleChoice]) -> list[Vehicle]:
    result = []
    for choice in choices:
        vehicle = database.get(Vehicle, choice.vehicle_id)
        if vehicle is None:
            raise not_found()
        result.append(vehicle)
    return result


def _vehicle_notes(choices: list[VehicleChoice]) -> dict[int, str]:
    return {choice.vehicle_id: choice.note for choice in choices if choice.note}


def _site(database: Session, site_id: int | None) -> Site | None:
    if site_id is None:
        return None
    site = database.get(Site, site_id)
    if site is None:
        raise not_found()
    return site


def _found_tool(database: Session, tool_id: int) -> Tool:
    tool = database.get(Tool, tool_id)
    if tool is None:
        raise not_found()
    return tool


def _tool(database: Session, tool_id: int | None) -> Tool | None:
    return None if tool_id is None else _found_tool(database, tool_id)


def _vehicle_twice() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "vehicle_twice")


def _cancelled() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "shift_cancelled")


def _person(employee: Employee) -> dict[str, object]:
    return {
        "employee_id": employee.id,
        "first_name": employee.first_name,
        "last_name": employee.last_name,
    }


def _blocked(blockers: shift_changes.Blockers) -> ApiError:
    """Everything in the way, at once, so the manager can deal with it and save again."""
    return ApiError(
        status.HTTP_409_CONFLICT,
        "change_blocked",
        {
            "not_certified": [_person(employee) for employee in blockers.not_certified],
            "overlapping": [
                _person(overlap.employee)
                | {
                    "shift_id": overlap.shift.id,
                    "report_at": in_israel(overlap.shift.report_at).isoformat(),
                    "end_at": in_israel(overlap.shift.end_at).isoformat(),
                }
                for overlap in blockers.overlapping
            ],
            "too_many": [
                {
                    "job_role": group.job_role,
                    "remove": group.remove,
                    "people": [_person(employee) for employee in group.people],
                }
                for group in blockers.too_many
            ],
        },
    )


# Requests


@router.get("/weeks/{week_start}/shifts")
def list_week_shifts(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> list[ShiftOut]:
    """Every shift touching the week (`week_start` is a Sunday), by report time.

    Cancelled shifts are included, marked, with their notice and workers.
    """
    if week_start.weekday() != 6:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")
    return shifts_out(database, shifts.week_shifts(database, login.employee, week_start))


@router.get("/shifts/{shift_id}")
def get_shift(shift_id: int, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    [result] = shifts_out(database, [find_shift(database, shift_id)])
    return result


@router.post("/shifts", status_code=status.HTTP_201_CREATED)
def create_shift(body: NewShift, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    shift_type = None
    if body.shift_type_id is not None:
        shift_type = database.get(ShiftType, body.shift_type_id)
        if shift_type is None:
            raise not_found()
    vehicles = _vehicles(database, body.vehicles)
    tool = _tool(database, body.tool_id)
    site = _site(database, body.site_id)
    takeoff_at, landing_at, end_at = body.takeoff_at, body.landing_at, body.end_at
    if site is not None:
        times = sites.default_times(
            site, body.report_at, takeoff_at=takeoff_at, landing_at=landing_at, end_at=end_at
        )
        takeoff_at, landing_at, end_at = times.takeoff_at, times.landing_at, times.end_at
    assert takeoff_at and landing_at and end_at  # without a site NewShift requires them
    if not body.report_at <= takeoff_at <= landing_at <= end_at or body.report_at == end_at:
        # Only possible when some times were given and the others filled from the site.
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "times_out_of_order")
    try:
        shift = shifts.create_shift(
            database,
            login.employee,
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
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except shifts.InvalidShiftError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "tool_and_crew_required") from None
    except IntegrityError:
        # The same saved vehicle twice on one shift.
        raise _vehicle_twice() from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


@router.post("/shifts/{shift_id}/cancel")
def cancel_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
    hide: Annotated[bool, Query()] = False,
) -> ShiftOut:
    """Keeps the shift, marked cancelled, and frees everyone on it. Returns how long
    before the report time it was cancelled, and who was on it. With `hide`, also takes
    it off the weekly plan, in the same transaction.
    """
    shift = find_shift(database, shift_id, version)
    shifts.cancel_shift(database, login.employee, shift)
    if hide:
        shifts.hide_shift(database, login.employee, shift)
    database.flush()
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


@router.get("/shifts/{shift_id}/free")
def free_for_shift(
    shift_id: int, login: ManagerLogin, database: DatabaseSession
) -> list[FreeForPositionOut]:
    """For a scramble shift: each empty position with who is free and qualified, best
    first, so the coordinator can ring them and then assign as usual. Nobody with a
    constraint, an absence or an overlapping shift then is listed.
    """
    shift = find_shift(database, shift_id)
    try:
        found = available.free_for_shift(database, login.employee, shift)
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    return [
        FreeForPositionOut(
            slot_id=slot.id,
            job_role=slot.job_role,
            position=slot.position,
            people=[
                FreePersonOut(
                    employee_id=c.employee.id,
                    first_name=c.employee.first_name,
                    last_name=c.employee.last_name,
                    shifts_assigned=c.assigned,
                    shifts_wanted=c.wanted,
                    short_break=c.short_break,
                )
                for c in people
            ],
        )
        for slot, people in found
    ]


@router.post("/shifts/{shift_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def hide_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Takes a cancelled shift off the weekly plan and its publication. It is kept,
    with who was on it, for their compensation.
    """
    shift = find_shift(database, shift_id, version)
    try:
        shifts.hide_shift(database, login.employee, shift)
    except shifts.ShiftNotCancelledError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_not_cancelled") from None
    database.commit()


@router.delete("/shifts/{shift_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Only for a shift nobody was ever on, such as one entered by mistake."""
    shift = find_shift(database, shift_id, version)
    try:
        shifts.delete_shift(database, login.employee, shift)
    except shifts.ShiftHasPeopleError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_has_people") from None
    database.commit()


@router.put("/shifts/{shift_id}")
def change_shift(
    shift_id: int, body: ChangedShift, login: ManagerLogin, database: DatabaseSession
) -> ChangeOut:
    """Nobody is removed automatically. A change that cannot be saved answers
    `change_blocked` with who is in the way. A change of report or end time returns
    the people to ask, and applies to both shifts of a two-tool mission.
    """
    shift = find_shift(database, shift_id, body.version)
    details = shift_changes.Details(
        **body.model_dump(exclude={"version", "tool_id", "site_id", "location", "vehicles"}),
        tool=_found_tool(database, body.tool_id),
        location=body.location or "",
        site=_site(database, body.site_id),
    )
    vehicles = None if body.vehicles is None else _vehicles(database, body.vehicles)
    if vehicles is not None:
        fleet.lock_for_use(database, vehicles)  # before the shift lock
    try:
        change = shift_changes.change_shift(database, login.employee, shift, details)
        if vehicles is not None:
            assert body.vehicles is not None
            notes = _vehicle_notes(body.vehicles)
            shift_changes.replace_vehicles(database, login.employee, shift, vehicles, notes)
    except shift_changes.ChangeBlockedError as error:
        raise _blocked(error.blockers) from None
    except shift_changes.SameToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "same_tool_in_mission") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except shift_changes.PartnerTimesError:
        raise ApiError(status.HTTP_409_CONFLICT, "partner_flight_outside_hours") from None
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    except assignments.OverlapError:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
    except IntegrityError:
        raise _vehicle_twice() from None
    result = ChangeOut(
        shifts=shifts_out(database, change.shifts),
        to_ask=[
            PersonToAskOut(
                employee_id=person.employee.id,
                first_name=person.employee.first_name,
                last_name=person.employee.last_name,
                shift_id=person.shift.id,
                conflicts=[conflict_out(entry) for entry in person.conflicts],
                short_breaks=[break_out(found) for found in person.short_breaks],
            )
            for person in change.to_ask
        ],
    )
    database.commit()
    return result


@router.put("/shifts/{shift_id}/vehicles")
def change_vehicles(
    shift_id: int, body: ChangedVehicles, login: ManagerLogin, database: DatabaseSession
) -> ShiftOut:
    """Replace the shift's list of vehicles."""
    shift = find_shift(database, shift_id, body.version)
    vehicles = _vehicles(database, body.vehicles)
    try:
        notes = _vehicle_notes(body.vehicles)
        shift_changes.replace_vehicles(database, login.employee, shift, vehicles, notes)
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    except IntegrityError:
        raise _vehicle_twice() from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result
