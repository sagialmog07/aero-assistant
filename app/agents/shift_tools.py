"""A general manager's shifts through a connected agent. Cancelling, hiding, deleting and
unlinking wait for approval (`action_tools.py`).
"""

from collections.abc import Iterator
from contextlib import contextmanager

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.write_tools import Id, write
from app.models import Employee, ShiftDemand
from app.services import agent_changes
from app.services import tools as tool_rules
from app.services.rostering import assignments, missions, shift_changes, shift_inputs, shifts
from app.services.rostering.shift_inputs import (
    ChangedShift,
    ChangedVehicles,
    NewShift,
    VehicleChoice,
)


class Changed(BaseModel):
    id: int


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except shift_changes.ChangeBlockedError as error:
        found = error.blockers
        raise ToolError(
            "People are in the way: "
            f"{len(found.not_certified)} not certified, {len(found.overlapping)} overlapping, "
            f"{len(found.too_many)} crew groups too full. Remove or move them first."
        ) from None
    except shift_inputs.UnknownThingError:
        raise ToolError("There is no such shift type, tool, site or vehicle.") from None
    except shift_inputs.TimesOutOfOrderError:
        raise ToolError("Times must be report <= takeoff <= landing <= end.") from None
    except tool_rules.RetiredToolError:
        raise ToolError("That tool is retired.") from None
    except shifts.InvalidShiftError:
        raise ToolError("Give a shift type, or the tool and both crew numbers.") from None
    except shift_changes.SameToolError:
        raise ToolError("The two shifts of a mission need different tools.") from None
    except shift_changes.PartnerTimesError:
        raise ToolError("The other shift's flight would fall outside these hours.") from None
    except assignments.CancelledShiftError:
        raise ToolError("The shift was cancelled.") from None
    except assignments.OverlapError:
        raise ToolError("This changed since you read it. Read it again.") from None
    except missions.InvalidMissionError as error:
        raise ToolError(f"These shifts cannot be one mission: {error.code}.") from None
    except IntegrityError:
        raise ToolError("The same vehicle twice, or the data changed meanwhile.") from None


def _shift(session: Session, shift_id: int, version: int | None = None) -> ShiftDemand:
    shift = session.get(ShiftDemand, shift_id)
    if shift is None:
        raise ToolError("There is no such shift.")
    if version is not None and shift.version != version:
        raise ToolError("This changed since you read it. Call `shift_details` again.")
    return shift


def register(server: MCPServer) -> None:
    adds = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
    changes = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(annotations=adds)
    async def create_shift(shift: NewShift) -> Changed:
        """For general managers: add a shift. Times are ISO 8601 with a time zone offset."""

        def change(session: Session, grant_id: int) -> Changed:
            def work(person: Employee) -> int:
                return shift_inputs.create(session, person, shift).id

            made = agent_changes.act(session, grant_id, "shift_created", work)
            assert made is not None
            return Changed(id=made)

        with _refusals():
            return await write(change)

    @server.tool(annotations=changes)
    async def change_shift(shift_id: Id, shift: ChangedShift) -> None:
        """For general managers: replace a shift's details. Read `shift_details` first and
        send every field, with its `version`.
        """

        def change(session: Session, grant_id: int) -> None:
            def work(person: Employee) -> int:
                found = _shift(session, shift_id, shift.version)
                shift_inputs.change(session, person, found, shift)
                return shift_id

            agent_changes.act(session, grant_id, "shift_changed", work)

        with _refusals():
            await write(change)

    @server.tool(annotations=changes)
    async def set_shift_vehicles(shift_id: Id, version: int, vehicles: list[VehicleChoice]) -> None:
        """For general managers: replace the list of a shift's vehicles."""
        wanted = ChangedVehicles(version=version, vehicles=vehicles)

        def change(session: Session, grant_id: int) -> None:
            def work(person: Employee) -> int:
                found = _shift(session, shift_id, version)
                shift_inputs.set_vehicles(session, person, found, wanted.vehicles)
                return shift_id

            agent_changes.act(session, grant_id, "shift_vehicles_changed", work)

        with _refusals():
            await write(change)

    @server.tool(annotations=adds)
    async def link_shifts(first_shift_id: Id, second_shift_id: Id) -> Changed:
        """For general managers: make two shifts one two-tool mission."""

        def change(session: Session, grant_id: int) -> Changed:
            def work(person: Employee) -> int:
                first, second = _shift(session, first_shift_id), _shift(session, second_shift_id)
                return missions.link_shifts(session, person, first, second).id

            made = agent_changes.act(session, grant_id, "shifts_linked", work)
            assert made is not None
            return Changed(id=made)

        with _refusals():
            return await write(change)
