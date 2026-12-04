"""General managers are placed only on purpose (D19): no contract and no shift number, never
placed by a run, and never offered as someone to ask about an empty position.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, Employee, PermissionRole, WeeklySubmission
from app.services import assignments, roster_warnings, scheduling, shortfalls, submissions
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


def test_they_have_no_contract_and_no_shifts(
    session: Session, boss: Employee, helper: Employee
) -> None:
    view = submissions.week_view(session, boss, helper.id, WEEK)

    assert (view.general_manager, view.contract_shifts) == (True, 0)
    assert submissions.week_entries(session, helper, WEEK).desired_shifts == 0
    assert helper.shifts_per_week == 4  # kept for if the permission is removed


@pytest.mark.parametrize("by_themselves", [True, False])
def test_nobody_can_give_them_shifts(
    session: Session, boss: Employee, helper: Employee, by_themselves: bool
) -> None:
    actor = helper if by_themselves else boss

    with pytest.raises(submissions.TooManyShiftsError):
        submissions.set_desired_shifts(session, actor, helper.id, WEEK, 1)


@pytest.mark.parametrize("sent", [False, True])
def test_a_number_stored_earlier_is_ignored_by_a_run(
    session: Session, boss: Employee, helper: Employee, sent: bool
) -> None:
    session.add(
        WeeklySubmission(
            employee_id=helper.id,
            week_start=WEEK,
            desired_shifts=3 if sent else None,
            manager_desired_shifts=3,
            submitted_at=MONDAY - timedelta(days=20) if sent else None,
        )
    )
    add_shift(session, boss)

    scheduling.run_week(session, boss, WEEK, seed=1)

    assert placed(session) == []


def test_a_manager_may_still_be_put_in_by_hand(
    session: Session, boss: Employee, helper: Employee
) -> None:
    shift = add_shift(session, boss)

    assignments.assign(session, boss, shift.slots[0], helper)

    assert placed(session) == [helper.id]


def test_a_run_never_offers_them_for_a_missing_position(
    session: Session, boss: Employee, helper: Employee
) -> None:
    add_shift(session, boss)
    employee = add_person(session, "dana", is_shift_manager=True, shifts_per_week=0)

    run = scheduling.run_week(session, boss, WEEK, seed=1).run

    [offered] = [
        entry["options"]
        for entry in run.missing
        if entry["position"] == 1 and entry["job_role"] == "operator"
    ]
    assert offered == [employee.id]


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
