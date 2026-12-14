"""Requests between people through a connected agent: absences, kilometer readings, swaps
and messages. Cancelling and approving a swap wait for approval (`action_tools.py`).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import local_time
from app.agents.tools import as_person
from app.agents.write_tools import Id, write
from app.models import Absence, Employee, ShiftDemand, Vehicle, VehicleKmUpdate
from app.services import agent_changes, calendar, vehicles
from app.services.messaging import notifications
from app.services.people.approvals import AlreadyDecidedError
from app.services.people.permissions import require_manager
from app.services.record_inputs import NewAbsence, NewSwap
from app.services.rostering import swaps


class Changed(BaseModel):
    id: int


class Entry(BaseModel):
    id: int
    version: int
    # "event" or "absence".
    kind: str
    title: str
    start_at: datetime
    end_at: datetime


class PendingAbsence(BaseModel):
    id: int
    version: int
    employee_id: int
    start_at: datetime
    end_at: datetime
    reason: str


class PendingReading(BaseModel):
    id: int
    version: int
    vehicle: str
    person: str
    km: int


class OpenSwap(BaseModel):
    id: int
    shift_id: int
    report_at: datetime
    requester: str
    mine: bool
    # For `request_approve_swap`; only a general manager sees them.
    volunteers: list[int]


class Message(BaseModel):
    id: int
    kind: str
    created_at: datetime
    read: bool


_SWAP_WORDS: dict[type[Exception], str] = {
    swaps.NotYourShiftError: "That is not your shift.",
    swaps.NotPublishedError: "The shift was not published.",
    swaps.ShiftOverError: "The shift is over.",
    swaps.AlreadyOpenError: "A swap is already open for it.",
    swaps.SwapClosedError: "The swap is closed.",
    swaps.CannotTakeError: "You cannot take this shift.",
    swaps.NotAVolunteerError: "Not a volunteer for it.",
    swaps.SharedLeadError: "The shared lead has to be removed first.",
}


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except tuple(_SWAP_WORDS) as error:
        raise ToolError(_SWAP_WORDS[type(error)]) from None
    except LookupError:
        raise ToolError("There is no such thing.") from None
    except calendar.AbsenceStartedError:
        raise ToolError("The absence already started.") from None
    except calendar.TooManyPendingError:
        raise ToolError("Too many requests are waiting for a manager.") from None
    except AlreadyDecidedError:
        raise ToolError("This was already decided.") from None
    except vehicles.LowerReadingError:
        raise ToolError(
            "The reading is lower than the current one. Send `confirm_lower` if it is right."
        ) from None
    except vehicles.RetiredVehicleError:
        raise ToolError("That vehicle is retired.") from None


def _found[Row: (Absence, VehicleKmUpdate)](
    session: Session, model: type[Row], row_id: int, version: int
) -> Row:
    row = session.get(model, row_id)
    if row is None:
        raise ToolError("There is no such thing.")
    if row.version != version:
        raise ToolError("This changed since you read it. Read it again.")
    return row


async def _change(
    name: str, work: Callable[[Session, Employee], int], *, managers_only: bool = False
) -> Changed:
    def change(session: Session, grant_id: int) -> Changed:
        made = agent_changes.act(
            session,
            grant_id,
            name,
            lambda person: work(session, person),
            managers_only=managers_only,
        )
        assert made is not None
        return Changed(id=made)

    with _refusals():
        return await write(change)


def _name(person: Employee) -> str:
    return f"{person.first_name} {person.last_name}"


def register(server: MCPServer) -> None:
    reads = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    adds = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
    changes = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(annotations=reads)
    async def calendar_entries() -> list[Entry]:
        """Coming announcements and the absences the user may see, soonest first."""

        def work(session: Session, me: Employee) -> list[Entry]:
            found = calendar.upcoming(session, me, limit=100)
            return [
                Entry(
                    id=row.id,
                    version=row.version,
                    kind="absence" if isinstance(row, Absence) else "event",
                    title=row.reason if isinstance(row, Absence) else row.title,
                    start_at=row.start_at.astimezone(local_time.LOCAL_ZONE),
                    end_at=row.end_at.astimezone(local_time.LOCAL_ZONE),
                )
                for row in found
            ]

        return await as_person(work)

    @server.tool(annotations=adds)
    async def request_absence(absence: NewAbsence) -> Changed:
        """Enter a future absence. A worker's waits for a manager; a manager may name
        `employee_id`, and it counts at once.
        """

        def work(session: Session, me: Employee) -> int:
            owner = absence.employee_id or me.id
            if owner != me.id:
                require_manager(me)
                person = session.get(Employee, owner)
                if person is None or person.deactivated_at is not None:
                    raise ToolError("There is no such person.")
            return calendar.add_absence(
                session,
                me,
                employee_id=owner,
                **absence.model_dump(exclude={"employee_id"}),
            ).id

        return await _change("absence_requested", work)

    @server.tool(annotations=reads)
    async def pending_absences() -> list[PendingAbsence]:
        """For general managers: absences waiting for a decision."""

        def work(session: Session, me: Employee) -> list[PendingAbsence]:
            return [
                PendingAbsence(
                    id=row.id,
                    version=row.version,
                    employee_id=row.employee_id,
                    start_at=row.start_at.astimezone(local_time.LOCAL_ZONE),
                    end_at=row.end_at.astimezone(local_time.LOCAL_ZONE),
                    reason=row.reason,
                )
                for row in calendar.pending_absences(session, me, limit=100)
            ]

        return await as_person(work)

    @server.tool(annotations=changes)
    async def decide_absence(absence_id: Id, version: int, approve: bool) -> Changed:
        """For general managers: approve or reject a waiting absence (`pending_absences`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, Absence, absence_id, version)
            decide = calendar.approve_absence if approve else calendar.reject_absence
            decide(session, me, found)
            return absence_id

        name = "absence_approved" if approve else "absence_rejected"
        return await _change(name, work, managers_only=True)

    @server.tool(annotations=adds)
    async def report_kilometers(vehicle_id: Id, km: int, confirm_lower: bool = False) -> Changed:
        """Report a vehicle's kilometers. A worker's reading waits for a manager."""
        if not 0 <= km <= 10_000_000:
            raise ToolError("`km` is out of range.")

        def work(session: Session, me: Employee) -> int:
            if session.get(Vehicle, vehicle_id) is None:
                raise ToolError("There is no such vehicle.")
            return vehicles.submit_km(session, me, vehicle_id, km, confirm_lower=confirm_lower).id

        return await _change("km_reported", work)

    @server.tool(annotations=reads)
    async def pending_readings() -> list[PendingReading]:
        """For general managers: kilometer readings waiting for approval."""

        def work(session: Session, me: Employee) -> list[PendingReading]:
            return [
                PendingReading(
                    id=update.id,
                    version=update.version,
                    vehicle=vehicle.name,
                    person=_name(person),
                    km=update.km,
                )
                for update, vehicle, person in vehicles.pending_updates(session, me, limit=100)
            ]

        return await as_person(work)

    @server.tool(annotations=changes)
    async def decide_reading(reading_id: Id, version: int, approve: bool) -> Changed:
        """For general managers: approve or reject a reading (`pending_readings`)."""

        def work(session: Session, me: Employee) -> int:
            found = _found(session, VehicleKmUpdate, reading_id, version)
            decide = vehicles.approve_km if approve else vehicles.reject_km
            decide(session, me, found)
            return reading_id

        name = "km_approved" if approve else "km_rejected"
        return await _change(name, work, managers_only=True)

    @server.tool(annotations=reads)
    async def open_swaps() -> list[OpenSwap]:
        """Open swap requests: for a manager all of them, otherwise the user's own and the
        ones they could take.
        """

        def work(session: Session, me: Employee) -> list[OpenSwap]:
            manager = me.permission_role.value == "manager"
            listed = []
            for request in swaps.open_requests(session):
                mine = request.requester_id == me.id
                if not (manager or mine or swaps.can_take(session, me, request)):
                    continue
                requester = session.get_one(Employee, request.requester_id)
                volunteers = swaps.volunteers_of(session, request) if manager else []
                shift = session.get_one(ShiftDemand, request.shift_demand_id)
                listed.append(
                    OpenSwap(
                        id=request.id,
                        shift_id=request.shift_demand_id,
                        report_at=shift.report_at.astimezone(local_time.LOCAL_ZONE),
                        requester=_name(requester),
                        mine=mine,
                        volunteers=[person.id for person in volunteers],
                    )
                )
            return listed

        return await as_person(work)

    @server.tool(annotations=adds)
    async def ask_for_swap(swap: NewSwap) -> Changed:
        """Ask to be replaced on the user's own published shift."""

        def work(session: Session, me: Employee) -> int:
            details = swaps.Details(suggested_id=swap.suggested_employee_id, note=swap.note)
            return swaps.ask(session, me, swap.shift_id, details).id

        return await _change("swap_asked", work)

    @server.tool(annotations=adds)
    async def volunteer_for_swap(request_id: Id) -> Changed:
        """Offer to take a shift somebody asked to be replaced on (`open_swaps`)."""

        def work(session: Session, me: Employee) -> int:
            swaps.volunteer(session, me, request_id)
            return request_id

        return await _change("swap_volunteered", work)

    @server.tool(annotations=reads)
    async def my_messages() -> list[Message]:
        """The user's own latest messages from the app."""

        def work(session: Session, me: Employee) -> list[Message]:
            return [
                Message(
                    id=row.id,
                    kind=row.kind,
                    created_at=row.created_at.astimezone(local_time.LOCAL_ZONE),
                    read=row.read_at is not None,
                )
                for row in notifications.inbox(session, me, limit=50, older_than_id=None)
            ]

        return await as_person(work)

    @server.tool(annotations=adds)
    async def mark_messages_read(up_to_id: Id) -> None:
        """Mark the user's messages up to this one as read."""

        def change(session: Session, grant_id: int) -> None:
            def work(me: Employee) -> int:
                notifications.mark_read(session, me, up_to_id)
                return up_to_id

            agent_changes.act(session, grant_id, "messages_read", work, managers_only=False)

        await write(change)
