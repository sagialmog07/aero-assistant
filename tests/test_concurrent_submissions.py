"""Many people use the app at the same moment and send their weeks together.

Every request here runs in its own thread with its own logged-in client, so each one has
its own database connection, as real phones do. A barrier makes them fire at the same
instant. The checks are about the end state (one row per person, nothing lost) and about
the answers (never a 500): a refusal such as 409 is fine, a crash is not.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import partial
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, EmployeeConstraint, PermissionRole, WeeklySubmission
from app.services.planning import submissions
from tests.test_availability_api import START, WEEK, client_for, constraint_body
from tests.test_users_api import new_user

PEOPLE = 8


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # "now" is Monday 28 December 2026: WEEK and NEXT_WEEK are open


@pytest.fixture(autouse=True)
def https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")


def fire_together(actions: list[Callable[[], Response]]) -> list[Response]:
    """Run every action in its own thread, all released at the same instant."""
    barrier = Barrier(len(actions))

    def run(action: Callable[[], Response]) -> Response:
        barrier.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


def sends(client: TestClient) -> Callable[[], Response]:
    return lambda: client.post(f"/me/weeks/{WEEK}/submit")


@pytest.fixture
def wide_race_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pause right after "is there a submission yet?" so two requests both see "no".

    Without this the two requests rarely overlap in a test and a missing guard stays hidden.
    """
    real = submissions.find_submission

    def slow(*args: object, **kwargs: object) -> object:
        found = real(*args, **kwargs)  # type: ignore[arg-type]
        time.sleep(0.3)
        return found

    monkeypatch.setattr(submissions, "find_submission", slow)


def logged_in_workers(session: Session, count: int) -> list[tuple[Employee, TestClient]]:
    # Logging in is done one by one first: the race under test is the weekly entries.
    people = []
    for number in range(count):
        account = new_user(session, f"worker{number}")
        people.append(
            (session.get_one(Employee, account.employee_id), client_for(f"worker{number}"))
        )
    return people


def test_everyone_sends_their_week_at_the_same_moment(
    session: Session, wide_race_window: None
) -> None:
    """This fails if two first-time submissions collide and one is lost or crashes."""
    people = logged_in_workers(session, PEOPLE)

    answers = fire_together([sends(client) for _, client in people])

    assert [a.status_code for a in answers] == [200] * PEOPLE
    sent = session.scalars(
        select(WeeklySubmission.employee_id).where(
            WeeklySubmission.week_start == WEEK, WeeklySubmission.submitted_at.is_not(None)
        )
    ).all()
    assert sorted(sent) == sorted(person.id for person, _ in people)


def test_everyone_adds_entries_and_sends_in_one_burst(session: Session) -> None:
    """This fails if entries of one person leak to another, or a send hides an entry."""
    people = logged_in_workers(session, PEOPLE)

    def whole_week(number: int, client: TestClient) -> Response:
        start = START + timedelta(days=number % 5)
        added = client.post(
            "/constraints",
            json=constraint_body(
                start_at=start.isoformat(), end_at=(start + timedelta(hours=4)).isoformat()
            ),
        )
        assert added.status_code == 201, added.json()
        client.put(f"/me/weeks/{WEEK}/desired-shifts", json={"count": 3, "version": None})
        return client.post(f"/me/weeks/{WEEK}/submit")

    answers = fire_together(
        [partial(whole_week, n, client) for n, (_, client) in enumerate(people)]
    )

    assert [a.status_code for a in answers] == [200] * PEOPLE
    for person, _ in people:
        owned = session.scalar(
            select(func.count()).where(EmployeeConstraint.employee_id == person.id)
        )
        assert owned == 1


def test_one_person_sending_from_two_devices_leaves_one_submission(
    session: Session, wide_race_window: None
) -> None:
    """This fails if the (employee, week) pair can be stored twice."""
    [(person, _)] = logged_in_workers(session, 1)
    phone, laptop = client_for("worker0"), client_for("worker0")

    answers = fire_together([sends(phone), sends(laptop)])

    assert all(a.status_code < 500 for a in answers), [a.text for a in answers]
    assert any(a.status_code == 200 for a in answers)
    rows = session.scalar(
        select(func.count()).where(
            WeeklySubmission.employee_id == person.id, WeeklySubmission.week_start == WEEK
        )
    )
    assert rows == 1


def test_a_manager_moving_the_deadline_while_people_send(session: Session) -> None:
    """This fails if a send racing a deadline change crashes instead of being answered."""
    people = logged_in_workers(session, PEOPLE)
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    office = client_for("boss")
    closing = (datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE) + timedelta(days=1)).isoformat()

    answers = fire_together(
        [sends(client) for _, client in people]
        + [
            lambda: office.put(
                f"/weeks/{WEEK}/deadline", json={"edit_deadline": closing, "version": None}
            )
        ]
    )

    assert all(a.status_code < 500 for a in answers), [
        a.text for a in answers if a.status_code >= 500
    ]
