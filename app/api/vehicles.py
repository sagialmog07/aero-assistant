"""Vehicles and kilometer readings: everyone reports, managers decide and keep the list."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.models import ApprovalStatus, Employee, Vehicle, VehicleKmUpdate, VehicleLicense
from app.services import vehicles
from app.services.approvals import AlreadyDecidedError

router = APIRouter(tags=["vehicles"])
managers_router = APIRouter(tags=["managers"])

NAME_LENGTH = 100
PLATE_LENGTH = 20
MAX_KM = 10_000_000

Limit = Annotated[int, Query(ge=1, le=100)]
AfterId = Annotated[int | None, Query(ge=1)]
Km = Annotated[int, Field(ge=0, le=MAX_KM)]


class VehicleDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=NAME_LENGTH)
    plate_number: str = Field(min_length=1, max_length=PLATE_LENGTH)
    license_required: VehicleLicense


class NewVehicle(VehicleDetails):
    km: Km


class ChangedVehicle(VehicleDetails):
    version: int


class VehicleOut(BaseModel):
    id: int
    version: int
    name: str
    plate_number: str
    license_required: VehicleLicense
    # The official reading, when it was reported and by whom.
    km: int | None
    updated_at: datetime | None
    updated_by: str | None


class VehiclePage(BaseModel):
    vehicles: list[VehicleOut]
    # Pass as `after_id` to get the next page. Empty on the last page.
    next_after_id: int | None


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    km: Km
    # Sent after the user answers "are you sure?" to a reading below the current one.
    confirm_lower: bool = False


class ReadingOut(BaseModel):
    id: int
    status: ApprovalStatus
    lower: bool


class PendingReading(BaseModel):
    id: int
    version: int
    vehicle_id: int
    vehicle_name: str
    km: int
    submitted_at: datetime
    submitted_by: str
    current_km: int | None
    lower: bool


class PendingPage(BaseModel):
    readings: list[PendingReading]
    next_after_id: int | None


class RemovedFrom(BaseModel):
    shift_id: int
    report_at: datetime


class RetirementResponse(BaseModel):
    # These shifts now need a vehicle to be chosen.
    removed_from_shifts: list[RemovedFrom]


def _name(employee: Employee) -> str:
    return f"{employee.first_name} {employee.last_name}"


def _vehicle(database: Session, vehicle_id: int) -> Vehicle:
    vehicle = database.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return vehicle


def _vehicles_out(database: Session, rows: list[Vehicle]) -> list[VehicleOut]:
    readings = vehicles.current_readings(database, [row.id for row in rows])
    result = []
    for row in rows:
        found = readings.get(row.id)
        result.append(
            VehicleOut(
                id=row.id,
                version=row.version,
                name=row.name,
                plate_number=row.plate_number,
                license_required=row.license_required,
                km=None if found is None else found[0].km,
                updated_at=None
                if found is None
                else found[0].submitted_at.astimezone(local_time.LOCAL_ZONE),
                updated_by=None if found is None else _name(found[1]),
            )
        )
    return result


def _page(database: Session, *, retired: bool, limit: int, after_id: int | None) -> VehiclePage:
    # One more than asked for shows whether another page exists.
    found = vehicles.fleet(database, retired=retired, limit=limit + 1, after_id=after_id)
    page = found[:limit]
    return VehiclePage(
        vehicles=_vehicles_out(database, page),
        next_after_id=page[-1].id if len(found) > limit else None,
    )


def _plate_taken(error: IntegrityError) -> ApiError:
    if "uq_vehicle_plate_number_lower" in str(error.orig):
        return ApiError(status.HTTP_409_CONFLICT, "plate_taken")
    raise error


@router.get("/vehicles")
def list_vehicles(
    login: ReadyLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> VehiclePage:
    """The vehicles in use."""
    return _page(database, retired=False, limit=limit, after_id=after_id)


@router.post("/vehicles/{vehicle_id}/km", status_code=status.HTTP_201_CREATED)
def report_km(
    vehicle_id: int, body: Reading, login: ReadyLogin, database: DatabaseSession
) -> ReadingOut:
    """A manager's reading counts at once; anyone else's waits for approval."""
    _vehicle(database, vehicle_id)
    try:
        update = vehicles.submit_km(
            database, login.employee, vehicle_id, body.km, confirm_lower=body.confirm_lower
        )
    except vehicles.LowerReadingError:
        current = vehicles.current_km(database, vehicle_id)
        assert current is not None  # a reading can only be lower than an existing one
        raise ApiError(
            status.HTTP_409_CONFLICT, "lower_reading", {"current_km": current.km}
        ) from None
    result = ReadingOut(
        id=update.id,
        status=update.status,
        lower=vehicles.is_lower_than_current(database, update),
    )
    database.commit()
    return result


@managers_router.post("/vehicles", status_code=status.HTTP_201_CREATED)
def add_vehicle(body: NewVehicle, login: ManagerLogin, database: DatabaseSession) -> VehicleOut:
    try:
        vehicle = vehicles.create_vehicle(database, login.employee, **body.model_dump())
    except IntegrityError as error:
        raise _plate_taken(error) from None
    result = _vehicles_out(database, [vehicle])[0]
    database.commit()
    return result


@managers_router.get("/vehicles/retired")
def list_retired_vehicles(
    login: ManagerLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> VehiclePage:
    return _page(database, retired=True, limit=limit, after_id=after_id)


@managers_router.put("/vehicles/{vehicle_id}")
def edit_vehicle(
    vehicle_id: int, body: ChangedVehicle, login: ManagerLogin, database: DatabaseSession
) -> VehicleOut:
    vehicle = _vehicle(database, vehicle_id)
    try:
        vehicles.update_vehicle(database, login.employee, vehicle, **body.model_dump())
    except IntegrityError as error:
        raise _plate_taken(error) from None
    result = _vehicles_out(database, [vehicle])[0]
    database.commit()
    return result


@managers_router.post("/vehicles/{vehicle_id}/retire")
def retire_vehicle(
    vehicle_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> RetirementResponse:
    vehicle = _vehicle(database, vehicle_id)
    removed = vehicles.retire(database, login.employee, vehicle, version=version)
    result = RetirementResponse(
        removed_from_shifts=[
            RemovedFrom(
                shift_id=shift.id,
                report_at=shift.report_at.astimezone(local_time.LOCAL_ZONE),
            )
            for shift in sorted(removed, key=lambda row: row.report_at)
        ]
    )
    database.commit()
    return result


@managers_router.post("/vehicles/{vehicle_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
def restore_vehicle(
    vehicle_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    vehicles.restore(database, login.employee, _vehicle(database, vehicle_id), version=version)
    database.commit()


@managers_router.get("/km-updates/pending")
def list_pending_readings(
    login: ManagerLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> PendingPage:
    found = vehicles.pending_updates(database, login.employee, limit=limit + 1, after_id=after_id)
    page = found[:limit]
    current = vehicles.current_readings(database, [vehicle.id for _, vehicle, _ in page])
    readings = []
    for update, vehicle, who in page:
        official = current[vehicle.id][0].km if vehicle.id in current else None
        readings.append(
            PendingReading(
                id=update.id,
                version=update.version,
                vehicle_id=vehicle.id,
                vehicle_name=vehicle.name,
                km=update.km,
                submitted_at=update.submitted_at.astimezone(local_time.LOCAL_ZONE),
                submitted_by=_name(who),
                current_km=official,
                lower=official is not None and update.km < official,
            )
        )
    return PendingPage(
        readings=readings,
        next_after_id=page[-1][0].id if len(found) > limit else None,
    )


def _decide(
    update_id: int,
    version: int,
    login: ManagerLogin,
    database: Session,
    decision: vehicles.Decision,
) -> None:
    update = database.get(VehicleKmUpdate, update_id)
    if update is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    if update.version != version:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    try:
        decision(database, login.employee, update)
    except AlreadyDecidedError:
        raise ApiError(status.HTTP_409_CONFLICT, "already_decided") from None
    database.commit()


@managers_router.post("/km-updates/{update_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve_reading(
    update_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    _decide(update_id, version, login, database, vehicles.approve_km)


@managers_router.post("/km-updates/{update_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_reading(
    update_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    _decide(update_id, version, login, database, vehicles.reject_km)
