"""A tool a manager added works like any other: on shifts, types, priorities and in the
run. A retired one cannot be chosen for something new, and stays where it already is.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Certification, Employee, PermissionRole, RosterPublicationVersion
from tests.approvals import approve_all_through_the_api
from tests.test_publication_api import WEEK_START
from tests.test_publication_versions import VERSIONS, employee_id
from tests.test_shifts_api import create
from tests.test_users_api import NEW_SHIFT, SHIFT_TYPE, TOOL, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

PRIORITIES = f"/weeks/{WEEK_START}/priorities"


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def made(response: Response) -> dict[str, Any]:
    assert response.status_code in (200, 201), response.json()
    body: dict[str, Any] = response.json()
    return body


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def heron(office: TestClient) -> dict[str, Any]:
    return made(office.post("/tools", json=TOOL))


def retire(office: TestClient, tool: dict[str, Any]) -> None:
    made(office.post(f"/tools/{tool['id']}/retire?version={tool['version']}"))


def certified_for(session: Session, username: str, tool_id: int) -> int:
    new_user(session, username, is_shift_manager=True)
    person = session.get_one(Employee, employee_id(session, username))
    person.certifications.append(Certification(tool_id=tool_id, job_role="operator"))
    session.commit()
    return person.id


def certified_wish(shift: dict[str, Any], tool_id: int) -> dict[str, Any]:
    return {
        "kind": "certified_on_shift",
        "shift_id": shift["id"],
        "certification_tool_id": tool_id,
        "count": 1,
    }


def test_the_run_staffs_a_new_tool_with_those_certified_for_it(
    session: Session, office: TestClient
) -> None:
    tool = heron(office)
    new_user(session, "other", operator_2c=True, is_shift_manager=True)
    dana = certified_for(session, "dana", tool["id"])
    shift = create(office, tool_id=tool["id"], operators=1, technicians=1)
    wish = made(office.post(PRIORITIES, json=certified_wish(shift, tool["id"])))

    made(office.post(f"/weeks/{WEEK_START}/schedule", json={"seed": 1}))

    assert (shift["tool_name"], shift["tool_color"]) == (TOOL["name"], TOOL["color"])
    assert wish["certification_name"] == TOOL["name"]
    [after] = office.get(f"/weeks/{WEEK_START}/shifts").json()
    assert after["positions"][0]["person"]["employee_id"] == dana
    [found] = office.get(PRIORITIES).json()["priorities"]
    assert found["met"] is True


def test_a_retired_tool_is_not_a_new_choice(office: TestClient) -> None:
    tool = heron(office)
    kind = made(office.post("/shift-types", json=SHIFT_TYPE | {"tool_id": tool["id"]}))
    shift = create(office, operators=1, technicians=1)
    retire(office, tool)
    refused = (409, "tool_retired")
    from_type = {
        k: v for k, v in NEW_SHIFT.items() if k not in {"tool_id", "operators", "technicians"}
    }

    assert code(office.post("/shifts", json=NEW_SHIFT | {"tool_id": tool["id"]})) == refused
    assert code(office.post("/shifts", json=from_type | {"shift_type_id": kind["id"]})) == refused
    assert (
        code(office.post("/shift-types", json=SHIFT_TYPE | {"name": "b", "tool_id": tool["id"]}))
        == refused
    )
    change = NEW_SHIFT | {"tool_id": tool["id"], "operators": 1, "technicians": 1}
    del change["vehicles"]
    assert code(office.put(f"/shifts/{shift['id']}", json=change | {"version": 1})) == refused
    assert code(office.post(PRIORITIES, json=certified_wish(shift, tool["id"]))) == refused


def test_a_shift_keeps_its_tool_after_it_is_retired(office: TestClient) -> None:
    tool = heron(office)
    shift = create(office, tool_id=tool["id"])
    retire(office, tool)
    change = NEW_SHIFT | {"tool_id": tool["id"], "location": "north", "version": shift["version"]}
    del change["vehicles"]

    changed = made(office.put(f"/shifts/{shift['id']}", json=change))["shifts"][0]

    assert (changed["location"], changed["tool_name"]) == ("north", TOOL["name"])


def test_a_week_published_before_tools_still_reads(session: Session, office: TestClient) -> None:
    create(office)
    approve_all_through_the_api(office, WEEK_START)
    made(office.post(f"/weeks/{WEEK_START}/publish"))
    version = session.scalars(select(RosterPublicationVersion)).one()
    old = [dict(shift) for shift in version.roster]
    for shift in old:
        del shift["tool"]
        shift["platform"] = "3b"
    version.roster = old
    session.commit()

    [shift] = made(office.get(f"{VERSIONS}/1"))["shifts"]

    assert shift["tool"] == "3B"
