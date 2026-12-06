"""The greedy scheduler on plain data, without a database (`app/scheduler`)."""

import random
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.scheduler.greedy import solve
from app.scheduler.problem import Missing, Period, Person, Problem, Result, Slot
from app.scheduler.repair import fill_gaps
from app.scheduler.rules import driver_shortage
from tests.factories import FLAGS, TOOL_2C, TOOL_3B, flies
from tests.scheduler_check import violations

MONDAY = datetime(2027, 1, 11, tzinfo=UTC)
LICENSES = ["c1", "regular", "none"]


def at(hours: float) -> datetime:
    return MONDAY + timedelta(hours=hours)


def period(start: float, end: float) -> Period:
    return Period(at(start), at(end))


def slot(
    slot_id: int,
    start: float = 8,
    end: float = 16,
    *,
    shift: int | None = None,
    role: str = "operator",
    position: int = 2,
    tool: int = TOOL_2C,
) -> Slot:
    return Slot(
        id=slot_id,
        shift_id=slot_id if shift is None else shift,
        role=role,
        position=position,
        tool=tool,
        period=period(start, end),
        day=at(start).date(),
    )


def operator(person_id: int, **fields: Any) -> Person:
    """A 2c operator who asked for five shifts. Each test changes what it is about."""
    values: dict[str, Any] = {"is_operator": True, "operator_2c": True, "cap": 5} | fields
    held = [name for name in FLAGS if values.pop(name, False)]
    return Person(id=person_id, flies=flies(*held), **values)


def run(slots: list[Slot], people: list[Person], seed: int = 1) -> dict[int, int]:
    problem = Problem(slots=tuple(slots), people=tuple(people), seed=seed)
    result = solve(problem)
    assert violations(problem, result) == []
    return result.assignments


# Hard rules


def test_fills_a_shift_with_its_lead() -> None:
    slots = [slot(1, shift=1, position=1), slot(2, shift=1, position=2)]
    people = [operator(10), operator(11, is_shift_manager=True)]

    assert run(slots, people) == {1: 11, 2: 10}


def test_a_lead_position_needs_the_lead_flag() -> None:
    assert run([slot(1, position=1)], [operator(10)]) == {}


def test_a_shift_crossing_midnight_is_blocked_by_a_constraint_the_next_morning() -> None:
    night = slot(1, 22, 30)  # 22:00 to 06:00 the next day
    busy_next_morning = operator(10, busy=(period(29, 31),))
    free_until_it_starts = operator(11, busy=(period(12, 22),))  # ends as the shift starts

    assert run([night], [busy_next_morning, free_until_it_starts]) == {1: 11}


def test_no_valid_roster_leaves_everything_missing() -> None:
    slots = [slot(1, role="technician"), slot(2, tool=TOOL_3B)]
    problem = Problem(slots=tuple(slots), people=(operator(10),), seed=1)

    result = solve(problem)

    assert result.assignments == {}
    assert result.missing == (Missing(1, "no_candidate"), Missing(2, "no_candidate"))


def test_one_person_is_never_on_two_overlapping_shifts() -> None:
    assert len(run([slot(1, 8, 16), slot(2, 12, 20)], [operator(10)])) == 1


def test_a_shift_they_already_hold_counts_too() -> None:
    assert run([slot(1, 8, 16)], [operator(10, booked=(period(-10, -2),))]) == {}


@pytest.mark.parametrize(("gap", "both"), [(11.5, False), (12, True)])
def test_never_less_than_twelve_hours_of_rest(gap: float, both: bool) -> None:
    slots = [slot(1, 8, 16), slot(2, 16 + gap, 24 + gap)]

    assert len(run(slots, [operator(10)])) == (2 if both else 1)


# The weekly number


def test_never_more_shifts_than_asked_for() -> None:
    slots = [slot(1, 0, 8), slot(2, 24, 32), slot(3, 48, 56)]

    assert len(run(slots, [operator(10, cap=3, already=1)])) == 2


def test_a_person_at_their_number_is_an_option_on_the_missing_slot() -> None:
    full = operator(10, cap=2, already=2)
    busy = operator(11, cap=0, busy=(period(0, 24),))
    problem = Problem(slots=(slot(1),), people=(full, busy), seed=1)

    assert solve(problem).missing == (Missing(1, "no_candidate", options=(10,)),)


def test_the_one_with_fewer_shifts_goes_first() -> None:
    for seed in range(10):
        assert run([slot(1)], [operator(10, cap=3, already=2), operator(11, cap=3)], seed) == {
            1: 11
        }


# Contracts (D17)


def test_below_the_contract_goes_first() -> None:
    # Dana reached her contract and prefers the day; Aviv is one short.
    dana = operator(10, contract=2, already=2, preferred_days=frozenset({MONDAY.date()}))
    aviv = operator(11, contract=3, already=2)

    for seed in range(10):
        assert run([slot(1)], [dana, aviv], seed) == {1: 11}


def test_the_furthest_below_the_contract_goes_first() -> None:
    one_short = operator(10, contract=4, already=3)
    two_short = operator(11, contract=4, already=2)

    for seed in range(10):
        assert run([slot(1)], [one_short, two_short], seed) == {1: 11}


def test_how_far_below_is_a_share_of_the_contract() -> None:
    # One of five is further along than none of two, although it lacks more shifts.
    one_of_five = operator(10, contract=5, already=1)
    none_of_two = operator(11, contract=2)

    for seed in range(10):
        assert run([slot(1)], [one_of_five, none_of_two], seed) == {1: 11}


def test_a_missing_driver_comes_before_the_contract() -> None:
    short = operator(10, contract=3)
    driver = operator(11, license="c1", contract=3, already=3)

    for seed in range(10):
        assert run(driven(1, "c1"), [short, driver], seed) == {0: 11}


def test_extra_shifts_are_shared_in_proportion_to_contracts() -> None:
    # Both reached their contract and asked for more. Six extra shifts on six days:
    # a contract of 4 gets two for each one a contract of 2 gets.
    big = operator(10, contract=4, already=4, cap=10)
    small = operator(11, contract=2, already=2, cap=10)
    days = [slot(n, 24 * n + 8, 24 * n + 16) for n in range(6)]

    for seed in range(10):
        placed = list(run(days, [big, small], seed).values())
        assert (placed.count(10), placed.count(11)) == (4, 2)


def test_without_a_contract_the_fewest_shifts_go_first() -> None:
    busy = operator(10, already=2)
    free = operator(11, already=1)

    for seed in range(10):
        assert run([slot(1)], [busy, free], seed) == {1: 11}


# Preferences and ties


def test_a_preferred_day_wins() -> None:
    monday = MONDAY.date()
    for seed in range(10):
        people = [operator(10), operator(11, preferred_days=frozenset({monday}))]
        assert run([slot(1)], people, seed) == {1: 11}


def test_a_tie_is_decided_by_the_seed() -> None:
    monday = MONDAY.date()
    people = [operator(p, preferred_days=frozenset({monday})) for p in (10, 11)]

    winners = {seed: run([slot(1)], people, seed)[1] for seed in range(20)}

    assert set(winners.values()) == {10, 11}  # either may win
    assert all(run([slot(1)], people, seed)[1] == winners[seed] for seed in range(20))


def test_the_same_seed_gives_the_same_roster() -> None:
    slots = [slot(i, 24 * (i % 5), 24 * (i % 5) + 8, shift=i % 5) for i in range(10)]
    people = [operator(p, cap=2) for p in range(8)]

    assert run(slots, people, seed=42) == run(slots, people, seed=42)


def test_the_hardest_position_is_filled_first() -> None:
    # Slot 1 comes earlier and both could take it; only 10 can lead slot 2, at the same
    # time. Taking the earlier slot first would leave slot 2 without a lead.
    slots = [slot(1, 8, 16), slot(2, 9, 17, position=1)]
    people = [operator(10, is_shift_manager=True), operator(11)]

    for seed in range(10):
        assert run(slots, people, seed) == {1: 11, 2: 10}


# Drivers: each vehicle needs its own


@pytest.mark.parametrize(
    ("vehicles", "licenses", "missing"),
    [
        ((), (), (0, 0)),
        (("regular", "c1"), (), (1, 1)),
        (("regular", "c1"), ("c1",), (0, 1)),  # one person drives one vehicle
        (("regular", "c1"), ("c1", "regular"), (0, 0)),
        (("regular", "c1"), ("c1", "c1"), (0, 0)),  # C1 drives a regular vehicle too
        (("c1",), ("regular", "regular"), (1, 0)),
        (("c1", "c1"), ("c1", "none"), (1, 0)),
        (("regular",), ("none",), (0, 1)),
    ],
)
def test_counts_missing_drivers(
    vehicles: tuple[str, ...], licenses: tuple[str, ...], missing: tuple[int, int]
) -> None:
    assert driver_shortage(vehicles, licenses) == missing


def driven(slots: int, *vehicles: str, crew: tuple[str, ...] = ()) -> list[Slot]:
    """One shift's operator positions, with these vehicles."""
    return [replace(slot(n, shift=1), vehicles=vehicles, crew_licenses=crew) for n in range(slots)]


def test_covering_a_vehicle_beats_a_preferred_day() -> None:
    keen = operator(10, preferred_days=frozenset({MONDAY.date()}))
    driver = operator(11, license="c1")

    for seed in range(10):
        assert run(driven(1, "c1"), [keen, driver], seed) == {0: 11}


def test_both_vehicles_get_a_driver() -> None:
    people = [operator(10, license="regular"), operator(11, license="regular")]
    people += [operator(12), operator(13, license="c1")]

    for seed in range(10):
        chosen = set(run(driven(2, "c1", "regular"), people, seed).values())
        assert 13 in chosen and chosen & {10, 11}


def test_once_covered_a_second_driver_is_preferred() -> None:
    walker, driver = operator(10), operator(11, license="regular")

    for seed in range(10):
        assert run(driven(1, "regular", crew=("regular",)), [walker, driver], seed) == {0: 11}


def test_a_preferred_day_beats_a_second_driver() -> None:
    keen = operator(10, preferred_days=frozenset({MONDAY.date()}))
    driver = operator(11, license="regular")

    for seed in range(10):
        assert run(driven(1, "regular", crew=("regular",)), [keen, driver], seed) == {0: 10}


def test_a_driver_just_placed_counts_for_the_next_position() -> None:
    people = [operator(10, license="c1"), operator(11, license="c1"), operator(12)]
    people += [operator(13, license="regular")]

    for seed in range(10):
        # One C1 holder covers the C1 vehicle; the regular one must not be left to chance.
        chosen = set(run(driven(2, "c1", "regular"), people, seed).values())
        assert chosen & {10, 11} and len(chosen & {10, 11, 13}) == 2


# The repair: augmenting paths after the greedy

TUESDAY, WEDNESDAY, THURSDAY, FRIDAY = 24, 48, 72, 96


def repaired(slots: list[Slot], people: list[Person], greedy: Result) -> Result:
    """Run the repair alone on a greedy result written by hand."""
    problem = Problem(slots=tuple(slots), people=tuple(people), seed=1)
    result = fill_gaps(problem, greedy, random.Random(1), deadline=1.0, clock=lambda: 0.0)
    assert violations(problem, result) == []
    return result


def test_greedy_alone_gets_stuck_and_a_chain_fills_it() -> None:
    """Thursday first (it starts first) goes to Dana, who prefers it and asked for one shift.
    Noa takes one Friday position, and the other is left: Dana is at her number, Noa is on
    Friday already. Moving Dana to Friday and Noa to Thursday fills all three.
    """
    slots = [slot(1, THURSDAY, THURSDAY + 8), slot(2, FRIDAY, FRIDAY + 8)]
    slots.append(slot(3, FRIDAY, FRIDAY + 8))
    dana = operator(10, cap=1, preferred_days=frozenset({at(THURSDAY).date()}))
    people = [dana, operator(11, cap=2)]

    for seed in range(10):
        problem = Problem(slots=tuple(slots), people=tuple(people), seed=seed)
        alone, result = solve(problem, repair=False), solve(problem)

        assert len(alone.missing) == 1
        assert result.missing == ()
        assert result.assignments[1] == 11
        assert {result.assignments[2], result.assignments[3]} == {10, 11}
        assert violations(problem, result) == []


def test_a_chain_moves_someone_the_run_placed() -> None:
    """Only Dana can take Tuesday, and the run put her on Wednesday. Noa can take Wednesday."""
    tuesday, wednesday = slot(1, TUESDAY, TUESDAY + 8), slot(2, WEDNESDAY, WEDNESDAY + 8)
    noa = operator(11, busy=(period(TUESDAY, TUESDAY + 8),))
    greedy = Result(assignments={2: 10}, missing=(Missing(1, "no_candidate"),))

    result = repaired([tuesday, wednesday], [operator(10, cap=1), noa], greedy)

    assert result.assignments == {1: 10, 2: 11}
    assert result.missing == ()


def test_a_longer_chain_moves_several_people() -> None:
    """Tuesday: only 10, who is on Wednesday. Wednesday: 10 or 11, who is on Thursday.
    Thursday: 11 or 12, who is free.
    """
    days = [slot(n, start, start + 8) for n, start in enumerate([TUESDAY, WEDNESDAY, THURSDAY])]
    people = [
        operator(10, cap=1, busy=(period(THURSDAY, THURSDAY + 8),)),
        operator(11, cap=1, busy=(period(TUESDAY, TUESDAY + 8),)),
        operator(12, busy=(period(TUESDAY, WEDNESDAY + 8),)),
    ]
    greedy = Result(assignments={1: 10, 2: 11}, missing=(Missing(0, "no_candidate"),))

    result = repaired(days, people, greedy)

    assert result.assignments == {0: 10, 1: 11, 2: 12}


def test_an_existing_assignment_never_moves() -> None:
    """Dana already holds Wednesday from before the run, so nothing can free her."""
    tuesday = slot(1, TUESDAY, TUESDAY + 8)
    dana = operator(10, booked=(period(TUESDAY + 10, TUESDAY + 18),))
    greedy = Result(missing=(Missing(1, "no_candidate"),))

    result = repaired([tuesday], [dana], greedy)

    assert result.assignments == {}
    assert result.missing == (Missing(1, "no_candidate"),)


def test_with_no_chain_the_options_stay_up_to_date() -> None:
    """Nobody else can take Wednesday, so Dana stays; she is listed as the option."""
    tuesday, wednesday = slot(1, TUESDAY, TUESDAY + 8), slot(2, WEDNESDAY, WEDNESDAY + 8)
    greedy = Result(assignments={2: 10}, missing=(Missing(1, "no_candidate"),))

    result = repaired([tuesday, wednesday], [operator(10, cap=1)], greedy)

    assert result.assignments == {2: 10}
    assert result.missing == (Missing(1, "no_candidate", (10,)),)


def test_the_repair_stops_at_the_time_limit() -> None:
    tuesday, wednesday = slot(1, TUESDAY, TUESDAY + 8), slot(2, WEDNESDAY, WEDNESDAY + 8)
    noa = operator(11, busy=(period(TUESDAY, TUESDAY + 8),))
    problem = Problem(slots=(tuesday, wednesday), people=(operator(10, cap=1), noa), seed=1)
    greedy = Result(assignments={2: 10}, missing=(Missing(1, "no_candidate"),))

    result = fill_gaps(problem, greedy, random.Random(1), deadline=1.0, clock=lambda: 2.0)

    assert result.assignments == {2: 10}  # unchanged, and every slot still accounted for
    assert violations(problem, result) == []


# Running out of time, and bad input


def test_stops_at_the_time_limit() -> None:
    ticks = iter([0.0, 0.0, 99.0, 99.0])
    problem = Problem(
        slots=(slot(1, 0, 8), slot(2, 24, 32)), people=(operator(10),), seed=1, time_limit_seconds=1
    )

    result = solve(problem, clock=lambda: next(ticks))

    assert result.timed_out
    assert [entry.reason for entry in result.missing] == ["time_limit"]
    assert len(result.assignments) == 1


@pytest.mark.parametrize(
    "build",
    [
        lambda: Problem(slots=(slot(1), slot(1)), people=(), seed=1),
        lambda: Problem(slots=(), people=(operator(1), operator(1)), seed=1),
        lambda: Problem(slots=(), people=(), seed=1, time_limit_seconds=0),
        lambda: period(8, 8),
    ],
)
def test_bad_input_is_refused(build: Any) -> None:
    with pytest.raises(ValueError):
        build()


# Random weeks: whatever comes in, no hard rule is broken


@st.composite
def problems(draw: st.DrawFn) -> Problem:
    def stretch() -> Period:
        start = draw(st.integers(0, 7 * 24))
        return period(start, start + draw(st.integers(1, 16)))

    flags = ("is_operator is_technician is_shift_manager is_technical_lead").split()
    days = [MONDAY.date() + timedelta(days=n) for n in range(8)]

    def person(person_id: int) -> Person:
        flagged: dict[str, Any] = {flag: draw(st.booleans()) for flag in flags}
        return Person(
            id=person_id,
            **flagged,
            flies=flies(*(name for name in FLAGS if draw(st.booleans()))),
            license=draw(st.sampled_from(LICENSES)),
            busy=tuple(stretch() for _ in range(draw(st.integers(0, 3)))),
            booked=tuple(stretch() for _ in range(draw(st.integers(0, 2)))),
            preferred_days=frozenset(draw(st.lists(st.sampled_from(days), max_size=3))),
            cap=draw(st.integers(0, 4)),
            already=draw(st.integers(0, 2)),
            contract=draw(st.integers(0, 5)),
        )

    people = tuple(person(person_id) for person_id in range(draw(st.integers(0, 10))))
    slots: list[Slot] = []
    for shift_id in range(draw(st.integers(0, 8))):
        shift = stretch()
        tool = draw(st.sampled_from([TOOL_2C, TOOL_3B]))
        vehicles = tuple(draw(st.lists(st.sampled_from(LICENSES[:2]), max_size=3)))
        crew = tuple(draw(st.lists(st.sampled_from(LICENSES), max_size=2)))
        for role in ("operator", "technician"):
            for position in range(1, draw(st.integers(1, 3)) + 1):
                day: date = shift.start.date()
                new = Slot(len(slots), shift_id, role, position, tool, shift, day)
                slots.append(replace(new, vehicles=vehicles, crew_licenses=crew))
    return Problem(slots=tuple(slots), people=people, seed=draw(st.integers(0, 2**32)))


@settings(max_examples=300, deadline=None)
@given(problems())
def test_no_hard_rule_is_ever_broken(problem: Problem) -> None:
    result = solve(problem)

    assert violations(problem, result) == []
    assert solve(problem) == result  # and the same input gives the same roster
    # The repair only adds: it starts from the greedy's roster and never empties a slot.
    assert len(result.assignments) >= len(solve(problem, repair=False).assignments)


def test_the_checker_finds_a_broken_rule() -> None:
    problem = Problem(slots=(slot(1, position=1),), people=(operator(10),), seed=1)
    wrong = solve(problem).__class__(assignments={1: 10})

    assert violations(problem, wrong) == ["10 is not qualified for slot 1"]


# Size


def test_a_realistic_week_is_fast() -> None:
    """About 80 people and 150 shifts of six positions: 900 slots."""
    people = []
    for person_id in range(80):
        technician = person_id % 2 == 1
        people.append(
            Person(
                id=person_id,
                is_operator=not technician,
                is_technician=technician,
                flies=flies(
                    "technician_2c" if technician else "operator_2c",
                    *(
                        ["technician_3b" if technician else "operator_3b"]
                        if person_id % 3 == 0
                        else []
                    ),
                ),
                is_shift_manager=not technician and person_id % 4 == 0,
                is_technical_lead=technician and person_id % 4 == 1,
                busy=(period(24 * (person_id % 7), 24 * (person_id % 7) + 10),),
                cap=5,
            )
        )
    slots: list[Slot] = []
    for shift_id in range(150):
        start = (shift_id * 7) % (7 * 24)
        for role in ("operator", "technician"):
            for position in (1, 2, 3):
                hours = (start, start + 8)
                new = slot(len(slots), *hours, shift=shift_id, role=role, position=position)
                slots.append(new)
    problem = Problem(slots=tuple(slots), people=tuple(people), seed=7)

    began = time.monotonic()
    result = solve(problem)
    elapsed = time.monotonic() - began

    assert not result.timed_out
    assert violations(problem, result) == []
    assert len(result.assignments) > 300
    assert elapsed < 5  # well under the 10-second limit; usually a fraction of a second
