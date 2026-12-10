"""Several rosters for a week, compared, and applying one (`planning/roster_options.py`)."""

import itertools
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    Employee,
    Notification,
    PermissionRole,
    PriorityKind,
    ScheduleRun,
)
from app.scheduler.greedy import solve
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints, priorities, roster_options, scheduling
from app.services.planning.roster_options import FactKind
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )


def leads(session: Session, *names: str) -> list[Employee]:
    return [add_person(session, name, is_shift_manager=True, shifts_per_week=1) for name in names]


def seeds() -> Callable[[], int]:
    counter = itertools.count(1)
    return lambda: next(counter)


def generate(session: Session, boss: Employee) -> roster_options.Options:
    return roster_options.generate(session, boss, WEEK, new_seed=seeds())


def count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def names(option: roster_options.Option) -> list[str]:
    return [placement.employee.first_name for placement in option.placements]


def test_three_different_rosters_and_nothing_is_saved(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben", "gal", "dan", "eli")
    add_shift(session, boss)

    found = generate(session, boss)

    assert len(found.options) == 3
    assert len({tuple(names(option)) for option in found.options}) == 3
    assert (count(session, Assignment), count(session, ScheduleRun)) == (0, 0)
    assert count(session, Notification) == 0


def test_one_possible_roster_is_shown_once(session: Session, boss: Employee) -> None:
    leads(session, "avi")
    add_shift(session, boss)

    [option] = generate(session, boss).options

    assert names(option) == ["avi"]


def test_a_week_with_nothing_to_fill_has_no_options(session: Session, boss: Employee) -> None:
    assert generate(session, boss).options == []


def test_each_option_is_measured_as_if_applied(session: Session, boss: Employee) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    priorities.add(
        session,
        boss,
        WEEK,
        PriorityKind.PERSON_ON_SHIFT,
        employee_id=avi.id,
        shift_id=shift.id,
    )

    [option] = generate(session, boss).options

    assert names(option) == ["avi"]
    assert [(s.employee.id, s.held) for s in option.below_contract] == [(ben.id, 0)]
    assert [status.met for status in option.priorities] == [True]
    assert [entry["job_role"] for entry in option.missing] == ["technician"]
    # Afterwards the week is as it was.
    [now] = priorities.week_priorities(session, boss, WEEK)
    assert not now.met


def test_applying_saves_exactly_what_was_shown(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben", "gal", "dan")
    add_shift(session, boss)
    chosen = generate(session, boss).options[1]

    outcome = roster_options.apply(session, boss, WEEK, chosen.seed, chosen.fingerprint)

    saved = session.scalars(select(Assignment.employee_id)).all()
    assert saved == [placement.employee.id for placement in chosen.placements]
    assert (outcome.run.seed, outcome.run.filled_count) == (chosen.seed, 1)


@pytest.mark.parametrize("change", ["constraint", "new_person", "new_shift"])
def test_nothing_is_saved_if_the_input_changed(
    session: Session, boss: Employee, change: str
) -> None:
    avi, _ = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    chosen = generate(session, boss).options[0]
    if change == "constraint":
        constraints.add_constraint(
            session,
            boss,
            employee_id=avi.id,
            start_at=shift.report_at,
            end_at=shift.end_at,
            reason="family",
        )
    elif change == "new_person":
        leads(session, "gal")
    else:
        add_shift(session, boss, MONDAY + timedelta(days=2))

    with pytest.raises(roster_options.OptionOutdatedError):
        roster_options.apply(session, boss, WEEK, chosen.seed, chosen.fingerprint)

    assert (count(session, Assignment), count(session, ScheduleRun)) == (0, 0)


def test_the_attempts_share_one_time_limit(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben", "gal")
    add_shift(session, boss)
    ticks = itertools.count(step=100)

    found = roster_options.generate(
        session, boss, WEEK, new_seed=seeds(), clock=lambda: next(ticks)
    )

    assert len(found.options) == 1


def test_only_a_general_manager(session: Session, boss: Employee) -> None:
    [avi] = leads(session, "avi")

    with pytest.raises(NotAManagerError):
        roster_options.generate(session, avi, WEEK)
    with pytest.raises(NotAManagerError):
        roster_options.apply(session, avi, WEEK, 1, "0" * 64)


def test_the_fingerprint_ignores_the_order_of_rows(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben")
    add_shift(session, boss, operators=2)
    prepared = scheduling.prepare(session, WEEK, seed=1)
    result = solve(prepared.problem)
    turned = replace(
        prepared.problem,
        slots=prepared.problem.slots[::-1],
        people=prepared.problem.people[::-1],
    )

    assert roster_options.fingerprint_of(turned, result) == roster_options.fingerprint_of(
        prepared.problem, result
    )


def facts(option: roster_options.Option) -> dict[FactKind, tuple[int, int]]:
    return {fact.kind: (fact.count, fact.total) for fact in option.facts}


def test_an_option_explains_itself_from_what_was_measured(session: Session, boss: Employee) -> None:
    avi, _ = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    priorities.add(
        session, boss, WEEK, PriorityKind.PERSON_ON_SHIFT, employee_id=avi.id, shift_id=shift.id
    )

    [option] = generate(session, boss).options

    assert facts(option) == {
        FactKind.MISSING: (1, 2),  # nobody can be the technician
        FactKind.BELOW_CONTRACT: (1, 0),
        FactKind.ALL_PRIORITIES_MET: (1, 1),
        FactKind.MISSING_DRIVERS: (1, 0),  # nobody placed may drive its vehicle
    }


def test_options_are_compared_in_their_explanations(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben", "gal")
    add_shift(session, boss)

    first, second, third = generate(session, boss).options

    # One position, three equal people: nothing sets them apart but who is chosen.
    for option in (first, second, third):
        assert FactKind.SAME_MEASURES in facts(option)
    assert FactKind.DIFFERS_FROM_FIRST not in facts(first)
    assert facts(second)[FactKind.DIFFERS_FROM_FIRST] == (1, 0)


def test_only_a_strictly_better_measure_is_praised(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben")
    add_shift(session, boss)
    base = generate(session, boss).options[0]
    wished = replace(base, preferred_days_met=2)
    plain = replace(base, preferred_days_met=1)

    best, other = roster_options.explain([wished, plain])

    assert FactKind.MOST_PREFERRED_DAYS in {fact.kind for fact in best}
    assert not {fact.kind for fact in other} & {
        FactKind.MOST_PREFERRED_DAYS,
        FactKind.SAME_MEASURES,
    }
