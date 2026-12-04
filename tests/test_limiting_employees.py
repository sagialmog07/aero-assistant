"""The 7 people whose constraints block the most positions of a week."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, ShiftDemand
from app.services import calendar, constraints, shifts, submissions
from app.services.limiting_employees import most_limiting
from app.services.permissions import NotAManagerError
from tests.test_availability_api import client_for
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift
from tests.test_users_api import new_user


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


def block(
    session: Session,
    boss: Employee,
    person: Employee,
    start: datetime = MONDAY,
    hours: float = 1,
) -> None:
    """A manager's entry: it counts whether or not the person sends the week."""
    constraints.add_constraint(
        session,
        boss,
        employee_id=person.id,
        start_at=start,
        end_at=start + timedelta(hours=hours),
        reason="private reason",
    )


def figures(session: Session, boss: Employee) -> list[tuple[str, int]]:
    return [
        (row.employee.first_name, row.blocked_positions)
        for row in most_limiting(session, boss, WEEK)
    ]


def lead_shift(session: Session, boss: Employee, start: datetime = MONDAY) -> ShiftDemand:
    """Two operator positions (the first is the shift manager's) and one technician."""
    return add_shift(session, boss, start, operators=2)


def test_only_positions_the_person_is_qualified_for_count(session: Session, boss: Employee) -> None:
    lead_shift(session, boss)
    people = {
        "leads": add_person(session, "leads", is_shift_manager=True),  # both operator positions
        "plain": add_person(session, "plain"),  # not the lead position
        "other": add_person(session, "other", operator_2c=False, operator_3b=True),
        "tech": add_person(
            session,
            "tech",
            is_operator=False,
            operator_2c=False,
            is_technician=True,
            technician_2c=True,
            is_technical_lead=True,
        ),
    }
    for person in people.values():
        block(session, boss, person)

    assert figures(session, boss) == [("leads", 2), ("plain", 1), ("tech", 1)]


@pytest.mark.parametrize(
    ("start", "hours", "counted"),
    [
        (MONDAY - timedelta(hours=2), 2, False),  # ends as the shift reports
        (MONDAY + timedelta(hours=8), 2, False),  # starts as it ends
        (MONDAY - timedelta(hours=2), 2.5, True),
        (MONDAY + timedelta(hours=7, minutes=30), 2, True),
    ],
)
def test_a_constraint_must_overlap_the_shift(
    session: Session, boss: Employee, start: datetime, hours: float, counted: bool
) -> None:
    lead_shift(session, boss)
    block(session, boss, add_person(session, "dana"), start, hours)

    assert figures(session, boss) == ([("dana", 1)] if counted else [])


def test_a_shift_into_the_next_week_also_meets_that_weeks_constraints(
    session: Session, boss: Employee
) -> None:
    saturday_night = datetime(2027, 1, 16, 22, 0, tzinfo=LOCAL_ZONE)
    lead_shift(session, boss, saturday_night)
    dana = add_person(session, "dana")
    block(session, boss, dana, saturday_night + timedelta(hours=4))  # Sunday 02:00

    [row] = most_limiting(session, boss, WEEK)
    assert row.blocked_positions == 1
    assert (row.open_days.weekdays, row.open_days.weekend) == (5, 2)  # this week is open


def test_absences_count_only_once_approved(session: Session, boss: Employee) -> None:
    lead_shift(session, boss)
    approved = add_person(session, "approved")
    waiting = add_person(session, "waiting")
    end = MONDAY + timedelta(hours=2)
    calendar.add_absence(
        session, boss, employee_id=approved.id, start_at=MONDAY, end_at=end, reason="x"
    )
    calendar.add_absence(
        session, waiting, employee_id=waiting.id, start_at=MONDAY, end_at=end, reason="x"
    )

    assert figures(session, boss) == [("approved", 1)]


def test_an_employees_own_entry_counts_only_after_send(session: Session, boss: Employee) -> None:
    lead_shift(session, boss)
    dana = add_person(session, "dana")
    constraints.add_constraint(
        session,
        dana,
        employee_id=dana.id,
        start_at=MONDAY,
        end_at=MONDAY + timedelta(hours=1),
        reason="x",
    )
    assert figures(session, boss) == []

    submissions.submit_week(session, dana, dana.id, WEEK)
    assert figures(session, boss) == [("dana", 1)]


def test_cancelled_shifts_do_not_count_and_started_ones_do(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    lead_shift(session, boss)
    shifts.cancel_shift(session, boss, lead_shift(session, boss, MONDAY + timedelta(days=1)))
    dana = add_person(session, "dana")
    block(session, boss, dana, hours=48)
    set_now(MONDAY + timedelta(days=3))

    assert figures(session, boss) == [("dana", 1)]


def test_a_week_with_no_shifts_lists_nobody(session: Session, boss: Employee) -> None:
    block(session, boss, add_person(session, "dana"))

    assert figures(session, boss) == []


def test_at_most_seven_the_most_blocked_first(session: Session, boss: Employee) -> None:
    for day in range(3):
        lead_shift(session, boss, MONDAY + timedelta(days=day))
    for name in "hgfedcb":
        block(session, boss, add_person(session, name), hours=1)
    block(session, boss, add_person(session, "z"), hours=72)  # all three shifts
    # As blocked as the others, but with fewer open days, so ahead of them.
    tight = add_person(session, "y")
    block(session, boss, tight)
    block(session, boss, tight, MONDAY + timedelta(days=4))

    assert figures(session, boss) == [
        ("z", 3), ("y", 1), ("b", 1), ("c", 1), ("d", 1), ("e", 1), ("f", 1),
    ]  # fmt: skip


def test_deactivated_people_are_left_out(session: Session, boss: Employee) -> None:
    lead_shift(session, boss)
    gone = add_person(session, "gone")
    block(session, boss, gone)
    gone.deactivated_at = datetime(2026, 12, 1, tzinfo=LOCAL_ZONE)
    gone.deactivated_by_id = boss.id
    session.flush()

    assert figures(session, boss) == []


@pytest.mark.parametrize(("count", "listed"), [(None, False), (1, True), (0, False)])
def test_a_general_manager_is_listed_only_when_they_take_shifts(
    session: Session, boss: Employee, count: int | None, listed: bool
) -> None:
    lead_shift(session, boss)
    helper = add_person(session, "helper", permission_role=PermissionRole.MANAGER)
    block(session, boss, helper)
    if count is not None:
        submissions.set_desired_shifts(session, boss, helper.id, WEEK, count)

    assert figures(session, boss) == ([("helper", 1)] if listed else [])


def test_an_employee_who_asks_for_no_shifts_is_still_listed(
    session: Session, boss: Employee
) -> None:
    lead_shift(session, boss)
    dana = add_person(session, "dana")
    block(session, boss, dana)
    submissions.set_desired_shifts(session, boss, dana.id, WEEK, 0)

    assert figures(session, boss) == [("dana", 1)]


def test_only_a_general_manager(session: Session, boss: Employee) -> None:
    lead = add_person(session, "lead", is_shift_manager=True)
    with pytest.raises(NotAManagerError):
        most_limiting(session, lead, WEEK)


# The request


@pytest.fixture
def office(monkeypatch: pytest.MonkeyPatch, session: Session) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "chief", permission_role=PermissionRole.MANAGER)
    with client_for("chief") as client:
        yield client


def test_the_answer_holds_numbers_and_no_reasons(
    session: Session, boss: Employee, office: TestClient
) -> None:
    lead_shift(session, boss)
    dana = add_person(session, "dana")
    block(session, boss, dana)
    session.commit()

    response = office.get(f"/weeks/{WEEK}/limiting-employees")

    expected: dict[str, Any] = {
        "employee_id": dana.id,
        "first_name": "dana",
        "last_name": "Levi",
        "blocked_positions": 1,
        "open_days": {"weekdays": 4, "weekend": 2},
    }
    assert response.json() == [expected]
    assert "private reason" not in response.text


def test_the_request_wants_a_sunday(office: TestClient) -> None:
    response = office.get(f"/weeks/{WEEK + timedelta(days=1)}/limiting-employees")

    assert (response.status_code, response.json()["code"]) == (422, "not_a_week_start")
