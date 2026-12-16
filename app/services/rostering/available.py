"""Who could take a position, from the rules alone. No AI.

Used by the add-on that suggests who to ask for a missing position, and by a scramble
shift, where the coordinator rings the people who are free. It lives in the core so the
add-on calls the core and never the other way round.

The same facts the scheduler uses (`app/services/planning/scheduling.py`), so the two cannot
disagree about who is free: role, certification and lead flag, no overlapping shift, no
constraint or approved absence then, not deactivated. General managers are never
suggested (`may_be_suggested`). People who fit but have a constraint
are left out of the free list.

For a missing position the manager also sees everyone else who fits, each with why they
do not look free: a constraint or absence (with its reason), another shift or office work
at that time, too little rest, or already at the shifts of their contract. The manager may
ring them anyway; assigning still goes through the usual checks.

Nothing is assigned here. The manager talks to the person and assigns as usual.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app import local_time
from app.models import Absence, Employee, RosterSlot, ShiftDemand
from app.scheduler.problem import Period, Person
from app.scheduler.rules import qualifies, rested
from app.services.people.permissions import require_manager
from app.services.planning.scheduling import (
    as_people,
    assignments_around,
    may_be_suggested,
    schedulable_people,
)
from app.services.rostering.assignments import (
    CancelledShiftError,
    SlotTakenError,
    find_conflicts_between,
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


@dataclass(frozen=True)
class Reason:
    # "constraint", "absence", "overlap", "short_rest" or "over_contract".
    kind: str
    # The constraint's or absence's reason, as the person wrote it; empty for the others.
    text: str = ""


@dataclass(frozen=True)
class Unavailable:
    """Fits the position, but does not look free: the manager may still ring them."""

    employee: Employee
    assigned: int
    contract: int
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Choice:
    free: list[Candidate]
    others: list[Unavailable]


def find_candidates(
    session: Session, manager: Employee, shift: ShiftDemand, slot: RosterSlot
) -> Choice:
    """`slot` is a position of `shift` that nobody fills. Everyone who fits it, in two lists:
    free with nothing against them (best first), then the others with their reasons.
    """
    require_manager(manager)
    return _Pool(session, shift).choice(slot)


def free_for_shift(
    session: Session, manager: Employee, shift: ShiftDemand
) -> list[tuple[RosterSlot, list[Candidate]]]:
    """Each empty position of the shift with who could take it, for ringing them up.

    The people and their weeks are read once, however many positions are empty.
    """
    require_manager(manager)
    pool = _Pool(session, shift)
    return [(slot, pool.for_slot(slot)) for slot in pool.empty_slots()]


class _Pool:
    """Everyone's week around one shift, read once."""

    def __init__(self, session: Session, shift: ShiftDemand) -> None:
        if shift.cancelled_at is not None:
            raise CancelledShiftError
        self.shift = shift
        self.day = shift.report_at.astimezone(local_time.LOCAL_ZONE).date()
        week_start = local_time.week_start_of(self.day)
        self.session = session
        employees = schedulable_people(session, lock=False)
        self.held = assignments_around(session, week_start, [shift])
        self.by_id = {employee.id: employee for employee in employees}
        self.people = as_people(session, employees, week_start, [shift], self.held)
        self.wanted_time = Period(shift.report_at, shift.end_at)

    def empty_slots(self) -> list[RosterSlot]:
        taken = {assignment.roster_slot_id for assignment in self.held}
        return [slot for slot in self.shift.slots if slot.id not in taken]

    def _free(self, person: Person) -> bool:
        taken = (*person.busy, *person.booked)
        return not any(self.wanted_time.overlaps(period) for period in taken)

    def for_slot(self, slot: RosterSlot) -> list[Candidate]:
        if any(assignment.roster_slot_id == slot.id for assignment in self.held):
            raise SlotTakenError
        found = [
            Candidate(
                employee=self.by_id[person.id],
                assigned=person.already,
                wanted=person.cap,
                preferred_day=self.day in person.preferred_days,
                short_break=not all(rested(self.wanted_time, other) for other in person.booked),
            )
            for person in self.people
            if qualifies(person, slot.job_role.value, self.shift.tool_id, lead=slot.position == 1)
            and self._free(person)
            and may_be_suggested(self.by_id[person.id])
        ]
        return sorted(found, key=_order)

    def choice(self, slot: RosterSlot) -> Choice:
        if any(assignment.roster_slot_id == slot.id for assignment in self.held):
            raise SlotTakenError
        free: list[Candidate] = []
        others: list[Unavailable] = []
        for person in self.people:
            employee = self.by_id[person.id]
            if not (
                qualifies(person, slot.job_role.value, self.shift.tool_id, lead=slot.position == 1)
                and may_be_suggested(employee)
            ):
                continue
            reasons = self._reasons(person, employee)
            if reasons:
                others.append(Unavailable(employee, person.already, person.contract, reasons))
            else:
                free.append(
                    Candidate(
                        employee=employee,
                        assigned=person.already,
                        wanted=person.cap,
                        preferred_day=self.day in person.preferred_days,
                        short_break=False,
                    )
                )
        others.sort(
            key=lambda o: (
                len(o.reasons),
                o.employee.first_name,
                o.employee.last_name,
                o.employee.id,
            )
        )
        return Choice(sorted(free, key=_order), others)

    def _reasons(self, person: Person, employee: Employee) -> tuple[Reason, ...]:
        found: list[Reason] = []
        if any(self.wanted_time.overlaps(period) for period in person.busy):
            # Read only for the few who have one: the reason is not in the scheduler's view.
            for entry in find_conflicts_between(
                self.session, employee, self.shift.report_at, self.shift.end_at
            ):
                kind = "absence" if isinstance(entry, Absence) else "constraint"
                found.append(Reason(kind, entry.reason))
        if any(self.wanted_time.overlaps(period) for period in person.booked):
            found.append(Reason("overlap"))
        elif not all(rested(self.wanted_time, other) for other in person.booked):
            found.append(Reason("short_rest"))
        if person.already >= person.contract:
            found.append(Reason("over_contract"))
        return tuple(found)
