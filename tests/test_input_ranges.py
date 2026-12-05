"""Numbers and dates no real use needs must be refused, never crash the server."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import PermissionRole
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

HUGE = 2**70  # beyond the database's integers
LAST_DAY = "9999-12-31"
ABSENCE = {"reason": "x", "start_at": "2027-03-01T08:00Z", "end_at": "2027-03-02T08:00Z"}


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def event(start: str, end: str) -> dict[str, Any]:
    return {"title": "x", "start_at": start, "end_at": end}


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("DELETE", f"/absences/{HUGE}?version=1", None),
        ("POST", f"/absences/{HUGE}/approve?version=1", None),
        ("DELETE", f"/calendar/events/{HUGE}?version=1", None),
        ("GET", f"/absences/pending?after_id={HUGE}", None),
        ("GET", f"/calendar/upcoming?after=event.{HUGE}.0", None),
        ("GET", f"/calendar/upcoming?after=absence.{HUGE}.0", None),
        ("POST", "/absences", ABSENCE | {"employee_id": HUGE}),
        ("GET", f"/shifts/{HUGE}", None),
        ("GET", f"/vehicles?after_id={HUGE}", None),
        ("POST", f"/vehicles/{HUGE}/retire?version=1", None),
        ("GET", f"/employees/{HUGE}/weeks/2027-01-10", None),
    ],
)
def test_a_huge_number_is_refused(
    office: TestClient, method: str, url: str, body: dict[str, Any] | None
) -> None:
    response = office.request(method, url, json=body)
    assert response.status_code in (404, 422), response.json()


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("GET", f"/calendar?from_day={LAST_DAY}&to_day={LAST_DAY}", None),
        ("POST", "/calendar/events", event("9999-12-30T00:00Z", "9999-12-31T23:59:59Z")),
        ("POST", "/calendar/events", event("0001-01-01T00:00+14:00", "2027-01-01T00:00Z")),
        ("GET", "/me/weeks/9999-12-26", None),
        ("GET", "/weeks/9999-12-26/shifts", None),
        ("POST", "/shifts", NEW_SHIFT | {"end_at": "9999-12-31T23:59:59Z"}),
    ],
)
def test_a_date_far_outside_real_use_is_refused(
    office: TestClient, method: str, url: str, body: dict[str, Any] | None
) -> None:
    response = office.request(method, url, json=body)
    assert response.status_code == 422, response.json()


def test_a_zero_byte_in_text_is_refused(office: TestClient) -> None:
    body = event("2027-03-01T08:00Z", "2027-03-01T09:00Z") | {"title": "a\x00b"}
    response = office.post("/calendar/events", json=body)
    assert response.status_code == 422, response.json()
