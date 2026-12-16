"""Who may call what, and how much they may send: checked on every request the app has.

A new request must be listed in one group below, or these tests fail. That is the point:
nobody can add one without deciding who may use it.
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import local_time
from app.main import app
from app.models import AgentAction, ApprovalStatus, Employee, PermissionRole, UserAccount
from app.services import agent_access, agent_actions
from tests.test_users_api import MANAGER_REQUESTS, log_in, new_client, new_user

Route = tuple[str, str]

PUBLIC: set[Route] = {
    ("GET", "/health"),
    ("GET", "/health/db"),
    ("POST", "/auth/signup"),
    ("POST", "/auth/login"),
}
# Logged in is enough: a temporary password does not stop these.
BEFORE_NEW_PASSWORD: set[Route] = {
    ("POST", "/auth/logout"),
    ("POST", "/auth/change-password"),
}
ANY_USER: set[Route] = {
    ("GET", "/auth/me"),
    ("GET", "/auth/devices"),
    ("GET", "/me/profile"),
    ("GET", "/me/weeks/{week_start}"),
    ("GET", "/me/weeks/{week_start}/needed-days"),
    ("PUT", "/me/weeks/{week_start}/desired-shifts"),
    ("POST", "/me/weeks/{week_start}/submit"),
    ("GET", "/vehicles"),
    ("GET", "/aircraft"),
    ("GET", "/aircraft/{aircraft_id}"),
    ("GET", "/aircraft/{aircraft_id}/logbook"),
    ("GET", "/sorties"),
    ("GET", "/sorties/defaults"),
    ("GET", "/today"),
    ("GET", "/weeks/{week_start}/notes"),
    ("GET", "/sorties/people"),
    ("GET", "/sorties/{sortie_id}"),
    ("POST", "/sorties"),
    ("PUT", "/sorties/{sortie_id}"),
    ("DELETE", "/sorties/{sortie_id}"),
    ("POST", "/vehicles/{vehicle_id}/km"),
    ("GET", "/calendar"),
    ("GET", "/calendar/upcoming"),
    ("GET", "/weeks/{week_start}/publication"),
    ("GET", "/published-weeks"),
    ("GET", "/me/assignments"),
    ("GET", "/me/notifications"),
    ("GET", "/me/push"),
    ("POST", "/me/push/subscribe"),
    ("POST", "/me/push/unsubscribe"),
    ("POST", "/me/notifications/read"),
    ("GET", "/weeks/{week_start}/public-shifts"),
    ("GET", "/swaps"),
    ("POST", "/swaps"),
    ("DELETE", "/swaps/{request_id}"),
    ("PUT", "/swaps/{request_id}/volunteer"),
    ("DELETE", "/swaps/{request_id}/volunteer"),
    ("GET", "/agents"),
    ("POST", "/agents/requests/read"),
    ("POST", "/agents/requests/approve"),
    ("POST", "/agents/requests/deny"),
    ("GET", "/agent-actions"),
}
# The record's owner and general managers. Anyone else gets "not found".
OWNER_OR_MANAGER: set[Route] = {
    ("POST", "/auth/devices/{device_id}/logout"),  # the owner only
    ("POST", "/agents/{agent_id}/disconnect"),  # the owner only
    ("POST", "/agent-actions/{action_id}/approve"),  # the owner only
    ("POST", "/agent-actions/{action_id}/reject"),  # the owner only
    ("GET", "/employees/{employee_id}/weeks/{week_start}"),
    ("PUT", "/employees/{employee_id}/weeks/{week_start}/desired-shifts"),
    ("POST", "/constraints"),
    ("PUT", "/constraints/{constraint_id}"),
    ("DELETE", "/constraints/{constraint_id}"),
    ("POST", "/preferences"),
    ("PUT", "/preferences/{preference_id}"),
    ("DELETE", "/preferences/{preference_id}"),
    ("POST", "/absences"),
    ("DELETE", "/absences/{absence_id}"),
}
# Manager requests that are not tagged "managers"; tests/test_limits.py checks them.
AUTH_MANAGER: set[Route] = {
    ("POST", "/auth/signup-places"),
    ("POST", "/auth/unlock"),
}


def tagged_managers() -> set[Route]:
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method, operation in operations.items()
        if "managers" in operation.get("tags", [])
    }


def all_routes() -> set[Route]:
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }


def url_of(path: str) -> str:
    """The path with something in every blank. Refusals come before anything is looked up."""
    names = [
        "account",
        "device",
        "employee",
        "constraint",
        "preference",
        "absence",
        "vehicle",
        "aircraft",
        "sortie",
        "type",
        "shift",
        "slot",
        "mission",
        "update",
        "event",
        "run",
        "priority",
        "site",
        "tool",
        "agent",
        "action",
        "draft",
        "request",
        "duty",
    ]
    return path.format(week_start="2027-01-10", number=1, **{f"{name}_id": 1 for name in names})


def test_every_request_is_in_exactly_one_group() -> None:
    groups = [PUBLIC, BEFORE_NEW_PASSWORD, ANY_USER, OWNER_OR_MANAGER, AUTH_MANAGER]
    groups.append(tagged_managers())

    listed = [route for group in groups for route in group]

    assert sorted(listed) == sorted(all_routes())


def test_every_manager_request_has_its_refusal_test() -> None:
    # `tests/test_users_api.py` checks that its list matches the "managers" tag.
    assert len({(method, path) for method, path, _ in MANAGER_REQUESTS}) == len(tagged_managers())


@pytest.mark.parametrize(("method", "path"), sorted(all_routes() - PUBLIC))
def test_every_request_but_the_public_ones_needs_a_login(
    migrated_database: str, method: str, path: str
) -> None:
    with new_client() as client:
        response = client.request(method, url_of(path))

    assert (response.status_code, response.json()["code"]) == (401, "not_logged_in")


@pytest.fixture
def temporary(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A general manager who still holds a temporary password."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    account.must_change_password = True
    session.commit()
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.mark.parametrize(("method", "path"), sorted(all_routes() - PUBLIC - BEFORE_NEW_PASSWORD))
def test_a_temporary_password_must_be_replaced_first(
    temporary: TestClient, method: str, path: str
) -> None:
    response = temporary.request(method, url_of(path))

    assert (response.status_code, response.json()["code"]) == (403, "password_change_required")


# Another worker's records

WEEK = "2027-01-10"
TIMES = {"start_at": "2027-01-11T08:00:00+02:00", "end_at": "2027-01-11T10:00:00+02:00"}
CONSTRAINT = TIMES | {"reason": "wedding"}
PREFERENCE = {"day": "2027-01-12"}


def client_of(session: Session, username: str) -> Iterator[tuple[TestClient, UserAccount]]:
    account = new_user(session, username)
    with new_client() as client:
        assert log_in(client, username).status_code == 200
        yield client, account


@pytest.fixture
def dana(
    session: Session, monkeypatch: pytest.MonkeyPatch, set_now: Callable[[datetime], None]
) -> Iterator[tuple[TestClient, UserAccount]]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_of(session, "dana")


@pytest.fixture
def noa(
    session: Session, dana: tuple[TestClient, UserAccount]
) -> Iterator[tuple[TestClient, UserAccount]]:
    yield from client_of(session, "noa")


def connected_agent(session: Session, account: UserAccount) -> int:
    """An agent this account approved and that holds its tokens."""
    callback = "https://agent.example/callback"
    agent_access.register_client(session, "client-1", "Helper", [callback])
    secret = agent_access.open_request(
        session,
        "client-1",
        redirect_uri=callback,
        redirect_explicit=True,
        state=None,
        code_challenge="c" * 43,
    )
    employee = session.get_one(Employee, account.employee_id)
    request, code = agent_access.approve(session, account, employee, secret)
    agent_access.exchange_code(session, "client-1", code)
    session.commit()
    assert request.grant_id is not None
    return request.grant_id


def waiting_action(session: Session, account: UserAccount, grant_id: int) -> int:
    """A row as if this worker's agent had asked for something."""
    now = local_time.now()
    action = AgentAction(
        grant_id=grant_id,
        kind="publish_week",
        arguments={"week_start": WEEK},
        status=ApprovalStatus.PENDING,
        created_at=now,
        expires_at=now + agent_actions.LIFETIME,
    )
    session.add(action)
    session.commit()
    return action.id


def test_a_worker_cannot_reach_another_workers_records(
    dana: tuple[TestClient, UserAccount],
    noa: tuple[TestClient, UserAccount],
    session: Session,
) -> None:
    owner, account = dana
    stranger, _ = noa
    constraint = owner.post("/constraints", json=CONSTRAINT).json()
    preference = owner.post("/preferences", json=PREFERENCE).json()
    absence = owner.post("/absences", json=CONSTRAINT).json()
    [device] = owner.get("/auth/devices").json()
    agent_id = connected_agent(session, account)
    waiting = waiting_action(session, account, agent_id)
    before = owner.get(f"/me/weeks/{WEEK}").json()
    person = account.employee_id
    theirs = {"employee_id": person}

    attempts: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", f"/auth/devices/{device['id']}/logout", None),
        ("POST", f"/agents/{agent_id}/disconnect", {}),
        ("POST", f"/agent-actions/{waiting}/approve", {"fingerprint": "0" * 64}),
        ("POST", f"/agent-actions/{waiting}/reject", {}),
        ("GET", f"/employees/{person}/weeks/{WEEK}", None),
        ("PUT", f"/employees/{person}/weeks/{WEEK}/desired-shifts", {"count": 1, "version": None}),
        ("POST", "/constraints", CONSTRAINT | theirs),
        ("PUT", f"/constraints/{constraint['id']}", CONSTRAINT | {"version": 1}),
        ("DELETE", f"/constraints/{constraint['id']}?version=1", None),
        ("POST", "/preferences", {"day": "2027-01-13"} | theirs),
        ("PUT", f"/preferences/{preference['id']}", PREFERENCE | {"version": 1}),
        ("DELETE", f"/preferences/{preference['id']}?version=1", None),
        ("POST", "/absences", CONSTRAINT | theirs),
        ("DELETE", f"/absences/{absence['id']}?version=1", None),
    ]
    for method, url, body in attempts:
        response = stranger.request(method, url, json=body)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), url

    assert len(attempts) == len(OWNER_OR_MANAGER)
    assert owner.get(f"/me/weeks/{WEEK}").json() == before
    assert owner.get("/auth/me").status_code == 200  # still logged in
    assert [agent["id"] for agent in owner.get("/agents").json()] == [agent_id]
    assert len(owner.get("/calendar/upcoming").json()["entries"]) == 1


# Input limits


def unlimited(schema: dict[str, Any], where: str, seen: set[str]) -> list[str]:
    """Every text or list under `schema` that has no maximum."""
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        if name in seen:
            return []
        seen.add(name)
        return unlimited(app.openapi()["components"]["schemas"][name], name, seen)
    found = []
    # A date, an email-like pattern or a fixed choice cannot grow without end.
    bounded = ("maxLength", "format", "enum", "const", "pattern")
    if schema.get("type") == "string" and not any(key in schema for key in bounded):
        found.append(where)
    if schema.get("type") == "array" and "maxItems" not in schema:
        found.append(where)
    for key, value in schema.get("properties", {}).items():
        found += unlimited(value, f"{where}.{key}", seen)
    items = [schema["items"]] if "items" in schema else []
    for part in [*schema.get("anyOf", []), *items]:
        found += unlimited(part, where, seen)
    return found


def test_every_text_and_list_a_request_accepts_has_a_maximum() -> None:
    found = []
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            where = f"{method.upper()} {path}"
            body = operation.get("requestBody", {}).get("content", {})
            for content in body.values():
                found += unlimited(content["schema"], where, set())
            for parameter in operation.get("parameters", []):
                # Headers and cookies are limited by the web server, not here.
                if parameter["in"] == "query":
                    found += unlimited(parameter["schema"], f"{where} {parameter['name']}", set())

    assert found == []


def test_the_limit_check_finds_a_missing_maximum() -> None:
    schema = {"properties": {"a": {"type": "string"}, "b": {"type": "array", "items": {}}}}

    assert unlimited(schema, "x", set()) == ["x.a", "x.b"]
