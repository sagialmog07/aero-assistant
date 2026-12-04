"""The coordinator's weekly priorities, as step 2 of the order of choice (D17, D18).

For one person and one position, `cost` counts the priorities the choice would break minus
those it would meet. The greedy prefers the lowest. A priority is a wish: it only decides
between people who may all take the position, so it never leaves a position empty, and
step 1 (covering a vehicle with no driver) still comes first.

- **Person on a shift:** meets it to put them on that shift. Breaks it to put them, before
  that, on a shift too close to it to leave 12 hours of rest, while it still has an open
  position.
- **Person not on a day:** breaks it to put them on a position that reports that day.
- **Certified people on a shift:** meets it to put someone certified on the platform (as
  an operator or a technician) on that shift, while it has fewer than the number asked for.
- **Not two days in a row:** breaks it to put them on the day before or after a day they
  already work, counting shifts held from before the run.

It tracks what the run has placed so far; the greedy calls `placed` after each choice.
"""

from collections import defaultdict
from datetime import date

from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Period,
    Person,
    Priority,
    Problem,
    Slot,
)
from app.scheduler.rules import certified, rested


class PriorityTracker:
    def __init__(self, problem: Problem) -> None:
        self._of_person: defaultdict[int, list[Priority]] = defaultdict(list)
        self._of_shift: defaultdict[int, list[int]] = defaultdict(list)  # certified ones
        self._certified_count: dict[int, int] = {}
        for index, priority in enumerate(problem.priorities):
            if priority.kind == CERTIFIED_ON_SHIFT and priority.shift_id is not None:
                self._of_shift[priority.shift_id].append(index)
                self._certified_count[index] = priority.already
            elif priority.person_id is not None:
                self._of_person[priority.person_id].append(priority)
        self._priorities = problem.priorities
        # The period of every shift with an open position, to see what would block it.
        self._open_shift: dict[int, Period] = {s.shift_id: s.period for s in problem.slots}
        self._days: dict[int, set[date]] = {p.id: set(p.booked_days) for p in problem.people}
        self._shifts: defaultdict[int, set[int]] = defaultdict(set)

    def cost(self, person: Person, slot: Slot) -> int:
        """Priorities broken minus priorities met, by putting `person` on `slot`."""
        cost = 0
        for priority in self._of_person.get(person.id, ()):
            if priority.kind == PERSON_ON_SHIFT:
                cost += self._on_shift(priority, person, slot)
            elif priority.kind == PERSON_NOT_ON_DAY:
                cost += slot.day == priority.day
            elif priority.kind == NOT_DAYS_IN_A_ROW:
                days = self._days[person.id]
                cost += any(abs((slot.day - day).days) == 1 for day in days)
        for index in self._of_shift.get(slot.shift_id, ()):
            priority = self._priorities[index]
            assert priority.certification is not None
            below = self._certified_count[index] < priority.count
            cost -= below and certified(person, priority.certification)
        return cost

    def placed(self, person: Person, slot: Slot) -> None:
        self._days[person.id].add(slot.day)
        self._shifts[person.id].add(slot.shift_id)
        for index in self._of_shift.get(slot.shift_id, ()):
            certification = self._priorities[index].certification
            assert certification is not None
            self._certified_count[index] += certified(person, certification)

    def _on_shift(self, priority: Priority, person: Person, slot: Slot) -> int:
        if slot.shift_id == priority.shift_id:
            return -1
        wanted = self._open_shift.get(priority.shift_id or 0)
        if wanted is None or priority.shift_id in self._shifts[person.id]:
            return 0  # no open position there, or they are on it already
        return 0 if rested(slot.period, wanted) else 1
