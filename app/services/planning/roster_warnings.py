"""Warnings about a week's roster, for the manager. None of them blocks anything.

Computed from the roster as it is now, so they follow manual changes and nothing has to
be stored or kept up to date. "The week" is the shifts that report in it and were not
cancelled. General managers only.

- Missing drivers: each vehicle needs its own driver (red).
- Single driver: only one person on the shift can drive a vehicle type, and will drive it
  all (a small notice).
- No lead: an empty shift manager or technical lead position that nobody can take now.
- Short breaks: under 12 hours between two shifts of one person (red under 6). They exist
  only where a manager approved them or moved a shift's hours.
- Vehicle booked twice: one vehicle on two shifts that overlap.
- Not sent: a worker is on a shift although they did not send that week.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import combinations, pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.models import (
    LEAD_POSITION,
    Assignment,
    Employee,
    JobRole,
    ShiftDemand,
    Vehicle,
    VehicleLicense,
)
from app.scheduler.greedy import who_can_take
from app.scheduler.rules import FULL_BREAK, can_drive, driver_shortage
from app.services.people.permissions import require_manager
from app.services.planning import scheduling
from app.services.planning.submissions import submission_status
from app.services.planning.weeks import require_week_start
from app.services.rostering.assignments import ShortBreak


@dataclass(frozen=True)
class MissingDrivers:
    shift_id: int
    c1: int
    regular: int


@dataclass(frozen=True)
class SingleDriver:
    shift_id: int
    license: VehicleLicense
    employee: Employee


@dataclass(frozen=True)
class NoLead:
    shift_id: int
    slot_id: int
    job_role: JobRole
    # Could take it, but already at the shifts they asked for. No general managers.
    options: list[Employee]


@dataclass(frozen=True)
class TightRest:
    employee: Employee
    first_shift_id: int
    rest: ShortBreak  # `other_shift_id` is the later shift


@dataclass(frozen=True)
class VehicleTwice:
    vehicle: Vehicle
    shift_ids: tuple[int, int]


@dataclass(frozen=True)
class NotSent:
    shift_id: int
    employee: Employee


@dataclass(frozen=True)
class WeekWarnings:
    missing_drivers: list[MissingDrivers]
    single_drivers: list[SingleDriver]
    no_leads: list[NoLead]
    short_breaks: list[TightRest]
    vehicles_twice: list[VehicleTwice]
    not_sent: list[NotSent]


def week_warnings(session: Session, manager: Employee, week_start: date) -> WeekWarnings:
    """`week_start` is a Sunday."""
    require_manager(manager)
    require_week_start(week_start)
    shifts = _week_shifts(session, week_start)
    held = scheduling.assignments_around(session, week_start, shifts)
    people = {
        employee.id: employee
        for employee in session.scalars(
            select(Employee).where(Employee.id.in_({a.employee_id for a in held}))
        )
    }
    drivers_missing, single = _drivers(shifts, held, people)
    return WeekWarnings(
        missing_drivers=drivers_missing,
        single_drivers=single,
        no_leads=_leads(session, week_start),
        short_breaks=_short_breaks(shifts, held, people),
        vehicles_twice=_vehicles_twice(session, shifts),
        not_sent=_not_sent(session, week_start, shifts, held, people),
    )


def _week_shifts(session: Session, week_start: date) -> list[ShiftDemand]:
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at >= local_time.start_of_day(week_start),
            ShiftDemand.report_at < local_time.start_of_day(week_start + timedelta(days=7)),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.report_at, ShiftDemand.id)
        .options(selectinload(ShiftDemand.vehicles))
    )
    return list(session.scalars(query))


def _drivers(
    shifts: Sequence[ShiftDemand], held: Sequence[Assignment], people: dict[int, Employee]
) -> tuple[list[MissingDrivers], list[SingleDriver]]:
    missing, single = [], []
    for shift in shifts:
        crew = sorted(
            (people[a.employee_id] for a in held if a.shift_demand_id == shift.id),
            key=lambda employee: employee.id,
        )
        vehicles = [vehicle.license_required.value for vehicle in shift.vehicles]
        c1, regular = driver_shortage(vehicles, [e.driver_license.value for e in crew])
        if c1 or regular:
            missing.append(MissingDrivers(shift.id, c1, regular))
        for license, short in ((VehicleLicense.C1, c1), (VehicleLicense.REGULAR, regular)):
            if license.value not in vehicles or short:
                continue
            able = [e for e in crew if can_drive(e.driver_license.value, license.value)]
            if len(able) == 1:
                single.append(SingleDriver(shift.id, license, able[0]))
    return missing, single


def _leads(session: Session, week_start: date) -> list[NoLead]:
    """Only shifts that have not started: nothing can be done about the others."""
    shifts = scheduling.coming_shifts(session, week_start, lock=False)
    employees = scheduling.schedulable_people(session, lock=False)
    held = scheduling.assignments_around(session, week_start, shifts)
    taken = {a.roster_slot_id for a in held}
    empty = [
        (shift, slot)
        for shift in shifts
        for slot in shift.slots
        if slot.position == LEAD_POSITION and slot.id not in taken
    ]
    if not empty:
        return []
    people = scheduling.as_people(session, employees, week_start, shifts, held)
    by_id = {employee.id: employee for employee in employees}
    found = []
    for shift, slot in empty:
        allowed, options = who_can_take(scheduling.as_slot(shift, slot, held, {}), people)
        if not allowed:
            ask = [by_id[i] for i in options if scheduling.may_be_suggested(by_id[i])]
            found.append(NoLead(shift.id, slot.id, slot.job_role, ask))
    return found


def _short_breaks(
    shifts: Sequence[ShiftDemand], held: Sequence[Assignment], people: dict[int, Employee]
) -> list[TightRest]:
    in_week = {shift.id for shift in shifts}
    own: dict[int, list[Assignment]] = {}
    # A shared lead mirrors an ordinary row, which is here.
    for row in sorted(held, key=lambda a: (a.start_at, a.id)):
        if row.shared_with_id is None:
            own.setdefault(row.employee_id, []).append(row)
    found = []
    for employee_id, rows in sorted(own.items()):
        # A person's shifts never overlap, so only neighbours can be close.
        for first, second in pairwise(rows):
            rest = second.start_at - first.end_at
            touches = in_week & {first.shift_demand_id, second.shift_demand_id}
            if touches and timedelta(0) <= rest < FULL_BREAK:
                found.append(
                    TightRest(
                        people[employee_id],
                        first.shift_demand_id,
                        ShortBreak(second.shift_demand_id, rest),
                    )
                )
    return found


def _vehicles_twice(session: Session, shifts: Sequence[ShiftDemand]) -> list[VehicleTwice]:
    if not shifts:
        return []
    # Also shifts of other weeks that run into this week's.
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at < max(shift.end_at for shift in shifts),
            ShiftDemand.end_at > min(shift.report_at for shift in shifts),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.report_at, ShiftDemand.id)
        .options(selectinload(ShiftDemand.vehicles))
    )
    in_week = {shift.id for shift in shifts}
    uses: dict[int, list[ShiftDemand]] = {}
    for shift in session.scalars(query):
        for row in shift.vehicles:
            if row.vehicle_id is not None:
                uses.setdefault(row.vehicle_id, []).append(shift)
    clashes = [
        (vehicle_id, (first.id, second.id))
        for vehicle_id, using in sorted(uses.items())
        for first, second in combinations(using, 2)
        if first.report_at < second.end_at
        and second.report_at < first.end_at
        and in_week & {first.id, second.id}
    ]
    vehicles = {
        vehicle.id: vehicle
        for vehicle in session.scalars(
            select(Vehicle).where(Vehicle.id.in_({vehicle_id for vehicle_id, _ in clashes}))
        )
    }
    return [VehicleTwice(vehicles[vehicle_id], pair) for vehicle_id, pair in clashes]


def _not_sent(
    session: Session,
    week_start: date,
    shifts: Sequence[ShiftDemand],
    held: Sequence[Assignment],
    people: dict[int, Employee],
) -> list[NotSent]:
    # General managers and deactivated people are not expected to send.
    waiting = {employee.id for employee in submission_status(session, week_start).missing}
    return [
        NotSent(shift.id, people[a.employee_id])
        for shift in shifts
        for a in sorted(held, key=lambda a: a.employee_id)
        if a.shift_demand_id == shift.id and a.employee_id in waiting
    ]
