"""Running the scheduler on a week: read the database, solve, save.

The algorithm itself is `app/scheduler`, which knows nothing about the database.

What a run does and does not touch:

- It fills only empty positions, of shifts that report in the week, have not started and
  were not cancelled. Every existing assignment stays, and counts toward its person.
- Drafts (shifts added after publication, not yet in the plan) are left alone by a run of the
  week. `run_shift` runs on one draft and nothing else; the people already on other shifts,
  drafts included, still count for rest and overlap.
- Everyone who is not deactivated and has a job role may be placed, general managers
  included.

Concurrency, in the order the locks are taken:

1. One advisory lock for all runs. A second run does not wait: it is refused. One lock and
   not one per week, because two neighbouring weeks share a night between them.
2. The week's shifts, shared: they cannot be changed or cancelled until the run is saved.
3. The people, as a manual assignment locks them: nobody can be assigned by hand,
   deactivated or lose a certification in the middle of a run.

The database still has the last word: if a row it protects (one person per position, no
overlap) is rejected, nothing of the run is saved.

Functions flush but do not commit. The locks are released when the caller's transaction ends.
"""

import secrets
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.config import get_settings
from app.models import (
    OVERLAP_CONSTRAINTS,
    Absence,
    Algorithm,
    Assignment,
    Employee,
    EmployeeConstraint,
    OfficeAssignment,
    PermissionRole,
    PriorityKind,
    RosterSlot,
    SchedulePriority,
    ScheduleRun,
    ShiftDemand,
)
from app.scheduler.exact import solve
from app.scheduler.problem import Period, Person, Priority, Problem, Result, Slot
from app.scheduler.rules import FULL_BREAK, certified
from app.services import audit
from app.services.messaging.roster_notices import rosters_changed
from app.services.people.permissions import require_manager
from app.services.planning.submissions import contract_of, submission_status, week_entries_for
from app.services.planning.weeks import require_week_start
from app.services.rostering.assignments import new_assignment
from app.services.rostering.draft_errors import ShiftNotDraftError

# Any fixed number: it names "the scheduler" among Postgres advisory locks.
SCHEDULER_LOCK = 0x5C4ED
# Seeds stay within what a browser's numbers hold exactly.
MAX_SEED = 2**31 - 1


class ShiftNotFoundError(Exception):
    """There is no such shift."""


class SchedulerBusyError(Exception):
    """Another run is in progress."""


class RosterChangedError(Exception):
    """The roster changed while the run was working, so nothing was saved."""


@dataclass(frozen=True)
class RunOutcome:
    run: ScheduleRun
    # People who have not sent the week, for the manager to check or set their number.
    not_submitted: list[Employee]


def run_week(
    session: Session, manager: Employee, week_start: date, seed: int | None = None
) -> RunOutcome:
    """Fill the week's empty positions. `week_start` is a Sunday."""
    require_manager(manager)
    require_week_start(week_start)
    take_scheduler_lock(session)
    seed = new_seed() if seed is None else seed
    prepared = prepare(session, week_start, seed)
    return save_run(session, manager, prepared, solve(prepared.problem))


def run_shift(
    session: Session, manager: Employee, shift_id: int, seed: int | None = None
) -> RunOutcome:
    """Fill the empty positions of one draft shift, from the people who are free for it.

    Nobody is told: a draft is not visible to workers, and the coordinator rings the people
    before adding it to the plan. Raises `ShiftNotDraftError` for any other shift, because
    changes to a shift workers can see are told to them.
    """
    require_manager(manager)
    take_scheduler_lock(session)
    shift = session.get(ShiftDemand, shift_id)
    if shift is None:
        raise ShiftNotFoundError
    if shift.draft_at is None:
        raise ShiftNotDraftError
    week_start = local_time.week_start_of(shift.report_at.astimezone(local_time.LOCAL_ZONE).date())
    seed = new_seed() if seed is None else seed
    prepared = prepare(session, week_start, seed, only_shift_id=shift_id)
    return save_run(session, manager, prepared, solve(prepared.problem))


def take_scheduler_lock(session: Session) -> None:
    """Held until the transaction ends. Refuses instead of waiting."""
    if not session.scalar(select(func.pg_try_advisory_xact_lock(SCHEDULER_LOCK))):
        raise SchedulerBusyError


def new_seed() -> int:
    return secrets.randbelow(MAX_SEED + 1)


@dataclass(frozen=True)
class Prepared:
    """A week read from the database, ready to solve."""

    week_start: date
    # Slot id to its shift and position, for every position to fill.
    empty: dict[int, tuple[ShiftDemand, RosterSlot]]
    employees: list[Employee]
    problem: Problem


def prepare(
    session: Session, week_start: date, seed: int, *, only_shift_id: int | None = None
) -> Prepared:
    """Read what the algorithm needs, locking the shifts and the people."""
    shifts = coming_shifts(session, week_start, lock=True, only_shift_id=only_shift_id)
    people = schedulable_people(session, lock=True)
    held = assignments_around(session, week_start, shifts)
    taken = {assignment.roster_slot_id for assignment in held}
    empty = {
        slot.id: (shift, slot) for shift in shifts for slot in shift.slots if slot.id not in taken
    }
    licenses = {person.id: person.driver_license.value for person in people}
    problem = Problem(
        slots=tuple(as_slot(shift, slot, held, licenses) for shift, slot in empty.values()),
        people=as_people(session, people, week_start, shifts, held),
        seed=seed,
        time_limit_seconds=get_settings().scheduler_time_limit_seconds,
        priorities=as_priorities(session, week_start, held),
    )
    return Prepared(week_start, empty, people, problem)


def save_run(session: Session, manager: Employee, prepared: Prepared, result: Result) -> RunOutcome:
    """Save a result of `prepared` as a run: its assignments, notices and the log."""
    week_start, empty, seed = prepared.week_start, prepared.empty, prepared.problem.seed
    save_assignments(session, empty, result)
    changed = {empty[slot_id][0].id: empty[slot_id][0] for slot_id in result.assignments}
    rosters_changed(session, [changed[shift_id] for shift_id in sorted(changed)])

    run = ScheduleRun(
        week_start=week_start,
        seed=seed,
        algorithm=Algorithm.EXACT,
        run_by_id=manager.id,
        ran_at=local_time.now(),
        filled_count=len(result.assignments),
        missing_count=len(result.missing),
        timed_out=result.timed_out,
        missing=missing_entries(prepared, result),
    )
    session.add(run)
    session.flush()
    audit.record(
        session,
        audit.Action.SCHEDULE_RUN,
        manager,
        audit.Subject.WEEK,
        subject_name=week_start.isoformat(),
        after={
            "run_id": run.id,
            "seed": seed,
            "filled": run.filled_count,
            "missing": run.missing_count,
        },
    )
    return RunOutcome(run=run, not_submitted=submission_status(session, week_start).missing)


def find_run(session: Session, manager: Employee, run_id: int) -> ScheduleRun | None:
    require_manager(manager)
    return session.get(ScheduleRun, run_id)


def missing_entries(prepared: Prepared, result: Result) -> list[dict[str, Any]]:
    """The positions left empty, as a run stores them."""
    suggestable = {person.id for person in prepared.employees if may_be_suggested(person)}
    empty = prepared.empty
    return [
        {
            "shift_id": empty[entry.slot_id][0].id,
            "slot_id": entry.slot_id,
            "job_role": empty[entry.slot_id][1].job_role.value,
            "position": empty[entry.slot_id][1].position,
            "reason": entry.reason,
            "options": [i for i in entry.options if i in suggestable],
        }
        for entry in result.missing
    ]


def coming_shifts(
    session: Session, week_start: date, *, lock: bool, only_shift_id: int | None = None
) -> list[ShiftDemand]:
    """The week's shifts that can still be filled, with their positions and vehicles.

    Drafts are left out, unless `only_shift_id` names one: then it is the only shift.
    With `lock`, they are locked in id order until the transaction ends.
    """
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at >= begins,
            ShiftDemand.report_at < ends,
            ShiftDemand.report_at > local_time.now(),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.id)
        .options(selectinload(ShiftDemand.slots), selectinload(ShiftDemand.vehicles))
        .execution_options(populate_existing=True)
    )
    if only_shift_id is None:
        query = query.where(ShiftDemand.draft_at.is_(None))
    else:
        query = query.where(ShiftDemand.id == only_shift_id)
    if lock:
        query = query.with_for_update(read=True)
    return list(session.scalars(query))


def schedulable_people(session: Session, *, lock: bool) -> list[Employee]:
    """Everyone who may be placed: not deactivated, with a job role."""
    query = (
        select(Employee)
        .where(
            Employee.deactivated_at.is_(None),
            Employee.is_operator | Employee.is_technician,
        )
        .order_by(Employee.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        # FOR NO KEY UPDATE, the lock `assignments.check_person` takes.
        query = query.with_for_update(key_share=True)
    return list(session.scalars(query))


def may_be_suggested(employee: Employee) -> bool:
    """Whether to offer this person to a manager as someone to ask about an empty position.
    Never a general manager (D19). A run places one only where a weekly priority names them
    (`as_people`).
    """
    return employee.permission_role != PermissionRole.MANAGER


def assignments_around(
    session: Session, week_start: date, shifts: Sequence[ShiftDemand]
) -> list[Assignment]:
    """Every assignment that can matter: the whole week's, and any close enough to one of
    the shifts to overlap it or cut its rest short.
    """
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))
    latest = max([ends, *(shift.end_at for shift in shifts)])
    query = (
        select(Assignment)
        .where(
            Assignment.start_at < latest + FULL_BREAK,
            Assignment.end_at > begins - FULL_BREAK,
        )
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query))


def office_periods_around(
    session: Session, week_start: date, shifts: Sequence[ShiftDemand]
) -> dict[int, list[Period]]:
    """Office work per employee, for the same window as `assignments_around`. It is busy
    time for the run: no overlap, and the 12 hours of rest count around it. It is not one of
    the shifts the person asked for (D39).
    """
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))
    latest = max([ends, *(shift.end_at for shift in shifts)])
    query = select(OfficeAssignment).where(
        OfficeAssignment.start_at < latest + FULL_BREAK,
        OfficeAssignment.end_at > begins - FULL_BREAK,
    )
    found: dict[int, list[Period]] = {}
    for entry in session.scalars(query):
        found.setdefault(entry.employee_id, []).append(Period(entry.start_at, entry.end_at))
    return found


def as_slot(
    shift: ShiftDemand,
    slot: RosterSlot,
    held: Sequence[Assignment],
    licenses: dict[int, str],
) -> Slot:
    """`licenses` maps employee id to driver's license."""
    return Slot(
        id=slot.id,
        shift_id=shift.id,
        role=slot.job_role.value,
        position=slot.position,
        tool=shift.tool_id,
        period=Period(shift.report_at, shift.end_at),
        day=local_day(shift.report_at),
        vehicles=tuple(vehicle.license_required.value for vehicle in shift.vehicles),
        crew_licenses=tuple(
            licenses[a.employee_id]
            for a in held
            if a.shift_demand_id == shift.id and a.employee_id in licenses
        ),
    )


def as_people(
    session: Session,
    employees: Sequence[Employee],
    week_start: date,
    shifts: Sequence[ShiftDemand],
    held: Sequence[Assignment],
) -> tuple[Person, ...]:
    """Each employee as the algorithm sees them. Their office work is busy time too.

    Constraints follow the submission rules of their own week (`week_entries_for`), so a
    shift running into the next week also respects that week. The shift count and the
    preferred days are the run week's.

    A general manager may only be placed on the shifts the run week's "person on a shift"
    priorities name them on, and their number is just enough for those (D19).
    """
    weeks = {week_start} | {
        week for shift in shifts for week in local_time.weeks_touched(shift.report_at, shift.end_at)
    }
    entries = {week: week_entries_for(session, employees, week) for week in sorted(weeks)}
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))

    named = _shifts_named_on(session, week_start)
    office = office_periods_around(session, week_start, shifts)

    result = []
    for employee in employees:
        busy = set()
        for of_week in entries.values():
            found = of_week[employee.id]
            blocking: list[EmployeeConstraint | Absence] = [*found.constraints, *found.absences]
            busy |= {Period(entry.start_at, entry.end_at) for entry in blocking}
        mine = [a for a in held if a.employee_id == employee.id]
        week = entries[week_start][employee.id]
        # A lead shared between the two shifts of a mission is one shift of work.
        already = sum(a.shared_with_id is None and begins <= a.start_at < ends for a in mine)
        cap = week.desired_shifts
        only_shifts = None
        if employee.permission_role == PermissionRole.MANAGER:
            only_shifts = frozenset(named.get(employee.id, ()))
            cap = already + len(only_shifts - {a.shift_demand_id for a in mine})
        result.append(
            Person(
                id=employee.id,
                is_operator=employee.is_operator,
                is_technician=employee.is_technician,
                flies=employee.flies,
                is_shift_manager=employee.is_shift_manager,
                is_technical_lead=employee.is_technical_lead,
                license=employee.driver_license.value,
                busy=tuple(sorted(busy, key=lambda period: (period.start, period.end))),
                booked=(
                    *(Period(a.start_at, a.end_at) for a in mine),
                    *office.get(employee.id, ()),
                ),
                booked_days=frozenset(local_day(a.start_at) for a in mine),
                preferred_days=frozenset(preference.day for preference in week.preferences),
                cap=cap,
                contract=contract_of(employee),
                already=already,
                only_shifts=only_shifts,
            )
        )
    return tuple(result)


def _shifts_named_on(session: Session, week_start: date) -> dict[int, set[int]]:
    """Employee id to the shifts the week's "person on a shift" priorities name them on."""
    query = select(SchedulePriority.employee_id, SchedulePriority.shift_demand_id).where(
        SchedulePriority.week_start == week_start,
        SchedulePriority.kind == PriorityKind.PERSON_ON_SHIFT,
    )
    found: defaultdict[int, set[int]] = defaultdict(set)
    for employee_id, shift_id in session.execute(query):
        assert employee_id is not None and shift_id is not None  # `fields_match_kind`
        found[employee_id].add(shift_id)
    return found


def local_day(moment: datetime) -> date:
    """The day in Israel time: what "Tuesday's shift" and preferred days mean."""
    return moment.astimezone(local_time.LOCAL_ZONE).date()


def as_priorities(
    session: Session, week_start: date, held: Sequence[Assignment]
) -> tuple[Priority, ...]:
    """The coordinator's priorities for the week (`services/planning/priorities.py`), as the
    algorithm sees them. For "certified people on a shift", it counts those already on it,
    deactivated people included: they still work that shift.
    """
    rows = list(
        session.scalars(
            select(SchedulePriority)
            .where(SchedulePriority.week_start == week_start)
            .order_by(SchedulePriority.id)
        )
    )
    crew_ids = {a.employee_id for a in held}
    crew = {e.id: e for e in session.scalars(select(Employee).where(Employee.id.in_(crew_ids)))}
    found = []
    for row in rows:
        already = 0
        if row.certification_tool_id is not None:
            on_shift = {a.employee_id for a in held if a.shift_demand_id == row.shift_demand_id}
            already = sum(certified(crew[e], row.certification_tool_id) for e in on_shift)
        found.append(
            Priority(
                kind=row.kind.value,
                person_id=row.employee_id,
                shift_id=row.shift_demand_id,
                day=row.day,
                certification=None
                if row.certification_tool_id is None
                else row.certification_tool_id,
                count=row.count or 0,
                already=already,
            )
        )
    return tuple(found)


def save_assignments(
    session: Session, empty: dict[int, tuple[ShiftDemand, RosterSlot]], result: Result
) -> None:
    rows = []
    for slot_id, employee_id in sorted(result.assignments.items()):
        shift, slot = empty[slot_id]
        rows.append(new_assignment(slot, shift, employee_id))
    try:
        # A nested transaction, so that a rejected row leaves the session usable.
        with session.begin_nested():
            session.add_all(rows)
    except IntegrityError as error:
        refusals = (*OVERLAP_CONSTRAINTS, "uq_assignment_roster_slot_id")
        if any(name in str(error.orig) for name in refusals):
            raise RosterChangedError from error
        raise
