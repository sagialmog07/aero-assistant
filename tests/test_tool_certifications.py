"""Certifications per tool: marked on the employee, or on the tool for everyone at once."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.models import PermissionRole, UserAccount
from tests.factories import TOOL_2C, holds
from tests.test_employees_api import edit, logged, put_on_shift
from tests.test_users_api import TOOL, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car", "set_now")


@pytest.fixture
def aviv(session: Session) -> UserAccount:
    return new_user(session, "aviv", operator_2c=True, is_shift_manager=True)


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def new_tool(office: TestClient) -> dict[str, Any]:
    response = office.post("/tools", json=TOOL)
    assert response.status_code == 201, response.json()
    tool: dict[str, Any] = response.json()
    return tool


def people(office: TestClient, tool_id: int) -> dict[str, dict[str, Any]]:
    return {p["first_name"]: p for p in office.get(f"/tools/{tool_id}/certifications").json()}


def mark(office: TestClient, tool_id: int, person: dict[str, Any], **roles: bool) -> Response:
    body = {key: person[key] for key in ("version", "operator", "technician")} | roles
    response: Response = office.put(
        f"/tools/{tool_id}/certifications/{person['account_id']}", json=body
    )
    return response


def test_nobody_is_certified_for_a_new_tool(office: TestClient, aviv: UserAccount) -> None:
    tool = new_tool(office)

    found = people(office, tool["id"])

    assert set(found) == {"aviv", "boss"}
    assert not any(p["operator"] or p["technician"] for p in found.values())
    assert people(office, TOOL_2C)["aviv"]["operator"] is True


def test_marking_on_the_tool_shows_on_the_employee_and_is_logged(
    office: TestClient, aviv: UserAccount
) -> None:
    tool = new_tool(office)

    response = mark(office, tool["id"], people(office, tool["id"])["aviv"], operator=True)

    assert response.status_code == 200, response.json()
    assert (response.json()["operator"], response.json()["version"]) == (True, 2)
    profile = office.get(f"/users/{aviv.id}").json()
    assert [(c["tool_name"], c["job_role"]) for c in profile["certifications"]] == [
        ("2C", "operator"),
        ("Heron", "operator"),
    ]
    assert (
        "certifications_changed",
        {"certifications": ["operator 2C"]},
        {"certifications": ["operator 2C", "operator Heron"]},
    ) in logged(office)


def test_a_role_the_person_does_not_hold_cannot_be_marked(
    office: TestClient, aviv: UserAccount
) -> None:
    person = people(office, TOOL_2C)["aviv"]

    assert code(mark(office, TOOL_2C, person, technician=True)) == (422, "invalid_employee_details")


def test_an_old_copy_cannot_overwrite(office: TestClient, aviv: UserAccount) -> None:
    tool = new_tool(office)
    person = people(office, tool["id"])["aviv"]
    assert mark(office, tool["id"], person, operator=True).status_code == 200

    assert code(mark(office, tool["id"], person, operator=False)) == (409, "stale_data")


def test_a_certification_in_use_cannot_be_unmarked(
    session: Session, office: TestClient, aviv: UserAccount
) -> None:
    put_on_shift(office, aviv, session)

    response = mark(office, TOOL_2C, people(office, TOOL_2C)["aviv"], operator=False)

    assert code(response) == (409, "assigned_to_shifts")
    assert holds(office.get(f"/users/{aviv.id}").json(), "operator_2c")


def test_a_retired_tool_takes_nobody_new_but_keeps_its_people(
    office: TestClient, aviv: UserAccount
) -> None:
    tool = new_tool(office)
    assert mark(office, tool["id"], people(office, tool["id"])["aviv"], operator=True).is_success
    assert office.post(f"/tools/{tool['id']}/retire?version=1").status_code == 200

    # An unrelated edit keeps the certification.
    assert edit(office, aviv, shifts_per_week=1).status_code == 200
    found = people(office, tool["id"])
    assert found["aviv"]["operator"] is True
    assert code(mark(office, tool["id"], found["boss"], operator=True)) == (409, "tool_retired")
    assert mark(office, tool["id"], found["aviv"], operator=False).status_code == 200
    assert code(
        edit(office, aviv, certifications=[{"tool_id": tool["id"], "job_role": "operator"}])
    ) == (409, "tool_retired")


def test_a_deactivated_person_is_not_listed(office: TestClient, aviv: UserAccount) -> None:
    assert office.post(f"/users/{aviv.id}/deactivate").status_code == 200

    assert set(people(office, TOOL_2C)) == {"boss"}
