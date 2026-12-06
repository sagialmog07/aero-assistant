"""CP-SAT, the second solver, compared with the greedy on the same input (`comparison/`)."""

from dataclasses import replace

from hypothesis import given, settings
from hypothesis import strategies as st

from app.scheduler.greedy import solve as greedy
from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Missing,
    Priority,
    Problem,
    Slot,
)
from comparison import run
from comparison.cpsat import solve
from comparison.measures import measure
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


def test_extra_shifts_are_shared_in_proportion_to_contracts() -> None:
    # Six shifts on separate days, beyond contracts of 2 and 1: twice as many for the first.
    slots = [slot(n, 24 * n + 8, 24 * n + 16) for n in range(6)]

    chosen = solved(slots, operator(10, contract=2, cap=6), operator(11, contract=1, cap=6))

    assert sorted(chosen.values()) == [10, 10, 10, 10, 11, 11]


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

    assert result.timed_out
    assert result.assignments == {}
    assert result.missing == (Missing(1, "time_limit"),)


# The comparison itself


def test_the_made_up_weeks_repeat() -> None:
    assert week(SIZES[0], 3) == week(SIZES[0], 3)
    assert week(SIZES[0], 3) != week(SIZES[0], 4)


def test_both_solvers_are_measured_by_the_same_code() -> None:
    problem = week(SIZES[0], 1)

    by_greedy, by_cpsat = (measure(problem, found(problem)) for found in (greedy, solve))

    assert by_cpsat.missing <= by_greedy.missing


def test_it_prints_a_table() -> None:
    text = run.table(SIZES[0], weeks=1, time_limit=10)

    assert [line.split("|")[1].strip() for line in text.splitlines()[-3:]] == [
        name for name, _ in run.SOLVERS
    ]
