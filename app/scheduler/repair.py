"""Repair after the greedy: augmenting paths fill missing positions (D2, slice 13).

The greedy never takes a choice back, so it can get stuck. Example: Tuesday's technician 2
is missing, and only Dana could take it, but Dana is on Wednesday. Noa can take Wednesday.
Moving Dana to Tuesday and putting Noa on Wednesday fills both, and nothing is missing.

That move is an **augmenting path**, the classic tool for the largest matching between two
sides (here people and positions): Kuhn's algorithm, whose fast version is Hopcroft-Karp. A
path starts at a missing slot, steps to someone who could take it if they left one of their
own slots, then to someone who could take *that* slot, and so on, until it reaches someone
who can simply take the last slot. Applying the path fills one more slot and empties none.

- **Breadth-first search**, so the shortest chain is found first, the way Dijkstra finds the
  shortest path: fewer people move.
- **Every step is checked with the hard rules** (`app/scheduler/rules.py`): qualified, not
  busy, full rest from every other shift the person would hold, and the newcomer at the end
  stays under the number of shifts they asked for. People in the middle only move, so their
  number does not change. Each person is on a path at most once, so the checks, made one
  person at a time, still hold when the whole path is applied.
- **It moves only people this run placed.** Existing and manual assignments are not slots
  of the problem at all, only `booked` periods, so they cannot move.
- **Soft rules are not re-ranked.** A filled position beats a preferred day or a second
  driver (D17: the goal is to fill as many positions as possible).
- **Seeded:** people are tried in an order drawn from the run's generator, so the same seed
  gives the same roster.
- **Within the time limit:** it stops at the run's deadline and keeps the paths applied
  so far; every slot is still either filled or missing.

Not guaranteed to be the largest possible roster, because the rest rule links a person's
shifts and makes this more than a plain matching. CP-SAT (slice 10) measures how close it is.
"""

import random
from collections import deque
from collections.abc import Callable
from datetime import date

from app.scheduler.problem import Missing, Period, Problem, Result, Slot
from app.scheduler.rules import fits, rested


class _OutOfTimeError(Exception):
    pass


def fill_gaps(
    problem: Problem,
    result: Result,
    rng: random.Random,
    deadline: float,
    clock: Callable[[], float],
) -> Result:
    """Fill what augmenting paths can of the greedy's missing slots."""
    slots = {slot.id: slot for slot in problem.slots}
    people = {person.id: person for person in problem.people}
    placed = dict(result.assignments)  # slot id to person id, only this run's
    held: dict[int, list[Period]] = {person_id: list(p.booked) for person_id, p in people.items()}
    count = {person_id: person.already for person_id, person in people.items()}
    for slot_id, person_id in placed.items():
        held[person_id].append(slots[slot_id].period)
        count[person_id] += 1
    # Tried in a seeded order, drawn once, in id order so the draws repeat.
    turn = {person_id: rng.random() for person_id in sorted(people)}
    fitting = {
        slot_id: sorted((p for p in people.values() if fits(p, slot)), key=lambda p: turn[p.id])
        for slot_id, slot in slots.items()
    }
    own: dict[int, list[int]] = {person_id: [] for person_id in people}
    for slot_id, person_id in sorted(placed.items()):
        own[person_id].append(slot_id)

    def rested_without(person_id: int, slot: Slot, leaving: Period | None) -> bool:
        """Could they take `slot` if they gave up `leaving`, one of their own periods?"""
        others = list(held[person_id])
        if leaving is not None:
            others.remove(leaving)
        return all(rested(slot.period, other) for other in others)

    def search(gap: int, dead: set[int]) -> bool:
        """One breadth-first search from a missing slot. Applies the path if it finds one.

        `parent[t] = (s, p)`: person `p` leaves slot `t` to take slot `s`.
        """
        parent: dict[int, tuple[int, int]] = {}
        queue = deque([gap])
        seen = {gap}
        while queue:
            if clock() > deadline:
                raise _OutOfTimeError
            slot_id = queue.popleft()
            slot = slots[slot_id]
            on_path = _people_on_path(slot_id, parent)
            free_people = [p.id for p in fitting[slot_id] if p.id not in on_path]
            for person_id in free_people:
                if count[person_id] < people[person_id].cap and rested_without(
                    person_id, slot, None
                ):
                    _apply(person_id, slot_id, gap, parent)
                    return True
            for person_id in free_people:
                for leaving in own[person_id]:
                    if leaving in seen or leaving in dead:
                        continue
                    if rested_without(person_id, slot, slots[leaving].period):
                        parent[leaving] = (slot_id, person_id)
                        seen.add(leaving)
                        queue.append(leaving)
        # Kuhn's speed-up: until some path is applied nothing changes, so the slots this
        # search reached cannot lead anywhere for the next missing slot either.
        dead.update(seen)
        return False

    def _apply(newcomer: int, last: int, gap: int, parent: dict[int, tuple[int, int]]) -> None:
        placed[last] = newcomer
        held[newcomer].append(slots[last].period)
        count[newcomer] += 1
        own[newcomer].append(last)
        slot_id = last
        while slot_id != gap:
            target, person_id = parent[slot_id]
            held[person_id].remove(slots[slot_id].period)
            held[person_id].append(slots[target].period)
            own[person_id].remove(slot_id)
            own[person_id].append(target)
            placed[target] = person_id
            slot_id = target

    gaps = sorted(entry.slot_id for entry in result.missing if entry.reason == "no_candidate")
    try:
        # Again until a whole pass fills nothing: the rest rule can let a path applied
        # later open one for a slot that failed earlier.
        progress = True
        while progress and gaps:
            progress = False
            dead: set[int] = set()
            for gap in list(gaps):
                if search(gap, dead):
                    gaps.remove(gap)
                    progress = True
                    dead = set()
    except _OutOfTimeError:
        pass

    missing = [entry for entry in result.missing if entry.reason != "no_candidate"]
    for slot_id in gaps:
        slot = slots[slot_id]
        options = tuple(
            p.id
            for p in sorted(fitting[slot_id], key=lambda p: p.id)
            if count[p.id] >= p.cap and rested_without(p.id, slot, None)
        )
        missing.append(Missing(slot_id, "no_candidate", options))
    return Result(
        assignments=placed,
        missing=tuple(sorted(missing, key=lambda found: found.slot_id)),
        preferred_days_honored=_preferred(problem, placed),
        timed_out=result.timed_out,
    )


def _people_on_path(slot_id: int, parent: dict[int, tuple[int, int]]) -> set[int]:
    """Who already moves on the path from the missing slot to `slot_id`."""
    found = set()
    while slot_id in parent:
        slot_id, person_id = parent[slot_id]
        found.add(person_id)
    return found


def _preferred(problem: Problem, placed: dict[int, int]) -> int:
    days: dict[int, frozenset[date]] = {p.id: p.preferred_days for p in problem.people}
    slots = {slot.id: slot for slot in problem.slots}
    return sum(slots[slot_id].day in days[person_id] for slot_id, person_id in placed.items())
