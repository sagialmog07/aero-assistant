"""The exact solver the app uses (`app/scheduler/exact.py`, D30), also against the greedy."""

import csv
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.scheduler import exact
from app.scheduler.exact import solve
from app.scheduler.greedy import solve as greedy
from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Missing,
    Priority,
    Problem,
    Result,
    Slot,
)
from app.scheduler.rules import driver_shortage
from comparison import run
from comparison.measures import Measures, measure
from comparison.weeks import SIZES, week
from tests.scheduler_check import violations
from tests.test_scheduler_engine import at, driven, operator, problems, slot
from tests.test_scheduler_priorities import with_priorities


def solved(slots: list[Slot], *people: object, **fields: object) -> dict[int, int]:
    problem = Problem(slots=tuple(slots), people=tuple(people), seed=1, **fields)  # type: ignore[arg-type]
    result = solve(problem)
    assert violations(problem, result) == []
    assert not result.timed_out
    return result.assignments


# Hard rules, on whatever comes in. Fewer examples than for the greedy: each one starts a
# solver.


@st.composite
def restricted(draw: st.DrawFn) -> Problem:
    """Also with people who may only be placed on some shifts, as general managers are."""
    problem = draw(with_priorities())
    shifts = sorted({s.shift_id for s in problem.slots}) or [0]
    only = st.none() | st.frozensets(st.sampled_from(shifts), max_size=2)
    return replace(
        problem, people=tuple(replace(p, only_shifts=draw(only)) for p in problem.people)
    )


@settings(max_examples=60, deadline=None)
@given(restricted())
def test_neither_solver_breaks_a_hard_rule(problem: Problem) -> None:
    for result in (greedy(problem), solve(problem)):
        assert violations(problem, result) == []


@settings(max_examples=40, deadline=None)
@given(problems())
def test_it_never_leaves_more_missing_than_the_greedy(problem: Problem) -> None:
    result = solve(problem)

    if not result.timed_out:
        assert len(result.missing) <= len(greedy(problem).missing)


# The soft rules, in the order of D17


def test_filling_comes_before_a_priority() -> None:
    # 10 is wished off Monday, but is the only one who can fill it.
    wish = Priority(PERSON_NOT_ON_DAY, person_id=10, day=at(8).date())

    assert solved([slot(1)], operator(10), priorities=(wish,)) == {1: 10}


def test_a_missing_driver_comes_before_a_priority() -> None:
    wish = Priority(PERSON_ON_SHIFT, person_id=11, shift_id=1)
    people = (operator(10, license="c1"), operator(11, license="none"))

    assert solved(driven(1, "c1"), *people, priorities=(wish,)) == {0: 10}


def test_a_priority_comes_before_the_contract() -> None:
    wish = Priority(PERSON_ON_SHIFT, person_id=11, shift_id=1)

    assert solved([slot(1)], operator(10, contract=3), operator(11), priorities=(wish,)) == {1: 11}


def test_the_contract_comes_before_a_preferred_day() -> None:
    preferring = operator(11, preferred_days=frozenset({at(8).date()}))

    assert solved([slot(1)], operator(10, contract=3), preferring) == {1: 10}


def test_a_preferred_day_wins_between_equals() -> None:
    preferring = operator(11, preferred_days=frozenset({at(8).date()}))

    assert solved([slot(1)], operator(10), preferring) == {1: 11}


def test_certified_people_and_days_apart() -> None:
    slots = [slot(1, 8, 16), slot(2, 32, 40)]
    wishes = (
        Priority(NOT_DAYS_IN_A_ROW, person_id=10),
        Priority(CERTIFIED_ON_SHIFT, shift_id=2, certification=2, count=1),
    )
    certified = operator(11, operator_3b=True)

    assert solved(slots, operator(10), certified, priorities=wishes)[2] == 11


def test_a_position_nobody_can_take_lists_who_to_ask() -> None:
    result = solve(Problem(slots=(slot(1),), people=(operator(10, cap=0),), seed=1))

    assert result.missing == (Missing(1, "no_candidate", (10,)),)


def test_the_time_limit_ends_it_with_a_roster_within_the_rules() -> None:
    ticks = iter([0.0, 100.0])
    problem = Problem(slots=(slot(1),), people=(operator(10),), seed=1, time_limit_seconds=1)

    result = solve(problem, clock=lambda: next(ticks, 100.0))

    assert result.timed_out  # so the screen does not call it the best
    assert result.cut_by_clock
    assert result.assignments == {1: 10}  # the greedy's starting roster
    assert violations(problem, result) == []


# D30: the most positions, then the most leads, then close to what was asked


def week_that_traps_the_greedy() -> Problem:
    """Dana (10) asked for one shift and Noa (11) for three. Only Noa can take C, which is
    hardest, but taking it costs Noa the three shifts within twelve hours of it.
    """
    a, b = slot(1, 60, 68), slot(2, 60, 68)
    c, d = slot(3, 72, 80), slot(4, 84, 92)
    dana = operator(10, cap=1, busy=(c.period,))
    return Problem(slots=(a, b, c, d), people=(dana, operator(11, cap=3)), seed=1)


def test_it_fills_the_week_that_traps_the_greedy() -> None:
    problem = week_that_traps_the_greedy()

    result = solve(problem)

    assert violations(problem, result) == []
    assert len(result.assignments) == 3
    assert [entry.slot_id for entry in result.missing] == [3]
    assert not result.timed_out


def test_a_lead_position_is_filled_before_another() -> None:
    # One person and two shifts at the same time, so only one position can be filled.
    lead = slot(2, position=1)
    other = replace(slot(1), period=lead.period)
    wish = Priority(PERSON_ON_SHIFT, person_id=10, shift_id=1)

    assert solved([other, lead], operator(10, is_shift_manager=True), priorities=(wish,)) == {2: 10}


def test_a_driver_comes_before_what_was_asked() -> None:
    # The one without a licence is further from what they asked for, and still waits.
    people = (operator(10, cap=1, license="c1"), operator(11, cap=4, license="none"))

    assert solved(driven(1, "c1"), *people) == {0: 10}


def test_a_complete_shift_comes_before_two_half_ready_ones() -> None:
    # One lead and one driver for two shifts. Together they make one shift ready to go;
    slots = [
        replace(slot(number, start, start + 8, shift=shift, position=position), vehicles=("c1",))
        for number, start, shift, position in (
            (1, 8, 1, 1),
            (2, 8, 1, 2),
            (3, 32, 2, 1),
            (4, 32, 2, 2),
        )
    ]
    people = (
        operator(10, cap=1, is_shift_manager=True),
        operator(12, cap=1, license="c1"),
        operator(13, cap=1),
    )
    apart = (
        Priority(PERSON_ON_SHIFT, person_id=10, shift_id=1),
        Priority(PERSON_ON_SHIFT, person_id=12, shift_id=2),
    )

    chosen = solved(slots, *people, priorities=apart)

    shift_of = {person: (1 if slot_id <= 2 else 2) for slot_id, person in chosen.items()}
    assert shift_of[10] == shift_of[12]


def test_what_is_short_is_shared_evenly() -> None:
    # Four shifts, two people who each asked for three: two each, not three and one.
    slots = [slot(n, 24 * n + 8, 24 * n + 16) for n in range(4)]

    chosen = solved(slots, operator(10, cap=3), operator(11, cap=3))

    assert sorted(chosen.values()) == [10, 10, 11, 11]


def test_the_one_further_from_what_they_asked_gets_the_shift() -> None:
    assert solved([slot(1)], operator(10, cap=2), operator(11, cap=5)) == {1: 11}


def _tiers(problem: Problem, chosen: dict[int, int]) -> tuple[int, int, int]:
    """(positions filled, complete shifts, essentials), worked out apart from the solver."""
    people = {person.id: person for person in problem.people}
    complete = essentials = 0
    for shift in {s.shift_id for s in problem.slots}:
        slots = [s for s in problem.slots if s.shift_id == shift]
        licenses = [people[chosen[s.id]].license for s in slots if s.id in chosen]
        leads = [s.id in chosen for s in slots if s.is_lead]
        short = sum(driver_shortage(slots[0].vehicles, licenses))
        complete += all(leads) and not short
        essentials += sum(leads) + len(slots[0].vehicles) - short
    return len(chosen), complete, essentials


def _best_by_trying_everything(problem: Problem) -> tuple[int, int, int]:
    best = (0, 0, 0)

    def go(index: int, chosen: dict[int, int]) -> None:
        nonlocal best
        if index == len(problem.slots):
            best = max(best, _tiers(problem, chosen))
            return
        go(index + 1, chosen)
        for person in problem.people:
            found = {**chosen, problem.slots[index].id: person.id}
            empty = tuple(Missing(s.id, "no_candidate") for s in problem.slots if s.id not in found)
            if not violations(problem, Result(assignments=found, missing=empty)):
                go(index + 1, found)

    go(0, {})
    return best


@st.composite
def tight(draw: st.DrawFn) -> Problem:
    """Small weeks where shifts crowd each other and share crews and vehicles, so that one
    choice blocks others.
    """
    shifts = draw(st.lists(st.sampled_from((60, 72, 84, 96)), min_size=1, max_size=3))
    slots: list[Slot] = []
    for shift, start in enumerate(shifts):
        vehicles = draw(st.sampled_from(((), ("c1",), ("regular",), ("c1", "regular"))))
        for position in draw(st.sampled_from(((1,), (2,), (1, 2), (2, 3)))):
            new = slot(len(slots), start, start + 8, shift=shift, position=position)
            slots.append(replace(new, vehicles=vehicles))
    people = tuple(
        operator(
            10 + number,
            cap=draw(st.integers(0, 3)),
            is_shift_manager=draw(st.booleans()),
            license=draw(st.sampled_from(("c1", "regular", "none"))),
            busy=tuple(s.period for s in slots if draw(st.booleans()) and draw(st.booleans())),
        )
        for number in range(draw(st.integers(1, 3)))
    )
    return Problem(slots=tuple(slots), people=people, seed=draw(st.integers(0, 100)))


@settings(max_examples=150, deadline=None)
@given(tight().filter(lambda p: len(p.slots) <= 5))
def test_no_roster_does_better_on_positions_or_essentials(problem: Problem) -> None:
    result = solve(problem)

    assert violations(problem, result) == []
    assert _tiers(problem, result.assignments) == _best_by_trying_everything(problem)
    assert not result.timed_out


def test_the_same_seed_gives_the_same_roster_and_others_may_not() -> None:
    problem = week(SIZES[0], 2)

    again = [solve(problem).assignments for _ in range(3)]
    others = [solve(replace(problem, seed=seed)).assignments for seed in range(2, 8)]

    assert again[0] == again[1] == again[2]
    assert any(other != again[0] for other in others)


def test_wishes_cut_short_by_work_are_not_called_short_of_positions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No work at all for the wishes: the positions are still proven, and it still repeats.
    monkeypatch.setattr(exact, "_WISH_WORK", 0.000001)

    result = solve(week(SIZES[2], 0, time_limit_seconds=60))

    assert not result.timed_out
    assert not result.cut_by_clock


# The comparison itself


def test_the_made_up_weeks_repeat() -> None:
    assert week(SIZES[0], 3) == week(SIZES[0], 3)
    assert week(SIZES[0], 3) != week(SIZES[0], 4)


def test_both_solvers_are_measured_by_the_same_code() -> None:
    problem = week(SIZES[0], 1)

    by_greedy, by_cpsat = (measure(problem, found(problem)) for found in (greedy, solve))

    assert by_cpsat.missing <= by_greedy.missing


def test_it_prints_a_table() -> None:
    problems = [week(SIZES[0], 0, time_limit_seconds=10)]

    text = run.table(SIZES[0], problems, run.solve_all(problems))

    assert [line.split("|")[1].strip() for line in text.splitlines()[-3:]] == [
        name for name, _ in run.SOLVERS
    ]


def test_csv_option_adds_a_row_per_week_and_solver(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "SIZES", SIZES[:2])
    path = tmp_path / "new folder" / "weeks.csv"

    run.main(["--weeks", "2", "--csv", str(path)])

    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert tuple(rows[0]) == run.CSV_COLUMNS
    assert [(r["size"], r["seed"], r["solver"]) for r in rows] == [
        (size.name, str(seed), name)
        for size in SIZES[:2]
        for seed in range(2)
        for name, _ in run.SOLVERS
    ]
    measured = measure(week(SIZES[0], 1), solve(week(SIZES[0], 1)))
    last = rows[5]  # the first size, seed 1, CP-SAT
    assert int(last["missing"]) == measured.missing
    assert int(last["missing_drivers"]) == measured.missing_drivers
    assert {(r["solver"] == run.EXACT, r["status"]) for r in rows} == {
        (True, "OPTIMAL"),
        (False, ""),
    }
    printed = capsys.readouterr()
    assert "proved OPTIMAL" not in printed.out
    assert f"{SIZES[1].name}: CP-SAT proved OPTIMAL in 100.0% of weeks." in printed.err


def test_the_summary_counts_the_weeks_greedy_fell_behind() -> None:
    def found(missing: int, timed_out: bool = False) -> run.Run:
        return run.Run(Measures(missing, 0, 0, 0, 0), 0.0, timed_out)

    text = run.summary(
        SIZES[0],
        {
            "Greedy": [found(3), found(5), found(2), found(7)],
            run.EXACT: [found(3), found(2), found(2, timed_out=True), found(6)],
        },
    )

    assert "proved OPTIMAL in 75.0% of weeks" in text
    assert "matched CP-SAT on missing positions in 50.0% of weeks" in text
    assert "mean 1.00, worst 3." in text
