"""Greedy scheduling with a priority queue: the hardest position first (D2).

1. For each slot, list the people who fit it at all: qualified, and not busy then.
2. Put every slot on a heap, keyed by how many people could take it right now. The slot
   with the fewest goes first ("most constrained variable"): if only one person can lead
   a shift, that slot is filled before the same person is used up elsewhere.
3. Pop a slot. Keep the people still allowed: under the number of shifts they asked for,
   no overlap and full rest from every shift they hold. Choose by (D17):
     - covering a vehicle that has no driver yet (one person per vehicle),
     - then the coordinator's weekly priorities: fewest broken minus met
       (`app/scheduler/priorities.py`),
     - then being below their contract, the smallest share of it reached first,
     - then a day they preferred,
     - then giving a vehicle type its second driver,
     - then the fewest shifts compared with their contract, so extra shifts are shared
       in proportion to contracts,
     - then a random draw from the seeded generator.
   Nobody allowed: the slot is missing, and the people stopped only by their number are
   listed as options.
4. Choosing someone may leave other slots with fewer people. Those slots are pushed again
   with their new count. Python's heap cannot change a key in place, so each slot has a
   version number, and an entry with an old number is skipped when it comes up.

Every hard rule is checked before a person is chosen, so no result can break one. Being
greedy, it never takes a choice back, so it may leave a slot missing that a cleverer
search would fill. So `solve` then runs augmenting paths (`app/scheduler/repair.py`),
which move people this run placed to fill such slots. Step 10 compares the result with
CP-SAT.
"""

import heapq
import random
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from fractions import Fraction

from app.scheduler.priorities import PriorityTracker
from app.scheduler.problem import Missing, Person, Problem, Result, Slot
from app.scheduler.repair import fill_gaps
from app.scheduler.rules import can_drive, driver_shortage, fits, rested

# Count of people who could take it, start time, random order between equals,
# version, slot id.
_Entry = tuple[int, datetime, float, int, int]


def solve(
    problem: Problem, clock: Callable[[], float] = time.monotonic, *, repair: bool = True
) -> Result:
    """Fill as many slots as the rules allow. Deterministic for a given seed.

    The greedy first, then augmenting paths for what it left missing (`repair.py`), within
    the same time limit. `repair=False` gives the greedy alone, to compare the two.
    """
    deadline = clock() + problem.time_limit_seconds
    rng = random.Random(problem.seed)
    result = _greedy(problem, rng, deadline, clock)
    if not repair or result.timed_out or not result.missing:
        return result
    return fill_gaps(problem, result, rng, deadline, clock)


def _greedy(
    problem: Problem, rng: random.Random, deadline: float, clock: Callable[[], float]
) -> Result:
    # Sorted, so the generator's draws happen in the same order on every run.
    slots = sorted(problem.slots, key=lambda slot: slot.id)
    people = {person.id: person for person in sorted(problem.people, key=lambda p: p.id)}
    held = {person.id: list(person.booked) for person in people.values()}
    crew = {slot.shift_id: list(slot.crew_licenses) for slot in slots}
    count = {person.id: person.already for person in people.values()}
    wishes = PriorityTracker(problem)

    def free(person_id: int, slot: Slot) -> bool:
        return all(rested(slot.period, other) for other in held[person_id])

    def allowed(person_id: int, slot: Slot) -> bool:
        return count[person_id] < people[person_id].cap and free(person_id, slot)

    fitting = {slot.id: [p.id for p in people.values() if fits(p, slot)] for slot in slots}
    slots_of: defaultdict[int, list[Slot]] = defaultdict(list)
    for slot in slots:
        for person_id in fitting[slot.id]:
            slots_of[person_id].append(slot)

    size = {slot.id: sum(allowed(p, slot) for p in fitting[slot.id]) for slot in slots}
    order = {slot.id: rng.random() for slot in slots}
    version = dict.fromkeys(size, 0)
    by_id = {slot.id: slot for slot in slots}
    heap: list[_Entry] = [(size[s.id], s.period.start, order[s.id], 0, s.id) for s in slots]
    heapq.heapify(heap)

    unfilled = set(by_id)
    assignments: dict[int, int] = {}
    missing: list[Missing] = []
    honored = 0
    timed_out = False
    while heap:
        _, _, _, entry_version, slot_id = heapq.heappop(heap)
        if entry_version != version[slot_id]:
            continue  # pushed again since, with a smaller count
        if clock() > deadline:
            timed_out = True
            break
        slot = by_id[slot_id]
        unfilled.discard(slot_id)
        candidates = [p for p in fitting[slot_id] if allowed(p, slot)]
        if not candidates:
            stopped = [p for p in fitting[slot_id] if count[p] >= people[p].cap]
            options = tuple(p for p in stopped if free(p, slot))
            missing.append(Missing(slot_id, "no_candidate", options))
            continue

        def rank(
            person_id: int, slot: Slot = slot
        ) -> tuple[bool, int, Fraction, bool, bool, Fraction]:
            person = people[person_id]
            on_shift = crew[slot.shift_id]
            # Smaller sorts first. The booleans say what the person does *not* bring.
            return (
                not _covers_a_vehicle(person.license, slot.vehicles, on_shift),
                wishes.cost(person, slot),
                contract_reached(person, count[person_id]),
                slot.day not in person.preferred_days,
                not _adds_second_driver(person.license, slot.vehicles, on_shift),
                load(person, count[person_id]),
            )

        best = min(rank(p) for p in candidates)
        chosen = rng.choice([p for p in candidates if rank(p) == best])

        # The open slots this person could take before, to see which ones they leave.
        before = [other for other in slots_of[chosen] if other.id in unfilled]
        before = [other for other in before if allowed(chosen, other)]
        held[chosen].append(slot.period)
        crew[slot.shift_id].append(people[chosen].license)
        count[chosen] += 1
        wishes.placed(people[chosen], slot)
        assignments[slot_id] = chosen
        honored += slot.day in people[chosen].preferred_days
        for other in before:
            if not allowed(chosen, other):
                size[other.id] -= 1
                version[other.id] += 1
                entry = (size[other.id], other.period.start, order[other.id])
                heapq.heappush(heap, (*entry, version[other.id], other.id))

    if timed_out:
        missing += [Missing(slot_id, "time_limit") for slot_id in unfilled]
    return Result(
        assignments=assignments,
        missing=tuple(sorted(missing, key=lambda found: found.slot_id)),
        preferred_days_honored=honored,
        timed_out=timed_out,
    )


def contract_reached(person: Person, count: int) -> Fraction:
    """The share of their contract the person holds, up to 1 once it is reached.

    A share and not a number of shifts: someone with 0 of 2 comes before someone with 1 of
    5. Counting shifts would always favour big contracts and leave more people below theirs
    (measured on 200 random weeks: 22.3 people below instead of 20.6).
    """
    if person.contract == 0:
        return Fraction(1)
    return min(Fraction(count, person.contract), Fraction(1))


def load(person: Person, count: int) -> Fraction:
    """Shifts held compared with the contract. The lowest gets the next extra shift, so
    extras are shared in proportion: with contracts of 4 and 2, the first gets two extra
    shifts for each one the second gets.

    An exact fraction, so equal loads compare equal and the seeded draw decides. Someone
    with no contract counts as a contract of one.
    """
    return Fraction(count - person.contract, max(person.contract, 1))


def who_can_take(slot: Slot, people: tuple[Person, ...]) -> tuple[list[int], list[int]]:
    """For one slot as things stand: who may be placed on it, and who fits and is free but
    already holds the shifts they asked for.
    """
    free = [
        person
        for person in people
        if fits(person, slot) and all(rested(slot.period, other) for other in person.booked)
    ]
    return (
        [person.id for person in free if person.already < person.cap],
        [person.id for person in free if person.already >= person.cap],
    )


def _covers_a_vehicle(license: str, vehicles: tuple[str, ...], crew: list[str]) -> bool:
    return sum(driver_shortage(vehicles, [*crew, license])) < sum(driver_shortage(vehicles, crew))


def _adds_second_driver(license: str, vehicles: tuple[str, ...], crew: list[str]) -> bool:
    """Two drivers for each vehicle type are preferred, so that one does not drive it all."""
    return any(
        can_drive(license, vehicle) and sum(can_drive(other, vehicle) for other in crew) < 2
        for vehicle in set(vehicles)
    )
