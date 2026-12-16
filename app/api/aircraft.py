"""Aircraft: everyone reads the list, general managers add, change and retire them."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.models import Aircraft, Employee, Tool
from app.services import aircraft as service
from app.services import sorties, tools
from app.services.record_inputs import AircraftFields, AircraftServiceable, ChangedAircraft

router = APIRouter(tags=["aircraft"])
managers_router = APIRouter(tags=["managers"])


class AircraftOut(BaseModel):
    id: int
    version: int
    tool_id: int
    tool_name: str
    tool_color: str
    tail_number: str
    retired: bool
    serviceable: bool


def _out(aircraft: Aircraft, tool: Tool) -> AircraftOut:
    return AircraftOut(
        id=aircraft.id,
        version=aircraft.version,
        tool_id=tool.id,
        tool_name=tool.name,
        tool_color=tool.color,
        tail_number=aircraft.tail_number,
        retired=aircraft.retired_at is not None,
        serviceable=aircraft.serviceable,
    )


def _find(database: Session, aircraft_id: int) -> Aircraft:
    aircraft = database.get(Aircraft, aircraft_id)
    if aircraft is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return aircraft


def _tail_taken(error: IntegrityError) -> ApiError:
    if "uq_aircraft_tail_number_lower" in str(error.orig):
        return ApiError(status.HTTP_409_CONFLICT, "aircraft_tail_number_taken")
    raise error


def _tool_problem(error: Exception) -> ApiError:
    if isinstance(error, tools.RetiredToolError):
        return ApiError(status.HTTP_409_CONFLICT, "tool_retired")
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def _details(body: AircraftFields) -> service.Details:
    return service.Details(tool_id=body.tool_id, tail_number=body.tail_number)


@router.get("/aircraft")
def list_aircraft(
    login: ReadyLogin, database: DatabaseSession, retired: bool = False
) -> list[AircraftOut]:
    """By type, then tail number. Few enough that no paging is needed."""
    return [_out(a, t) for a, t in service.list_aircraft(database, retired=retired)]


class LogbookFlight(BaseModel):
    id: int
    shift_id: int
    site: str
    manager_name: str | None
    operator_name: str | None
    technician_name: str | None
    payload_type: str
    payload_serial: str
    takeoff_at: datetime
    landing_at: datetime
    minutes: int
    gcs_serial: str
    antenna_type: str
    antenna_serial: str


class Logbook(BaseModel):
    aircraft: AircraftOut
    page: int
    pages: int
    flights: list[LogbookFlight]
    # Whole minutes: on this page, and from the first flight to the end of this page.
    page_minutes: int
    accumulated_minutes: int


@router.get("/aircraft/{aircraft_id}/logbook")
def aircraft_logbook(
    aircraft_id: int,
    login: ReadyLogin,
    database: DatabaseSession,
    page: Annotated[int | None, Query(ge=1, le=100_000)] = None,
) -> Logbook:
    """Four flights a page, oldest first. Without `page`, the newest page."""
    aircraft = _find(database, aircraft_id)
    found = sorties.logbook_page(database, aircraft_id, page)
    ids = {
        person
        for sortie, _ in found.rows
        for person in (sortie.manager_id, sortie.operator_id, sortie.technician_id)
        if person is not None
    }
    names = {
        employee.id: f"{employee.first_name} {employee.last_name}"
        for employee in database.scalars(select(Employee).where(Employee.id.in_(ids)))
    }

    def name(person: int | None) -> str | None:
        return None if person is None else names.get(person)

    return Logbook(
        aircraft=_out(aircraft, database.get_one(Tool, aircraft.tool_id)),
        page=found.page,
        pages=found.pages,
        flights=[
            LogbookFlight(
                id=sortie.id,
                shift_id=shift.id,
                site=shift.location,
                manager_name=name(sortie.manager_id),
                operator_name=name(sortie.operator_id),
                technician_name=name(sortie.technician_id),
                payload_type=sortie.payload_type,
                payload_serial=sortie.payload_serial,
                takeoff_at=sortie.takeoff_at,
                landing_at=sortie.landing_at,
                minutes=int((sortie.landing_at - sortie.takeoff_at).total_seconds() // 60),
                gcs_serial=sortie.gcs_serial,
                antenna_type=sortie.antenna_type,
                antenna_serial=sortie.antenna_serial,
            )
            for sortie, shift in found.rows
        ],
        page_minutes=found.page_minutes,
        accumulated_minutes=found.accumulated_minutes,
    )


@router.get("/aircraft/{aircraft_id}")
def aircraft_details(aircraft_id: int, login: ReadyLogin, database: DatabaseSession) -> AircraftOut:
    aircraft = _find(database, aircraft_id)
    return _out(aircraft, database.get_one(Tool, aircraft.tool_id))


@managers_router.post("/aircraft", status_code=status.HTTP_201_CREATED)
def create_aircraft(
    body: AircraftFields, login: ManagerLogin, database: DatabaseSession
) -> AircraftOut:
    try:
        aircraft = service.create_aircraft(database, login.employee, _details(body))
    except IntegrityError as error:
        raise _tail_taken(error) from None
    except (tools.RetiredToolError, service.UnknownToolError) as error:
        raise _tool_problem(error) from None
    result = _out(aircraft, database.get_one(Tool, aircraft.tool_id))
    database.commit()
    return result


@managers_router.put("/aircraft/{aircraft_id}")
def change_aircraft(
    aircraft_id: int, body: ChangedAircraft, login: ManagerLogin, database: DatabaseSession
) -> AircraftOut:
    aircraft = _find(database, aircraft_id)
    try:
        service.update_aircraft(
            database, login.employee, aircraft, _details(body), version=body.version
        )
    except IntegrityError as error:
        raise _tail_taken(error) from None
    except (tools.RetiredToolError, service.UnknownToolError) as error:
        raise _tool_problem(error) from None
    result = _out(aircraft, database.get_one(Tool, aircraft.tool_id))
    database.commit()
    return result


@managers_router.post("/aircraft/{aircraft_id}/serviceable")
def set_aircraft_serviceable(
    aircraft_id: int, body: AircraftServiceable, login: ManagerLogin, database: DatabaseSession
) -> AircraftOut:
    """Mark the aircraft fit to fly or not. For information: nothing is blocked."""
    aircraft = _find(database, aircraft_id)
    service.set_serviceable(
        database, login.employee, aircraft, body.serviceable, version=body.version
    )
    result = _out(aircraft, database.get_one(Tool, aircraft.tool_id))
    database.commit()
    return result


@managers_router.post("/aircraft/{aircraft_id}/retire")
def retire_aircraft(
    aircraft_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> AircraftOut:
    aircraft = _find(database, aircraft_id)
    service.retire(database, login.employee, aircraft, version=version)
    result = _out(aircraft, database.get_one(Tool, aircraft.tool_id))
    database.commit()
    return result


@managers_router.post("/aircraft/{aircraft_id}/restore")
def restore_aircraft(
    aircraft_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> AircraftOut:
    aircraft = _find(database, aircraft_id)
    service.restore(database, login.employee, aircraft, version=version)
    result = _out(aircraft, database.get_one(Tool, aircraft.tool_id))
    database.commit()
    return result
