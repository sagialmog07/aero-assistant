"""Who could take a missing position, from the rules alone. No AI.

The same facts the scheduler uses (`app/services/scheduling.py`), so the two cannot
disagree about who is free: role, certification and lead flag, no overlapping shift, no
constraint or approved absence then, not deactivated. General managers are never
suggested (`may_be_suggested`). People who fit but have a constraint
are left out; rating those is the AI part, which is not built yet.

Nothing is assigned here. The manager talks to the person and assigns as usual.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, RosterSlot, ShiftDemand
from app.scheduler.problem import Period, Person
from app.scheduler.rules import qualifies, rested
from app.services.assignments import CancelledShiftError, SlotTakenError
from app.services.permissions import require_manager
from app.services.scheduling import (
    as_people,
    assignments_around,
    may_be_suggested,
    schedulable_people,
)


@dataclass(frozen=True)
class Candidate:
    employee: Employee
    # Shifts they hold this week, and how many they asked for.
    assigned: int
    wanted: int
    preferred_day: bool
    # Less than 12 hours of rest before or after: assigning needs the person's agreement.
    short_break: bool

    @property
    def below_wanted(self) -> bool:
        return self.assigned < self.wanted


def _order(candidate: Candidate) -> tuple[bool, bool, bool, int, str, str, int]:
    """Best first: still wants shifts, keeps full rest, preferred the day, wants the most
    more shifts. The name only makes the order stable.
    """
    return (
        not candidate.below_wanted,
        candidate.short_break,
        not candidate.preferred_day,
        candidate.assigned - candidate.wanted,
        candidate.employee.first_name,
        candidate.employee.last_name,
        candidate.employee.id,
    )


def find_candidates(
    session: Session, manager: Employee, shift: ShiftDemand, slot: RosterSlot
) -> list[Candidate]:
    """`slot` is a position of `shift` that nobody fills."""
    require_manager(manager)
    if shift.cancelled_at is not None:
        raise CancelledShiftError
    day = shift.report_at.astimezone(local_time.LOCAL_ZONE).date()
    week_start = local_time.week_start_of(day)
    employees = schedulable_people(session, lock=False)
    held = assignments_around(session, week_start, [shift])
    if any(assignment.roster_slot_id == slot.id for assignment in held):
        raise SlotTakenError

    wanted_time = Period(shift.report_at, shift.end_at)
    by_id = {employee.id: employee for employee in employees}

    def free(person: Person) -> bool:
        taken = (*person.busy, *person.booked)
        return not any(wanted_time.overlaps(period) for period in taken)

    found = [
        Candidate(
            employee=by_id[person.id],
            assigned=person.already,
            wanted=person.cap,
            preferred_day=day in person.preferred_days,
            short_break=not all(rested(wanted_time, other) for other in person.booked),
        )
        for person in as_people(session, employees, week_start, [shift], held)
        if qualifies(person, slot.job_role.value, shift.platform.value, lead=slot.position == 1)
        and free(person)
        and may_be_suggested(by_id[person.id])
    ]
    return sorted(found, key=_order)
