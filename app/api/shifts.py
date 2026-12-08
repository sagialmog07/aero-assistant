"""Client shifts: creating them, the week's list with its "חסר" positions, changing,
cancelling and deleting them, and removing a person from a position. General managers
only: employees see shifts only in a published roster.
"""

from datetime import datetime, timedelta
from typing import Annotated, Self

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day, EmptyIsNone, Moment
from app.local_time import LOCAL_ZONE
from app.models import (
    PROJECT_NUMBER_LENGTH,
    SHIFT_NOTES_LENGTH,
    VEHICLE_NOTE_LENGTH,
    Absence,
    Assignment,
    Employee,
    EmployeeConstraint,
    JobRole,
    JointMission,
    RosterSlot,
    SequenceType,
    ShiftDemand,
    ShiftType,
    Site,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import tools
from app.services import vehicles as fleet
from app.services.rostering import (
    assignments,
    available,
    missions,
    shift_changes,
    shifts,
    sites,
    swaps,
)
from app.services.rostering.shifts import Cancellation

router = APIRouter(tags=["managers"])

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


# Responses


class PersonOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str


class PositionOut(BaseModel):
    slot_id: int
    job_role: JobRole
    position: int  # 1 is the lead: shift manager or technical lead
    person: PersonOut | None
    missing: bool  # shown in red as "חסר"
    swap_requested: bool  # the person on it asked to be replaced


class ShiftVehicleOut(BaseModel):
    id: int
    license_required: VehicleLicense
    vehicle_id: int | None  # empty until a saved vehicle is chosen
    vehicle_name: str | None
    note: str | None


class CancelledWorkerOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    job_role: JobRole
    position: int


class CancellationOut(BaseModel):
    cancelled_at: datetime
    # How long before the report time it was cancelled, for the workers' compensation.
    # Negative if the shift had already started.
    notice_minutes: int
    # "ביטול 12" under 12 hours (or after the start), "ביטול 24" under 24, else "מבוטלת".
    label: shifts.CancelLabel
    workers: list[CancelledWorkerOut]


class ShiftOut(BaseModel):
    id: int
    version: int
    shift_type_id: int | None
    tool_id: int
    tool_name: str
    tool_color: str
    sequence_type: SequenceType
    is_scramble: bool
    site_id: int | None
    location: str
    project_number: str | None
    notes: str | None
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    joint_mission_id: int | None
    positions: list[PositionOut]
    vehicles: list[ShiftVehicleOut]
    cancellation: CancellationOut | None


class FreePersonOut(PersonOut):
    shifts_assigned: int
    shifts_wanted: int
    short_break: bool  # less than 12 hours of rest: needs the person's agreement


class FreeForPositionOut(BaseModel):
    slot_id: int
    job_role: JobRole
    position: int
    people: list[FreePersonOut]


class ConflictOut(BaseModel):
    kind: str  # "constraint" or "absence"
    start_at: datetime
    end_at: datetime
    reason: str


class ShortBreakOut(BaseModel):
    other_shift_id: int
    minutes: int
    level: str  # "red" under 6 hours, "yellow" under 12


class PersonToAskOut(PersonOut):
    shift_id: int
    # Empty when nothing is entered for that time. They still need to be asked.
    conflicts: list[ConflictOut]
    short_breaks: list[ShortBreakOut]


class ChangeOut(BaseModel):
    # The changed shift, followed by the other shift of its mission if its hours moved.
    shifts: list[ShiftOut]
    # After a change of report or end time: who the manager has to ask.
    to_ask: list[PersonToAskOut]


def _local(moment: datetime) -> datetime:
    return moment.astimezone(LOCAL_ZONE)


def _minutes(span: timedelta) -> int:
    return int(span.total_seconds() // 60)


def _people(database: Session, ids: set[int]) -> dict[int, Employee]:
    if not ids:
        return {}
    found = database.scalars(select(Employee).where(Employee.id.in_(ids)))
    return {employee.id: employee for employee in found}


def _cancellation_out(
    cancellation: Cancellation | None, people: dict[int, Employee]
) -> CancellationOut | None:
    if cancellation is None:
        return None
    return CancellationOut(
        cancelled_at=_local(cancellation.cancelled_at),
        notice_minutes=_minutes(cancellation.notice),
        label=cancellation.label,
        workers=[
            CancelledWorkerOut(
                employee_id=worker.employee_id,
                first_name=people[worker.employee_id].first_name,
                last_name=people[worker.employee_id].last_name,
                job_role=worker.job_role,
                position=worker.position,
            )
            for worker in cancellation.workers
        ],
    )


def _shifts_out(database: Session, rows: list[ShiftDemand]) -> list[ShiftOut]:
    """Built with one query per kind of row, not one per shift."""
    shift_ids = [shift.id for shift in rows]
    on_shifts = (
        list(database.scalars(select(Assignment).where(Assignment.shift_demand_id.in_(shift_ids))))
        if shift_ids
        else []
    )
    by_slot = {assignment.roster_slot_id: assignment for assignment in on_shifts}
    cancellations = shifts.cancellations_of(database, rows)
    swapping = swaps.open_slot_ids(database, shift_ids)
    person_ids = {a.employee_id for a in on_shifts} | {
        worker.employee_id
        for cancellation in cancellations.values()
        for worker in cancellation.workers
    }
    people = _people(database, person_ids)
    vehicle_ids = {v.vehicle_id for shift in rows for v in shift.vehicles if v.vehicle_id}
    vehicles = (
        {v.id: v for v in database.scalars(select(Vehicle).where(Vehicle.id.in_(vehicle_ids)))}
        if vehicle_ids
        else {}
    )

    result = []
    for shift in rows:
        positions = []
        for slot in shift.slots:
            assignment = by_slot.get(slot.id)
            person = None if assignment is None else people[assignment.employee_id]
            positions.append(
                PositionOut(
                    slot_id=slot.id,
                    job_role=slot.job_role,
                    position=slot.position,
                    person=None
                    if person is None
                    else PersonOut(
                        employee_id=person.id,
                        first_name=person.first_name,
                        last_name=person.last_name,
                    ),
                    missing=person is None and shift.cancelled_at is None,
                    swap_requested=slot.id in swapping,
                )
            )
        result.append(
            ShiftOut(
                id=shift.id,
                version=shift.version,
                shift_type_id=shift.shift_type_id,
                tool_id=shift.tool_id,
                tool_name=shift.tool.name,
                tool_color=shift.tool.color,
                sequence_type=shift.sequence_type,
                is_scramble=shift.is_scramble,
                site_id=shift.site_id,
                location=shift.location,
                project_number=shift.project_number,
                notes=shift.notes,
                report_at=_local(shift.report_at),
                takeoff_at=_local(shift.takeoff_at),
                landing_at=_local(shift.landing_at),
                end_at=_local(shift.end_at),
                joint_mission_id=shift.joint_mission_id,
                positions=positions,
                vehicles=[
                    ShiftVehicleOut(
                        id=v.id,
                        license_required=v.license_required,
                        vehicle_id=v.vehicle_id,
                        vehicle_name=None if v.vehicle_id is None else vehicles[v.vehicle_id].name,
                        note=v.note,
                    )
                    for v in shift.vehicles
                ],
                cancellation=_cancellation_out(cancellations.get(shift.id), people),
            )
        )
    return result


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def _find(database: Session, shift_id: int, version: int | None = None) -> ShiftDemand:
    shift = database.get(ShiftDemand, shift_id)
    if shift is None:
        raise _not_found()
    if version is not None and shift.version != version:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    return shift


def _vehicles(database: Session, choices: list[VehicleChoice]) -> list[Vehicle]:
    result = []
    for choice in choices:
        vehicle = database.get(Vehicle, choice.vehicle_id)
        if vehicle is None:
            raise _not_found()
        result.append(vehicle)
    return result


def _vehicle_notes(choices: list[VehicleChoice]) -> dict[int, str]:
    return {choice.vehicle_id: choice.note for choice in choices if choice.note}


def _site(database: Session, site_id: int | None) -> Site | None:
    if site_id is None:
        return None
    site = database.get(Site, site_id)
    if site is None:
        raise _not_found()
    return site


def _found_tool(database: Session, tool_id: int) -> Tool:
    tool = database.get(Tool, tool_id)
    if tool is None:
        raise _not_found()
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
                    "report_at": _local(overlap.shift.report_at).isoformat(),
                    "end_at": _local(overlap.shift.end_at).isoformat(),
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


def _conflict_out(entry: EmployeeConstraint | Absence) -> ConflictOut:
    return ConflictOut(
        kind="absence" if isinstance(entry, Absence) else "constraint",
        start_at=_local(entry.start_at),
        end_at=_local(entry.end_at),
        reason=entry.reason,
    )


def _break_out(found: assignments.ShortBreak) -> ShortBreakOut:
    return ShortBreakOut(
        other_shift_id=found.other_shift_id,
        minutes=_minutes(found.length),
        level=found.level,
    )


def _needs_confirmation(error: assignments.ConfirmationNeededError) -> ApiError:
    """Every warning at once, so that the manager confirms with the whole picture."""
    return ApiError(
        status.HTTP_409_CONFLICT,
        "needs_confirmation",
        {
            "conflicts": [
                _conflict_out(entry).model_dump(mode="json") for entry in error.conflicts
            ],
            "short_breaks": [_break_out(found).model_dump() for found in error.short_breaks],
        },
    )


def _assignment_refusal(error: Exception) -> ApiError:
    if isinstance(error, assignments.ConfirmationNeededError):
        return _needs_confirmation(error)
    if isinstance(error, assignments.CancelledShiftError):
        return ApiError(status.HTTP_409_CONFLICT, "shift_cancelled")
    if isinstance(error, assignments.DeactivatedError):
        return ApiError(status.HTTP_409_CONFLICT, "employee_deactivated")
    if isinstance(error, assignments.NotQualifiedError):
        return ApiError(status.HTTP_409_CONFLICT, "not_qualified")
    if isinstance(error, assignments.OverlapError):
        return ApiError(status.HTTP_409_CONFLICT, "overlap")
    return ApiError(status.HTTP_409_CONFLICT, "position_taken")


_ASSIGNMENT_REFUSALS = (
    assignments.ConfirmationNeededError,
    assignments.CancelledShiftError,
    assignments.DeactivatedError,
    assignments.NotQualifiedError,
    assignments.OverlapError,
    assignments.SlotTakenError,
)


def _slot(database: Session, shift: ShiftDemand, slot_id: int) -> RosterSlot:
    slot = database.get(RosterSlot, slot_id)
    if slot is None or slot.shift_demand_id != shift.id:
        raise _not_found()
    return slot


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
    return _shifts_out(database, shifts.week_shifts(database, login.employee, week_start))


@router.get("/shifts/{shift_id}")
def get_shift(shift_id: int, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    [result] = _shifts_out(database, [_find(database, shift_id)])
    return result


@router.post("/shifts", status_code=status.HTTP_201_CREATED)
def create_shift(body: NewShift, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    shift_type = None
    if body.shift_type_id is not None:
        shift_type = database.get(ShiftType, body.shift_type_id)
        if shift_type is None:
            raise _not_found()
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
    [result] = _shifts_out(database, [shift])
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
    shift = _find(database, shift_id, version)
    shifts.cancel_shift(database, login.employee, shift)
    if hide:
        shifts.hide_shift(database, login.employee, shift)
    database.flush()
    [result] = _shifts_out(database, [shift])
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
    shift = _find(database, shift_id)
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
    shift = _find(database, shift_id, version)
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
    shift = _find(database, shift_id, version)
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
    shift = _find(database, shift_id, body.version)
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
        shifts=_shifts_out(database, change.shifts),
        to_ask=[
            PersonToAskOut(
                employee_id=person.employee.id,
                first_name=person.employee.first_name,
                last_name=person.employee.last_name,
                shift_id=person.shift.id,
                conflicts=[_conflict_out(entry) for entry in person.conflicts],
                short_breaks=[_break_out(found) for found in person.short_breaks],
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
    shift = _find(database, shift_id, body.version)
    vehicles = _vehicles(database, body.vehicles)
    try:
        notes = _vehicle_notes(body.vehicles)
        shift_changes.replace_vehicles(database, login.employee, shift, vehicles, notes)
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    except IntegrityError:
        raise _vehicle_twice() from None
    [result] = _shifts_out(database, [shift])
    database.commit()
    return result


@router.delete("/shifts/{shift_id}/positions/{slot_id}/person")
def remove_person(
    shift_id: int,
    slot_id: int,
    employee_id: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> list[ShiftOut]:
    """Take a person off a position, which then shows as missing.

    `employee_id` is who the screen showed there, so that someone else who was put there
    in the meantime is not removed. Removing a lead who also leads the other shift of
    a mission removes them from both; every changed shift is returned.
    """
    shift = _find(database, shift_id)
    assignment = database.scalars(
        select(Assignment).where(
            Assignment.shift_demand_id == shift.id, Assignment.roster_slot_id == slot_id
        )
    ).first()
    if assignment is None:
        raise _not_found()
    if assignment.employee_id != employee_id:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    copies = database.scalars(
        select(Assignment.shift_demand_id).where(Assignment.shared_with_id == assignment.id)
    ).all()
    assignments.unassign(database, login.employee, assignment)
    changed = [shift, *(database.get_one(ShiftDemand, other) for other in copies)]
    result = _shifts_out(database, changed)
    database.commit()
    return result


# Putting people on shifts


class NewAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int
    # Set after the manager saw the warnings of a `needs_confirmation` answer.
    confirm_unavailable: bool = False
    # A short break needs both: the manager confirms, and records that the worker agreed.
    confirm_short_break: bool = False
    worker_agreed: bool = False


@router.post("/shifts/{shift_id}/positions/{slot_id}/person")
def assign_person(
    shift_id: int,
    slot_id: int,
    body: NewAssignment,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Put a person on an empty position.

    A constraint, absence or short break answers `needs_confirmation` with the details.
    """
    shift = _find(database, shift_id)
    slot = _slot(database, shift, slot_id)
    employee = database.get(Employee, body.employee_id)
    if employee is None:
        raise _not_found()
    try:
        assignments.assign(
            database,
            login.employee,
            slot,
            employee,
            confirm_unavailable=body.confirm_unavailable,
            confirm_short_break=body.confirm_short_break,
            worker_agreed=body.worker_agreed,
        )
    except _ASSIGNMENT_REFUSALS as error:
        raise _assignment_refusal(error) from None
    [result] = _shifts_out(database, [shift])
    database.commit()
    return result


class SharedLead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The person who already leads the other shift of the mission.
    employee_id: int
    confirm_unavailable: bool = False


@router.post("/shifts/{shift_id}/positions/{slot_id}/shared-lead")
def share_lead(
    shift_id: int,
    slot_id: int,
    body: SharedLead,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Approve the person leading the other shift of a mission to lead this one too."""
    shift = _find(database, shift_id)
    slot = _slot(database, shift, slot_id)
    original = database.scalars(
        select(Assignment)
        .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
        .where(
            Assignment.employee_id == body.employee_id,
            Assignment.shared_with_id.is_(None),
            ShiftDemand.id != shift.id,
            ShiftDemand.joint_mission_id == shift.joint_mission_id,
        )
    ).first()
    if shift.joint_mission_id is None or original is None:
        raise ApiError(status.HTTP_409_CONFLICT, "not_the_same_mission")
    try:
        missions.share_lead(
            database,
            login.employee,
            original,
            slot,
            confirm_unavailable=body.confirm_unavailable,
        )
    except missions.SharedLeadError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    except _ASSIGNMENT_REFUSALS as error:
        raise _assignment_refusal(error) from None
    [result] = _shifts_out(database, [shift])
    database.commit()
    return result


# Two-tool missions


class NewMission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shift_ids: list[int] = Field(min_length=2, max_length=2)


@router.post("/missions", status_code=status.HTTP_201_CREATED)
def link_shifts(body: NewMission, login: ManagerLogin, database: DatabaseSession) -> list[ShiftOut]:
    """Join two shifts into one mission: different tools, same report and end."""
    first, second = (_find(database, shift_id) for shift_id in body.shift_ids)
    try:
        missions.link_shifts(database, login.employee, first, second)
    except missions.InvalidMissionError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    except IntegrityError:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
    result = _shifts_out(database, [first, second])
    database.commit()
    return result


@router.delete("/missions/{mission_id}")
def unlink_shifts(
    mission_id: int, login: ManagerLogin, database: DatabaseSession
) -> list[ShiftOut]:
    """Make the two shifts ordinary again. A shared lead has to be removed first."""
    mission = database.get(JointMission, mission_id)
    if mission is None:
        raise _not_found()
    linked = list(
        database.scalars(
            select(ShiftDemand)
            .where(ShiftDemand.joint_mission_id == mission.id)
            .order_by(ShiftDemand.id)
        )
    )
    try:
        missions.unlink_shifts(database, login.employee, mission)
    except missions.SharedLeadError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    result = _shifts_out(database, linked)
    database.commit()
    return result
