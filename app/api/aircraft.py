"""Aircraft: everyone reads the list, general managers add, change and retire them."""

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.models import Aircraft, Tool
from app.services import aircraft as service
from app.services import tools
from app.services.record_inputs import AircraftFields, ChangedAircraft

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


def _out(aircraft: Aircraft, tool: Tool) -> AircraftOut:
    return AircraftOut(
        id=aircraft.id,
        version=aircraft.version,
        tool_id=tool.id,
        tool_name=tool.name,
        tool_color=tool.color,
        tail_number=aircraft.tail_number,
        retired=aircraft.retired_at is not None,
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
