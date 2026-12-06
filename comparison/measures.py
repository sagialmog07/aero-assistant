"""What a roster achieves, worked out from the problem and the result alone, so that both
solvers are judged by the same code and neither by its own.
"""

from dataclasses import dataclass
from datetime import timedelta

from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Priority,
    Problem,
    Result,
)
from app.scheduler.rules import certified, driver_shortage


@dataclass(frozen=True)
class Measures:
    """In the order of D17."""

    missing: int
    missing_drivers: int
    priorities_met: int
    short_of_contracts: int  # shifts people hold below their contracts, added up
    preferred_days: int


def measure(problem: Problem, result: Result) -> Measures:
    slots = {slot.id: slot for slot in problem.slots}
    placed: dict[int, list[int]] = {person.id: [] for person in problem.people}
    for slot_id, person_id in result.assignments.items():
        placed[person_id].append(slot_id)
    people = {person.id: person for person in problem.people}
    on_shift: dict[int, list[int]] = {}
    for slot_id, person_id in result.assignments.items():
        on_shift.setdefault(slots[slot_id].shift_id, []).append(person_id)

    def met(wish: Priority) -> bool:
        if wish.kind == CERTIFIED_ON_SHIFT:
            assert wish.certification is not None
            found = sum(
                certified(people[p], wish.certification)
                for p in on_shift.get(wish.shift_id or 0, [])
            )
            return wish.already + found >= wish.count
        assert wish.person_id is not None
        own = [slots[slot_id] for slot_id in placed.get(wish.person_id, [])]
        if wish.kind == PERSON_ON_SHIFT:
            return any(slot.shift_id == wish.shift_id for slot in own)
        if wish.kind == PERSON_NOT_ON_DAY:
            return all(slot.day != wish.day for slot in own)
        # Not two days in a row: no day the run added touches another day they work.
        new = {slot.day for slot in own}
        person = people.get(wish.person_id)
        every = new | (person.booked_days if person else frozenset())
        return not any(day + timedelta(days=step) in every for day in new for step in (-1, 1))

    shifts = {slot.shift_id: slot for slot in problem.slots}
    drivers = sum(
        sum(
            driver_shortage(
                shift.vehicles,
                [*shift.crew_licenses, *(people[p].license for p in on_shift.get(shift_id, []))],
            )
        )
        for shift_id, shift in shifts.items()
    )
    return Measures(
        missing=len(result.missing),
        missing_drivers=drivers,
        priorities_met=sum(met(wish) for wish in problem.priorities),
        short_of_contracts=sum(
            max(0, p.contract - p.already - len(placed[p.id])) for p in problem.people
        ),
        preferred_days=result.preferred_days_honored,
    )
