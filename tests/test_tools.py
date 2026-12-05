"""Tools: what shifts fly with, each with a color."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, PermissionRole
from tests.test_users_api import TOOL, log_in, new_client, new_user


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def made(response: Response) -> dict[str, Any]:
    assert response.status_code in (200, 201), response.json()
    body: dict[str, Any] = response.json()
    return body


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def listed(office: TestClient, **query: Any) -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in office.get("/tools", params=query).json()}


def test_the_two_platforms_are_there_from_the_start(office: TestClient) -> None:
    assert [(t["name"], t["color"], t["built_in"]) for t in listed(office).values()] == [
        ("2C", "#7c2d12", True),
        ("3B", "#ffb020", True),
    ]


def test_a_manager_adds_a_tool_with_any_color(session: Session, office: TestClient) -> None:
    tool = made(office.post("/tools", json={"name": " Heron ", "color": "#12ABef"}))

    assert (tool["name"], tool["color"], tool["built_in"]) == ("Heron", "#12abef", False)
    assert "Heron" in listed(office)
    [entry] = session.scalars(select(AuditEntry).where(AuditEntry.action == "tool_created"))
    assert entry.after == {"name": "Heron", "color": "#12abef"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": " "},
        {"name": "x" * 21},
        {"color": "red"},
        {"color": "#12345"},
        {"color": "#12345g"},
        {"color": None},
        {"legacy_platform": "2c"},
    ],
)
def test_bad_tools_are_refused(office: TestClient, overrides: dict[str, Any]) -> None:
    assert code(office.post("/tools", json=TOOL | overrides)) == (422, "invalid_input")


def test_two_tools_in_use_cannot_share_a_name(office: TestClient) -> None:
    assert code(office.post("/tools", json=TOOL | {"name": "2c"})) == (409, "tool_name_taken")
    other = made(office.post("/tools", json=TOOL))

    rename = {"name": "3B", "color": other["color"], "version": other["version"]}

    assert code(office.put(f"/tools/{other['id']}", json=rename)) == (409, "tool_name_taken")


def test_a_change_is_logged_and_an_old_copy_cannot_overwrite(
    session: Session, office: TestClient
) -> None:
    tool = made(office.post("/tools", json=TOOL))
    url = f"/tools/{tool['id']}"
    new = {"name": TOOL["name"], "color": "#000000", "version": tool["version"]}

    assert made(office.put(url, json=new))["color"] == "#000000"

    assert code(office.put(url, json=new)) == (409, "stale_data")
    [entry] = session.scalars(select(AuditEntry).where(AuditEntry.action == "tool_changed"))
    assert entry.before is not None and entry.before["color"] == TOOL["color"]


def test_a_retired_tool_frees_its_name_and_can_come_back(office: TestClient) -> None:
    tool = made(office.post("/tools", json=TOOL))

    gone = made(office.post(f"/tools/{tool['id']}/retire?version={tool['version']}"))

    assert TOOL["name"] not in listed(office)
    assert TOOL["name"] in listed(office, retired=True)
    twin = made(office.post("/tools", json=TOOL))
    restore = f"/tools/{tool['id']}/restore?version={gone['version']}"
    assert code(office.post(restore)) == (409, "tool_name_taken")
    made(office.post(f"/tools/{twin['id']}/retire?version={twin['version']}"))
    assert made(office.post(restore))["retired"] is False


def test_the_two_platforms_cannot_be_retired_yet(office: TestClient) -> None:
    tool = listed(office)["2C"]

    response = office.post(f"/tools/{tool['id']}/retire?version={tool['version']}")

    assert code(response) == (409, "tool_built_in")
    assert "2C" in listed(office)


def test_an_unknown_tool_is_not_found(office: TestClient) -> None:
    assert code(office.post("/tools/999/retire?version=1")) == (404, "not_found")
