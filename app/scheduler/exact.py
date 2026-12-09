"""The weekly roster, solved exactly with OR-Tools CP-SAT (D30).

It takes the scheduler's input (`problem.py`) and returns its output.

**The model.** One yes/no variable for each (position, person) pair that could ever be
chosen. The hard rules are constraints on them: at most one person on a position, nobody
above the number of shifts they asked for, and never two positions without full rest
between them. What never changes (qualified, busy, rest around shifts already held)
decides which variables exist at all, with the same functions as everywhere (`rules.py`).
`tests/scheduler_check.py` checks the results independently.

**The order (D30)** is solved one stage at a time, and each stage fixes its result before
the next, so a lower rule can never cost a higher one:

1. as many positions filled as possible;
2. of those rosters, as many shifts as possible with their essentials: the shift manager,
   the technical lead and a driver for each vehicle;
3. then as many of those essentials as possible on the other shifts;
4. then everyone as close as possible, and evenly, to the number of shifts they asked for;
5. then the weekly priorities, contracts, preferred days and second drivers, and last a
   seeded draw between whatever is still equal.

**What is guaranteed.** Stages 1 to 3 are proven best, or the result says it was cut
short (`timed_out`) and the screen must not present it as the best. The later stages are
wishes: each gets a fixed amount of work and keeps the best it found.

**Repeatable.** One worker, a fixed seed, and limits counted in the solver's own units of
work instead of seconds, so the same input and seed give the same roster. The clock is only
a safety net, and a run it stopped is marked `cut_by_clock`.

The greedy (`greedy.py`) runs first: it is the solver's starting point, and the answer if
the solver finds nothing in time.
"""

import random
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta

from ortools.sat.python import cp_model

from app.scheduler import greedy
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
from app.scheduler.rules import FULL_BREAK, can_drive, certified, fits, rested

# One worker: several search in an order that differs between runs.
WORKERS = 1
# The work each wish stage may do, in CP-SAT's deterministic units (roughly seconds).
_WISH_WORK = 0.5
# The stages that must be proven: positions, complete shifts and their essentials.
PROVEN_STAGES = 3
# The work each of them may do. Far above what a real week needs.
_PROOF_WORK = 20.0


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
            # Everyone's positions that clash at one moment, as one rule each: a position
            # blocks its person from its start until full rest after its end. One rule
            # for the whole group tells the solver far more than a rule for each pair,
            # and so lets it prove the best answer quickly. Two positions of one shift
            # overlap, so they are in a group too.
            for first, _ in chosen:
                start = first.period.start
                clash = [
                    var
                    for slot, var in chosen
                    if slot.period.start <= start < slot.period.end + FULL_BREAK
                ]
                if len(clash) > 1:
                    self.model.add_at_most_one(clash)
        self._same_positions()

    def _same_positions(self) -> None:
        """ "Technician 2" and "technician 3" of one shift are the same job. Without this the
        solver tries every way of swapping them before it can say nothing better exists.
        """
        alike: defaultdict[tuple[int, str], list[Slot]] = defaultdict(list)
        for slot in self.slots:
            if not slot.is_lead:
                alike[slot.shift_id, slot.role].append(slot)
        for slots in alike.values():
            for first, second in zip(slots, slots[1:], strict=False):
                # The first is filled before the second, by the person with the lower id.
                a = [(p, self.x[first.id, p]) for p in self.people if (first.id, p) in self.x]
                b = [(p, self.x[second.id, p]) for p in self.people if (second.id, p) in self.x]
                self.model.add(sum(v for _, v in a) >= sum(v for _, v in b))
                # id(first) <= id(second), switched off when the second is empty.
                beyond = max(self.people, default=0) + 1
                variables = [v for _, v in a] + [v for _, v in b]
                weights = [p for p, _ in a] + [beyond - p for p, _ in b]
                self.model.add(cp_model.LinearExpr.weighted_sum(variables, weights) <= beyond)

    # The soft rules. Each returns an expression and whether more of it is better.

    def filled(self) -> tuple[cp_model.LinearExprT, bool]:
        return sum(self.x.values()), True

    def complete_shifts(self) -> tuple[cp_model.LinearExprT, bool]:
        """Shifts that have what they need to go out: every lead position held and a
        driver for each vehicle.
        """
        ready = []
        for shift_id, slots in self._shifts().items():
            complete = self.model.new_bool_var(f"complete{shift_id}")
            for slot in slots:
                if slot.is_lead:
                    # A lead position that is not here is held already.
                    self.model.add(complete <= sum(self.of_slot.get(slot.id, [])))
            vehicles = slots[0].vehicles
            if vehicles:
                self.model.add(self._driven(shift_id, slots[0]) >= len(vehicles) * complete)
            ready.append(complete)
        return sum(ready), True

    def essentials(self) -> tuple[cp_model.LinearExprT, bool]:
        """Lead positions filled and vehicles with a driver, added up, so that a shift that
        cannot be complete still gets as much of what it needs as possible.
        """
        lead = {slot.id for slot in self.slots if slot.is_lead}
        # One list and one sum: filled lead positions, then each shift's driven vehicles.
        counted: list[cp_model.LinearExprT] = [
            var for (slot_id, _), var in self.x.items() if slot_id in lead
        ]
        counted += [
            self._driven(shift_id, slots[0])
            for shift_id, slots in self._shifts().items()
            if slots[0].vehicles
        ]
        return sum(counted), True

    def _shifts(self) -> dict[int, list[Slot]]:
        found: dict[int, list[Slot]] = {}
        for slot in self.slots:
            found.setdefault(slot.shift_id, []).append(slot)
        return found

    def _driven(self, shift_id: int, shift: Slot) -> cp_model.LinearExprT:
        """Vehicles of one shift that have a driver, one person each (`rules.driver_shortage`)."""
        c1_needed, regular_needed = (shift.vehicles.count(kind) for kind in ("c1", "regular"))
        c1, licensed = (
            shift.crew_licenses.count(kind)
            + sum(var for person, var in self.of_shift[shift_id] if can_drive(person.license, kind))
            for kind in ("c1", "regular")
        )
        by_c1 = self.model.new_int_var(0, c1_needed, f"c1_{shift_id}")
        by_any = self.model.new_int_var(0, regular_needed, f"regular_{shift_id}")
        self.model.add(by_c1 <= c1)
        self.model.add(by_c1 + by_any <= licensed)
        return by_c1 + by_any

    def near_asked(self) -> tuple[cp_model.LinearExprT, bool]:
        """Everyone close to the number of shifts they asked for, and evenly.

        It minimizes the sum of the squares of what each person is short, so two people
        short by one shift each (1 + 1) beat one person short by two (4). Written as a
        gain per shift: with `short` still missing, one more shift lowers the square by
        `2 * short - 1`, so the gains fall and the solver takes them in order.
        """
        gains = []
        for person_id, chosen in self.of_person.items():
            person = self.people[person_id]
            short = person.cap - person.already
            steps = []
            for taken in range(min(short, len(chosen))):
                step = self.model.new_bool_var(f"asked{person_id}_{taken}")
                steps.append(step)
                gains.append((2 * (short - taken) - 1) * step)
            self.model.add(sum(steps) == sum(var for _, var in chosen))
            for lower, higher in zip(steps, steps[1:], strict=False):
                self.model.add(lower >= higher)
        return sum(gains), True

    def seeded_draw(self) -> tuple[cp_model.LinearExprT, bool]:
        """Between rosters equal in everything, a random choice that the seed repeats."""
        rng = random.Random(self.problem.seed)
        return sum(rng.randrange(100) * var for _, var in sorted(self.x.items())), True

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


def solve(problem: Problem, clock: Callable[[], float] = time.monotonic) -> Result:
    """Fill as many positions as possible, then follow D30, within the time limit.

    `timed_out` means the roster may not be the best on positions or essentials; `cut_by_clock`
    that the clock ended some stage. The roster is within the hard rules either way.
    """
    deadline = clock() + problem.time_limit_seconds
    start = greedy.solve(problem, clock)
    placed = dict(start.assignments)
    built = _Model(problem)
    if not built.x:
        return _result(problem, {}, False)
    stages = (
        built.filled,
        built.complete_shifts,
        built.essentials,
        built.near_asked,
        built.priorities,
        built.toward_contracts,
        built.preferred_days,
        built.second_drivers,
        built.seeded_draw,
    )
    timed_out = cut_by_clock = False
    for number, stage in enumerate(stages):
        proof = number < PROVEN_STAGES
        remaining = deadline - clock()
        if remaining <= 0:
            timed_out = timed_out or proof
            cut_by_clock = True
            break
        expression, more_is_better = stage()
        if isinstance(expression, int):
            continue  # nothing the solver could change
        if more_is_better:
            built.model.maximize(expression)
        else:
            built.model.minimize(expression)
        built.model.clear_hints()  # type: ignore[no-untyped-call]
        for (slot_id, person), var in built.x.items():
            built.model.add_hint(var, placed.get(slot_id) == person)
        work = _PROOF_WORK if proof else _WISH_WORK
        solver = cp_model.CpSolver()
        solver.parameters.max_deterministic_time = work
        solver.parameters.max_time_in_seconds = remaining
        solver.parameters.num_workers = WORKERS
        # Reason about whole rules at once. Without it a large week's complete shifts were
        # often left unproven.
        solver.parameters.linearization_level = 2
        solver.parameters.random_seed = problem.seed % 2**31
        status = solver.solve(built.model)
        if status != cp_model.OPTIMAL:
            timed_out = timed_out or proof
            by_clock = solver.response_proto.deterministic_time < work * 0.99
            cut_by_clock = cut_by_clock or by_clock
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if proof:
                break
            continue  # a wish found nothing in its work: keep the roster so far
        placed = {
            slot_id: person for (slot_id, person), var in built.x.items() if solver.value(var)
        }
        reached = int(solver.value(expression))
        built.model.add(expression >= reached if more_is_better else expression <= reached)
    return _result(problem, placed, timed_out, cut_by_clock)


def _result(
    problem: Problem, placed: dict[int, int], timed_out: bool, cut_by_clock: bool = False
) -> Result:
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
        cut_by_clock=cut_by_clock,
    )
