"""Shift types through the API: the manager's list of templates such as "netz"."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, ShiftDemand, ShiftType, Tool
from app.services.people.permissions import NotAManagerError
from app.services.rostering import shift_types, shifts
from tests.factories import TOOL_3B
from tests.test_users_api import SHIFT_TYPE, log_in, new_client, new_user

REPORT = datetime(2027, 1, 5, 8, 0, tzinfo=LOCAL_ZONE)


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


def create(office: TestClient, **overrides: Any) -> dict[str, Any]:
    response = office.post("/shift-types", json=SHIFT_TYPE | overrides)
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def test_a_manager_adds_and_lists_shift_types(office: TestClient) -> None:
    netz = create(office)
    create(office, name="Alpha", tool_id=TOOL_3B, operators_required=2, technicians_required=1)

    listed = office.get("/shift-types").json()

    assert [row["name"] for row in listed] == ["Alpha", "netz"]  # by name, ignoring case
    assert listed[1] == netz
    assert (netz["operators_required"], netz["technicians_required"], netz["version"]) == (
        3,
        2,
        1,
    )


def test_names_are_unique_ignoring_case(office: TestClient) -> None:
    create(office)

    again = office.post("/shift-types", json=SHIFT_TYPE | {"name": " NETZ "})

    assert (again.status_code, again.json()) == (409, {"code": "name_taken"})


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": " "},
        {"name": "x" * 51},
        {"platform": "9z"},
        {"operators_required": 0},  # every shift needs a shift manager
        {"technicians_required": 0},  # and a technical lead
        {"operators_required": 21},
        {"color": "red"},
    ],
)
def test_bad_types_are_refused(office: TestClient, overrides: dict[str, Any]) -> None:
    response = office.post("/shift-types", json=SHIFT_TYPE | overrides)

    assert (response.status_code, response.json()["code"]) == (422, "invalid_input")


def test_changing_a_type_keeps_existing_shifts(
    session: Session, office: TestClient, boss: Employee
) -> None:
    netz = create(office)
    shift = shifts.create_shift(
        session,
        boss,
        shift_type=session.get_one(ShiftType, netz["id"]),
        location="base",
        report_at=REPORT,
        takeoff_at=REPORT + timedelta(hours=1),
        landing_at=REPORT + timedelta(hours=6),
        end_at=REPORT + timedelta(hours=8),
    )
    session.commit()

    changed = office.put(
        f"/shift-types/{netz['id']}",
        json=SHIFT_TYPE | {"operators_required": 5, "version": netz["version"]},
    )

    assert (changed.status_code, changed.json()["operators_required"]) == (200, 5)
    assert changed.json()["version"] == 2
    session.expire_all()
    assert len([s for s in shift.slots if s.job_role == "operator"]) == 3


def test_deleting_a_type_keeps_its_shifts(
    session: Session, office: TestClient, boss: Employee
) -> None:
    netz = create(office)
    shift = shifts.create_shift(
        session,
        boss,
        shift_type=session.get_one(ShiftType, netz["id"]),
        location="base",
        report_at=REPORT,
        takeoff_at=REPORT + timedelta(hours=1),
        landing_at=REPORT + timedelta(hours=6),
        end_at=REPORT + timedelta(hours=8),
    )
    session.commit()

    response = office.delete(f"/shift-types/{netz['id']}", params={"version": 1})

    assert response.status_code == 204
    assert office.get("/shift-types").json() == []
    session.expire_all()
    kept = session.get_one(ShiftDemand, shift.id)
    assert (kept.shift_type_id, len(kept.slots)) == (None, 5)


def test_renaming_to_a_taken_name_is_refused(office: TestClient) -> None:
    create(office)
    other = create(office, name="Alpha")

    response = office.put(
        f"/shift-types/{other['id']}", json=SHIFT_TYPE | {"version": other["version"]}
    )

    assert response.json() == {"code": "name_taken"}


def test_keeping_its_own_name_is_fine(office: TestClient) -> None:
    netz = create(office)

    response = office.put(
        f"/shift-types/{netz['id']}", json=SHIFT_TYPE | {"name": "Netz", "version": 1}
    )

    assert (response.status_code, response.json()["name"]) == (200, "Netz")


def test_an_old_copy_cannot_overwrite_or_delete(office: TestClient) -> None:
    netz = create(office)
    # Another manager saves a change first. (Saving identical values changes nothing.)
    office.put(
        f"/shift-types/{netz['id']}", json=SHIFT_TYPE | {"operators_required": 4, "version": 1}
    )

    stale_change = office.put(f"/shift-types/{netz['id']}", json=SHIFT_TYPE | {"version": 1})
    stale_delete = office.delete(f"/shift-types/{netz['id']}", params={"version": 1})

    assert stale_change.json() == stale_delete.json() == {"code": "stale_data"}
    assert stale_change.status_code == stale_delete.status_code == 409


def test_an_unknown_type_is_not_found(office: TestClient) -> None:
    response = office.put("/shift-types/999", json=SHIFT_TYPE | {"version": 1})

    assert (response.status_code, response.json()) == (404, {"code": "not_found"})


def test_the_services_check_permission_too(session: Session) -> None:
    worker = session.get_one(Employee, new_user(session, "dana").employee_id)

    with pytest.raises(NotAManagerError):
        shift_types.list_types(session, worker)
    with pytest.raises(NotAManagerError):
        shift_types.create_type(
            session,
            worker,
            name="netz",
            tool=session.get_one(Tool, SHIFT_TYPE["tool_id"]),
            operators_required=3,
            technicians_required=2,
        )
