"""Saving over a change you have not seen is refused (409 `stale_data`): the week's
deadline and shift counts. Each other record's test sits with its own requests.
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.models import Employee, PermissionRole
from tests.test_users_api import log_in, new_client, new_user

# Open to employees at the default "now".
WEEK = "2027-01-10"
DEADLINE = f"/weeks/{WEEK}/deadline"
MINE = f"/me/weeks/{WEEK}/desired-shifts"
FRIDAY = "2027-01-08T12:00:00+02:00"
SATURDAY = "2027-01-09T12:00:00+02:00"


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


def client_for(username: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, username).status_code == 200
        yield client


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    yield from client_for("boss")


@pytest.fixture
def dana(session: Session) -> Employee:
    account = new_user(session, "dana")
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def field(dana: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_for("dana")


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def deadline(client: TestClient, moment: str, version: int | None) -> Response:
    body = {"edit_deadline": moment, "version": version}
    response: Response = client.put(DEADLINE, json=body)
    return response


def status(client: TestClient) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/weeks/{WEEK}/status").json()
    return body


def week(client: TestClient) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/me/weeks/{WEEK}").json()
    return body


# The deadline


def test_moving_the_deadline_needs_the_current_version(office: TestClient) -> None:
    assert status(office)["deadline_version"] is None
    first = deadline(office, FRIDAY, None).json()
    assert status(office)["deadline_version"] == first["version"]
    moved = deadline(office, SATURDAY, first["version"]).json()

    old = deadline(office, FRIDAY, first["version"])
    unaware = deadline(office, FRIDAY, None)

    assert moved["version"] != first["version"]
    assert code(old) == code(unaware) == (409, "stale_data")
    assert status(office)["deadline"] == SATURDAY


def test_a_version_for_a_deadline_that_does_not_exist_is_stale(office: TestClient) -> None:
    assert code(deadline(office, FRIDAY, 1)) == (409, "stale_data")


def test_two_first_deadlines_at_once_answer_stale(
    office: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert deadline(office, FRIDAY, None).status_code == 200
    # As if the other save landed after this request had looked.
    for module in ("app.api.planning.availability", "app.services.planning.submissions"):
        monkeypatch.setattr(f"{module}.find_deadline", lambda session, week_start: None)

    assert code(deadline(office, SATURDAY, None)) == (409, "stale_data")


# Shift counts


def test_saving_a_count_needs_the_current_version(field: TestClient) -> None:
    assert week(field)["submission_version"] is None
    first = field.put(MINE, json={"count": 3, "version": None}).json()
    changed = field.put(MINE, json={"count": 4, "version": first["submission_version"]}).json()

    old = field.put(MINE, json={"count": 1, "version": first["submission_version"]})
    unaware = field.put(MINE, json={"count": 1, "version": None})

    assert changed["submission_version"] != first["submission_version"]
    assert code(old) == code(unaware) == (409, "stale_data")
    assert week(field)["desired_shifts"] == 4


def test_a_manager_cannot_erase_a_count_they_have_not_seen(
    office: TestClient, field: TestClient, dana: Employee
) -> None:
    url = f"/employees/{dana.id}/weeks/{WEEK}/desired-shifts"
    field.put(MINE, json={"count": 5, "version": None})

    response = office.put(url, json={"count": 2, "version": None})

    assert code(response) == (409, "stale_data")
    assert week(field)["desired_shifts"] == 5


def test_sending_the_week_makes_an_older_screen_stale(field: TestClient) -> None:
    first = field.put(MINE, json={"count": 3, "version": None}).json()
    field.post(f"/me/weeks/{WEEK}/submit")

    response = field.put(MINE, json={"count": 1, "version": first["submission_version"]})

    assert code(response) == (409, "stale_data")


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("PUT", MINE, {"count": 1, "version": None}),
        ("POST", f"/me/weeks/{WEEK}/submit", None),
    ],
)
def test_two_first_saves_of_a_week_at_once_answer_stale(
    field: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    url: str,
    body: dict[str, Any] | None,
) -> None:
    assert field.put(MINE, json={"count": 3, "version": None}).status_code == 200
    monkeypatch.setattr(
        "app.services.planning.submissions.find_submission",
        lambda session, employee_id, week_start: None,
    )

    assert code(field.request(method, url, json=body)) == (409, "stale_data")


@pytest.mark.parametrize(
    ("url", "body"), [(MINE, {"count": 1}), (DEADLINE, {"edit_deadline": FRIDAY})]
)
def test_the_version_cannot_be_left_out(office: TestClient, url: str, body: dict[str, Any]) -> None:
    assert code(office.put(url, json=body)) == (422, "invalid_input")
