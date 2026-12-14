"""How often does each solver reach the best possible roster, on weeks whose answer is
known before any solver runs?

uv run python -m comparison.known                  # 200 weeks of each kind
uv run python -m comparison.known --csv out.csv    # also one row per week and solver

A roster is as good as possible when it is legal and ties the answer on three numbers, in
the app's order (D30): positions filled, then shifts with their minimum (shift manager,
technical lead and a driver), then those essentials counted one by one.

The answer comes from one of two places, neither of which uses a solver:

* small weeks: every legal roster is tried (`best_by_trying_all`);
* full-size weeks: a perfect roster is built first and the week around it (`planted`).
"""

import argparse
import csv
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
from pathlib import Path
from statistics import mean

from app.scheduler.problem import Period, Person, Problem, Result, Slot
from comparison.run import SOLVERS
from comparison.weeks import ROLES, SIZES, SUNDAY, TOOLS, Size, priorities, week
from tests.scheduler_check import qualified, too_close, violations


@dataclass(frozen=True, order=True)
class Score:
    """Compared field by field, so an earlier one always beats a later one."""

    filled: int
    complete_shifts: int
    essentials: int


def _can_drive(person: Person, vehicle: str) -> bool:
    return person.license == "c1" or person.license == vehicle == "regular"


def score(problem: Problem, assignments: dict[int, int]) -> Score:
    """For the weeks made here: one vehicle a shift, and nobody assigned beforehand."""
    people = {person.id: person for person in problem.people}
    shifts: dict[int, list[Slot]] = {}
    for slot in problem.slots:
        shifts.setdefault(slot.shift_id, []).append(slot)
    complete = essentials = 0
    for slots in shifts.values():
        leads = sum(s.position == 1 and s.id in assignments for s in slots)
        driven = any(
            _can_drive(people[assignments[s.id]], slots[0].vehicles[0])
            for s in slots
            if s.id in assignments
        )
        complete += leads == 2 and driven
        essentials += leads + driven
    return Score(len(assignments), complete, essentials)


# One shift as one role leaves it: positions filled, lead filled, somebody can drive.
_Shift = tuple[int, bool, bool]


def _outcomes(problem: Problem, role: str, shift_ids: list[int]) -> set[tuple[_Shift, ...]]:
    """Everything the positions of one role can come to, over every legal way to fill them."""
    slots = [slot for slot in problem.slots if slot.role == role]
    taken: dict[int, list[Period]] = {person.id: [] for person in problem.people}
    state: dict[int, _Shift] = {shift_id: (0, False, False) for shift_id in shift_ids}
    found: set[tuple[_Shift, ...]] = set()

    def place(index: int) -> None:
        if index == len(slots):
            found.add(tuple(state[shift_id] for shift_id in shift_ids))
            return
        place(index + 1)  # left empty
        slot = slots[index]
        for person in problem.people:
            mine = taken[person.id]
            if (
                len(mine) >= person.cap
                or not qualified(person, slot)
                or any(busy.overlaps(slot.period) for busy in person.busy)
                or any(too_close(slot.period, other) for other in mine)
            ):
                continue
            before = state[slot.shift_id]
            mine.append(slot.period)
            state[slot.shift_id] = (
                before[0] + 1,
                before[1] or slot.position == 1,
                before[2] or _can_drive(person, slot.vehicles[0]),
            )
            place(index + 1)
            state[slot.shift_id] = before
            mine.pop()

    place(0)
    return found


def best_by_trying_all(problem: Problem) -> Score:
    """The best score any legal roster has. Only for small weeks.

    Each person has one role, so operators and technicians can be tried apart and every
    pair of their outcomes then put together.
    """
    shift_ids = sorted({slot.shift_id for slot in problem.slots})
    operators, technicians = (_outcomes(problem, role, shift_ids) for role in ROLES)
    best = Score(0, 0, 0)
    for first in operators:
        for second in technicians:
            filled = complete = essentials = 0
            for a, b in zip(first, second, strict=True):
                driven = a[2] or b[2]
                filled += a[0] + b[0]
                complete += a[1] and b[1] and driven
                essentials += a[1] + b[1] + driven
            best = max(best, Score(filled, complete, essentials))
    return best


@dataclass(frozen=True)
class Known:
    problem: Problem
    answer: Score
    # The roster the week was built around, or None where the answer came from trying all.
    plant: dict[int, int] | None = None


def planted(size: Size, seed: int, extra: int = 0) -> Known:
    """A week built around a perfect roster: every position filled, every shift complete.

    With `extra` positions added on top, nobody has a shift to spare for them (each person
    asks for exactly what they hold in the plan), so exactly `extra` stay empty.
    """
    rng = random.Random(f"planted/{size.name}/{seed}/{extra}")
    for _ in range(1000):
        found = _plant(rng, size, seed, extra)
        if found:
            return found
    raise RuntimeError(f"could not build a week of size {size.name!r}")


def _plant(rng: random.Random, size: Size, seed: int, extra: int) -> Known | None:
    days = [SUNDAY + timedelta(days=n) for n in range(7)]
    slots: list[Slot] = []
    plant: dict[int, int] = {}
    held: list[list[Slot]] = [[] for _ in range(size.people)]
    for shift_id in range(size.shifts):
        start = rng.choice(days) + timedelta(hours=rng.choice((5, 6, 7, 13, 18)))
        period = Period(start, start + timedelta(hours=rng.choice((8, 10, 12))))
        tool = rng.choice(TOOLS)
        vehicles = (rng.choice(("c1", "regular")),)
        for parity, role in enumerate(ROLES):
            # Even ids are operators, odd ids technicians, as in `weeks.py`.
            free = [
                who
                for who in range(parity, size.people, 2)
                if len(held[who]) < 5 and not any(too_close(period, s.period) for s in held[who])
            ]
            if len(free) < 2:
                return None
            # Those with the fewest shifts first, so the plan is spread like a real roster.
            chosen = sorted(free, key=lambda p: (len(held[p]), rng.random()))[:2]
            for position, who in enumerate(chosen, start=1):
                slot = Slot(
                    len(slots), shift_id, role, position, tool, period, start.date(), vehicles
                )
                slots.append(slot)
                held[who].append(slot)
                plant[slot.id] = who

    drivers: dict[int, str] = {}
    for shift_id in range(size.shifts):
        crew = [plant[s.id] for s in slots if s.shift_id == shift_id]
        needed = next(s.vehicles[0] for s in slots if s.shift_id == shift_id)
        driver = rng.choice(crew)
        if drivers.get(driver) != "c1":
            drivers[driver] = needed

    def person(person_id: int) -> Person:
        role = ROLES[person_id % 2]
        mine = held[person_id]
        tools = {s.tool for s in mine} | {t for t in TOOLS if rng.random() < 0.5}
        lead = any(s.position == 1 for s in mine) or rng.random() < 0.3
        return Person(
            id=person_id,
            is_operator=role == "operator",
            is_technician=role == "technician",
            flies=frozenset((role, tool) for tool in tools),
            is_shift_manager=role == "operator" and lead,
            is_technical_lead=role == "technician" and lead,
            license=drivers.get(person_id) or rng.choice(("none", "none", "regular")),
            # Away only on days that leave the planned shifts alone.
            busy=tuple(
                away
                for away in (Period(day, day + timedelta(days=1)) for day in days)
                if rng.random() < size.constraints
                and not any(away.overlaps(s.period) for s in mine)
            ),
            preferred_days=frozenset(day.date() for day in rng.sample(days, rng.randint(0, 2))),
            cap=len(mine),
            contract=len(mine),
        )

    people = tuple(person(person_id) for person_id in range(size.people))
    shifts = size.shifts
    complete = Score(len(plant), shifts, 3 * shifts)
    for number in range(extra):
        # A third (or later) position of an existing shift.
        like = slots[rng.randrange(4 * shifts)]
        slots.append(replace(like, id=len(slots), position=3 + number))
    problem = Problem(
        slots=tuple(slots),
        people=people,
        seed=seed,
        priorities=priorities(rng, size, days),
    )
    return Known(problem, complete, plant)


def by_trying_all(size: Size, seed: int) -> Known:
    problem = week(size, seed)
    return Known(problem, best_by_trying_all(problem))


TINY = Size("Tiny", people=8, shifts=4, constraints=0.2, priorities=2)
TINY_SHORT = Size("Tiny, short of people", people=6, shifts=4, constraints=0.25, priorities=2)
BUSY = Size("Busy week", people=14, shifts=12, constraints=0.25, priorities=4)
FULL = (SIZES[0], BUSY, SIZES[2])

KINDS: tuple[tuple[str, Callable[[int], Known]], ...] = (
    *((f"{size.name} (all tried)", partial(by_trying_all, size)) for size in (TINY, TINY_SHORT)),
    *((f"{size.name} (planted)", partial(planted, size)) for size in FULL),
    *((f"{size.name}, 4 impossible (planted)", partial(planted, size, extra=4)) for size in FULL),
)


@dataclass(frozen=True)
class Row:
    kind: str
    seed: int
    solver: str
    answer: Score
    got: Score
    legal: bool

    @property
    def optimal(self) -> bool:
        return self.legal and self.got == self.answer


def judge(kind: str, seed: int, known: Known, solver: str, result: Result) -> Row:
    got = score(known.problem, result.assignments)
    legal = not violations(known.problem, result)
    if legal and got > known.answer:
        raise AssertionError(f"{kind}, seed {seed}: {solver} beat the answer key")
    return Row(kind, seed, solver, known.answer, got, legal)


CSV_COLUMNS = (
    "kind",
    "seed",
    "solver",
    "best_filled",
    "filled",
    "best_complete_shifts",
    "complete_shifts",
    "best_essentials",
    "essentials",
    "legal",
    "optimal",
)


def _csv_row(row: Row) -> tuple[object, ...]:
    return (
        row.kind,
        row.seed,
        row.solver,
        row.answer.filled,
        row.got.filled,
        row.answer.complete_shifts,
        row.got.complete_shifts,
        row.answer.essentials,
        row.got.essentials,
        row.legal,
        row.optimal,
    )


def table(kind: str, rows: list[Row]) -> str:
    lines = [
        f"**{kind}**",
        "",
        "| Solver | Optimal | Fewest empty positions | Extra empty, mean (worst) "
        "| Illegal rosters |",
        "|---|---|---|---|---|",
    ]
    for name, _ in SOLVERS:
        own = [row for row in rows if row.solver == name]
        extra = [row.answer.filled - row.got.filled for row in own]
        lines.append(
            f"| {name} "
            f"| {sum(row.optimal for row in own) / len(own):.1%} "
            f"| {extra.count(0) / len(own):.1%} "
            f"| {mean(extra):.2f} ({max(extra)}) "
            f"| {sum(not row.legal for row in own)} |"
        )
    return "\n".join(lines)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weeks", type=int, default=200, help="weeks of each kind")
    parser.add_argument("--csv", type=Path, help="write one row per week and solver here")
    options = parser.parse_args(arguments)
    every: list[Row] = []
    for kind, make in KINDS:
        rows = []
        for seed in range(options.weeks):
            known = make(seed)
            rows += [
                judge(kind, seed, known, name, solver(known.problem)) for name, solver in SOLVERS
            ]
        print(table(kind, rows), end="\n\n", flush=True)
        every += rows
    if options.csv:
        options.csv.parent.mkdir(parents=True, exist_ok=True)
        with options.csv.open("w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(CSV_COLUMNS)
            writer.writerows(_csv_row(row) for row in every)


if __name__ == "__main__":
    main()
