"""People below their contract in a week, why, and a manager's approval of each (D17).

A week is published only when every person on the list is ticked. The list is computed
from the roster as it is now; only the ticks are stored. A tick holds the contract and the
assignments the manager saw, and counts only while both are the same. So every way a
roster can change (by hand, a run, a cancelled shift, a deactivation) voids the tick
without any of them having to remember to delete it.

"Below contract": someone who may be placed (not deactivated, with a job role) and holds
fewer of the week's shifts than their contract. A lead shared between the two shifts of a
mission is one shift. General managers only.

Functions flush but do not commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.models import (
    LEAD_POSITION,
    Assignment,
    ContractShortfallApproval,
    Employee,
    ShiftDemand,
)
from app.scheduler.greedy import who_can_take
from app.scheduler.problem import Period, Person
from app.scheduler.rules import qualifies, rested
from app.services import audit
from app.services.people.permissions import require_manager
from app.services.planning import scheduling
from app.services.planning.weeks import require_week_start


class Reason(StrEnum):
    """Why someone is below their contract. The first that applies, in this order."""

    # Their own number for the week, or the manager's, is below the contract.
    ASKED_FOR_FEWER = "asked_for_fewer"
    # Constraints and approved absences leave too few shifts they could work.
    NOT_AVAILABLE = "not_available"
    # An empty position could still take them: assign them, or run the scheduler.
    POSITION_FREE = "position_free"
    NO_POSITION_LEFT = "no_position_left"


class ShortfallChangedError(Exception):
    """What the manager ticked is no longer how things are."""


class ShortfallsNotApprovedError(Exception):
    def __init__(self, waiting: int) -> None:
        super().__init__("people below their contract are waiting for approval")
        self.waiting = waiting


@dataclass(frozen=True)
class Approval:
    by: Employee
    row: ContractShortfallApproval


@dataclass(frozen=True)
class Shortfall:
    employee: Employee
    held: int
    contract: int
    asked: int  # the week's number: their own, else the manager's, else the contract
    reason: Reason
    assignment_ids: tuple[int, ...]  # what a tick is compared with
    approval: Approval | None = None  # only one that still matches


def week_shortfalls(session: Session, manager: Employee, week_start: date) -> list[Shortfall]:
    """`week_start` is a Sunday. Ordered by name."""
    require_manager(manager)
    require_week_start(week_start)
    return _find(session, week_start, lock=False)


def approve(
    session: Session,
    manager: Employee,
    week_start: date,
    employee_id: int,
    *,
    contract: int,
    assignment_ids: Sequence[int],
) -> None:
    """Tick one person. `contract` and `assignment_ids` are what the manager was shown."""
    require_manager(manager)
    require_week_start(week_start)
    # The lock a manual assignment takes, so the person's shifts hold still meanwhile, and
    # two managers ticking the same person take turns.
    session.get(Employee, employee_id, with_for_update={"key_share": True})
    found = next(
        (s for s in _find(session, week_start, lock=False) if s.employee.id == employee_id),
        None,
    )
    seen = (contract, tuple(sorted(assignment_ids)))
    if found is None or (found.contract, found.assignment_ids) != seen:
        raise ShortfallChangedError
    values = {
        "contract": found.contract,
        "assignment_ids": list(found.assignment_ids),
        "approved_by_id": manager.id,
        "approved_at": local_time.now(),
    }
    row = insert(ContractShortfallApproval).values(
        week_start=week_start, employee_id=employee_id, **values
    )
    session.execute(
        row.on_conflict_do_update(
            index_elements=[
                ContractShortfallApproval.week_start,
                ContractShortfallApproval.employee_id,
            ],
            set_=values,
        )
    )
    _record(
        session,
        audit.Action.SHORTFALL_APPROVED,
        manager,
        week_start,
        found.employee,
        {"held": found.held, "contract": found.contract, "reason": found.reason.value},
    )


def remove_approval(
    session: Session, manager: Employee, week_start: date, employee_id: int
) -> None:
    """Untick. Nothing happens if the person was not ticked."""
    require_manager(manager)
    require_week_start(week_start)
    removed = session.scalar(
        delete(ContractShortfallApproval)
        .where(
            ContractShortfallApproval.week_start == week_start,
            ContractShortfallApproval.employee_id == employee_id,
        )
        .returning(ContractShortfallApproval.id)
    )
    if removed is not None:
        person = session.get_one(Employee, employee_id)
        _record(session, audit.Action.SHORTFALL_APPROVAL_REMOVED, manager, week_start, person, {})


def require_all_approved(session: Session, week_start: date) -> None:
    """For publishing. Locks the week's shifts and the people until the transaction ends,
    so that the roster cannot change between this check and the copy that is published.
    """
    waiting = sum(found.approval is None for found in _find(session, week_start, lock=True))
    if waiting:
        raise ShortfallsNotApprovedError(waiting)


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    week_start: date,
    person: Employee,
    values: dict[str, object],
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.ROSTER,
        subject_name=f"{week_start.isoformat()} {person.first_name} {person.last_name}",
        after={"employee_id": person.id, **values},
    )


def _find(session: Session, week_start: date, *, lock: bool) -> list[Shortfall]:
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at >= local_time.start_of_day(week_start),
            ShiftDemand.report_at < local_time.start_of_day(week_start + timedelta(days=7)),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.id)
        .options(selectinload(ShiftDemand.slots), selectinload(ShiftDemand.vehicles))
        .execution_options(populate_existing=True)
    )
    if lock:
        # Shifts before people, the order in which a run and a manual edit lock them.
        query = query.with_for_update(read=True)
    shifts = list(session.scalars(query))
    employees = scheduling.schedulable_people(session, lock=lock)
    held = scheduling.assignments_around(session, week_start, shifts)
    people = scheduling.as_people(session, employees, week_start, shifts, held)
    below = [person for person in people if person.already < person.contract]
    if not below:
        return []

    by_id = {employee.id: employee for employee in employees}
    taken = {assignment.roster_slot_id for assignment in held}
    now = local_time.now()
    # Positions that can still be filled: empty, on a shift that has not started.
    empty = [
        scheduling.as_slot(shift, slot, held, {})
        for shift in shifts
        if shift.report_at > now
        for slot in shift.slots
        if slot.id not in taken
    ]
    own = _own_assignments(held, week_start)
    ticks = _ticks(session, week_start)

    found = []
    for person in below:
        if person.cap < person.contract:
            reason = Reason.ASKED_FOR_FEWER
        elif _constraints_cost_shifts(person, shifts):
            reason = Reason.NOT_AVAILABLE
        elif any(who_can_take(slot, (person,))[0] for slot in empty):
            reason = Reason.POSITION_FREE
        else:
            reason = Reason.NO_POSITION_LEFT
        entry = Shortfall(
            employee=by_id[person.id],
            held=person.already,
            contract=person.contract,
            asked=person.cap,
            reason=reason,
            assignment_ids=own.get(person.id, ()),
        )
        tick = ticks.get(person.id)
        if tick is not None:
            seen = (tick.row.contract, tuple(tick.row.assignment_ids))
            if seen == (entry.contract, entry.assignment_ids):
                entry = replace(entry, approval=tick)
        found.append(entry)
    return sorted(found, key=lambda s: (s.employee.first_name, s.employee.last_name, s.employee.id))


def _own_assignments(held: Sequence[Assignment], week_start: date) -> dict[int, tuple[int, ...]]:
    """Each person's assignments on shifts that report in the week, shared leads included."""
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))
    own: dict[int, list[int]] = {}
    for row in sorted(held, key=lambda a: a.id):
        if begins <= row.start_at < ends:
            own.setdefault(row.employee_id, []).append(row.id)
    return {employee_id: tuple(ids) for employee_id, ids in own.items()}


def _ticks(session: Session, week_start: date) -> dict[int, Approval]:
    query = (
        select(ContractShortfallApproval, Employee)
        .join(Employee, Employee.id == ContractShortfallApproval.approved_by_id)
        .where(ContractShortfallApproval.week_start == week_start)
        .execution_options(populate_existing=True)
    )
    return {row.employee_id: Approval(by, row) for row, by in session.execute(query)}


def _constraints_cost_shifts(person: Person, shifts: Sequence[ShiftDemand]) -> bool:
    """Whether constraints and absences leave the person fewer shifts than their contract,
    out of those the week had for them. A week with too few shifts is not their doing.
    """
    qualified = [
        Period(shift.report_at, shift.end_at)
        for shift in shifts
        if any(
            qualifies(
                person,
                slot.job_role.value,
                shift.tool_id,
                lead=slot.position == LEAD_POSITION,
            )
            for slot in shift.slots
        )
    ]
    free = [p for p in qualified if not any(busy.overlaps(p) for busy in person.busy)]
    return _most_together(free) < min(person.contract, _most_together(qualified))


def _most_together(periods: Sequence[Period]) -> int:
    """The most of these shifts one person could work, with full rest between them.
    Taking whichever ends first, each time, gives the largest possible number.
    """
    last: Period | None = None
    count = 0
    for period in sorted(periods, key=lambda p: (p.end, p.start)):
        if last is None or rested(period, last):
            last, count = period, count + 1
    return count
