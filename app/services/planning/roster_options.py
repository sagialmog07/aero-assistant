"""Up to three rosters for a week, compared, and applying one of them.

Generating saves nothing. The algorithm runs with several seeds, which decide only the
ties of its order of choice, and rosters that put the same people on the same shifts are
shown once. So there may be fewer than three.

Each option is measured with the checks the planning screen already uses: it is saved
inside a nested transaction, read back, and rolled back.

Each option carries its explanation: facts drawn from its measures and from comparing
them, with no model or judgement behind them.

No option is stored. Applying one sends back its seed and fingerprint, a hash of
everything the algorithm was given and of what it chose. The server runs the seed again
and saves only if the fingerprint is the same, so nobody saves a roster they did not see.

General managers only. Functions flush but do not commit.
"""

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date
from enum import StrEnum

from sqlalchemy.orm import Session

from app.models import Employee, RosterSlot, ShiftDemand
from app.scheduler.exact import solve
from app.scheduler.problem import Problem, Result
from app.services.people.permissions import require_manager
from app.services.planning import priorities, roster_warnings, scheduling, shortfalls
from app.services.planning.submissions import submission_status
from app.services.planning.weeks import require_week_start

WANTED = 3
# Seeds tried to find that many different rosters.
MAX_ATTEMPTS = 12


class OptionOutdatedError(Exception):
    """The seed no longer gives the roster that was shown."""


@dataclass(frozen=True)
class Placement:
    shift: ShiftDemand
    slot: RosterSlot
    employee: Employee


class FactKind(StrEnum):
    """One thing worth saying about an option. The screen words it in Hebrew."""

    # About the option itself. `count` of `total`.
    ALL_FILLED = "all_filled"  # every empty position gets someone
    MISSING = "missing"  # positions left empty
    # Of the empty ones: someone is free and qualified but already has what they asked for.
    MISSING_COULD_ASK = "missing_could_ask"
    OUT_OF_TIME = "out_of_time"  # empty positions the run did not reach in time
    ALL_AT_CONTRACT = "all_at_contract"
    BELOW_CONTRACT = "below_contract"  # people
    ALL_PRIORITIES_MET = "all_priorities_met"
    PRIORITIES_MET = "priorities_met"
    MISSING_DRIVERS = "missing_drivers"
    PREFERRED_DAYS = "preferred_days"
    # Compared with the other options: strictly better than every one of them.
    FEWEST_MISSING = "fewest_missing"
    FEWEST_BELOW_CONTRACT = "fewest_below_contract"
    MOST_PRIORITIES = "most_priorities"
    FEWEST_MISSING_DRIVERS = "fewest_missing_drivers"
    MOST_PREFERRED_DAYS = "most_preferred_days"
    # Every measure equals every other option's: only who gets which shift differs.
    SAME_MEASURES = "same_measures"
    # `count` placements are not in the first option.
    DIFFERS_FROM_FIRST = "differs_from_first"


@dataclass(frozen=True)
class Fact:
    kind: FactKind
    count: int = 0
    total: int = 0


@dataclass(frozen=True)
class Option:
    seed: int
    fingerprint: str
    timed_out: bool
    placements: list[Placement]
    missing: list[dict[str, object]]  # as `ScheduleRun.missing`
    # About the whole week as it would be with this option applied.
    below_contract: list[shortfalls.Shortfall]
    priorities: list[priorities.PriorityStatus]
    missing_drivers: list[roster_warnings.MissingDrivers]
    # About the positions this option fills.
    preferred_days_met: int
    # Its explanation, which needs the other options too (`explain`).
    facts: tuple[Fact, ...] = ()


@dataclass(frozen=True)
class Options:
    options: list[Option]  # empty when the week has no position to fill
    not_submitted: list[Employee]


def generate(
    session: Session,
    manager: Employee,
    week_start: date,
    *,
    new_seed: Callable[[], int] = scheduling.new_seed,
    clock: Callable[[], float] = time.monotonic,
) -> Options:
    """The attempts share one run's time limit."""
    require_manager(manager)
    require_week_start(week_start)
    scheduling.take_scheduler_lock(session)
    prepared = scheduling.prepare(session, week_start, new_seed())
    not_submitted = submission_status(session, week_start).missing
    if not prepared.empty:
        return Options([], not_submitted)

    problem = prepared.problem
    deadline = clock() + problem.time_limit_seconds
    found: list[Option] = []
    seen: set[frozenset[tuple[int, str, bool, int]]] = set()
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            left = deadline - clock()
            if left <= 0:
                break
            problem = replace(problem, seed=new_seed(), time_limit_seconds=left)
        result = solve(problem)
        if result.cut_by_clock and found:
            break  # cut short by what was left, so applying it might not repeat it
        same = _who_is_where(prepared, result)
        if same in seen:
            continue
        seen.add(same)
        found.append(_measure(session, manager, replace(prepared, problem=problem), result))
        if len(found) == WANTED:
            break
    facts = explain(found)
    return Options(
        [replace(option, facts=of) for option, of in zip(found, facts, strict=True)], not_submitted
    )


def explain(options: Sequence[Option]) -> list[tuple[Fact, ...]]:
    """A short explanation of each option, made only from what was measured about it. No
    judgement is added: the screen puts each fact into one Hebrew sentence.
    """
    measures = [_measures(option) for option in options]
    first = _placed(options[0]) if options else set()
    result = []
    for index, option in enumerate(options):
        facts = _own_facts(option)
        others = measures[:index] + measures[index + 1 :]
        if others:
            mine = measures[index]
            # Every measure is written so that more is better.
            better = [
                Fact(kind)
                for place, kind in enumerate(_COMPARED)
                if all(mine[place] > other[place] for other in others)
            ]
            if all(other == mine for other in others):
                better = [Fact(FactKind.SAME_MEASURES)]
            facts += better
        if index:
            facts.append(Fact(FactKind.DIFFERS_FROM_FIRST, len(_placed(option) - first)))
        result.append(tuple(facts))
    return result


# In the order of `_measures`.
_COMPARED = (
    FactKind.FEWEST_MISSING,
    FactKind.FEWEST_BELOW_CONTRACT,
    FactKind.MOST_PRIORITIES,
    FactKind.FEWEST_MISSING_DRIVERS,
    FactKind.MOST_PREFERRED_DAYS,
)


def _measures(option: Option) -> tuple[int, int, int, int, int]:
    return (
        -len(option.missing),
        -len(option.below_contract),
        sum(status.met for status in option.priorities),
        -_drivers(option),
        option.preferred_days_met,
    )


def _drivers(option: Option) -> int:
    return sum(shift.c1 + shift.regular for shift in option.missing_drivers)


def _placed(option: Option) -> set[tuple[int, int]]:
    return {(p.slot.id, p.employee.id) for p in option.placements}


def _own_facts(option: Option) -> list[Fact]:
    filled, empty = len(option.placements), len(option.missing)
    if not empty:
        facts = [Fact(FactKind.ALL_FILLED, filled, filled)]
    else:
        facts = [Fact(FactKind.MISSING, empty, filled + empty)]
        could_ask = sum(bool(entry["options"]) for entry in option.missing)
        late = sum(entry["reason"] == "time_limit" for entry in option.missing)
        if could_ask:
            facts.append(Fact(FactKind.MISSING_COULD_ASK, could_ask, empty))
        if late:
            facts.append(Fact(FactKind.OUT_OF_TIME, late, empty))
    below = len(option.below_contract)
    facts.append(Fact(FactKind.BELOW_CONTRACT, below) if below else Fact(FactKind.ALL_AT_CONTRACT))
    if option.priorities:
        met = sum(status.met for status in option.priorities)
        total = len(option.priorities)
        kind = FactKind.ALL_PRIORITIES_MET if met == total else FactKind.PRIORITIES_MET
        facts.append(Fact(kind, met, total))
    if _drivers(option):
        facts.append(Fact(FactKind.MISSING_DRIVERS, _drivers(option)))
    if option.preferred_days_met:
        facts.append(Fact(FactKind.PREFERRED_DAYS, option.preferred_days_met))
    return facts


def apply(
    session: Session, manager: Employee, week_start: date, seed: int, fingerprint: str
) -> scheduling.RunOutcome:
    """Save the option, recorded as a run."""
    require_manager(manager)
    require_week_start(week_start)
    scheduling.take_scheduler_lock(session)
    prepared = scheduling.prepare(session, week_start, seed)
    result = solve(prepared.problem)
    if fingerprint_of(prepared.problem, result) != fingerprint:
        raise OptionOutdatedError
    return scheduling.save_run(session, manager, prepared, result)


def fingerprint_of(problem: Problem, result: Result) -> str:
    """The same for the same input and choices, whatever order the database gave rows in.
    The seed and the time limit are left out: they are how the choices were made.
    """
    given = replace(problem, seed=0, time_limit_seconds=1.0)
    text = json.dumps([_plain(given), sorted(result.assignments.items())])
    return hashlib.sha256(text.encode()).hexdigest()


def _plain(value: object) -> object:
    """JSON values, with every collection sorted: no list in a `Problem` has a meaningful
    order.
    """
    if is_dataclass(value):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, tuple | frozenset):
        return sorted((_plain(item) for item in value), key=json.dumps)
    if isinstance(value, date):  # and datetime
        return value.isoformat()
    return value


def _who_is_where(
    prepared: scheduling.Prepared, result: Result
) -> frozenset[tuple[int, str, bool, int]]:
    """Rosters that differ only in who is operator 2 and who operator 3 count as one."""
    found = []
    for slot_id, employee_id in result.assignments.items():
        shift, slot = prepared.empty[slot_id]
        found.append((shift.id, slot.job_role.value, slot.position == 1, employee_id))
    return frozenset(found)


def _measure(
    session: Session, manager: Employee, prepared: scheduling.Prepared, result: Result
) -> Option:
    week_start = prepared.week_start
    trial = session.begin_nested()
    try:
        scheduling.save_assignments(session, prepared.empty, result)
        below = shortfalls.week_shortfalls(session, manager, week_start)
        wishes = priorities.week_priorities(session, manager, week_start)
        drivers = roster_warnings.week_warnings(session, manager, week_start).missing_drivers
    finally:
        trial.rollback()
    employees = {employee.id: employee for employee in prepared.employees}
    placements = [
        Placement(*prepared.empty[slot_id], employees[employee_id])
        for slot_id, employee_id in result.assignments.items()
    ]
    placements.sort(
        key=lambda p: (p.shift.report_at, p.shift.id, p.slot.job_role.value, p.slot.position)
    )
    return Option(
        seed=prepared.problem.seed,
        fingerprint=fingerprint_of(prepared.problem, result),
        timed_out=result.timed_out,
        placements=placements,
        missing=scheduling.missing_entries(prepared, result),
        below_contract=below,
        priorities=wishes,
        missing_drivers=drivers,
        preferred_days_met=result.preferred_days_honored,
    )
