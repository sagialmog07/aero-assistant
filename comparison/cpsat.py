"""The same scheduling problem, solved by OR-Tools CP-SAT.

It takes the greedy's input (`app/scheduler/problem.py`) and returns the greedy's output,
so both can be measured the same way.

**The model.** One yes/no variable for each (position, person) pair that could ever be
chosen. The hard rules are constraints on them: at most one person on a position, nobody
above the number of shifts they asked for, and never two positions without full rest
between them. What never changes (qualified, busy, rest around shifts already held)
decides which variables exist at all, with the same functions the greedy uses (`rules.py`).
`tests/scheduler_check.py` checks the results independently.

**The soft rules** are solved one stage at a time, in the order of D17: first fill as many
positions as possible; then, keeping that, the fewest missing drivers; and so on. Each
stage fixes its result before the next one, so a lower rule can never cost a higher one.

**Where it differs from the greedy.** The greedy applies D17's order to one choice at a
time. Here each rule is optimized over the whole week, which is what an optimizer is for.
Ties are left to the solver rather than drawn.

With several workers the search is not repeatable, even with the same seed. That is fine
for a comparison; the app itself must be repeatable, and uses the greedy.
"""

import math
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from itertools import combinations

from ortools.sat.python import cp_model

from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Missing,
    Person,
    Problem,
    Result,
    Slot,
)
from app.scheduler.rules import can_drive, certified, fits, rested

WORKERS = 8
# Every stage gets at least this long, so that a tiny remainder of the limit still lets
# the solver confirm the roster it already has.
_LEAST_SECONDS = 0.05


class _Model:
    def __init__(self, problem: Problem) -> None:
        self.model = cp_model.CpModel()
        self.problem = problem
        self.slots = sorted(problem.slots, key=lambda slot: slot.id)
        self.people = {p.id: p for p in sorted(problem.people, key=lambda p: p.id)}
        # (slot id, person id) to its variable, only for pairs that could ever be chosen.
        self.x: dict[tuple[int, int], cp_model.IntVar] = {}
        self.of_slot: defaultdict[int, list[cp_model.IntVar]] = defaultdict(list)
        self.of_person: defaultdict[int, list[tuple[Slot, cp_model.IntVar]]] = defaultdict(list)
        self.of_shift: defaultdict[int, list[tuple[Person, cp_model.IntVar]]] = defaultdict(list)
        for slot in self.slots:
            for person in self.people.values():
                if person.already >= person.cap or not fits(person, slot):
                    continue
                if not all(rested(slot.period, other) for other in person.booked):
                    continue
                var = self.model.new_bool_var(f"slot{slot.id}_person{person.id}")
                self.x[slot.id, person.id] = var
                self.of_slot[slot.id].append(var)
                self.of_person[person.id].append((slot, var))
                self.of_shift[slot.shift_id].append((person, var))
        self._hard_rules()

    def _hard_rules(self) -> None:
        for variables in self.of_slot.values():
            self.model.add_at_most_one(variables)
        for person_id, chosen in self.of_person.items():
            person = self.people[person_id]
            self.model.add(sum(var for _, var in chosen) <= person.cap - person.already)
            # Includes two positions of one shift, which overlap.
            for (first, a), (second, b) in combinations(chosen, 2):
                if not rested(first.period, second.period):
                    self.model.add_at_most_one([a, b])

    # The soft rules. Each returns an expression and whether more of it is better.

    def filled(self) -> tuple[cp_model.LinearExprT, bool]:
        return sum(self.x.values()), True

    def covered_vehicles(self) -> tuple[cp_model.LinearExprT, bool]:
        """Vehicles that have a driver, one person each (`rules.driver_shortage`)."""
        covered = []
        for shift in {slot.shift_id: slot for slot in self.slots}.values():
            c1_needed, regular_needed = (shift.vehicles.count(kind) for kind in ("c1", "regular"))
            if not shift.vehicles:
                continue
            c1, licensed = (
                shift.crew_licenses.count(kind)
                + sum(
                    var
                    for person, var in self.of_shift[shift.shift_id]
                    if can_drive(person.license, kind)
                )
                for kind in ("c1", "regular")
            )
            by_c1 = self.model.new_int_var(0, c1_needed, f"c1_{shift.shift_id}")
            by_any = self.model.new_int_var(0, regular_needed, f"regular_{shift.shift_id}")
            self.model.add(by_c1 <= c1)
            self.model.add(by_c1 + by_any <= licensed)
            covered += [by_c1, by_any]
        return sum(covered), True

    def priorities(self) -> tuple[cp_model.LinearExprT, bool]:
        """Priorities met minus broken, as `app/scheduler/priorities.py` counts them."""
        score: list[cp_model.LinearExprT] = []
        for index, wish in enumerate(self.problem.priorities):
            chosen = self.of_person.get(wish.person_id, []) if wish.person_id is not None else []
            if wish.kind == PERSON_ON_SHIFT:
                score += [var for slot, var in chosen if slot.shift_id == wish.shift_id]
            elif wish.kind == PERSON_NOT_ON_DAY:
                score += [-var for slot, var in chosen if slot.day == wish.day]
            elif wish.kind == CERTIFIED_ON_SHIFT:
                assert wish.certification is not None
                counted = self.model.new_int_var(
                    0, max(0, wish.count - wish.already), f"certified{index}"
                )
                self.model.add(
                    counted
                    <= sum(
                        var
                        for person, var in self.of_shift.get(wish.shift_id or 0, [])
                        if certified(person, wish.certification)
                    )
                )
                score.append(counted)
            elif wish.kind == NOT_DAYS_IN_A_ROW and wish.person_id in self.people:
                score += [-pair for pair in self._days_in_a_row(wish.person_id, index)]
        return sum(score), True

    def _days_in_a_row(self, person_id: int, index: int) -> list[cp_model.IntVar]:
        """One variable for each two days in a row the run would make them work."""
        placed: defaultdict[date, list[cp_model.IntVar]] = defaultdict(list)
        for slot, var in self.of_person.get(person_id, []):
            placed[slot.day].append(var)
        before = self.people[person_id].booked_days
        pairs = []
        for day in sorted({*placed, *before}):
            following = day + timedelta(days=1)
            if following not in placed and following not in before:
                continue
            if day in before and following in before:
                continue  # already so before the run
            pair = self.model.new_bool_var(f"row{index}_{day}")
            # A day worked already counts as a yes.
            first = [1] if day in before else placed[day]
            second = [1] if following in before else placed[following]
            for a in first:
                for b in second:
                    self.model.add(pair >= a + b - 1)
            pairs.append(pair)
        return pairs

    def toward_contracts(self) -> tuple[cp_model.LinearExprT, bool]:
        """Shifts that count toward a contract."""
        counted = []
        for person_id, chosen in self.of_person.items():
            person = self.people[person_id]
            wanted = max(0, person.contract - person.already)
            if wanted:
                toward = self.model.new_int_var(0, wanted, f"contract{person_id}")
                self.model.add(toward <= sum(var for _, var in chosen))
                counted.append(toward)
        return sum(counted), True

    def preferred_days(self) -> tuple[cp_model.LinearExprT, bool]:
        return (
            sum(
                var
                for person_id, chosen in self.of_person.items()
                for slot, var in chosen
                if slot.day in self.people[person_id].preferred_days
            ),
            True,
        )

    def second_drivers(self) -> tuple[cp_model.LinearExprT, bool]:
        """Up to two people who can drive each vehicle type on a shift."""
        counted = []
        for shift in {slot.shift_id: slot for slot in self.slots}.values():
            for kind in sorted(set(shift.vehicles)):
                drivers = self.model.new_int_var(0, 2, f"drivers_{kind}_{shift.shift_id}")
                self.model.add(
                    drivers
                    <= sum(can_drive(other, kind) for other in shift.crew_licenses)
                    + sum(
                        var
                        for person, var in self.of_shift[shift.shift_id]
                        if can_drive(person.license, kind)
                    )
                )
                counted.append(drivers)
        return sum(counted), True

    def shares(self) -> tuple[cp_model.LinearExprT, bool]:
        """Fairness (D17 steps 3 and 6): each further shift costs the holder's load before
        it, `(held - contract) / contract`, so the next one is cheapest for whoever has
        the smallest share. The costs rise, so the solver takes them in order.
        """
        contracts = [max(p.contract, 1) for p in self.people.values()]
        scale = math.lcm(*contracts) if contracts else 1
        costs = []
        for person_id, chosen in self.of_person.items():
            person = self.people[person_id]
            steps = []
            for held in range(person.already, min(person.cap, person.already + len(chosen))):
                step = self.model.new_bool_var(f"step{person_id}_{held}")
                steps.append(step)
                costs.append((held - person.contract) * (scale // max(person.contract, 1)) * step)
            self.model.add(sum(steps) == sum(var for _, var in chosen))
            for lower, higher in zip(steps, steps[1:], strict=False):
                self.model.add(lower >= higher)
        return sum(costs), False


def solve(problem: Problem, clock: Callable[[], float] = time.monotonic) -> Result:
    """Fill as many positions as possible, then follow D17, within the time limit.

    `timed_out` means the limit ended the search before every stage was proven best. The
    roster returned is still within the hard rules.
    """
    deadline = clock() + problem.time_limit_seconds
    built = _Model(problem)
    stages = (
        built.filled,
        built.covered_vehicles,
        built.priorities,
        built.toward_contracts,
        built.preferred_days,
        built.second_drivers,
        built.shares,
    )
    placed: dict[int, int] = {}
    timed_out = False
    for stage in stages:
        remaining = deadline - clock()
        if remaining <= 0:
            timed_out = True
            break
        expression, more_is_better = stage()
        if isinstance(expression, int):
            continue  # nothing the solver could change
        if more_is_better:
            built.model.maximize(expression)
        else:
            built.model.minimize(expression)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(remaining, _LEAST_SECONDS)
        solver.parameters.num_workers = WORKERS
        solver.parameters.random_seed = problem.seed % 2**31
        status = solver.solve(built.model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            timed_out = True  # the model always has a solution: an empty roster
            break
        timed_out = status != cp_model.OPTIMAL
        placed = {
            slot_id: person for (slot_id, person), var in built.x.items() if solver.value(var)
        }
        reached = int(solver.value(expression))
        built.model.add(expression >= reached if more_is_better else expression <= reached)
        built.model.clear_hints()  # type: ignore[no-untyped-call]
        for key, var in built.x.items():
            built.model.add_hint(var, placed.get(key[0]) == key[1])
        if timed_out:
            break
    return _result(problem, placed, timed_out)


def _result(problem: Problem, placed: dict[int, int], timed_out: bool) -> Result:
    slots = {slot.id: slot for slot in problem.slots}
    people = {person.id: person for person in problem.people}
    held = {person.id: list(person.booked) for person in problem.people}
    count = {person.id: person.already for person in problem.people}
    for slot_id, person_id in placed.items():
        held[person_id].append(slots[slot_id].period)
        count[person_id] += 1
    missing = []
    for slot_id in sorted(set(slots) - set(placed)):
        slot = slots[slot_id]
        free = [
            person
            for person in sorted(problem.people, key=lambda p: p.id)
            if fits(person, slot) and all(rested(slot.period, other) for other in held[person.id])
        ]
        # A free person below their number can be left over only if the search was cut off.
        reason = "time_limit" if any(count[p.id] < p.cap for p in free) else "no_candidate"
        options = tuple(p.id for p in free if count[p.id] >= p.cap)
        missing.append(Missing(slot_id, reason, options))
    return Result(
        assignments=dict(sorted(placed.items())),
        missing=tuple(missing),
        preferred_days_honored=sum(
            slots[slot_id].day in people[person_id].preferred_days
            for slot_id, person_id in placed.items()
        ),
        timed_out=timed_out,
    )
