"""Client shifts: creating them, the week's list with its "חסר" positions, cancelling
and deleting. General managers only: employees see shifts only in a published roster.
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Self

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    Employee,
    JobRole,
    Platform,
    ShiftDemand,
    ShiftType,
    Vehicle,
    VehicleLicense,
)
from app.services import shifts
from app.services.shifts import Cancellation

router = APIRouter(tags=["managers"])

LOCATION_LENGTH = 100
MAX_CREW = 20
MAX_VEHICLES = 10


# Request bodies


class VehicleChoice(BaseModel):
    """Either a saved vehicle, or only the license it will need (chosen later)."""

    model_config = ConfigDict(extra="forbid")

    vehicle_id: int | None = None
    license_required: VehicleLicense | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.vehicle_id is None) == (self.license_required is None):
            raise ValueError("give vehicle_id or license_required")
        return self


class NewShift(BaseModel):
    """With `shift_type_id`, the type fills platform and crew; any given here override it.

    Without it, `platform`, `operators` and `technicians` are required. Both counts
    include the lead. Without `vehicles`, the shift needs one regular and one C1 vehicle.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    shift_type_id: int | None = None
    platform: Platform | None = None
    operators: int | None = Field(default=None, ge=1, le=MAX_CREW)
    technicians: int | None = Field(default=None, ge=1, le=MAX_CREW)
    location: str = Field(min_length=1, max_length=LOCATION_LENGTH)
    report_at: AwareDatetime
    takeoff_at: AwareDatetime
    landing_at: AwareDatetime
    end_at: AwareDatetime
    vehicles: list[VehicleChoice] | None = Field(default=None, max_length=MAX_VEHICLES)

    @model_validator(mode="after")
    def _times_in_order(self) -> Self:
        if not self.report_at <= self.takeoff_at <= self.landing_at <= self.end_at:
            raise ValueError("times must be report <= takeoff <= landing <= end")
        if self.report_at == self.end_at:
            raise ValueError("a shift must last some time")
        return self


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


class ShiftVehicleOut(BaseModel):
    id: int
    license_required: VehicleLicense
    vehicle_id: int | None  # empty until a saved vehicle is chosen
    vehicle_name: str | None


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
    workers: list[CancelledWorkerOut]


class ShiftOut(BaseModel):
    id: int
    version: int
    shift_type_id: int | None
    platform: Platform
    location: str
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    joint_mission_id: int | None
    positions: list[PositionOut]
    vehicles: list[ShiftVehicleOut]
    cancellation: CancellationOut | None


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
    assignments = (
        list(database.scalars(select(Assignment).where(Assignment.shift_demand_id.in_(shift_ids))))
        if shift_ids
        else []
    )
    by_slot = {assignment.roster_slot_id: assignment for assignment in assignments}
    cancellations = {shift.id: shifts.cancellation_of(database, shift) for shift in rows}
    person_ids = {a.employee_id for a in assignments} | {
        worker.employee_id
        for cancellation in cancellations.values()
        if cancellation is not None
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
                )
            )
        result.append(
            ShiftOut(
                id=shift.id,
                version=shift.version,
                shift_type_id=shift.shift_type_id,
                platform=shift.platform,
                location=shift.location,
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
                    )
                    for v in shift.vehicles
                ],
                cancellation=_cancellation_out(cancellations[shift.id], people),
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


# Requests


@router.get("/weeks/{week_start}/shifts")
def list_week_shifts(
    week_start: date, login: ManagerLogin, database: DatabaseSession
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
    vehicles: list[Vehicle | VehicleLicense] | None = None
    if body.vehicles is not None:
        vehicles = []
        for choice in body.vehicles:
            if choice.vehicle_id is None:
                assert choice.license_required is not None
                vehicles.append(choice.license_required)
                continue
            vehicle = database.get(Vehicle, choice.vehicle_id)
            if vehicle is None:
                raise _not_found()
            vehicles.append(vehicle)
    try:
        shift = shifts.create_shift(
            database,
            login.employee,
            location=body.location,
            report_at=body.report_at,
            takeoff_at=body.takeoff_at,
            landing_at=body.landing_at,
            end_at=body.end_at,
            shift_type=shift_type,
            platform=body.platform,
            operators=body.operators,
            technicians=body.technicians,
            vehicles=vehicles,
        )
    except shifts.InvalidShiftError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "platform_and_crew_required"
        ) from None
    except IntegrityError:
        # The same saved vehicle twice on one shift.
        raise ApiError(status.HTTP_409_CONFLICT, "vehicle_twice") from None
    [result] = _shifts_out(database, [shift])
    database.commit()
    return result


@router.post("/shifts/{shift_id}/cancel")
def cancel_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Keeps the shift, marked cancelled, and frees everyone on it. Returns how long
    before the report time it was cancelled, and who was on it.
    """
    shift = _find(database, shift_id, version)
    shifts.cancel_shift(database, login.employee, shift)
    database.flush()
    [result] = _shifts_out(database, [shift])
    database.commit()
    return result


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
