"""Lists that keep growing come in pages, and one worker cannot fill them without end."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole
from app.services import calendar
from app.services.planning import constraints
from tests.test_users_api import log_in, new_client, new_user

# A Monday in the week of 10 January 2027, which is open to employees at the default "now".
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


def person(session: Session, username: str, **fields: Any) -> Employee:
    account = new_user(session, username, **fields)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def boss(session: Session) -> Employee:
    return person(session, "boss", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def dana(session: Session) -> Employee:
    return person(session, "dana")


def client_for(username: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, username).status_code == 200
        yield client


@pytest.fixture
def office(boss: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_for("boss")


@pytest.fixture
def field(dana: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_for("dana")


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def pages(client: TestClient, url: str, key: str, limit: int) -> list[list[str]]:
    """The usernames on every page, in order."""
    found = []
    after: dict[str, int] = {}
    while True:
        body = client.get(url, params={"limit": limit} | after).json()
        found.append([row["username"] for row in body[key]])
        if body["next_after_id"] is None:
            return found
        after = {"after_id": body["next_after_id"]}


# Users and sign-ups


def test_users_come_in_pages_sorted_by_name(session: Session, office: TestClient) -> None:
    # Two people share a name, on both sides of a page boundary.
    for username, first_name in [("zed", "Zed"), ("a1", "Avi"), ("a2", "Avi"), ("mia", "Mia")]:
        account = new_user(session, username)
        employee = session.get_one(Employee, account.employee_id)
        employee.first_name = first_name
        session.commit()

    found = pages(office, "/users", "users", limit=2)

    everyone = [name for page in found for name in page]
    assert [len(page) for page in found] == [2, 2, 1]
    assert sorted(everyone) == ["a1", "a2", "boss", "mia", "zed"]
    assert everyone == [row["username"] for row in office.get("/users").json()["users"]]
    assert everyone.index("a2") == everyone.index("a1") + 1
    assert everyone.index("a2") < everyone.index("mia") < everyone.index("zed")


def test_sign_ups_come_in_pages_oldest_first(office: TestClient) -> None:
    for username in ("first", "second", "third"):
        with new_client() as visitor:
            response = visitor.post(
                "/auth/signup",
                json={
                    "first_name": "New",
                    "last_name": "Person",
                    "work_email": f"{username}@example.com",
                    "username": username,
                    "password": "Correct-horse",
                    "accept_terms": True,
                },
            )
            assert response.status_code == 201, response.json()

    assert pages(office, "/signups", "signups", limit=2) == [["first", "second"], ["third"]]


@pytest.mark.parametrize("url", ["/users", "/signups"])
@pytest.mark.parametrize("query", ["limit=0", "limit=101", "after_id=0", "after_id=x"])
def test_a_bad_page_request_is_refused(office: TestClient, url: str, query: str) -> None:
    assert code(office.get(f"{url}?{query}")) == (422, "invalid_input")


def test_users_after_an_unknown_account_is_refused(office: TestClient) -> None:
    assert code(office.get("/users?after_id=999")) == (422, "invalid_cursor")


# Constraints per week


def constraint(start: datetime = MONDAY, **extra: Any) -> dict[str, Any]:
    return {
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=1)).isoformat(),
        "reason": "x",
    } | extra


def fill(session: Session, actor: Employee, count: int, start: datetime = MONDAY) -> None:
    for _ in range(count):
        constraints.add_constraint(
            session,
            actor,
            employee_id=actor.id,
            start_at=start,
            end_at=start + timedelta(hours=1),
            reason="x",
        )
    session.commit()


def test_a_week_holds_fifty_constraints_per_person(
    session: Session, field: TestClient, office: TestClient, dana: Employee, boss: Employee
) -> None:
    fill(session, dana, constraints.MAX_CONSTRAINTS_PER_WEEK - 1)

    assert field.post("/constraints", json=constraint()).status_code == 201
    assert code(field.post("/constraints", json=constraint())) == (409, "too_many_constraints")
    # The cap is on the week's content, so it holds for a manager adding to it too.
    refused = office.post("/constraints", json=constraint(employee_id=dana.id))
    assert code(refused) == (409, "too_many_constraints")
    # Another week, and another person, still have room.
    next_week = constraint(MONDAY - timedelta(days=7))
    assert field.post("/constraints", json=next_week).status_code == 201
    mine = constraint(employee_id=boss.id)
    assert office.post("/constraints", json=mine).status_code == 201


def test_a_constraint_reaching_into_a_full_week_is_refused(
    session: Session, field: TestClient, dana: Employee
) -> None:
    fill(session, dana, constraints.MAX_CONSTRAINTS_PER_WEEK)
    saturday = datetime(2027, 1, 9, 22, 0, tzinfo=LOCAL_ZONE)
    across = constraint(saturday) | {"end_at": MONDAY.isoformat()}

    assert code(field.post("/constraints", json=across)) == (409, "too_many_constraints")


def test_a_change_may_stay_in_a_full_week_but_not_move_into_one(
    session: Session, field: TestClient, dana: Employee
) -> None:
    earlier = MONDAY - timedelta(days=7)
    moving = field.post("/constraints", json=constraint(earlier)).json()
    fill(session, dana, constraints.MAX_CONSTRAINTS_PER_WEEK)
    shown = field.get("/me/weeks/2027-01-10").json()["constraints"][0]

    stays = field.put(
        f"/constraints/{shown['id']}",
        json=constraint(MONDAY + timedelta(days=1)) | {"version": shown["version"]},
    )
    moves = field.put(
        f"/constraints/{moving['id']}", json=constraint() | {"version": moving["version"]}
    )

    assert stays.status_code == 200, stays.json()
    assert code(moves) == (409, "too_many_constraints")


# Waiting absence requests

VACATION = datetime(2027, 3, 1, 8, 0, tzinfo=LOCAL_ZONE)


def ask(session: Session, actor: Employee, count: int) -> None:
    for _ in range(count):
        calendar.add_absence(
            session,
            actor,
            employee_id=actor.id,
            start_at=VACATION,
            end_at=VACATION + timedelta(days=1),
            reason="x",
        )
    session.commit()


def absence(**extra: Any) -> dict[str, Any]:
    return constraint(VACATION) | extra


def test_a_worker_may_have_twenty_requests_waiting(
    session: Session, field: TestClient, office: TestClient, dana: Employee
) -> None:
    ask(session, dana, calendar.MAX_PENDING_ABSENCES - 1)

    last = field.post("/absences", json=absence())
    assert last.status_code == 201
    assert code(field.post("/absences", json=absence())) == (409, "too_many_pending")
    # A manager's entry is approved at once, so it does not wait.
    assert office.post("/absences", json=absence(employee_id=dana.id)).status_code == 201

    # Cancelling one makes room.
    row = last.json()
    assert field.delete(f"/absences/{row['id']}?version={row['version']}").status_code == 204
    assert field.post("/absences", json=absence()).status_code == 201


def test_requests_whose_time_passed_do_not_count(
    session: Session, field: TestClient, dana: Employee, set_now: Callable[[datetime], None]
) -> None:
    ask(session, dana, calendar.MAX_PENDING_ABSENCES)
    set_now(VACATION + timedelta(days=2))
    later = constraint(VACATION + timedelta(days=30))

    assert field.post("/absences", json=later).status_code == 201
