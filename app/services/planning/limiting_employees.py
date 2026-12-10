"""Whose constraints limit staffing most in a week, for the managers' constraints screen.

For each person: how many of the week's positions they are qualified for fall on a
constraint or an approved absence of theirs. People and their constraints are read exactly
as a scheduler run reads them (`scheduling.as_people`, `rules.qualifies`), so "blocked"
here means the same as there, also for someone who did not send their week.

Only numbers leave this module: no reasons.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.models import Employee, PermissionRole, ShiftDemand
from app.scheduler.problem import Period, Person
from app.scheduler.rules import qualifies
from app.services.people.permissions import require_manager
from app.services.planning.open_days import OpenDays, open_days
from app.services.planning.scheduling import as_people, schedulable_people
from app.services.planning.submissions import week_entries_for
from app.services.planning.weeks import require_week_start

MOST_LIMITING = 7


@dataclass(frozen=True)
class LimitingEmployee:
    employee: Employee
    blocked_positions: int
    open_days: OpenDays


def most_limiting(session: Session, manager: Employee, week_start: date) -> list[LimitingEmployee]:
    """At most `MOST_LIMITING` people, the most blocked positions first. Between equals,
    fewer open days first, then by name. Someone who blocks nothing is not listed.
    """
    require_manager(manager)
    require_week_start(week_start)
    shifts = _week_shifts(session, week_start)
    # General managers are not counted on as staff, so they limit nothing (D19).
    employees = [
        employee
        for employee in schedulable_people(session, lock=False)
        if employee.permission_role != PermissionRole.MANAGER
    ]
    # Assignments do not matter here: only what a person said they cannot do.
    people = as_people(session, employees, week_start, shifts, held=[])
    entries = week_entries_for(session, employees, week_start)

    found = []
    for employee, person in zip(employees, people, strict=True):
        blocked = _blocked_positions(person, shifts)
        if blocked == 0:
            continue
        mine = entries[employee.id]
        free = open_days(week_start, [*mine.constraints, *mine.absences])
        found.append(LimitingEmployee(employee, blocked, free))

    found.sort(
        key=lambda row: (
            -row.blocked_positions,
            row.open_days.weekdays + row.open_days.weekend,
            row.employee.first_name,
            row.employee.last_name,
            row.employee.id,
        )
    )
    return found[:MOST_LIMITING]


def _week_shifts(session: Session, week_start: date) -> list[ShiftDemand]:
    """Every shift reporting in the week that was not cancelled. Unlike a run, shifts that
    already started count too, so a week's figures do not shrink as it goes by.
    """
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at >= local_time.start_of_day(week_start),
            ShiftDemand.report_at < local_time.start_of_day(week_start + timedelta(days=7)),
            ShiftDemand.cancelled_at.is_(None),
        )
        .options(selectinload(ShiftDemand.slots))
    )
    return list(session.scalars(query))


def _blocked_positions(person: Person, shifts: Sequence[ShiftDemand]) -> int:
    """Filled or empty alike: the figure is about the person, not about today's roster."""
    count = 0
    for shift in shifts:
        period = Period(shift.report_at, shift.end_at)
        if not any(busy.overlaps(period) for busy in person.busy):
            continue
        count += sum(
            qualifies(person, slot.job_role.value, shift.tool_id, lead=slot.position == 1)
            for slot in shift.slots
        )
    return count
