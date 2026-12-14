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
from app.services import agent_access, agent_planning
from app.services.people.permissions import NotAManagerError, NotOwnerError, require_manager
from app.services.planning import (
    drafts,
    priorities,
    publication,
    roster_warnings,
    shortfalls,
    submissions,
)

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
    try:
        return await in_database(
            lambda session: work(session, session.get_one(Employee, employee_id))
        )
    except (NotAManagerError, NotOwnerError):
        raise ToolError("Only a general manager may do this.") from None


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


def a_week(text: str) -> date:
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
    # For `change_constraint`.
    id: int
    version: int
    start_at: datetime
    end_at: datetime
    reason: str
    details: str | None


class WeekPreference(BaseModel):
    # For `change_preferred_day`.
    id: int
    version: int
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
    # For `set_desired_shifts`.
    submission_version: int | None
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


class PlanPosition(RosterPosition):
    # For `employee_week`. Null when the position is missing.
    employee_id: int | None
    # For `assign_person`.
    slot_id: int | None


class PlanShift(BaseModel):
    shift_id: int
    tool: str
    # For `add_priority`.
    tool_id: int | None
    location: str
    report_at: datetime
    end_at: datetime
    cancelled: bool
    positions: list[PlanPosition]


class WeekPlan(BaseModel):
    week_start: date
    # Whether the people can already see this week.
    published: bool
    shifts: list[PlanShift]


class PersonStatus(BaseModel):
    employee_id: int
    name: str
    submitted: bool
    desired_shifts: int
    # Days with no constraint and no absence: Sunday to Thursday, then Friday and Saturday.
    open_weekdays: int
    open_weekend_days: int


class WeekStatus(BaseModel):
    week_start: date
    deadline: datetime | None
    # For `set_deadline`.
    deadline_version: int | None
    people: list[PersonStatus]


class PersonShortfall(BaseModel):
    employee_id: int
    name: str
    shifts_held: int
    contract_shifts: int
    asked_shifts: int
    reason: str
    # A manager ticked it in the app; publishing waits until everyone is ticked.
    approved: bool


class WeekShortfalls(BaseModel):
    week_start: date
    people: list[PersonShortfall]


class MissingDrivers(BaseModel):
    shift_id: int
    # How many more drivers the shift's vehicles need, by license.
    c1: int
    regular: int


class SingleDriver(BaseModel):
    shift_id: int
    license: str
    person: str


class NoLead(BaseModel):
    shift_id: int
    job_role: str
    # Could take it, but already at the number of shifts they asked for.
    could_be_asked: list[str]


class ShortRest(BaseModel):
    person: str
    first_shift_id: int
    second_shift_id: int
    minutes: int
    # "red" under 6 hours, "yellow" under 12.
    level: str


class VehicleTwice(BaseModel):
    vehicle: str
    shift_ids: list[int]


class NotSent(BaseModel):
    shift_id: int
    person: str


class WeekWarnings(BaseModel):
    week_start: date
    missing_drivers: list[MissingDrivers]
    single_drivers: list[SingleDriver]
    # A shift manager or technical lead position that nobody can take now.
    no_leads: list[NoLead]
    short_breaks: list[ShortRest]
    vehicles_twice: list[VehicleTwice]
    # On a shift although they did not send the week.
    not_sent: list[NotSent]


class Priority(BaseModel):
    # For `request_remove_priority`.
    id: int
    kind: str
    person: str | None
    # Null also when the shift was cancelled or left the week.
    shift_id: int | None
    day: date | None
    certification: str | None
    count: int | None
    met: bool
    # Why not, when not met.
    reason: str | None


class WeekPriorities(BaseModel):
    week_start: date
    priorities: list[Priority]


class Draft(BaseModel):
    # For `request_apply_draft` and `request_delete_draft`.
    id: int
    name: str
    note: str | None
    saved_by: str
    saved_at: datetime


class SavedDrafts(BaseModel):
    week_start: date
    # Newest first. Empty once the week has ended.
    drafts: list[Draft]


def _week_entries(session: Session, viewer: Employee, employee_id: int, week: date) -> MyWeek:
    view = submissions.week_view(session, viewer, employee_id, week)
    return MyWeek(
        week_start=week,
        constraints=[
            WeekConstraint(
                id=row.id,
                version=row.version,
                start_at=_local(row.start_at),
                end_at=_local(row.end_at),
                reason=row.reason,
                details=row.details,
            )
            for row in view.constraints
        ],
        preferred_days=[
            WeekPreference(id=row.id, version=row.version, day=row.day, note=row.note)
            for row in view.preferences
        ],
        absences=[
            WeekAbsence(start_at=_local(row.start_at), end_at=_local(row.end_at), reason=row.reason)
            for row in view.absences
        ],
        desired_shifts=view.manager_desired_shifts
        if view.manager_desired_shifts is not None
        else view.desired_shifts,
        contract_shifts=view.contract_shifts,
        submitted=view.submitted,
        submission_version=view.submission_version,
        deadline=None if view.deadline is None else _local(view.deadline),
        editable=view.editable,
    )


def _name(person: Employee) -> str:
    return f"{person.first_name} {person.last_name}"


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
        week = a_week(week_start)

        return await as_person(
            lambda session, employee: _week_entries(session, employee, employee.id, week)
        )

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def published_roster(week_start: str) -> PublishedRoster:
        """The roster of one week, for everybody, as the people see it in the app. Only a
        week a manager published can be read. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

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

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def week_plan(week_start: str) -> WeekPlan:
        """For general managers: a week's shifts and who is on each position, published or
        not. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> WeekPlan:
            roster = publication.plan_copy(session, employee, week)
            names = publication.names_in(session, roster)
            slots, tools_of = agent_planning.positions_of(
                session, employee, [shift["shift_id"] for shift in roster]
            )
            return WeekPlan(
                week_start=week,
                published=publication.get_publication(session, week) is not None,
                shifts=[
                    PlanShift(
                        shift_id=shift["shift_id"],
                        tool=shift["tool"],
                        tool_id=tools_of.get(shift["shift_id"]),
                        location=shift["location"],
                        report_at=datetime.fromisoformat(shift["report_at"]),
                        end_at=datetime.fromisoformat(shift["end_at"]),
                        cancelled=shift["cancelled"],
                        positions=[
                            PlanPosition(
                                job_role=position["job_role"].value,
                                position=position["position"],
                                person=names.get(position["employee_id"]),
                                employee_id=position["employee_id"],
                                slot_id=slots.get(
                                    (shift["shift_id"], position["job_role"], position["position"])
                                ),
                            )
                            for position in shift["positions"]
                        ],
                    )
                    for shift in roster
                ],
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def week_status(week_start: str) -> WeekStatus:
        """For general managers: who sent their week, how many shifts each asked for and how
        many days each left free. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> WeekStatus:
            overview = submissions.week_overview(session, employee, week)
            return WeekStatus(
                week_start=week,
                deadline=None if overview.deadline is None else _local(overview.deadline),
                deadline_version=overview.deadline_version,
                people=[
                    PersonStatus(
                        employee_id=row.employee.id,
                        name=_name(row.employee),
                        submitted=row.submitted,
                        desired_shifts=row.desired_shifts,
                        open_weekdays=row.open_days.weekdays,
                        open_weekend_days=row.open_days.weekend,
                    )
                    for row in overview.employees
                ],
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def week_shortfalls(week_start: str) -> WeekShortfalls:
        """For general managers: the people below their contract in a week, and why.
        `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> WeekShortfalls:
            found = shortfalls.week_shortfalls(session, employee, week)
            return WeekShortfalls(
                week_start=week,
                people=[
                    PersonShortfall(
                        employee_id=row.employee.id,
                        name=_name(row.employee),
                        shifts_held=row.held,
                        contract_shifts=row.contract,
                        asked_shifts=row.asked,
                        reason=row.reason.value,
                        approved=row.approval is not None,
                    )
                    for row in found
                ],
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def employee_week(employee_id: int, week_start: str) -> MyWeek:
        """For general managers: one person's constraints (with their reasons), preferred
        days, absences and requested shifts for a week. Take `employee_id` from
        `week_status`. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)
        if not 1 <= employee_id < 2**31:
            raise ToolError("There is no such person.")

        def work(session: Session, employee: Employee) -> MyWeek:
            # Asked first, so that nobody learns which ids exist by asking.
            require_manager(employee)
            if session.get(Employee, employee_id) is None:
                raise ToolError("There is no such person.")
            return _week_entries(session, employee, employee_id, week)

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def week_warnings(week_start: str) -> WeekWarnings:
        """For general managers: the warnings about a week's roster as it is now. None of
        them blocks anything. Shift ids are those of `week_plan`. `week_start` is the Sunday,
        as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> WeekWarnings:
            found = roster_warnings.week_warnings(session, employee, week)
            return WeekWarnings(
                week_start=week,
                missing_drivers=[
                    MissingDrivers(shift_id=w.shift_id, c1=w.c1, regular=w.regular)
                    for w in found.missing_drivers
                ],
                single_drivers=[
                    SingleDriver(
                        shift_id=w.shift_id, license=w.license.value, person=_name(w.employee)
                    )
                    for w in found.single_drivers
                ],
                no_leads=[
                    NoLead(
                        shift_id=w.shift_id,
                        job_role=w.job_role.value,
                        could_be_asked=[_name(person) for person in w.options],
                    )
                    for w in found.no_leads
                ],
                short_breaks=[
                    ShortRest(
                        person=_name(w.employee),
                        first_shift_id=w.first_shift_id,
                        second_shift_id=w.rest.other_shift_id,
                        minutes=int(w.rest.length.total_seconds() // 60),
                        level="red" if w.rest.level == "red" else "yellow",
                    )
                    for w in found.short_breaks
                ],
                vehicles_twice=[
                    VehicleTwice(vehicle=w.vehicle.name, shift_ids=list(w.shift_ids))
                    for w in found.vehicles_twice
                ],
                not_sent=[
                    NotSent(shift_id=w.shift_id, person=_name(w.employee)) for w in found.not_sent
                ],
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def weekly_priorities(week_start: str) -> WeekPriorities:
        """For general managers: a week's priorities, and whether the roster as it is now
        meets each one. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> WeekPriorities:
            found = priorities.week_priorities(session, employee, week)
            return WeekPriorities(
                week_start=week,
                priorities=[
                    Priority(
                        id=entry.row.id,
                        kind=entry.row.kind.value,
                        person=None if entry.employee is None else _name(entry.employee),
                        shift_id=None if entry.shift is None else entry.shift.id,
                        day=entry.row.day,
                        certification=None
                        if entry.row.certification_tool is None
                        else entry.row.certification_tool.name,
                        count=entry.row.count,
                        met=entry.met,
                        reason=None if entry.reason is None else entry.reason.value,
                    )
                    for entry in found
                ],
            )

        return await as_person(work)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def saved_drafts(week_start: str) -> SavedDrafts:
        """For general managers: the rosters saved under a name for a week. Comparing and
        applying them is done in the app. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, employee: Employee) -> SavedDrafts:
            found = drafts.week_drafts(session, employee, week)
            return SavedDrafts(
                week_start=week,
                drafts=[
                    Draft(
                        id=draft.id,
                        name=draft.name,
                        note=draft.note,
                        saved_by=_name(author),
                        saved_at=_local(draft.created_at),
                    )
                    for draft, author in found
                ],
            )

        return await as_person(work)
