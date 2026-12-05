"""Publish versions: a week can be looked back at as it was published. Manual roster edits
are written to the audit log.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, Employee, PermissionRole, UserAccount
from tests.approvals import approve_all_through_the_api
from tests.test_publication_api import WEEK_START
from tests.test_shifts_api import create
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

VERSIONS = f"/weeks/{WEEK_START}/publications"


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A logged-in general manager."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.fixture
def worker(session: Session) -> None:
    new_user(session, "dana", operator_2c=True, is_shift_manager=True)


def employee_id(session: Session, username: str) -> int:
    account = session.scalars(select(UserAccount).where(UserAccount.username == username)).one()
    assert account.employee_id is not None
    return account.employee_id


def lead_slot(shift: dict[str, Any]) -> int:
    for slot in shift["positions"]:
        if slot["job_role"] == "operator" and slot["position"] == 1:
            return int(slot["slot_id"])
    raise AssertionError("no operator lead position")


def put(office: TestClient, shift: dict[str, Any], person: int) -> None:
    url = f"/shifts/{shift['id']}/positions/{lead_slot(shift)}/person"
    response = office.post(url, json={"employee_id": person})
    assert response.status_code == 200, response.json()


def remove(office: TestClient, shift: dict[str, Any], person: int) -> None:
    url = f"/shifts/{shift['id']}/positions/{lead_slot(shift)}/person"
    response = office.delete(url, params={"employee_id": person})
    assert response.status_code == 200, response.json()


def lead_of(version: dict[str, Any]) -> tuple[int | None, str | None]:
    for position in version["shifts"][0]["positions"]:
        if position["job_role"] == "operator" and position["position"] == 1:
            return position["employee_id"], position["employee_name"]
    raise AssertionError("no operator lead position")


def test_a_week_may_be_published_with_positions_still_missing(office: TestClient) -> None:
    create(office)

    assert office.post(f"/weeks/{WEEK_START}/publish").status_code == 200

    [shift] = office.get(f"/weeks/{WEEK_START}/public-shifts").json()
    assert all(position["person"] is None for position in shift["positions"])
    assert lead_of(office.get(f"{VERSIONS}/1").json()) == (None, None)


def test_every_publish_keeps_the_week_as_it_was(
    office: TestClient, worker: None, session: Session
) -> None:
    shift = create(office)
    dana = employee_id(session, "dana")
    put(office, shift, dana)
    approve_all_through_the_api(office, WEEK_START)
    office.post(f"/weeks/{WEEK_START}/publish")
    remove(office, shift, dana)
    approve_all_through_the_api(office, WEEK_START)
    office.post(f"/weeks/{WEEK_START}/publish")

    listed = office.get(VERSIONS).json()["versions"]
    assert [entry["number"] for entry in listed] == [2, 1]
    assert listed[0]["published_by_name"]
    assert listed[0]["seed"] is None  # filled by hand only
    first = office.get(f"{VERSIONS}/1").json()
    assert lead_of(first)[0] == dana
    assert lead_of(first)[1]
    assert lead_of(office.get(f"{VERSIONS}/2").json()) == (None, None)


def test_a_version_keeps_the_seed_of_the_weeks_latest_run(office: TestClient, worker: None) -> None:
    create(office)
    run = office.post(f"/weeks/{WEEK_START}/schedule", json={"seed": 4321})
    assert run.status_code == 201, run.json()
    approve_all_through_the_api(office, WEEK_START)
    office.post(f"/weeks/{WEEK_START}/publish")

    [entry] = office.get(VERSIONS).json()["versions"]
    assert entry["seed"] == 4321
    assert entry["schedule_run_id"] is not None


def test_versions_come_in_pages(office: TestClient) -> None:
    for _ in range(3):
        office.post(f"/weeks/{WEEK_START}/publish")

    page = office.get(VERSIONS, params={"limit": 2}).json()
    assert [entry["number"] for entry in page["versions"]] == [3, 2]
    rest = office.get(VERSIONS, params={"limit": 2, "before": page["next_before"]}).json()
    assert [entry["number"] for entry in rest["versions"]] == [1]
    assert rest["next_before"] is None


def test_a_version_that_was_never_published_is_not_found(office: TestClient) -> None:
    assert office.get(f"{VERSIONS}/1").status_code == 404
    assert office.get(VERSIONS).json() == {"versions": [], "next_before": None}


def test_putting_and_removing_a_person_are_written_to_the_audit_log(
    office: TestClient, worker: None, session: Session
) -> None:
    shift = create(office)
    dana = employee_id(session, "dana")
    put(office, shift, dana)
    remove(office, shift, dana)

    entries = session.scalars(
        select(AuditEntry).where(AuditEntry.action.like("roster_%")).order_by(AuditEntry.id)
    ).all()
    assert [entry.action for entry in entries] == ["roster_assigned", "roster_removed"]
    added, removed = entries
    assert added.subject_id == removed.subject_id == shift["id"]
    assert added.after is not None and added.after["employee_id"] == dana
    assert removed.before is not None and removed.before["employee_id"] == dana
    person = session.get_one(Employee, dana)
    assert added.subject_name is not None and person.first_name in added.subject_name
