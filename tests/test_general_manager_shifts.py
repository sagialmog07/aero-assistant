"""General managers work only when they choose to: no contract, no shifts unless they give
a number for the week, and never offered as someone to ask about an empty position.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, Employee, PermissionRole
from app.services import roster_warnings, scheduling, shortfalls, submissions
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


@pytest.fixture
def helper(session: Session) -> Employee:
    """A general manager who is also a shift manager, with an old contract number."""
    return add_person(
        session,
        "helper",
        permission_role=PermissionRole.MANAGER,
        is_shift_manager=True,
        shifts_per_week=4,
    )


def placed(session: Session) -> list[int]:
    return list(session.scalars(select(Assignment.employee_id)))


def test_by_default_they_have_no_shifts(session: Session, boss: Employee, helper: Employee) -> None:
    view = submissions.week_view(session, boss, helper.id, WEEK)

    assert view.contract_shifts == 0
    assert submissions.week_entries(session, helper, WEEK).desired_shifts == 0
    assert helper.shifts_per_week == 4  # kept for if the permission is removed


@pytest.mark.parametrize("by_themselves", [True, False])
def test_a_run_places_them_up_to_the_number_given(
    session: Session, boss: Employee, helper: Employee, by_themselves: bool
) -> None:
    for day in range(3):
        add_shift(session, boss, MONDAY + timedelta(days=day))
    actor = helper if by_themselves else boss
    submissions.set_desired_shifts(session, actor, helper.id, WEEK, 2)

    scheduling.run_week(session, boss, WEEK, seed=1)

    assert placed(session) == [helper.id, helper.id]


@pytest.mark.parametrize("count", [-1, 8])
def test_their_number_stays_within_a_week(
    session: Session, boss: Employee, helper: Employee, count: int
) -> None:
    with pytest.raises(submissions.TooManyShiftsError):
        submissions.set_desired_shifts(session, boss, helper.id, WEEK, count)


@pytest.mark.parametrize("count", [None, 1])
def test_a_run_never_offers_them_for_a_missing_position(
    session: Session, boss: Employee, helper: Employee, count: int | None
) -> None:
    for hour in (0, 1):  # two overlapping shifts and a third a day later
        add_shift(session, boss, MONDAY + timedelta(hours=hour))
    add_shift(session, boss, MONDAY + timedelta(days=1))
    employee = add_person(session, "dana", is_shift_manager=True, shifts_per_week=0)
    if count is not None:
        submissions.set_desired_shifts(session, boss, helper.id, WEEK, count)

    run = scheduling.run_week(session, boss, WEEK, seed=1).run

    offered = [entry["options"] for entry in run.missing if entry["position"] == 1]
    assert offered
    assert all(helper.id not in options for options in offered)
    assert any(employee.id in options for options in offered)


def test_the_no_lead_warning_does_not_offer_them(
    session: Session, boss: Employee, helper: Employee
) -> None:
    add_shift(session, boss)
    employee = add_person(session, "dana", is_shift_manager=True, shifts_per_week=0)

    found = roster_warnings.week_warnings(session, boss, WEEK).no_leads

    [operator] = [warning for warning in found if warning.job_role.value == "operator"]
    assert [person.id for person in operator.options] == [employee.id]


def test_they_are_never_below_a_contract(
    session: Session, boss: Employee, helper: Employee
) -> None:
    add_shift(session, boss)

    assert shortfalls.week_shortfalls(session, boss, WEEK) == []
