"""Agents connected over MCP (D22): the OAuth flow as a client does it, what a connection
may do, and everything that must end it.
"""

import base64
import hashlib
import json
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.applications import Starlette

from app import demo, local_time
from app.models import (
    AgentAction,
    AgentGrant,
    AgentRequest,
    AgentToken,
    AuditEntry,
    Employee,
    PermissionRole,
    UserAccount,
)
from app.serve import create_app
from app.services import agent_access
from app.services.planning import shortfalls
from tests.test_users_api import PASSWORD

ORIGIN = "https://testserver"
CALLBACK = "https://agent.example/callback"


@pytest.fixture(autouse=True)
def clock(set_now: Any) -> None:
    pass


@pytest.fixture
def people(session: Session, monkeypatch: pytest.MonkeyPatch) -> dict[str, UserAccount]:
    """The demonstration department: a manager, workers and a published week."""
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    demo.create(session, PASSWORD)
    session.commit()
    return {account.username: account for account in session.scalars(select(UserAccount))}


@pytest.fixture
def web(people: dict[str, UserAccount], tmp_path: Path) -> Iterator[Starlette]:
    (tmp_path / "index.html").write_text("<!doctype html>")
    app = create_app(tmp_path)
    # Entering the client runs the app's startup, which the MCP server needs.
    with TestClient(app, base_url=ORIGIN):
        yield app


def client_of(web: Starlette, username: str | None = None) -> TestClient:
    client = TestClient(web, base_url=ORIGIN)
    if username is not None:
        body = {"username": username, "password": PASSWORD}
        assert client.post("/api/auth/login", json=body).status_code == 200
    return client


@pytest.fixture
def agent(web: Starlette) -> TestClient:
    """The agent's side: no cookie, only what the protocol gives it."""
    return client_of(web)


@pytest.fixture
def worker(web: Starlette) -> TestClient:
    return client_of(web, "worker1")


def register(agent: TestClient, **changes: Any) -> Response:
    body = {"client_name": "Helper", "redirect_uris": [CALLBACK]} | changes
    response: Response = agent.post("/register", json=body)
    return response


@dataclass
class Asked:
    client_id: str
    verifier: str
    request: str


def authorize(agent: TestClient, client_id: str, verifier: str, **changes: str) -> Response:
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": CALLBACK,
        "state": "s-1",
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        "code_challenge_method": "S256",
    } | changes
    response: Response = agent.get("/authorize", params=query, follow_redirects=False)
    return response


def ask(agent: TestClient) -> Asked:
    client_id = register(agent).json()["client_id"]
    verifier = secrets.token_urlsafe(48)
    response = authorize(agent, client_id, verifier)
    assert response.status_code == 302, response.text
    page = urlsplit(response.headers["location"])
    assert (page.scheme, page.netloc, page.path) == ("https", "testserver", "/connect-agent")
    return Asked(client_id, verifier, parse_qs(page.query)["request"][0])


def answer(person: TestClient, asked: Asked, verb: str = "approve") -> dict[str, str]:
    """The person answers on the approval screen; returns what goes back to the agent."""
    response = person.post(f"/api/agents/requests/{verb}", json={"request": asked.request})
    assert response.status_code == 200, response.text
    back = urlsplit(response.json()["redirect_to"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == CALLBACK
    return {key: values[0] for key, values in parse_qs(back.query).items()}


def trade(agent: TestClient, asked: Asked, code: str, **changes: str) -> Response:
    form = {
        "grant_type": "authorization_code",
        "client_id": asked.client_id,
        "code": code,
        "redirect_uri": CALLBACK,
        "code_verifier": asked.verifier,
    } | changes
    response: Response = agent.post("/token", data=form)
    return response


def refresh(agent: TestClient, asked: Asked, token: str) -> Response:
    form = {"grant_type": "refresh_token", "client_id": asked.client_id, "refresh_token": token}
    response: Response = agent.post("/token", data=form)
    return response


@dataclass
class Connection:
    asked: Asked
    access: str
    refresh: str


def connect(agent: TestClient, person: TestClient) -> Connection:
    asked = ask(agent)
    response = trade(agent, asked, answer(person, asked)["code"])
    assert response.status_code == 200, response.text
    tokens = response.json()
    return Connection(asked, tokens["access_token"], tokens["refresh_token"])


def mcp(
    agent: TestClient, access: str | None, method: str, params: Any, **headers: str
) -> Response:
    sent = {"Accept": "application/json, text/event-stream"} | headers
    if access is not None:
        sent["Authorization"] = f"Bearer {access}"
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    response: Response = agent.post("/mcp", json=body, headers=sent)
    return response


def my_shifts(agent: TestClient, access: str, **arguments: Any) -> dict[str, Any]:
    response = mcp(agent, access, "tools/call", {"name": "my_shifts", "arguments": arguments})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


def tool(agent: TestClient, access: str, name: str, **arguments: Any) -> dict[str, Any]:
    response = mcp(agent, access, "tools/call", {"name": name, "arguments": arguments})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


def this_week() -> str:
    """The demonstration's published week; the week after it is open and unpublished."""
    return local_time.week_start_of(local_time.today()).isoformat()


def next_week() -> str:
    return (local_time.week_start_of(local_time.today()) + timedelta(days=7)).isoformat()


def works(agent: TestClient, access: str) -> bool:
    response = mcp(agent, access, "tools/list", {})
    assert response.status_code in (200, 401), response.text
    return response.status_code == 200


def test_a_client_finds_where_to_connect(agent: TestClient) -> None:
    refused = mcp(agent, None, "tools/list", {})
    assert refused.status_code == 401
    pointer = f'resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource/mcp"'
    assert pointer in refused.headers["www-authenticate"]

    for address in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        resource = agent.get(address).json()
        assert resource["resource"] == f"{ORIGIN}/mcp"
        # Compared letter by letter by clients: no final slash.
        assert resource["authorization_servers"] == [ORIGIN]

    server = agent.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == ORIGIN
    assert server["registration_endpoint"] == f"{ORIGIN}/register"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["token_endpoint_auth_methods_supported"] == ["none"]


def test_no_client_gets_a_secret(agent: TestClient) -> None:
    made = register(agent, token_endpoint_auth_method="client_secret_post")

    assert made.status_code == 201
    assert made.json()["token_endpoint_auth_method"] == "none"
    assert made.json().get("client_secret") is None


@pytest.mark.parametrize(
    "address",
    [
        "http://agent.example/callback",
        "javascript:alert(1)",
        "https://user@agent.example/callback",
        "https://agent.example/callback#part",
        "app://callback",
    ],
)
def test_only_safe_redirect_addresses_register(agent: TestClient, address: str) -> None:
    response = register(agent, redirect_uris=[address])

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_redirect_uri"


def test_a_program_on_this_computer_may_use_http(agent: TestClient) -> None:
    assert register(agent, redirect_uris=["http://127.0.0.1:7777/callback"]).status_code == 201


def test_the_name_loses_characters_that_could_disguise_it(
    agent: TestClient, session: Session
) -> None:
    client_id = register(agent, client_name="‮Helper\n").json()["client_id"]

    found = agent_access.get_client(session, client_id)
    assert found is not None and found.name == "Helper"


def test_an_unregistered_redirect_address_is_never_followed(agent: TestClient) -> None:
    client_id = register(agent).json()["client_id"]

    response = authorize(agent, client_id, "v" * 50, redirect_uri="https://thief.example/")

    assert response.status_code == 400
    assert "location" not in response.headers


def test_a_request_for_another_server_is_refused(agent: TestClient) -> None:
    client_id = register(agent).json()["client_id"]

    response = authorize(agent, client_id, "v" * 50, resource="https://other.example/mcp")

    assert "error=invalid_target" in response.headers["location"]


def test_a_connected_agent_reads_its_persons_shifts(
    agent: TestClient, worker: TestClient, web: Starlette
) -> None:
    asked = ask(agent)
    shown = worker.post("/api/agents/requests/read", json={"request": asked.request})
    assert shown.json() == {"name": "Helper", "address": "agent.example"}

    back = answer(worker, asked)
    assert back["state"] == "s-1"
    tokens = trade(agent, asked, back["code"]).json()
    assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 3600

    listed = mcp(agent, tokens["access_token"], "tools/list", {}).json()["result"]["tools"]
    assert sorted(tool["name"] for tool in listed) == sorted(
        [
            "my_shifts",
            "my_week",
            "published_roster",
            "week_plan",
            "week_status",
            "week_shortfalls",
            "employee_week",
            "week_warnings",
            "weekly_priorities",
            "saved_drafts",
            "add_constraint",
            "change_constraint",
            "add_preferred_day",
            "change_preferred_day",
            "set_desired_shifts",
            "run_scheduler",
            "assign_person",
            "set_deadline",
            "add_priority",
            "save_draft",
            "request_publish_week",
            "request_remove_person",
            "request_share_lead",
            "request_remove_priority",
            "request_apply_draft",
            "request_delete_draft",
            "request_approve_shortfall",
            "request_remove_shortfall_approval",
            "request_delete_constraint",
            "request_delete_preferred_day",
            "request_cancel_shift",
            "request_hide_shift",
            "request_delete_shift",
            "request_unlink_shifts",
            "list_signups",
            "list_users",
            "user_details",
            "request_approve_signup",
            "request_reject_signup",
            "request_edit_user",
            "request_block_user",
            "request_unblock_user",
            "request_deactivate_user",
            "request_reactivate_user",
            "create_site",
            "change_site",
            "restore_site",
            "create_tool",
            "change_tool",
            "restore_tool",
            "add_vehicle",
            "change_vehicle",
            "restore_vehicle",
            "create_shift_type",
            "change_shift_type",
            "add_event",
            "change_event",
            "calendar_entries",
            "request_absence",
            "pending_absences",
            "decide_absence",
            "report_kilometers",
            "pending_readings",
            "decide_reading",
            "open_swaps",
            "ask_for_swap",
            "volunteer_for_swap",
            "my_messages",
            "mark_messages_read",
            "request_delete_shift_type",
            "request_retire_site",
            "request_retire_tool",
            "request_retire_vehicle",
            "request_delete_event",
            "request_cancel_absence",
            "request_withdraw_swap",
            "request_step_back_from_swap",
            "request_approve_swap",
            "action_status",
            "create_shift",
            "change_shift",
            "set_shift_vehicles",
            "link_shifts",
            "shift_details",
            "list_shift_types",
            "list_sites",
            "list_tools",
            "list_vehicles",
        ]
    )
    result = my_shifts(agent, tokens["access_token"], limit=50)
    assert not result.get("isError")
    seen = result["structuredContent"]["shifts"]
    on_screen = worker.get("/api/me/assignments", params={"limit": 50}).json()["shifts"]
    assert seen and [s["shift_id"] for s in seen] == [s["shift_id"] for s in on_screen]
    # Somebody else's agent sees somebody else's shifts.
    other = connect(client_of(web), client_of(web, "worker2"))
    theirs = my_shifts(agent, other.access, limit=50)["structuredContent"]["shifts"]
    assert theirs != seen


def test_shifts_come_in_pages(agent: TestClient, worker: TestClient) -> None:
    access = connect(agent, worker).access
    whole = my_shifts(agent, access, limit=50)["structuredContent"]["shifts"]

    first = my_shifts(agent, access, limit=1)["structuredContent"]
    second = my_shifts(agent, access, limit=50, before=first["next_before"])["structuredContent"]

    assert first["shifts"] + second["shifts"] == whole
    assert second["next_before"] is None


def test_an_agent_reads_the_published_roster_as_the_screen_shows_it(
    agent: TestClient, worker: TestClient
) -> None:
    access = connect(agent, worker).access

    result = tool(agent, access, "published_roster", week_start=this_week())

    assert not result.get("isError"), result
    on_screen = worker.get(f"/api/weeks/{this_week()}/public-shifts").json()
    seen = result["structuredContent"]["shifts"]
    assert seen and [s["shift_id"] for s in seen] == [s["id"] for s in on_screen]
    # Names are shown, as on the roster screen; nothing else about a person.
    named = [p["person"] for shift in seen for p in shift["positions"] if p["person"]]
    assert named and all(isinstance(name, str) for name in named)
    assert set(seen[0]["positions"][0]) == {"job_role", "position", "person"}


def test_a_week_nobody_published_cannot_be_read(agent: TestClient, worker: TestClient) -> None:
    access = connect(agent, worker).access

    assert tool(agent, access, "published_roster", week_start=next_week())["isError"]
    assert worker.get(f"/api/weeks/{next_week()}/public-shifts").status_code == 404


def test_an_agent_reads_only_its_persons_own_week(
    agent: TestClient, worker: TestClient, web: Starlette
) -> None:
    mine = connect(agent, worker).access
    other = connect(agent, client_of(web, "worker2")).access

    first = tool(agent, mine, "my_week", week_start=next_week())["structuredContent"]
    second = tool(agent, other, "my_week", week_start=next_week())["structuredContent"]

    screen = worker.get(f"/api/me/weeks/{next_week()}").json()
    assert [c["reason"] for c in first["constraints"]] == [
        c["reason"] for c in screen["constraints"]
    ]
    assert [d["day"] for d in first["preferred_days"]] == [d["day"] for d in screen["preferences"]]
    assert (first["submitted"], first["editable"]) == (screen["submitted"], screen["editable"])
    # The demonstration gave the two workers different entries.
    assert first != second


def test_an_agent_reads_a_preferred_day_that_has_no_note(
    agent: TestClient, worker: TestClient
) -> None:
    access = connect(agent, worker).access
    day = next_week()  # a Sunday is also a day of that week
    added = worker.post("/api/preferences", json={"day": day})
    assert added.status_code == 201, added.text

    result = tool(agent, access, "my_week", week_start=next_week())

    assert not result.get("isError"), result
    days = result["structuredContent"]["preferred_days"]
    assert (day, None) in [(d["day"], d["note"]) for d in days]


@pytest.mark.parametrize(
    "week_start",
    ["", "tomorrow", "2027-01-04", "9999-12-31", "0001-01-03", "2027-1-3", "x" * 500],
    ids=["empty", "word", "a-monday", "far-future", "far-past", "unpadded", "very-long"],
)
@pytest.mark.parametrize("name", ["my_week", "published_roster"])
def test_the_week_tools_refuse_a_day_that_is_not_a_week_start(
    agent: TestClient, worker: TestClient, name: str, week_start: str
) -> None:
    access = connect(agent, worker).access

    assert tool(agent, access, name, week_start=week_start)["isError"]


@pytest.mark.parametrize("name", ["my_week", "published_roster"])
def test_the_week_tools_stop_when_the_person_disconnects(
    agent: TestClient, worker: TestClient, name: str
) -> None:
    connection = connect(agent, worker)
    assert not tool(agent, connection.access, name, week_start=this_week()).get("isError")

    [mine] = worker.get("/api/agents").json()
    assert worker.post(f"/api/agents/{mine['id']}/disconnect", json={}).status_code == 204

    assert not works(agent, connection.access)


MANAGER_TOOLS = [
    "week_plan",
    "week_status",
    "week_shortfalls",
    "week_warnings",
    "weekly_priorities",
    "saved_drafts",
]


def seen_by(agent: TestClient, access: str, name: str, **arguments: Any) -> dict[str, Any]:
    result = tool(agent, access, name, **arguments)
    assert not result.get("isError"), result
    content: dict[str, Any] = result["structuredContent"]
    return content


@pytest.mark.parametrize("name", MANAGER_TOOLS)
def test_a_workers_agent_is_refused_the_planning_screens(
    agent: TestClient, worker: TestClient, name: str
) -> None:
    access = connect(agent, worker).access

    result = tool(agent, access, name, week_start=next_week())

    assert result["isError"]
    assert "Only a general manager" in result["content"][0]["text"]


def test_a_workers_agent_cannot_read_anybodys_week_by_id(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    ids = [person.id for person in session.scalars(select(Employee))]

    answers = {
        tool(agent, access, "employee_week", employee_id=i, week_start=next_week())["content"][0][
            "text"
        ]
        for i in [*ids, 999999]
    }

    # Refused the same way whether or not the person exists, their own id included.
    assert len(answers) == 1 and "Only a general manager" in answers.pop()


def test_a_managers_agent_reads_what_the_planning_screens_show(
    agent: TestClient, web: Starlette
) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()

    status = seen_by(agent, access, "week_status", week_start=week)["people"]
    screen = boss.get(f"/api/weeks/{week}/status").json()["employees"]
    assert [(p["employee_id"], p["submitted"], p["desired_shifts"]) for p in status] == [
        (p["employee_id"], p["submitted"], p["desired_shifts"]) for p in screen
    ]

    plan = seen_by(agent, access, "week_plan", week_start=week)
    shifts = boss.get(f"/api/weeks/{week}/shifts").json()
    assert plan["published"] is False
    assert plan["shifts"] and [s["shift_id"] for s in plan["shifts"]] == [s["id"] for s in shifts]
    assert seen_by(agent, access, "week_plan", week_start=this_week())["published"] is True

    assert "people" in seen_by(agent, access, "week_shortfalls", week_start=week)


def test_a_managers_agent_reads_one_persons_week_with_reasons(
    agent: TestClient, web: Starlette
) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()
    people = seen_by(agent, access, "week_status", week_start=week)["people"]

    read = [
        (
            person["employee_id"],
            seen_by(
                agent, access, "employee_week", employee_id=person["employee_id"], week_start=week
            ),
        )
        for person in people
    ]

    for employee_id, entries in read:
        screen = boss.get(f"/api/employees/{employee_id}/weeks/{week}").json()
        assert [c["reason"] for c in entries["constraints"]] == [
            c["reason"] for c in screen["constraints"]
        ]
    assert any(entries["constraints"] for _, entries in read)


def test_a_managers_agent_reads_the_warnings_the_screen_shows(
    agent: TestClient, web: Starlette
) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()

    found = seen_by(agent, access, "week_warnings", week_start=week)

    screen = boss.get(f"/api/weeks/{week}/warnings").json()
    kinds = set(screen) - {"week_start"}
    assert set(found) - {"week_start"} == kinds
    for kind in kinds:
        assert len(found[kind]) == len(screen[kind]), kind
    assert [(w["shift_id"], w["job_role"]) for w in found["no_leads"]] == [
        (w["shift_id"], w["job_role"]) for w in screen["no_leads"]
    ]
    # Nobody is scheduled yet, so there is something to compare.
    assert any(found[kind] for kind in kinds)


def test_a_managers_agent_reads_the_weekly_priorities(agent: TestClient, web: Starlette) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()
    assert seen_by(agent, access, "weekly_priorities", week_start=week)["priorities"] == []
    person = boss.get(f"/api/weeks/{week}/status").json()["employees"][0]["employee_id"]
    body = {"kind": "person_not_on_day", "employee_id": person, "day": week}
    added = boss.post(f"/api/weeks/{week}/priorities", json=body)
    assert added.status_code == 201, added.text

    [found] = seen_by(agent, access, "weekly_priorities", week_start=week)["priorities"]

    [screen] = boss.get(f"/api/weeks/{week}/priorities").json()["priorities"]
    assert (found["kind"], found["day"], found["met"], found["reason"]) == (
        screen["kind"],
        screen["day"],
        screen["met"],
        screen["reason"],
    )
    assert found["person"] == f"{screen['person']['first_name']} {screen['person']['last_name']}"


def test_a_managers_agent_lists_the_saved_drafts_of_that_week_only(
    agent: TestClient, web: Starlette
) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()
    saved = boss.post(f"/api/weeks/{week}/drafts", json={"name": "First try"})
    assert saved.status_code == 201, saved.text

    [found] = seen_by(agent, access, "saved_drafts", week_start=week)["drafts"]

    assert (found["name"], found["note"]) == ("First try", None)
    assert seen_by(agent, access, "saved_drafts", week_start=this_week())["drafts"] == []


@pytest.mark.parametrize("name", MANAGER_TOOLS)
def test_the_planning_tools_refuse_a_day_that_is_not_a_week_start(
    agent: TestClient, web: Starlette, name: str
) -> None:
    access = connect(agent, client_of(web, demo.MANAGER)).access

    result = tool(agent, access, name, week_start="2027-01-04")

    assert result["isError"]
    assert "must be a Sunday" in result["content"][0]["text"]


@pytest.mark.parametrize("employee_id", [0, -1, 999999, 2**40])
def test_a_person_who_does_not_exist_is_a_plain_refusal(
    agent: TestClient, web: Starlette, employee_id: int
) -> None:
    access = connect(agent, client_of(web, demo.MANAGER)).access

    result = tool(agent, access, "employee_week", employee_id=employee_id, week_start=next_week())

    assert result["isError"]
    assert "no such person" in result["content"][0]["text"]


@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 51}, {"before": "yesterday"}])
def test_the_tool_limits_its_input(
    agent: TestClient, worker: TestClient, arguments: dict[str, Any]
) -> None:
    assert my_shifts(agent, connect(agent, worker).access, **arguments)["isError"]


def test_only_hashes_are_stored(agent: TestClient, worker: TestClient, session: Session) -> None:
    connection = connect(agent, worker)

    stored = [token.token_hash for token in session.scalars(select(AgentToken))]
    assert len(stored) == 2
    assert not {connection.access, connection.refresh} & set(stored)


def test_a_code_needs_the_secret_of_whoever_asked(agent: TestClient, worker: TestClient) -> None:
    asked = ask(agent)
    code = answer(worker, asked)["code"]

    response = trade(agent, asked, code, code_verifier="w" * 50)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


def test_a_code_works_once_and_a_second_try_ends_the_connection(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    asked = ask(agent)
    code = answer(worker, asked)["code"]
    access = trade(agent, asked, code).json()["access_token"]
    assert works(agent, access)

    again = trade(agent, asked, code)

    assert again.json()["error"] == "invalid_grant"
    assert not works(agent, access)
    reasons = [
        entry.after["reason"]
        for entry in session.scalars(select(AuditEntry))
        if entry.action == "agent_disconnected" and entry.after
    ]
    assert reasons == ["code_used_twice"]


def test_a_code_and_a_request_expire(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    asked = ask(agent)
    code = answer(worker, asked)["code"]
    past = local_time.now() - timedelta(seconds=1)
    session.execute(update(AgentRequest).values(code_expires_at=past))
    session.commit()
    assert trade(agent, asked, code).json()["error"] == "invalid_grant"

    late = ask(agent)
    session.execute(update(AgentRequest).values(expires_at=past))
    session.commit()
    response = worker.post("/api/agents/requests/approve", json={"request": late.request})
    assert response.json() == {"code": "agent_request_gone"}


def test_a_request_is_answered_once(agent: TestClient, worker: TestClient) -> None:
    asked = ask(agent)
    answer(worker, asked)

    response = worker.post("/api/agents/requests/approve", json={"request": asked.request})

    assert response.status_code == 404


def test_saying_no_sends_the_agent_away_empty_handed(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    asked = ask(agent)

    back = answer(worker, asked, "deny")

    assert back == {"error": "access_denied", "state": "s-1"}
    assert session.scalars(select(AgentGrant)).all() == []
    gone = worker.post("/api/agents/requests/read", json={"request": asked.request})
    assert gone.status_code == 404


def test_refreshing_replaces_the_refresh_token(agent: TestClient, worker: TestClient) -> None:
    connection = connect(agent, worker)

    renewed = refresh(agent, connection.asked, connection.refresh).json()

    assert renewed["refresh_token"] != connection.refresh
    assert works(agent, renewed["access_token"])


def test_an_old_refresh_token_ends_the_connection(agent: TestClient, worker: TestClient) -> None:
    connection = connect(agent, worker)
    renewed = refresh(agent, connection.asked, connection.refresh).json()

    again = refresh(agent, connection.asked, connection.refresh)

    assert again.json()["error"] == "invalid_grant"
    assert not works(agent, renewed["access_token"])
    assert refresh(agent, connection.asked, renewed["refresh_token"]).status_code == 400


def test_another_client_cannot_use_a_refresh_token(agent: TestClient, worker: TestClient) -> None:
    connection = connect(agent, worker)
    stranger = ask(agent)

    assert refresh(agent, stranger, connection.refresh).status_code == 400
    assert works(agent, connection.access)


def test_expired_tokens_stop_working(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    connection = connect(agent, worker)
    past = local_time.now() - timedelta(seconds=1)
    session.execute(
        update(AgentToken).values(expires_at=past, created_at=past - timedelta(hours=1))
    )
    session.commit()

    assert not works(agent, connection.access)
    assert refresh(agent, connection.asked, connection.refresh).status_code == 400


@pytest.mark.parametrize("what", ["block", "deactivate", "reset-password"])
def test_what_a_manager_does_to_an_account_ends_its_agents(
    agent: TestClient,
    worker: TestClient,
    web: Starlette,
    people: dict[str, UserAccount],
    what: str,
) -> None:
    connection = connect(agent, worker)
    boss = client_of(web, demo.MANAGER)
    body = {"temporary_password": "Temporary-pass1"} if what == "reset-password" else None

    response = boss.post(f"/api/users/{people['worker1'].id}/{what}", json=body or {})

    assert response.status_code in (200, 204), response.text
    assert not works(agent, connection.access)
    assert refresh(agent, connection.asked, connection.refresh).status_code == 400


def test_changing_the_password_ends_every_agent(agent: TestClient, worker: TestClient) -> None:
    connection = connect(agent, worker)
    body = {"current_password": PASSWORD, "new_password": "Another-horse"}

    assert worker.post("/api/auth/change-password", json=body).status_code == 204

    assert not works(agent, connection.access)


@pytest.mark.parametrize(
    "state",
    [
        {"must_change_password": True},
        {"password_changed_at": "long ago"},
    ],
)
def test_an_account_that_may_not_use_the_app_has_no_agent(
    agent: TestClient,
    worker: TestClient,
    session: Session,
    people: dict[str, UserAccount],
    state: dict[str, Any],
) -> None:
    """Checked on every request, not only when something revokes the connection."""
    connection = connect(agent, worker)
    if "password_changed_at" in state:
        state = {"password_changed_at": local_time.now() - timedelta(days=2000)}
    session.execute(
        update(UserAccount).where(UserAccount.id == people["worker1"].id).values(**state)
    )
    session.commit()

    assert not works(agent, connection.access)
    assert refresh(agent, connection.asked, connection.refresh).status_code == 400


def test_a_person_sees_and_disconnects_only_their_own_agents(
    agent: TestClient, worker: TestClient, web: Starlette, session: Session
) -> None:
    connection = connect(agent, worker)
    [mine] = worker.get("/api/agents").json()
    assert (mine["name"], mine["address"], mine["last_used_at"]) == (
        "Helper",
        "agent.example",
        None,
    )
    other = client_of(web, demo.MANAGER)
    assert other.get("/api/agents").json() == []
    assert other.post(f"/api/agents/{mine['id']}/disconnect", json={}).status_code == 404

    assert worker.post(f"/api/agents/{mine['id']}/disconnect", json={}).status_code == 204

    assert not works(agent, connection.access)
    assert worker.get("/api/agents").json() == []
    actions = [
        entry.action for entry in session.scalars(select(AuditEntry).order_by(AuditEntry.id))
    ]
    assert actions[-2:] == ["agent_connected", "agent_disconnected"]


def test_connecting_the_same_client_again_replaces_the_connection(
    agent: TestClient, worker: TestClient
) -> None:
    first = connect(agent, worker)
    verifier = secrets.token_urlsafe(48)
    page = authorize(agent, first.asked.client_id, verifier).headers["location"]
    asked = Asked(first.asked.client_id, verifier, parse_qs(urlsplit(page).query)["request"][0])
    trade(agent, asked, answer(worker, asked)["code"])

    assert not works(agent, first.access)
    assert len(worker.get("/api/agents").json()) == 1


def test_a_client_can_give_up_its_connection(agent: TestClient, worker: TestClient) -> None:
    connection = connect(agent, worker)
    form = {
        "client_id": connection.asked.client_id,
        "token": connection.refresh,
        "client_secret": "",
    }

    assert agent.post("/revoke", data=form).status_code == 200

    assert not works(agent, connection.access)


def test_a_runaway_agent_is_slowed_down(
    agent: TestClient, worker: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_access, "CALLS_PER_MINUTE", 1)
    access = connect(agent, worker).access
    assert not my_shifts(agent, access).get("isError")

    assert "Too many requests" in json.dumps(my_shifts(agent, access))


def test_registering_is_limited_by_address(agent: TestClient) -> None:
    answers = [register(agent).status_code for _ in range(21)]

    assert answers == [201] * 20 + [429]


def test_waiting_requests_are_limited(agent: TestClient) -> None:
    client_id = register(agent).json()["client_id"]
    for _ in range(agent_access.MAX_PENDING_REQUESTS):
        assert "request=" in authorize(agent, client_id, "v" * 50).headers["location"]

    assert "error=invalid_request" in authorize(agent, client_id, "v" * 50).headers["location"]


@pytest.mark.parametrize("address", ["/register", "/token", "/mcp"])
def test_a_large_request_is_refused(agent: TestClient, address: str) -> None:
    assert agent.post(address, content=b"x" * 70_000).status_code == 413


@pytest.mark.parametrize(
    ("header", "value"), [("Host", "other.example"), ("Origin", "https://other.example")]
)
def test_another_sites_requests_are_refused(
    agent: TestClient, worker: TestClient, header: str, value: str
) -> None:
    access = connect(agent, worker).access

    response = mcp(agent, access, "tools/list", {}, **{header: value})

    assert response.status_code in (403, 421)


def test_a_login_cookie_is_not_a_way_in(worker: TestClient) -> None:
    assert mcp(worker, None, "tools/list", {}).status_code == 401


def test_clients_nobody_approved_are_removed(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    connect(agent, worker)
    register(agent)
    later = local_time.now() + timedelta(days=2)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr("app.local_time.now", lambda: later)
        assert agent_access.remove_unused_clients(session) == 1


def a_time(hour: int, day: str | None = None) -> str:
    moment = f"{day or next_week()}T{hour:02d}:00:00"
    return datetime.fromisoformat(moment).replace(tzinfo=local_time.LOCAL_ZONE).isoformat()


def agent_changes(session: Session) -> list[dict[str, Any]]:
    query = select(AuditEntry).where(AuditEntry.action == "agent_week_changed")
    session.expire_all()
    return [entry.after or {} for entry in session.scalars(query.order_by(AuditEntry.id))]


def refusal(result: dict[str, Any]) -> str:
    assert result.get("isError"), result
    text: str = result["content"][0]["text"]
    return text


def test_an_agent_adds_and_changes_a_constraint_and_it_is_logged(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    times = {"start_at": a_time(8), "end_at": a_time(12)}

    made = seen_by(agent, access, "add_constraint", reason="Secret wedding", **times)
    changed = seen_by(
        agent,
        access,
        "change_constraint",
        constraint_id=made["id"],
        version=made["version"],
        reason="Secret party",
        **times,
    )

    screen = worker.get(f"/api/me/weeks/{next_week()}").json()["constraints"]
    assert [c["reason"] for c in screen if c["id"] == changed["id"]] == ["Secret party"]
    logged = agent_changes(session)
    assert [(e["agent"], e["change"], e["entry_id"]) for e in logged] == [
        ("Helper", "constraint_added", made["id"]),
        ("Helper", "constraint_changed", changed["id"]),
    ]
    assert "Secret" not in json.dumps(logged)

    # The first version is now old.
    old = tool(
        agent,
        access,
        "change_constraint",
        constraint_id=made["id"],
        version=made["version"],
        reason="Again",
        **times,
    )
    assert "changed since" in refusal(old)


def test_an_agent_adds_and_changes_a_preferred_day(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    day = next_week()

    made = seen_by(agent, access, "add_preferred_day", day=day)
    again = tool(agent, access, "add_preferred_day", day=day)
    changed = seen_by(
        agent,
        access,
        "change_preferred_day",
        preference_id=made["id"],
        version=made["version"],
        day=day,
        note="morning",
    )

    assert "already a preferred day" in refusal(again)
    screen = worker.get(f"/api/me/weeks/{day}").json()["preferences"]
    assert [p["note"] for p in screen if p["id"] == changed["id"]] == ["morning"]
    # The refused one left nothing behind.
    assert [e["change"] for e in agent_changes(session)] == [
        "preference_added",
        "preference_changed",
    ]


def test_an_agent_sets_the_number_of_shifts_but_does_not_send_the_week(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    week = next_week()
    before = seen_by(agent, access, "my_week", week_start=week)
    arguments: dict[str, Any] = {"week_start": week, "count": 3}
    if before["submission_version"] is not None:
        arguments["version"] = before["submission_version"]

    result = tool(agent, access, "set_desired_shifts", **arguments)

    assert not result.get("isError"), result
    after = seen_by(agent, access, "my_week", week_start=week)
    assert after["desired_shifts"] == 3 and after["submitted"] == before["submitted"]
    assert agent_changes(session)[-1]["count"] == 3
    stale = tool(agent, access, "set_desired_shifts", **arguments)
    assert "changed since" in refusal(stale)
    too_many = tool(
        agent,
        access,
        "set_desired_shifts",
        week_start=week,
        count=8,
        version=after["submission_version"],
    )
    assert "not allowed" in refusal(too_many)


@pytest.mark.parametrize("who", ["worker2", demo.MANAGER])
def test_an_agent_cannot_change_somebody_elses_entry(
    agent: TestClient, worker: TestClient, web: Starlette, session: Session, who: str
) -> None:
    mine = connect(agent, worker).access
    made = seen_by(
        agent, mine, "add_constraint", start_at=a_time(8), end_at=a_time(12), reason="Mine"
    )
    theirs = connect(agent, client_of(web, who)).access
    arguments = {
        "version": made["version"],
        "start_at": a_time(8),
        "end_at": a_time(9),
        "reason": "Taken",
    }

    existing = tool(agent, theirs, "change_constraint", constraint_id=made["id"], **arguments)
    missing = tool(agent, theirs, "change_constraint", constraint_id=999999, **arguments)

    assert refusal(existing) == refusal(missing)
    assert [e["change"] for e in agent_changes(session)] == ["constraint_added"]


def test_a_workers_agent_cannot_change_a_closed_week(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    day = this_week()

    results = [
        tool(
            agent,
            access,
            "add_constraint",
            start_at=a_time(8, day),
            end_at=a_time(9, day),
            reason="Late",
        ),
        tool(agent, access, "add_preferred_day", day=day),
        tool(agent, access, "set_desired_shifts", week_start=day, count=1),
    ]

    for result in results:
        assert result.get("isError"), result
    assert agent_changes(session) == []


@pytest.mark.parametrize(
    "wrong",
    [
        {"start_at": "2027-01-04T08:00:00"},
        {"end_at": "1999-01-04T08:00:00+02:00"},
        {"end_at": "tomorrow"},
        {"reason": "   "},
        {"reason": "x" * 101},
        {"details": "x" * 501},
    ],
    ids=["no-time-zone", "year-out-of-range", "not-a-time", "blank", "long-reason", "long-details"],
)
def test_the_writing_tools_limit_their_input(
    agent: TestClient, worker: TestClient, session: Session, wrong: dict[str, str]
) -> None:
    access = connect(agent, worker).access
    arguments = {"start_at": a_time(8), "end_at": a_time(12), "reason": "Fine"} | wrong

    assert tool(agent, access, "add_constraint", **arguments)["isError"]
    assert agent_changes(session) == []


def tick_everyone_below_contract(session: Session) -> None:
    """Publishing is blocked until the manager accepts each person below their contract."""
    boss = session.scalars(
        select(Employee).where(Employee.permission_role == PermissionRole.MANAGER)
    ).first()
    assert boss is not None
    week = local_time.week_start_of(local_time.today()) + timedelta(days=7)
    for found in shortfalls.week_shortfalls(session, boss, week):
        shortfalls.approve(
            session,
            boss,
            week,
            found.employee.id,
            contract=found.contract,
            assignment_ids=found.assignment_ids,
        )
    session.commit()


def test_an_agent_asks_to_publish_and_nothing_happens_until_the_person_approves(
    agent: TestClient, web: Starlette, session: Session
) -> None:
    tick_everyone_below_contract(session)
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    week = next_week()

    asked = seen_by(agent, access, "request_publish_week", week_start=week)

    assert asked["status"] == "pending"
    assert seen_by(agent, access, "week_plan", week_start=week)["published"] is False
    [shown] = boss.get("/api/agent-actions").json()
    assert shown["id"] == asked["action_id"]
    url = f"/api/agent-actions/{shown['id']}/approve"
    approved = boss.post(url, json={"fingerprint": shown["fingerprint"]})
    assert approved.status_code == 204, approved.text
    assert seen_by(agent, access, "week_plan", week_start=week)["published"] is True
    found = seen_by(agent, access, "action_status", action_id=asked["action_id"])
    assert found["status"] == "approved"


def test_an_agent_learns_that_its_request_was_rejected(agent: TestClient, web: Starlette) -> None:
    boss = client_of(web, demo.MANAGER)
    access = connect(agent, boss).access
    asked = seen_by(agent, access, "request_publish_week", week_start=next_week())

    url = f"/api/agent-actions/{asked['action_id']}/reject"
    assert boss.post(url, json={}).status_code == 204

    found = seen_by(agent, access, "action_status", action_id=asked["action_id"])
    assert found["status"] == "rejected"


def test_a_workers_agent_cannot_ask_to_publish(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access

    result = tool(agent, access, "request_publish_week", week_start=next_week())

    assert "Only a general manager" in refusal(result)
    assert session.scalars(select(AgentAction)).all() == []


def test_an_agent_does_not_learn_about_another_connections_request(
    agent: TestClient, worker: TestClient, web: Starlette
) -> None:
    boss = connect(agent, client_of(web, demo.MANAGER)).access
    asked = seen_by(agent, boss, "request_publish_week", week_start=next_week())
    other = connect(agent, worker).access

    existing = tool(agent, other, "action_status", action_id=asked["action_id"])
    missing = tool(agent, other, "action_status", action_id=999999)

    assert refusal(existing) == refusal(missing)


def test_an_unanswered_request_shows_as_expired(
    agent: TestClient, web: Starlette, session: Session
) -> None:
    access = connect(agent, client_of(web, demo.MANAGER)).access
    asked = seen_by(agent, access, "request_publish_week", week_start=next_week())
    earlier = local_time.now() - timedelta(days=2)
    session.execute(
        update(AgentAction).values(created_at=earlier, expires_at=earlier + timedelta(hours=24))
    )
    session.commit()

    found = seen_by(agent, access, "action_status", action_id=asked["action_id"])

    assert found["status"] == "expired"
