"""The coordinator's weekly priorities in the scheduler, on plain data (step 2 of D17)."""

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.scheduler.greedy import solve
from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    PRIORITY_KINDS,
    Person,
    Priority,
    Problem,
    Slot,
)
from tests.factories import TOOL_2C, TOOL_3B, flies
from tests.scheduler_check import violations
from tests.test_scheduler_engine import MONDAY, at, operator, problems, slot

SEEDS = range(10)


def run(slots: list[Slot], people: list[Person], *wishes: Priority, seed: int) -> dict[int, int]:
    problem = Problem(tuple(slots), tuple(people), seed=seed, priorities=wishes)
    result = solve(problem)
    assert violations(problem, result) == []
    return result.assignments


def test_a_person_on_a_shift() -> None:
    wish = Priority(PERSON_ON_SHIFT, person_id=11, shift_id=1)
    for seed in SEEDS:
        assert run([slot(1)], [operator(10), operator(11)], wish, seed=seed) == {1: 11}


def test_a_priority_comes_before_the_contract() -> None:
    """Step 2 before step 3: Dana is below her contract, but Aviv is the coordinator's wish."""
    dana, aviv = operator(10, contract=3), operator(11)
    wish = Priority(PERSON_ON_SHIFT, person_id=11, shift_id=1)
    for seed in SEEDS:
        assert run([slot(1)], [dana, aviv], wish, seed=seed) == {1: 11}


def test_a_person_wanted_later_is_not_used_up_first() -> None:
    """Shift 1 comes first, and would leave Aviv too little rest for shift 2, his wish."""
    early, late = slot(1, 0, 8), slot(2, 10, 18)
    wish = Priority(PERSON_ON_SHIFT, person_id=11, shift_id=2)
    for seed in SEEDS:
        assert run([early, late], [operator(10), operator(11)], wish, seed=seed) == {1: 10, 2: 11}


def test_a_person_not_on_a_day() -> None:
    wish = Priority(PERSON_NOT_ON_DAY, person_id=10, day=MONDAY.date())
    for seed in SEEDS:
        assert run([slot(1)], [operator(10), operator(11)], wish, seed=seed) == {1: 11}


def test_a_priority_never_leaves_a_position_empty() -> None:
    """Only Dana fits, so she goes, wish or not."""
    wish = Priority(PERSON_NOT_ON_DAY, person_id=10, day=MONDAY.date())
    assert run([slot(1)], [operator(10)], wish, seed=1) == {1: 10}


def test_covering_a_vehicle_comes_before_a_priority() -> None:
    """Step 1 before step 2: only Dana can drive the shift's C1 vehicle."""
    driven = replace(slot(1), vehicles=("c1",))
    wish = Priority(PERSON_NOT_ON_DAY, person_id=10, day=MONDAY.date())
    for seed in SEEDS:
        assert run([driven], [operator(10, license="c1"), operator(11)], wish, seed=seed) == {1: 10}


def test_certified_people_on_a_shift() -> None:
    """Two positions on a 2c shift; the coordinator wants one person certified on 3b."""
    positions = [slot(1, shift=7), slot(2, shift=7, position=3)]
    people = [operator(10, contract=2), operator(11, contract=2), operator(12, operator_3b=True)]
    wish = Priority(CERTIFIED_ON_SHIFT, shift_id=7, certification=TOOL_3B, count=1)
    for seed in SEEDS:
        assert 12 in run(positions, people, wish, seed=seed).values()


def test_a_technician_certification_counts_too() -> None:
    wish = Priority(CERTIFIED_ON_SHIFT, shift_id=1, certification=TOOL_3B, count=1)
    tech = slot(1, role="technician")
    people = [
        Person(id=10, is_technician=True, flies=flies("technician_2c"), cap=5, contract=2),
        Person(id=11, is_technician=True, flies=flies("technician_2c", "technician_3b"), cap=5),
    ]
    for seed in SEEDS:
        assert run([tech], people, wish, seed=seed) == {1: 11}


def test_certified_people_already_on_the_shift_count() -> None:
    """One 3b holder is on the shift from before, so the wish is met: the contract decides."""
    people = [operator(10, contract=2), operator(11, operator_3b=True)]
    wish = Priority(CERTIFIED_ON_SHIFT, shift_id=1, certification=TOOL_3B, count=1, already=1)
    for seed in SEEDS:
        assert run([slot(1)], people, wish, seed=seed) == {1: 10}


def test_not_two_days_in_a_row() -> None:
    """Noa already works Monday, from before the run; Tuesday would make two in a row."""
    tuesday = slot(1, 24, 32)
    noa = operator(10, booked_days=frozenset({MONDAY.date()}))
    wish = Priority(NOT_DAYS_IN_A_ROW, person_id=10)
    for seed in SEEDS:
        assert run([tuesday], [noa, operator(11)], wish, seed=seed) == {1: 11}


def test_a_day_in_between_is_fine() -> None:
    wednesday = slot(1, 48, 56)
    noa = operator(10, booked_days=frozenset({MONDAY.date()}))
    wish = Priority(NOT_DAYS_IN_A_ROW, person_id=10)
    chosen = {run([wednesday], [noa, operator(11)], wish, seed=seed)[1] for seed in SEEDS}
    assert chosen == {10, 11}  # a plain tie, decided by the seed


def test_days_placed_by_the_run_count_too() -> None:
    """Monday goes to Noa first (only she fits it); then Tuesday should go to Aviv."""
    monday = slot(1, 0, 8, position=1)
    tuesday = slot(2, 24, 32)
    noa = operator(10, is_shift_manager=True)
    wish = Priority(NOT_DAYS_IN_A_ROW, person_id=10)
    for seed in SEEDS:
        assert run([monday, tuesday], [noa, operator(11)], wish, seed=seed) == {1: 10, 2: 11}


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError):
        Priority("person_on_moon", person_id=1)


@st.composite
def with_priorities(draw: st.DrawFn) -> Problem:
    problem = draw(problems())
    person_ids = [p.id for p in problem.people] or [0]
    shift_ids = sorted({s.shift_id for s in problem.slots}) or [0]
    days = [at(24 * n).date() for n in range(8)]
    wishes = []
    for _ in range(draw(st.integers(0, 6))):
        kind = draw(st.sampled_from(PRIORITY_KINDS))
        wishes.append(
            Priority(
                kind,
                person_id=None if kind == CERTIFIED_ON_SHIFT else draw(st.sampled_from(person_ids)),
                shift_id=draw(st.sampled_from(shift_ids)),
                day=draw(st.sampled_from(days)),
                certification=draw(st.sampled_from([TOOL_2C, TOOL_3B])),
                count=draw(st.integers(1, 3)),
                already=draw(st.integers(0, 2)),
            )
        )
    people = tuple(
        replace(p, booked_days=frozenset(b.start.date() for b in p.booked)) for p in problem.people
    )
    return replace(problem, people=people, priorities=tuple(wishes))


@settings(max_examples=200, deadline=None)
@given(with_priorities())
def test_priorities_never_break_a_hard_rule(problem: Problem) -> None:
    result = solve(problem)

    assert violations(problem, result) == []
    assert solve(problem) == result  # and the same input gives the same roster
