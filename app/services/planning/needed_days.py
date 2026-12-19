"""How hard each day of a week is to staff, shown to employees while they fill in the week,
so that they leave the hard days open or mark them as preferred (D17).

For each day: the positions the manager entered, against the people who qualify and whose
constraints and approved absences leave them free for such a shift. Counted for the whole
day, and for each kind of position (role and tool, and the lead positions apart),
because a day can have plenty of people and still no shift manager.

Employees read this, so only numbers leave the module: no names, no reasons, and nothing
from the roster, which they may not see before it is published. Assignments are not read
at all. Constraints count by the submission rules a scheduler run follows
(`scheduling.as_people`).

Not counted as free: general managers (never placed by a run, D19), and anyone whose number
of shifts for the week is 0.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.models import LEAD_POSITION, Employee, JobRole, PermissionRole, ShiftDemand
from app.scheduler.problem import Period, Person
from app.scheduler.rules import qualifies
from app.services.planning.scheduling import as_people, schedulable_people
from app.services.planning.weeks import require_open_weeks, require_week_start


class Level(StrEnum):
    SHORT = "short"  # fewer free people than positions
    TIGHT = "tight"  # fewer than two free people for each position
    OK = "ok"


# Hardest first.
_ORDER = (Level.SHORT, Level.TIGHT, Level.OK)


@dataclass(frozen=True)
class Need:
    positions: int
    free_people: int

    @property
    def level(self) -> Level:
        if self.free_people < self.positions:
            return Level.SHORT
        if self.free_people < 2 * self.positions:
            return Level.TIGHT
        return Level.OK


@dataclass(frozen=True)
class Kind:
    role: JobRole
    tool_id: int
    tool_name: str
    lead: bool  # True: only the lead positions. False: all of the role's positions.


@dataclass(frozen=True)
class NeededDay:
    day: date  # the day the shifts report on, in Israel
    all: Need
    kinds: list[tuple[Kind, Need]]

    @property
    def level(self) -> Level:
        """The hardest of the whole day and each kind of position."""
        levels = [self.all.level, *(need.level for _, need in self.kinds)]
        return min(levels, key=_ORDER.index)


def needed_days(session: Session, viewer: Employee, week_start: date) -> list[NeededDay]:
    """The days of the week that have shifts, in order. `week_start` is a Sunday.

    Employees may ask only about a week they can still edit (`require_open_weeks`).
    """
    require_week_start(week_start)
    require_open_weeks(session, viewer, [week_start])
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at >= local_time.start_of_day(week_start),
            ShiftDemand.report_at < local_time.start_of_day(week_start + timedelta(days=7)),
            ShiftDemand.cancelled_at.is_(None),
            # A draft is not in the plan yet: workers are not asked to keep a day for it.
            ShiftDemand.draft_at.is_(None),
        )
        .order_by(ShiftDemand.report_at, ShiftDemand.id)
        .options(selectinload(ShiftDemand.slots))
    )
    shifts = list(session.scalars(query))
    employees = [
        employee
        for employee in schedulable_people(session, lock=False)
        if employee.permission_role != PermissionRole.MANAGER
    ]
    people = [
        person
        for person in as_people(session, employees, week_start, shifts, held=[])
        if person.cap > 0
    ]

    by_day: defaultdict[date, list[ShiftDemand]] = defaultdict(list)
    for shift in shifts:
        by_day[shift.report_at.astimezone(local_time.LOCAL_ZONE).date()].append(shift)
    return [_day(day, on_day, people) for day, on_day in sorted(by_day.items())]


def _day(day: date, shifts: list[ShiftDemand], people: list[Person]) -> NeededDay:
    positions: defaultdict[Kind, int] = defaultdict(int)
    free: defaultdict[Kind, set[int]] = defaultdict(set)
    anyone: set[int] = set()
    total = 0
    for shift in shifts:
        period = Period(shift.report_at, shift.end_at)
        available = [p for p in people if not any(busy.overlaps(period) for busy in p.busy)]
        for slot in shift.slots:
            total += 1
            lead = slot.position == LEAD_POSITION
            able = {
                p.id
                for p in available
                if qualifies(p, slot.job_role.value, shift.tool_id, lead=lead)
            }
            anyone |= able
            every = Kind(slot.job_role, shift.tool_id, shift.tool.name, lead=False)
            positions[every] += 1
            free[every] |= {
                p.id
                for p in available
                if qualifies(p, slot.job_role.value, shift.tool_id, lead=False)
            }
            if lead:
                leads = Kind(slot.job_role, shift.tool_id, shift.tool.name, lead=True)
                positions[leads] += 1
                free[leads] |= able
    kinds = [
        (kind, Need(positions[kind], len(free[kind])))
        for kind in sorted(positions, key=lambda k: (k.role, k.tool_name, k.tool_id, k.lead))
    ]
    return NeededDay(day, Need(total, len(anyone)), kinds)
