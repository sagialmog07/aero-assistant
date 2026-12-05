"""Roster publication API: publish a week and read the public roster."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import PermissionRole
from tests.approvals import approve_all_through_the_api
from tests.test_shifts_api import WEEK, create
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

# A Sunday in WEEK so the week-start check passes (WEEK is 2027-01-10, a Sunday).
WEEK_START = WEEK.isoformat() if hasattr(WEEK, "isoformat") else str(WEEK)


@pytest.fixture
def boss(session: Session) -> None:
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)


@pytest.fixture
def worker(session: Session) -> None:
    new_user(session, "dana", operator_2c=True, is_shift_manager=True)


@pytest.fixture
def office(boss: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.fixture
def employee_client(worker: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        yield client


# --- publish endpoint ---


def test_manager_can_publish_a_week(office: TestClient) -> None:
    response = office.post(f"/weeks/{WEEK_START}/publish")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body["week_start"] == WEEK_START
    assert "published_at" in body
    assert "published_by_id" in body


def test_publish_is_idempotent(office: TestClient) -> None:
    office.post(f"/weeks/{WEEK_START}/publish")
    response = office.post(f"/weeks/{WEEK_START}/publish")
    assert response.status_code == 200


def test_employee_cannot_publish(employee_client: TestClient) -> None:
    response = employee_client.post(f"/weeks/{WEEK_START}/publish")
    assert response.status_code == 403


def test_anonymous_cannot_publish(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as anon:
        response = anon.post(f"/weeks/{WEEK_START}/publish")
    assert response.status_code == 401


def test_publish_requires_a_sunday(office: TestClient) -> None:
    response = office.post("/weeks/2027-01-11/publish")  # a Monday
    assert response.status_code == 422


# --- publication status endpoint ---


def test_get_publication_returns_404_before_publish(office: TestClient) -> None:
    response = office.get(f"/weeks/{WEEK_START}/publication")
    assert response.status_code == 404


def test_get_publication_returns_record_after_publish(office: TestClient) -> None:
    office.post(f"/weeks/{WEEK_START}/publish")
    response = office.get(f"/weeks/{WEEK_START}/publication")
    assert response.status_code == 200
    assert response.json()["week_start"] == WEEK_START


def test_employee_can_read_publication_status(
    employee_client: TestClient, office: TestClient
) -> None:
    approve_all_through_the_api(office, WEEK_START)
    office.post(f"/weeks/{WEEK_START}/publish")
    response = employee_client.get(f"/weeks/{WEEK_START}/publication")
    assert response.status_code == 200


# --- public shifts endpoint ---


def test_employee_cannot_read_shifts_before_publish(employee_client: TestClient) -> None:
    response = employee_client.get(f"/weeks/{WEEK_START}/public-shifts")
    assert response.status_code == 404
    assert response.json()["code"] == "not_published"


def test_employee_reads_published_roster(office: TestClient, employee_client: TestClient) -> None:
    shift = create(office)
    approve_all_through_the_api(office, WEEK_START)
    office.post(f"/weeks/{WEEK_START}/publish")
    response = employee_client.get(f"/weeks/{WEEK_START}/public-shifts")
    assert response.status_code == 200
    ids = [s["id"] for s in response.json()]
    assert shift["id"] in ids


def test_manager_can_also_read_public_shifts_after_publish(office: TestClient) -> None:
    create(office)
    office.post(f"/weeks/{WEEK_START}/publish")
    response = office.get(f"/weeks/{WEEK_START}/public-shifts")
    assert response.status_code == 200
    assert len(response.json()) >= 1


def test_publish_writes_audit_log(office: TestClient, session: Session) -> None:
    from app.models import AuditEntry

    office.post(f"/weeks/{WEEK_START}/publish")
    entry = session.query(AuditEntry).filter_by(action="roster_published").first()
    assert entry is not None
    assert entry.subject_name == WEEK_START
