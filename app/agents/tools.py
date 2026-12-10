"""What a connected agent can do. Every tool acts through a service, as one person, with
that person's permissions at that moment.
"""

from collections.abc import Callable
from datetime import datetime

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import local_time
from app.agents.provider import in_database
from app.models import Employee
from app.services import agent_access
from app.services.planning import publication

MAX_SHIFTS = 50


async def as_person[T](work: Callable[[Session, Employee], T]) -> T:
    """The one way into the database for a tool: checks the connection and its owner,
    and counts the request. Every tool goes through here.
    """
    token = get_access_token()
    if token is None or token.subject is None:
        raise ToolError("The connection is not valid.")
    grant_id = int(token.subject)

    def count(session: Session) -> int:
        return agent_access.use(session, grant_id).id

    try:
        # Counted in its own transaction, so a request that fails still counts.
        employee_id = await in_database(count)
    except agent_access.NotAllowedError:
        raise ToolError("This connection may not be used now.") from None
    except agent_access.TooManyCallsError:
        raise ToolError("Too many requests. Wait a minute and try again.") from None
    return await in_database(lambda session: work(session, session.get_one(Employee, employee_id)))


class MyShift(BaseModel):
    shift_id: int
    location: str
    tool: str
    # All times are Israel time, with their offset.
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    job_role: str
    # The shift manager of the operators, or the technical lead of the technicians.
    leads: bool


class MyShifts(BaseModel):
    shifts: list[MyShift]
    # Pass as `before` to get older shifts. Empty on the last page.
    next_before: str | None


def _local(moment: datetime) -> datetime:
    return moment.astimezone(local_time.LOCAL_ZONE)


def register(server: MCPServer) -> None:
    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def my_shifts(limit: int = 10, before: str | None = None) -> MyShifts:
        """The user's own shifts in published weeks, newest first, up to two years back.
        Times are Israel time. A shift that was not published yet is not listed.
        """
        if not 1 <= limit <= MAX_SHIFTS:
            raise ToolError(f"`limit` must be between 1 and {MAX_SHIFTS}.")
        try:
            if before is not None and len(before) > 40:
                raise ValueError(before)
            place = None if before is None else publication.place_of(before)
        except ValueError:
            raise ToolError(
                "`before` must be a `next_before` value from an earlier answer."
            ) from None

        def work(session: Session, employee: Employee) -> MyShifts:
            rows = publication.own_assignments(session, employee, limit=limit + 1, before=place)
            page = rows[:limit]
            last = page[-1][0] if len(rows) > limit else None
            return MyShifts(
                shifts=[
                    MyShift(
                        shift_id=shift.id,
                        location=shift.location,
                        tool=shift.tool.name,
                        report_at=_local(shift.report_at),
                        takeoff_at=_local(shift.takeoff_at),
                        landing_at=_local(shift.landing_at),
                        end_at=_local(shift.end_at),
                        job_role=assignment.job_role.value,
                        leads=assignment.position == 1,
                    )
                    for assignment, shift in page
                ],
                next_before=None if last is None else publication.cursor_of(last),
            )

        return await as_person(work)
