"""A general manager's settings through a connected agent: sites, tools, vehicles, shift
types and calendar events. Retiring and deleting wait for approval (`action_tools.py`).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.write_tools import Id, write
from app.models import CalendarEvent, Employee, ShiftType, Site, Tool, Vehicle
from app.services import agent_changes, calendar, vehicles
from app.services import tools as tool_rules
from app.services.record_inputs import (
    ChangedEvent,
    ChangedShiftType,
    ChangedSite,
    ChangedTool,
    ChangedVehicle,
    EventFields,
    NewVehicle,
    ShiftTypeFields,
    SiteFields,
    ToolFields,
)
from app.services.rostering import shift_types, sites


class Changed(BaseModel):
    id: int


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except tool_rules.RetiredToolError:
        raise ToolError("That tool is retired.") from None
    except shift_types.NameTakenError:
        raise ToolError("That name is taken.") from None
    except IntegrityError:
        raise ToolError("That name or plate number is taken, or it changed meanwhile.") from None


def _found[Row: (CalendarEvent, ShiftType, Site, Tool, Vehicle)](
    session: Session, model: type[Row], row_id: int, version: int | None = None
) -> Row:
    row = session.get(model, row_id)
    if row is None:
        raise ToolError("There is no such thing.")
    if version is not None and row.version != version:
        raise ToolError("This changed since you read it. Read it again.")
    return row


async def _change(name: str, work: Callable[[Session, Employee], int]) -> Changed:
    def change(session: Session, grant_id: int) -> Changed:
        made = agent_changes.act(session, grant_id, name, lambda person: work(session, person))
        assert made is not None
        return Changed(id=made)

    with _refusals():
        return await write(change)


def _site_details(fields: SiteFields) -> sites.Details:
    return sites.Details(**fields.model_dump(exclude={"version"}))


def _type_fields(session: Session, fields: ShiftTypeFields) -> dict[str, object]:
    values = fields.model_dump(exclude={"version", "tool_id"})
    return values | {"tool": _found(session, Tool, fields.tool_id)}


def register(server: MCPServer) -> None:
    adds = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
    changes = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(annotations=adds)
    async def create_site(site: SiteFields) -> Changed:
        """For general managers: add a site."""
        return await _change(
            "site_created",
            lambda s, me: sites.create_site(s, me, _site_details(site)).id,
        )

    @server.tool(annotations=changes)
    async def change_site(site_id: Id, site: ChangedSite) -> Changed:
        """For general managers: replace a site's details (`list_sites`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, Site, site_id)
            sites.update_site(session, me, found, _site_details(site), version=site.version)
            return site_id

        return await _change("site_changed", work)

    @server.tool(annotations=changes)
    async def restore_site(site_id: Id, version: int) -> Changed:
        """For general managers: take a retired site back into use."""

        def work(session: Session, me: Employee) -> int:
            sites.restore(session, me, _found(session, Site, site_id), version=version)
            return site_id

        return await _change("site_restored", work)

    @server.tool(annotations=adds)
    async def create_tool(tool: ToolFields) -> Changed:
        """For general managers: add a tool that shifts fly with."""
        return await _change(
            "tool_created",
            lambda s, me: tool_rules.create_tool(s, me, tool_rules.Details(**tool.model_dump())).id,
        )

    @server.tool(annotations=changes)
    async def change_tool(tool_id: Id, tool: ChangedTool) -> Changed:
        """For general managers: replace a tool's name and color (`list_tools`)."""

        def work(session: Session, me: Employee) -> int:
            details = tool_rules.Details(name=tool.name, color=tool.color)
            found = _found(session, Tool, tool_id)
            tool_rules.update_tool(session, me, found, details, version=tool.version)
            return tool_id

        return await _change("tool_changed", work)

    @server.tool(annotations=changes)
    async def restore_tool(tool_id: Id, version: int) -> Changed:
        """For general managers: take a retired tool back into use."""

        def work(session: Session, me: Employee) -> int:
            tool_rules.restore(session, me, _found(session, Tool, tool_id), version=version)
            return tool_id

        return await _change("tool_restored", work)

    @server.tool(annotations=adds)
    async def add_vehicle(vehicle: NewVehicle) -> Changed:
        """For general managers: add a vehicle with its current kilometers."""
        return await _change(
            "vehicle_added",
            lambda s, me: vehicles.create_vehicle(s, me, **vehicle.model_dump()).id,
        )

    @server.tool(annotations=changes)
    async def change_vehicle(vehicle_id: Id, vehicle: ChangedVehicle) -> Changed:
        """For general managers: replace a vehicle's details (`list_vehicles`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, Vehicle, vehicle_id)
            vehicles.update_vehicle(session, me, found, **vehicle.model_dump())
            return vehicle_id

        return await _change("vehicle_changed", work)

    @server.tool(annotations=changes)
    async def restore_vehicle(vehicle_id: Id, version: int) -> Changed:
        """For general managers: take a retired vehicle back into use."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, Vehicle, vehicle_id)
            vehicles.restore(session, me, found, version=version)
            return vehicle_id

        return await _change("vehicle_restored", work)

    @server.tool(annotations=adds)
    async def create_shift_type(shift_type: ShiftTypeFields) -> Changed:
        """For general managers: add a named template for new shifts."""
        return await _change(
            "shift_type_created",
            lambda s, me: shift_types.create_type(s, me, **_type_fields(s, shift_type)).id,  # type: ignore[arg-type]
        )

    @server.tool(annotations=changes)
    async def change_shift_type(type_id: Id, shift_type: ChangedShiftType) -> Changed:
        """For general managers: replace a shift type (`list_shift_types`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, ShiftType, type_id, shift_type.version)
            fields = _type_fields(session, shift_type)
            shift_types.update_type(session, me, found, **fields)  # type: ignore[arg-type]
            return type_id

        return await _change("shift_type_changed", work)

    @server.tool(annotations=adds)
    async def add_event(event: EventFields) -> Changed:
        """For general managers: add a calendar announcement everyone sees."""
        return await _change(
            "event_added",
            lambda s, me: calendar.add_event(s, me, **event.model_dump()).id,
        )

    @server.tool(annotations=changes)
    async def change_event(event_id: Id, event: ChangedEvent) -> Changed:
        """For general managers: replace a calendar announcement (`calendar_entries`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, CalendarEvent, event_id, event.version)
            calendar.update_event(session, me, found, **event.model_dump(exclude={"version"}))
            return event_id

        return await _change("event_changed", work)
