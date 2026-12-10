"""The coordinator's weekly priorities: adding, removing, and whether each is met (D18).

A priority is a wish for one week, such as "Aviv on Tuesday's shift". The scheduler uses
them at step 2 of its order of choice (`app/scheduler/priorities.py`); they never leave a
position empty and never beat covering a vehicle.

Whether each one is met, and why not, is worked out from the roster **as it is now**, like
the list of people below their contract. So it stays true after a run, a hand edit or a
cancelled shift, and nothing about it is stored. The reason is the first that applies, in
the order of `PriorityReason`.

General managers only. Functions flush but do not commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.models import (
    LEAD_POSITION,
    MAX_CERTIFIED_COUNT,
    Assignment,
    Employee,
    PriorityKind,
    SchedulePriority,
    ShiftDemand,
    Tool,
)
from app.scheduler.greedy import who_can_take
from app.scheduler.problem import Period, Slot
from app.scheduler.rules import certified, qualifies, rested
from app.services import tools
from app.services.people.permissions import require_manager
from app.services.planning import scheduling
from app.services.planning.weeks import require_week_start

# Enough for a busy week; more would be a list nobody reads.
MAX_PER_WEEK = 50


class UnknownToolError(Exception):
    """The certification names a tool that does not exist."""


class PriorityReason(StrEnum):
    """Why a priority is not met."""

    # The shift was cancelled, or moved out of the week.
    SHIFT_GONE = "shift_gone"
    # The person was deactivated or has no job role any more.
    NOT_SCHEDULABLE = "not_schedulable"
    # Person on a shift: no position on it fits their role and certifications.
    NOT_QUALIFIED = "not_qualified"
    # Person on a shift: a constraint or an approved absence covers it.
    NOT_AVAILABLE = "not_available"
    # Person on a shift: another of their shifts is too close for 12 hours of rest.
    SHORT_REST = "short_rest"
    # Person on a shift: they already hold the number of shifts they asked for.
    AT_THEIR_NUMBER = "at_their_number"
    # A position could still take them (or someone certified): assign, or run again.
    POSITION_FREE = "position_free"
    # Every position that fits is taken.
    NO_POSITION_LEFT = "no_position_left"
    # Certified people: the shift has fewer positions than the number asked for.
    TOO_FEW_POSITIONS = "too_few_positions"
    # Not on a day, or not two days in a row: someone else could take one of the
    # positions in the way. A manager can swap them by hand.
    ANOTHER_COULD_TAKE_IT = "another_could_take_it"
    # ... nobody else could, so the wish gave way to filling the position.
    NOBODY_ELSE = "nobody_else"
    # ... the shifts in the way have started, so nothing can change.
    SHIFT_STARTED = "shift_started"


class PriorityFieldsError(ValueError):
    """The fields given do not match the kind."""


class TooManyPrioritiesError(Exception):
    pass


class DuplicatePriorityError(Exception):
    pass


class PriorityNotFoundError(Exception):
    pass


class EmployeeNotSchedulableError(Exception):
    """No such person, or one who cannot be scheduled."""


class ShiftNotInWeekError(Exception):
    """No such shift, or it does not report in the week, or it was cancelled."""


class DayNotInWeekError(ValueError):
    pass


@dataclass(frozen=True)
class PriorityStatus:
    row: SchedulePriority
    employee: Employee | None
    shift: ShiftDemand | None
    created_by: Employee
    met: bool
    reason: PriorityReason | None  # only when not met


def add(
    session: Session,
    manager: Employee,
    week_start: date,
    kind: PriorityKind,
    *,
    employee_id: int | None = None,
    shift_id: int | None = None,
    day: date | None = None,
    certification_tool_id: int | None = None,
    count: int | None = None,
) -> SchedulePriority:
    require_manager(manager)
    require_week_start(week_start)
    _check_fields(kind, employee_id, shift_id, day, certification_tool_id, count)
    if employee_id is not None:
        _require_schedulable(session, employee_id)
    if shift_id is not None:
        _require_shift_in_week(session, shift_id, week_start)
    if certification_tool_id is not None:
        tool = session.get(Tool, certification_tool_id)
        if tool is None:
            raise UnknownToolError
        tools.require_in_use(session, tool)
    if day is not None and not week_start <= day < week_start + timedelta(days=7):
        raise DayNotInWeekError("the day is not in the week")
    existing = _rows(session, week_start)
    if len(existing) >= MAX_PER_WEEK:
        raise TooManyPrioritiesError
    row = SchedulePriority(
        week_start=week_start,
        kind=kind,
        employee_id=employee_id,
        shift_demand_id=shift_id,
        day=day,
        certification_tool_id=certification_tool_id,
        count=count,
        created_by_id=manager.id,
        created_at=local_time.now(),
    )
    try:
        # A nested transaction, so that a refused row leaves the session usable.
        with session.begin_nested():
            session.add(row)
    except IntegrityError as error:
        if "uq_schedule_priority_same_wish" in str(error.orig):
            raise DuplicatePriorityError from None
        raise
    return row


def remove(session: Session, manager: Employee, week_start: date, priority_id: int) -> None:
    require_manager(manager)
    require_week_start(week_start)
    row = session.get(SchedulePriority, priority_id)
    if row is None or row.week_start != week_start:
        raise PriorityNotFoundError
    session.delete(row)
    session.flush()


def week_priorities(session: Session, manager: Employee, week_start: date) -> list[PriorityStatus]:
    """Every priority of the week, oldest first, with whether it is met now and why not."""
    require_manager(manager)
    require_week_start(week_start)
    rows = _rows(session, week_start)
    if not rows:
        return []
    return _Week(session, week_start).review(rows)


def _check_fields(
    kind: PriorityKind,
    employee_id: int | None,
    shift_id: int | None,
    day: date | None,
    certification: int | None,
    count: int | None,
) -> None:
    """The same rule as the table's `fields_match_kind` check, to give a clear error."""
    given = {
        "employee": employee_id is not None,
        "shift": shift_id is not None,
        "day": day is not None,
        "certification": certification is not None,
        "count": count is not None,
    }
    needed = {
        PriorityKind.PERSON_ON_SHIFT: {"employee", "shift"},
        PriorityKind.PERSON_NOT_ON_DAY: {"employee", "day"},
        PriorityKind.CERTIFIED_ON_SHIFT: {"shift", "certification", "count"},
        PriorityKind.NOT_DAYS_IN_A_ROW: {"employee"},
    }[kind]
    if {name for name, present in given.items() if present} != needed:
        raise PriorityFieldsError(f"{kind.value} needs exactly {sorted(needed)}")
    if count is not None and not 1 <= count <= MAX_CERTIFIED_COUNT:
        raise PriorityFieldsError("count out of range")


def _require_schedulable(session: Session, employee_id: int) -> None:
    person = session.get(Employee, employee_id)
    if person is None or person.deactivated_at is not None:
        raise EmployeeNotSchedulableError
    if not (person.is_operator or person.is_technician):
        raise EmployeeNotSchedulableError


def _require_shift_in_week(session: Session, shift_id: int, week_start: date) -> None:
    shift = session.get(ShiftDemand, shift_id)
    if shift is None or shift.cancelled_at is not None:
        raise ShiftNotInWeekError
    if local_time.week_start_of(scheduling.local_day(shift.report_at)) != week_start:
        raise ShiftNotInWeekError


def _rows(session: Session, week_start: date) -> list[SchedulePriority]:
    query = (
        select(SchedulePriority)
        .where(SchedulePriority.week_start == week_start)
        .order_by(SchedulePriority.id)
    )
    return list(session.scalars(query))


class _Week:
    """The week's roster as it is now, read once, to review every priority against it."""

    def __init__(self, session: Session, week_start: date) -> None:
        self.now = local_time.now()
        query = (
            select(ShiftDemand)
            .where(
                ShiftDemand.report_at >= local_time.start_of_day(week_start),
                ShiftDemand.report_at < local_time.start_of_day(week_start + timedelta(days=7)),
                ShiftDemand.cancelled_at.is_(None),
            )
            .order_by(ShiftDemand.id)
            .options(selectinload(ShiftDemand.slots), selectinload(ShiftDemand.vehicles))
        )
        self.shifts = {shift.id: shift for shift in session.scalars(query)}
        shifts = list(self.shifts.values())
        self.held = scheduling.assignments_around(session, week_start, shifts)
        employees = scheduling.schedulable_people(session, lock=False)
        people = scheduling.as_people(session, employees, week_start, shifts, self.held)
        self.people = {person.id: person for person in people}
        taken = {a.roster_slot_id for a in self.held}
        # Positions that can still be filled: empty, on a shift that has not started.
        self.empty = [
            scheduling.as_slot(shift, slot, self.held, {})
            for shift in shifts
            if shift.report_at > self.now
            for slot in shift.slots
            if slot.id not in taken
        ]
        self.slot_of = {slot.id: (shift, slot) for shift in shifts for slot in shift.slots}
        ids = {a.employee_id for a in self.held}
        self.employees = {
            e.id: e for e in session.scalars(select(Employee).where(Employee.id.in_(ids)))
        } | {e.id: e for e in employees}
        self.session = session

    def review(self, rows: Sequence[SchedulePriority]) -> list[PriorityStatus]:
        makers = {row.created_by_id for row in rows}
        named = {row.employee_id for row in rows} - {None} - set(self.employees)
        found = self.session.scalars(select(Employee).where(Employee.id.in_(makers | named)))
        everyone = self.employees | {e.id: e for e in found}
        statuses = []
        for row in rows:
            reason = self._reason(row)
            statuses.append(
                PriorityStatus(
                    row=row,
                    employee=None if row.employee_id is None else everyone[row.employee_id],
                    shift=self.shifts.get(row.shift_demand_id or 0),
                    created_by=everyone[row.created_by_id],
                    met=reason is None,
                    reason=reason,
                )
            )
        return statuses

    def _reason(self, row: SchedulePriority) -> PriorityReason | None:
        if row.kind == PriorityKind.PERSON_ON_SHIFT:
            return self._on_shift(row)
        if row.kind == PriorityKind.CERTIFIED_ON_SHIFT:
            return self._certified(row)
        assert row.employee_id is not None
        mine = self._assignments_of(row.employee_id)
        if row.kind == PriorityKind.PERSON_NOT_ON_DAY:
            in_the_way = [a for a in mine if scheduling.local_day(a.start_at) == row.day]
        else:
            days = {scheduling.local_day(a.start_at) for a in mine}
            in_a_row = {d for d in days if d + timedelta(days=1) in days}
            in_a_row |= {d + timedelta(days=1) for d in in_a_row}
            in_the_way = [a for a in mine if scheduling.local_day(a.start_at) in in_a_row]
        return self._why_placed(row.employee_id, in_the_way) if in_the_way else None

    def _on_shift(self, row: SchedulePriority) -> PriorityReason | None:
        assert row.employee_id is not None and row.shift_demand_id is not None
        shift = self.shifts.get(row.shift_demand_id)
        if shift is None:
            return PriorityReason.SHIFT_GONE
        if any(a.employee_id == row.employee_id for a in self._crew(shift.id)):
            return None
        person = self.people.get(row.employee_id)
        if person is None:
            return PriorityReason.NOT_SCHEDULABLE
        lead = LEAD_POSITION
        if not any(
            qualifies(person, s.job_role.value, shift.tool_id, lead=s.position == lead)
            for s in shift.slots
        ):
            return PriorityReason.NOT_QUALIFIED
        period = Period(shift.report_at, shift.end_at)
        if any(busy.overlaps(period) for busy in person.busy):
            return PriorityReason.NOT_AVAILABLE
        if not all(rested(period, other) for other in person.booked):
            return PriorityReason.SHORT_REST
        if person.already >= person.cap:
            return PriorityReason.AT_THEIR_NUMBER
        open_here = [slot for slot in self.empty if slot.shift_id == shift.id]
        if any(who_can_take(slot, (person,))[0] for slot in open_here):
            return PriorityReason.POSITION_FREE
        return PriorityReason.NO_POSITION_LEFT

    def _certified(self, row: SchedulePriority) -> PriorityReason | None:
        assert row.shift_demand_id is not None and row.certification_tool_id is not None
        assert row.count is not None
        shift = self.shifts.get(row.shift_demand_id)
        if shift is None:
            return PriorityReason.SHIFT_GONE
        tool = row.certification_tool_id
        crew = {a.employee_id for a in self._crew(shift.id)}
        if sum(certified(self.employees[e], tool) for e in crew) >= row.count:
            return None
        if len(shift.slots) < row.count:
            return PriorityReason.TOO_FEW_POSITIONS
        others = tuple(p for p in self.people.values() if p.id not in crew and certified(p, tool))
        open_here = [slot for slot in self.empty if slot.shift_id == shift.id]
        if any(who_can_take(slot, others)[0] for slot in open_here):
            return PriorityReason.POSITION_FREE
        return PriorityReason.NO_POSITION_LEFT

    def _why_placed(self, employee_id: int, in_the_way: Sequence[Assignment]) -> PriorityReason:
        """The person holds positions the wish wanted them off. Could anyone take one?"""
        coming = [a for a in in_the_way if a.start_at > self.now]
        if not coming:
            return PriorityReason.SHIFT_STARTED
        others = tuple(p for p in self.people.values() if p.id != employee_id)
        for assignment in coming:
            if assignment.shared_with_id is not None:
                continue  # the second half of a shared lead goes with the first
            if who_can_take(self._as_slot(assignment), others)[0]:
                return PriorityReason.ANOTHER_COULD_TAKE_IT
        return PriorityReason.NOBODY_ELSE

    def _as_slot(self, assignment: Assignment) -> Slot:
        shift, slot = self.slot_of[assignment.roster_slot_id]
        return scheduling.as_slot(shift, slot, self.held, {})

    def _crew(self, shift_id: int) -> list[Assignment]:
        return [a for a in self.held if a.shift_demand_id == shift_id]

    def _assignments_of(self, employee_id: int) -> list[Assignment]:
        return sorted(
            (a for a in self.held if a.employee_id == employee_id), key=lambda a: a.start_at
        )
