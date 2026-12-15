"""How hard each day is to staff, as employees see it (`app/services/planning/needed_days.py`)."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, JobRole, PermissionRole
from app.services import calendar
from app.services.planning import constraints, submissions
from app.services.planning.needed_days import Level, NeededDay, needed_days
from app.services.planning.weeks import DeadlinePassedError, WeekNotOpenError
from app.services.rostering import shifts
from tests.test_availability_api import client_for
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift, lead
from tests.test_users_api import new_user

TUESDAY = MONDAY + timedelta(days=1)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session, "boss", permission_role="manager", is_operator=False, operator_2c=False
    )


def operators(day: NeededDay, *, leads: bool = False) -> tuple[int, int, Level]:
    """Positions, free people and level of the day's 2c operator positions."""
    [need] = [n for k, n in day.kinds if k.role == JobRole.OPERATOR and k.lead == leads]
    return need.positions, need.free_people, need.level


def block(session: Session, boss: Employee, person: Employee, start: datetime, hours: int) -> None:
    constraints.add_constraint(
        session,
        boss,
        employee_id=person.id,
        start_at=start,
        end_at=start + timedelta(hours=hours),
        reason="private reason",
    )


@pytest.mark.parametrize(
    ("people", "level"), [(1, Level.SHORT), (2, Level.TIGHT), (3, Level.TIGHT), (4, Level.OK)]
)
def test_the_level_compares_free_people_with_positions(
    session: Session, boss: Employee, people: int, level: Level
) -> None:
    add_shift(session, boss, operators=2)
    for number in range(people):
        lead(session, f"p{number}")

    [day] = needed_days(session, boss, WEEK)

    assert operators(day) == (2, people, level)


def test_a_constraint_or_an_approved_absence_takes_a_person_off_that_day(
    session: Session, boss: Employee
) -> None:
    add_shift(session, boss)
    add_shift(session, boss, TUESDAY)
    dana, noa = lead(session, "dana"), lead(session, "noa")
    block(session, boss, dana, MONDAY, 1)
    calendar.add_absence(
        session,
        boss,
        employee_id=noa.id,
        start_at=MONDAY,
        end_at=MONDAY + timedelta(hours=1),
        reason="x",
    )

    monday, tuesday = needed_days(session, boss, WEEK)

    assert (monday.day, operators(monday)[1]) == (MONDAY.date(), 0)
    assert (tuesday.day, operators(tuesday)[1]) == (TUESDAY.date(), 2)


def test_a_constraint_that_was_never_sent_does_not_count(session: Session, boss: Employee) -> None:
    add_shift(session, boss)
    dana = lead(session, "dana")
    constraints.add_constraint(
        session, dana, employee_id=dana.id, start_at=MONDAY, end_at=TUESDAY, reason="x"
    )

    [day] = needed_days(session, boss, WEEK)

    assert operators(day)[1] == 1


def test_a_night_shift_counts_on_the_day_it_reports_and_meets_the_next_morning(
    session: Session, boss: Employee
) -> None:
    night = MONDAY.replace(hour=22)
    add_shift(session, boss, night)
    dana = lead(session, "dana")
    block(session, boss, dana, TUESDAY.replace(hour=2), 1)

    [day] = needed_days(session, boss, WEEK)

    assert (day.day, operators(day)[1]) == (MONDAY.date(), 0)


def test_plenty_of_people_but_no_shift_manager_is_short(session: Session, boss: Employee) -> None:
    add_shift(session, boss)
    for number in range(5):
        add_person(session, f"p{number}")

    [day] = needed_days(session, boss, WEEK)

    assert operators(day) == (1, 5, Level.OK)
    assert operators(day, leads=True) == (1, 0, Level.SHORT)
    assert day.level == Level.SHORT


def test_managers_the_deactivated_and_those_asking_for_nothing_are_not_free(
    session: Session, boss: Employee
) -> None:
    add_shift(session, boss)
    lead(session, "manager", permission_role=PermissionRole.MANAGER)
    gone = lead(session, "gone")
    gone.deactivated_at = datetime(2026, 12, 1, tzinfo=LOCAL_ZONE)
    gone.deactivated_by_id = boss.id
    resting = lead(session, "resting")
    submissions.set_desired_shifts(session, boss, resting.id, WEEK, 0)

    [day] = needed_days(session, boss, WEEK)

    assert operators(day)[1] == 0


def test_cancelled_shifts_do_not_count(session: Session, boss: Employee) -> None:
    shifts.cancel_shift(
        session, boss, add_shift(session, boss), shifts.CancelLabel.CANCELLED, "סיבה"
    )

    assert needed_days(session, boss, WEEK) == []


def test_an_employee_may_ask_only_about_a_week_they_can_edit(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    dana = lead(session, "dana")
    assert needed_days(session, dana, WEEK) == []
    with pytest.raises(WeekNotOpenError):
        needed_days(session, dana, WEEK + timedelta(days=28))
    submissions.set_deadline(session, boss, WEEK, datetime(2026, 12, 29, tzinfo=LOCAL_ZONE))
    set_now(datetime(2026, 12, 30, tzinfo=LOCAL_ZONE))

    with pytest.raises(DeadlinePassedError):
        needed_days(session, dana, WEEK)
    assert needed_days(session, boss, WEEK) == []  # a manager always may


# The request


@pytest.fixture
def employee(monkeypatch: pytest.MonkeyPatch, session: Session) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "aviv")
    with client_for("aviv") as client:
        yield client


def test_an_employee_gets_numbers_without_names_or_reasons(
    session: Session, boss: Employee, employee: TestClient
) -> None:
    add_shift(session, boss)
    dana = lead(session, "dana")
    block(session, boss, dana, MONDAY, 1)
    session.commit()

    response = employee.get(f"/me/weeks/{WEEK}/needed-days")

    assert response.status_code == 200, response.json()
    [day] = response.json()["days"]
    assert set(day) == {"day", "level", "positions", "free_people", "kinds"}
    for kind in day["kinds"]:
        assert set(kind) == {
            "job_role",
            "tool_id",
            "tool_name",
            "lead",
            "level",
            "positions",
            "free_people",
        }
    assert "dana" not in response.text
    assert "private reason" not in response.text


@pytest.mark.parametrize(
    ("week", "status", "code"),
    [
        (WEEK + timedelta(days=1), 422, "not_a_week_start"),
        (WEEK + timedelta(days=28), 403, "week_not_open"),
    ],
)
def test_refusals(employee: TestClient, week: object, status: int, code: str) -> None:
    response = employee.get(f"/me/weeks/{week}/needed-days")

    assert (response.status_code, response.json()["code"]) == (status, code)
