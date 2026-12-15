"""The main screens ask the database the same number of questions however much they show.

A screen that asks once per row is quick with test data and slow with real data. Counting
queries catches that, and unlike timing, gives the same answer on every run.
"""

import functools
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, PriorityKind, Tool
from app.services import calendar
from app.services.planning import constraints, priorities, submissions
from app.services.rostering import assignments, shifts
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_users_api import log_in, new_client, new_user

# A Monday in the week of 10 January 2027, which is open at the default "now".
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=LOCAL_ZONE)
WEEK = MONDAY.date() - timedelta(days=1)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def office(boss: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def add_busy_week(session: Session, boss: Employee, number: int) -> None:
    """One more worker with something of every kind in the week, and one more shift.

    Every second shift is cancelled with its worker on it, and every second worker
    has pressed "send", so both sides of each rule are on the screens.
    """
    account = new_user(session, f"worker{number}", operator_2c=True, is_shift_manager=True)
    worker = session.get_one(Employee, account.employee_id)
    start = MONDAY + timedelta(hours=number)
    end = start + timedelta(hours=1)
    constraints.add_constraint(
        session, worker, employee_id=worker.id, start_at=start, end_at=end, reason="x"
    )
    constraints.add_preference(session, worker, employee_id=worker.id, day=MONDAY.date())
    submissions.set_desired_shifts(session, worker, worker.id, WEEK, 3)
    if number % 2:
        submissions.submit_week(session, worker, worker.id, WEEK)
    calendar.add_absence(
        session, boss, employee_id=worker.id, start_at=start, end_at=end, reason="x"
    )
    calendar.add_event(session, boss, title="x", start_at=start, end_at=end)

    report = MONDAY + timedelta(days=1, minutes=number)
    shift = shifts.create_shift(
        session,
        boss,
        location="base",
        report_at=report,
        takeoff_at=report,
        landing_at=report + timedelta(hours=2),
        end_at=report + timedelta(hours=2),
        tool=session.get_one(Tool, TOOL_2C),
        operators=2,
        technicians=1,
    )
    assignments.assign(session, boss, shift.slots[0], worker)
    add = functools.partial(priorities.add, session, boss, WEEK)
    add(PriorityKind.PERSON_ON_SHIFT, employee_id=worker.id, shift_id=shift.id)
    add(PriorityKind.PERSON_NOT_ON_DAY, employee_id=worker.id, day=report.date())
    add(PriorityKind.CERTIFIED_ON_SHIFT, shift_id=shift.id, certification_tool_id=TOOL_3B, count=1)
    add(PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=worker.id)
    if number % 2 == 0:
        shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.CANCELLED, "סיבה")
    session.commit()


@pytest.mark.parametrize(
    "url",
    [
        f"/weeks/{WEEK}/status",
        f"/weeks/{WEEK}/limiting-employees",
        f"/weeks/{WEEK}/shifts",
        f"/calendar?from_day={WEEK}&to_day={WEEK + timedelta(days=6)}",
        "/calendar/upcoming",
        f"/weeks/{WEEK}/warnings",
        f"/weeks/{WEEK}/shortfalls",
        f"/weeks/{WEEK}/priorities",
        f"/me/weeks/{WEEK}/needed-days",
    ],
)
def test_more_rows_do_not_mean_more_queries(
    session: Session,
    boss: Employee,
    office: TestClient,
    count_queries: Callable[[Callable[[], object]], int],
    url: str,
) -> None:
    def load() -> None:
        response = office.get(url)
        assert response.status_code == 200, response.json()

    for number in range(2):
        add_busy_week(session, boss, number)
    load()  # the first request of a session may also record its use
    few = count_queries(load)
    for number in range(2, 8):
        add_busy_week(session, boss, number)

    assert count_queries(load) == few
