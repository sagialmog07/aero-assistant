"""Aircraft: the physical machines of each tool, told apart by tail number.

Managers add, rename and retire them; everyone may read the list. Functions flush but do
not commit: the caller decides.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import Aircraft, Employee, Tool
from app.services import audit, tools
from app.services.people.permissions import require_manager


class RetiredAircraftError(Exception):
    """A retired aircraft cannot be chosen for something new."""


@dataclass(frozen=True)
class Details:
    tool_id: int
    tail_number: str


def list_aircraft(session: Session, *, retired: bool = False) -> list[tuple[Aircraft, Tool]]:
    """By type, then tail number. Few enough that no paging is needed."""
    is_retired = Aircraft.retired_at.is_not(None) if retired else Aircraft.retired_at.is_(None)
    query = (
        select(Aircraft, Tool)
        .join(Tool, Aircraft.tool_id == Tool.id)
        .where(is_retired)
        .order_by(Tool.name, Aircraft.tail_number, Aircraft.id)
    )
    return [(aircraft, tool) for aircraft, tool in session.execute(query)]


def create_aircraft(session: Session, manager: Employee, details: Details) -> Aircraft:
    require_manager(manager)
    _use_tool(session, details.tool_id)
    aircraft = Aircraft(tool_id=details.tool_id, tail_number=details.tail_number.strip())
    session.add(aircraft)
    session.flush()
    _record(session, audit.Action.AIRCRAFT_CREATED, manager, aircraft, after=_values(aircraft))
    return aircraft


def update_aircraft(
    session: Session, manager: Employee, aircraft: Aircraft, details: Details, *, version: int
) -> None:
    require_manager(manager)
    _lock(session, aircraft, version)
    before = _values(aircraft)
    if details.tool_id != aircraft.tool_id:
        _use_tool(session, details.tool_id)
    aircraft.tool_id = details.tool_id
    aircraft.tail_number = details.tail_number.strip()
    session.flush()
    if _values(aircraft) != before:
        _record(
            session,
            audit.Action.AIRCRAFT_CHANGED,
            manager,
            aircraft,
            before=before,
            after=_values(aircraft),
        )


def retire(session: Session, manager: Employee, aircraft: Aircraft, *, version: int) -> None:
    require_manager(manager)
    _lock(session, aircraft, version)
    if aircraft.retired_at is not None:
        return
    aircraft.retired_at = local_time.now()
    aircraft.retired_by_id = manager.id
    session.flush()
    _record(session, audit.Action.AIRCRAFT_RETIRED, manager, aircraft)


def restore(session: Session, manager: Employee, aircraft: Aircraft, *, version: int) -> None:
    require_manager(manager)
    _lock(session, aircraft, version)
    if aircraft.retired_at is None:
        return
    aircraft.retired_at = None
    aircraft.retired_by_id = None
    session.flush()
    _record(session, audit.Action.AIRCRAFT_RESTORED, manager, aircraft)


def set_serviceable(
    session: Session, manager: Employee, aircraft: Aircraft, serviceable: bool, *, version: int
) -> None:
    """Mark the aircraft fit to fly or not (information only). Audited."""
    require_manager(manager)
    _lock(session, aircraft, version)
    if aircraft.serviceable == serviceable:
        return
    aircraft.serviceable = serviceable
    session.flush()
    _record(
        session,
        audit.Action.AIRCRAFT_SERVICEABLE,
        manager,
        aircraft,
        after={"serviceable": serviceable},
    )


def require_in_use(session: Session, aircraft: Aircraft) -> None:
    """Refuse a retired aircraft, for a new choice of it (a sortie record, later).

    Read again under a shared lock: a retirement happening at this moment either finishes
    first and is seen here, or waits.
    """
    session.refresh(aircraft, with_for_update={"read": True})
    if aircraft.retired_at is not None:
        raise RetiredAircraftError


def _use_tool(session: Session, tool_id: int) -> None:
    """The type must exist and still be in use. Raises `tools.RetiredToolError`."""
    tool = session.get(Tool, tool_id)
    if tool is None:
        raise UnknownToolError
    tools.require_in_use(session, tool)


class UnknownToolError(Exception):
    """No such tool."""


def _lock(session: Session, aircraft: Aircraft, version: int) -> None:
    session.refresh(aircraft, with_for_update={"key_share": True})
    if aircraft.version != version:
        raise StaleDataError("the aircraft was changed since it was read")


def _values(aircraft: Aircraft) -> dict[str, object]:
    return {"tool_id": aircraft.tool_id, "tail_number": aircraft.tail_number}


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    aircraft: Aircraft,
    *,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.AIRCRAFT,
        subject_id=aircraft.id,
        subject_name=aircraft.tail_number,
        before=before,
        after=after,
    )
