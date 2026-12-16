"""Sortie records: any signed-in worker writes, changes, deletes and reads (D36)."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ReadyLogin
from app.api.errors import ApiError
from app.api.inputs import Limit
from app.models import Aircraft, Employee, Sortie
from app.models.sortie import NO_AIRCRAFT_OVERLAP_CONSTRAINT, SORTIE_TEXT_LENGTH
from app.services import aircraft as aircraft_rules
from app.services import sorties as service
from app.services.inputs import Moment

router = APIRouter(tags=["sorties"])

Text = Annotated[str, Field(min_length=1, max_length=SORTIE_TEXT_LENGTH)]


class SortieFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    shift_id: Annotated[int, Field(ge=1)]
    aircraft_id: Annotated[int, Field(ge=1)]
    manager_id: Annotated[int, Field(ge=1)] | None = None
    operator_id: Annotated[int, Field(ge=1)] | None = None
    technician_id: Annotated[int, Field(ge=1)] | None = None
    takeoff_by_id: Annotated[int, Field(ge=1)] | None = None
    landing_by_id: Annotated[int, Field(ge=1)] | None = None
    payload_type: Text
    payload_serial: Text
    takeoff_at: Moment
    landing_at: Moment
    gcs_serial: Text
    antenna_type: Literal["MR", "LR"]
    antenna_serial: Text


class ChangedSortie(SortieFields):
    version: int


class SortieOut(BaseModel):
    id: int
    version: int
    shift_id: int
    aircraft_id: int
    tail_number: str
    manager_id: int | None
    manager_name: str | None
    operator_id: int | None
    operator_name: str | None
    technician_id: int | None
    technician_name: str | None
    takeoff_by_id: int | None
    takeoff_by_name: str | None
    landing_by_id: int | None
    landing_by_name: str | None
    payload_type: str
    payload_serial: str
    takeoff_at: datetime
    landing_at: datetime
    minutes: int
    gcs_serial: str
    antenna_type: str
    antenna_serial: str


class SortieList(BaseModel):
    items: list[SortieOut]
    total: int
    # Whole minutes in the air over every matching record.
    total_minutes: int


class SortieDefaults(BaseModel):
    shift_id: int | None
    manager_id: int | None
    operator_id: int | None
    technician_id: int | None


def _names(database: Session, sorties: list[Sortie]) -> dict[int, str]:
    ids = {
        person
        for sortie in sorties
        for person in (
            sortie.manager_id,
            sortie.operator_id,
            sortie.technician_id,
            sortie.takeoff_by_id,
            sortie.landing_by_id,
        )
        if person is not None
    }
    return {
        employee.id: f"{employee.first_name} {employee.last_name}"
        for employee in database.query(Employee).filter(Employee.id.in_(ids))
    }


def _out(sortie: Sortie, aircraft: Aircraft, names: dict[int, str]) -> SortieOut:
    def name(person: int | None) -> str | None:
        return None if person is None else names.get(person)

    return SortieOut(
        id=sortie.id,
        version=sortie.version,
        shift_id=sortie.shift_demand_id,
        aircraft_id=aircraft.id,
        tail_number=aircraft.tail_number,
        manager_id=sortie.manager_id,
        manager_name=name(sortie.manager_id),
        operator_id=sortie.operator_id,
        operator_name=name(sortie.operator_id),
        technician_id=sortie.technician_id,
        technician_name=name(sortie.technician_id),
        takeoff_by_id=sortie.takeoff_by_id,
        takeoff_by_name=name(sortie.takeoff_by_id),
        landing_by_id=sortie.landing_by_id,
        landing_by_name=name(sortie.landing_by_id),
        payload_type=sortie.payload_type,
        payload_serial=sortie.payload_serial,
        takeoff_at=sortie.takeoff_at,
        landing_at=sortie.landing_at,
        minutes=int((sortie.landing_at - sortie.takeoff_at).total_seconds() // 60),
        gcs_serial=sortie.gcs_serial,
        antenna_type=sortie.antenna_type,
        antenna_serial=sortie.antenna_serial,
    )


def _details(body: SortieFields) -> service.Details:
    return service.Details(**body.model_dump(exclude={"version"}))


def _refusal(error: Exception) -> ApiError:
    # Literal codes, so that the check of Hebrew messages finds them.
    if isinstance(error, aircraft_rules.RetiredAircraftError):
        return ApiError(status.HTTP_409_CONFLICT, "aircraft_retired")
    if isinstance(error, service.CancelledShiftError):
        return ApiError(status.HTTP_409_CONFLICT, "sortie_shift_cancelled")
    if isinstance(error, service.NobodyWritingError):
        return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "sortie_needs_a_crew_member")
    if isinstance(error, service.WrongPersonError):
        return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "sortie_person_role")
    if isinstance(error, service.BadTimesError):
        return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "sortie_times")
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")  # unknown shift or aircraft


def _integrity(error: IntegrityError) -> ApiError:
    if NO_AIRCRAFT_OVERLAP_CONSTRAINT in str(error.orig):
        return ApiError(status.HTTP_409_CONFLICT, "sortie_aircraft_busy")
    raise error


def _find(database: Session, sortie_id: int) -> Sortie:
    sortie = database.get(Sortie, sortie_id)
    if sortie is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return sortie


def _one(database: Session, sortie: Sortie) -> SortieOut:
    return _out(sortie, database.get_one(Aircraft, sortie.aircraft_id), _names(database, [sortie]))


class CrewMember(BaseModel):
    """What the form needs to offer a person: a name and which roles they hold. Nothing else."""

    id: int
    name: str
    is_operator: bool
    is_technician: bool
    is_shift_manager: bool


@router.get("/sorties/people")
def crew_members(login: ReadyLogin, database: DatabaseSession) -> list[CrewMember]:
    """The active employees who can be on a record, for the form's pickers."""
    people = database.scalars(
        select(Employee)
        .where(
            Employee.deactivated_at.is_(None),
            or_(Employee.is_operator, Employee.is_technician),
        )
        .order_by(Employee.first_name, Employee.last_name, Employee.id)
    )
    return [
        CrewMember(
            id=person.id,
            name=f"{person.first_name} {person.last_name}",
            is_operator=person.is_operator,
            is_technician=person.is_technician,
            is_shift_manager=person.is_shift_manager,
        )
        for person in people
    ]


@router.get("/sorties/defaults")
def sortie_defaults(
    login: ReadyLogin,
    database: DatabaseSession,
    shift_id: Annotated[int | None, Query(ge=1)] = None,
) -> SortieDefaults:
    """What the form starts with. Pass `shift_id` after the writer chose another shift."""
    found = service.defaults(database, login.employee, local_time.now(), shift_id)
    return SortieDefaults(
        shift_id=found.shift_id,
        manager_id=found.manager_id,
        operator_id=found.operator_id,
        technician_id=found.technician_id,
    )


@router.get("/sorties")
def list_sorties(
    login: ReadyLogin,
    database: DatabaseSession,
    shift_id: Annotated[int | None, Query(ge=1)] = None,
    aircraft_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Limit = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> SortieList:
    listing = service.list_sorties(
        database, shift_id=shift_id, aircraft_id=aircraft_id, limit=limit, offset=offset
    )
    names = _names(database, [sortie for sortie, _ in listing.rows])
    return SortieList(
        items=[_out(sortie, aircraft, names) for sortie, aircraft in listing.rows],
        total=listing.total,
        total_minutes=listing.total_minutes,
    )


@router.get("/sorties/{sortie_id}")
def read_sortie(sortie_id: int, login: ReadyLogin, database: DatabaseSession) -> SortieOut:
    """One record in full, for the logbook's edit form."""
    return _one(database, _find(database, sortie_id))


@router.post("/sorties", status_code=status.HTTP_201_CREATED)
def create_sortie(body: SortieFields, login: ReadyLogin, database: DatabaseSession) -> SortieOut:
    try:
        sortie = service.create_sortie(database, login.employee, _details(body))
    except (service.SortieError, aircraft_rules.RetiredAircraftError) as error:
        raise _refusal(error) from None
    except IntegrityError as error:
        raise _integrity(error) from None
    result = _one(database, sortie)
    database.commit()
    return result


@router.put("/sorties/{sortie_id}")
def change_sortie(
    sortie_id: int, body: ChangedSortie, login: ReadyLogin, database: DatabaseSession
) -> SortieOut:
    sortie = _find(database, sortie_id)
    try:
        service.update_sortie(database, sortie, _details(body), version=body.version)
    except (service.SortieError, aircraft_rules.RetiredAircraftError) as error:
        raise _refusal(error) from None
    except IntegrityError as error:
        raise _integrity(error) from None
    result = _one(database, sortie)
    database.commit()
    return result


@router.delete("/sorties/{sortie_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sortie(sortie_id: int, login: ReadyLogin, database: DatabaseSession) -> None:
    service.delete_sortie(database, _find(database, sortie_id))
    database.commit()
