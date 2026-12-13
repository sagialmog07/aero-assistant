"""What a connected agent can do. Every tool acts through a service, as one person, with
that person's permissions at that moment.
"""

from collections.abc import Callable
from datetime import date, datetime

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
from app.services.planning import publication, submissions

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


def _a_week(text: str) -> date:
    """A Sunday as "YYYY-MM-DD", the way the screens name a week. Anything else is refused
    in words the agent can act on, never with an internal error.
    """
    try:
        day = date.fromisoformat(text) if len(text) == 10 else None
    except ValueError:
        day = None
    if day is None or not 2000 <= day.year <= 2100 or local_time.week_start_of(day) != day:
        raise ToolError("`week_start` must be a Sunday written as YYYY-MM-DD.")
    return day


class WeekConstraint(BaseModel):
    start_at: datetime
    end_at: datetime
    reason: str
    details: str | None


class WeekPreference(BaseModel):
    day: date
    note: str | None


class WeekAbsence(BaseModel):
    start_at: datetime
    end_at: datetime
    reason: str


class MyWeek(BaseModel):
    week_start: date
    constraints: list[WeekConstraint]
    preferred_days: list[WeekPreference]
    # Approved absences only; they block scheduling without being sent.
    absences: list[WeekAbsence]
    # Null until the person (or a manager) set a number.
    desired_shifts: int | None
    contract_shifts: int
    submitted: bool
    deadline: datetime | None
    # False once the deadline passed or the week is not open for changes.
    editable: bool


class RosterPosition(BaseModel):
    job_role: str
    # 1 is the lead: the shift manager of the operators, the technical lead of the technicians.
    position: int
    # Null: the position is missing, nobody could fill it.
    person: str | None


class RosterShift(BaseModel):
    shift_id: int
    tool: str
    location: str
    report_at: datetime
    end_at: datetime
    cancelled: bool
    positions: list[RosterPosition]


class PublishedRoster(BaseModel):
    week_start: date
    shifts: list[RosterShift]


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

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def my_week(week_start: str) -> MyWeek:
        """The user's own entries for one week: constraints, preferred days, approved
        absences, the number of shifts they asked for and whether they sent the week.
        `week_start` is the Sunday of that week, as YYYY-MM-DD.
        """
        week = _a_week(week_start)

        def work(session: Session, employee: Employee) -> MyWeek:
            view = submissions.week_view(session, employee, employee.id, week)
            return MyWeek(
                week_start=week,
                constraints=[
                    WeekConstraint(
                        start_at=_local(row.start_at),
                        end_at=_local(row.end_at),
                        reason=row.reason,
                        details=row.details,
                    )
                    for row in view.constraints
                ],
                preferred_days=[
                    WeekPreference(day=row.day, note=row.note) for row in view.preferences
                ],
                absences=[
                    WeekAbsence(
                        start_at=_local(row.start_at), end_at=_local(row.end_at), reason=row.reason
                    )
                    for row in view.absences
                ],
                desired_shifts=view.manager_desired_shifts
                if view.manager_desired_shifts is not None
                else view.desired_shifts,
                contract_shifts=view.contract_shifts,
                submitted=view.submitted,
                deadline=None if view.deadline is None else _local(view.deadline),
                editable=view.editable,
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def published_roster(week_start: str) -> PublishedRoster:
        """The roster of one week, for everybody, as the people see it in the app. Only a
        week a manager published can be read. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = _a_week(week_start)

        def work(session: Session, employee: Employee) -> PublishedRoster:
            if publication.get_publication(session, week) is None:
                raise ToolError("This week was not published.")
            roster = publication.week_copy(session, week)
            names = publication.names_in(session, roster)
            return PublishedRoster(
                week_start=week,
                shifts=[
                    RosterShift(
                        shift_id=shift["shift_id"],
                        tool=shift["tool"],
                        location=shift["location"],
                        report_at=datetime.fromisoformat(shift["report_at"]),
                        end_at=datetime.fromisoformat(shift["end_at"]),
                        cancelled=shift["cancelled"],
                        positions=[
                            RosterPosition(
                                job_role=position["job_role"].value,
                                position=position["position"],
                                person=names.get(position["employee_id"]),
                            )
                            for position in shift["positions"]
                        ],
                    )
                    for shift in roster
                ],
            )

        return await as_person(work)
