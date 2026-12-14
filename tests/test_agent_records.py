"""Settings and requests between people through an agent: changes run at once, deleting and
cancelling wait for approval, and a worker's agent gets only what a worker may do.
"""

# The fixtures are those of the other agent tests, imported by name.
# ruff: noqa: F401, F811

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Absence, AuditEntry, CalendarEvent, Site, Tool, Vehicle
from tests.test_agent_planning import access, boss
from tests.test_agent_planning_approvals import approve
from tests.test_agents import (
    a_time,
    agent,
    clock,
    connect,
    people,
    refusal,
    seen_by,
    tool,
    web,
    worker,
)

TIMES = {"to_takeoff_minutes": 30, "flight_minutes": 60, "to_end_minutes": 30}
VAN = {"name": "van 9", "plate_number": "99-999-99", "license_required": "regular", "km": 10}


@pytest.fixture
def mine(agent: TestClient, worker: TestClient) -> str:
    """A worker's agent."""
    return connect(agent, worker).access


def made(agent: TestClient, access: str, name: str, **arguments: Any) -> int:
    found: int = seen_by(agent, access, name, **arguments)["id"]
    return found


def listed(agent: TestClient, access: str, name: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = seen_by(agent, access, name)["result"]
    return found


def test_a_managers_agent_keeps_the_settings(
    agent: TestClient, access: str, session: Session
) -> None:
    site = made(
        agent,
        access,
        "create_site",
        site={
            "name": "south field",
            "to_takeoff_minutes": 30,
            "flight_minutes": 60,
            "to_end_minutes": 30,
        },
    )
    kind = made(agent, access, "create_tool", tool={"name": "9Z", "color": "#112233"})
    van = made(
        agent,
        access,
        "add_vehicle",
        vehicle={
            "name": "van 9",
            "plate_number": "99-999-99",
            "license_required": "regular",
            "km": 10,
        },
    )
    made(
        agent,
        access,
        "create_shift_type",
        shift_type={
            "name": "dawn",
            "tool_id": kind,
            "operators_required": 1,
            "technicians_required": 1,
        },
    )
    event = made(
        agent,
        access,
        "add_event",
        event={"title": "open day", "start_at": a_time(1), "end_at": a_time(2)},
    )

    assert session.get_one(Site, site).name == "south field"
    assert session.get_one(Vehicle, van).name == "van 9"
    assert session.get_one(CalendarEvent, event).title == "open day"
    stale = tool(
        agent,
        access,
        "change_tool",
        tool_id=kind,
        tool={"name": "9Y", "color": "#112233", "version": 99},
    )
    assert stale["isError"]
    logged = select(AuditEntry).where(AuditEntry.action == "agent_change")
    assert len(session.scalars(logged).all()) == 5


def test_retiring_and_deleting_wait_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    kind = made(agent, access, "create_tool", tool={"name": "9Z", "color": "#112233"})
    event = made(
        agent,
        access,
        "add_event",
        event={"title": "open day", "start_at": a_time(1), "end_at": a_time(2)},
    )

    retire = seen_by(agent, access, "request_retire_tool", tool_id=kind)
    delete = seen_by(agent, access, "request_delete_event", event_id=event)
    session.expire_all()
    assert session.get_one(Tool, kind).retired_at is None
    assert session.get(CalendarEvent, event) is not None
    approve(boss, retire["action_id"])
    approve(boss, delete["action_id"])

    session.expire_all()
    assert session.get_one(Tool, kind).retired_at is not None
    assert session.get(CalendarEvent, event) is None


def test_a_workers_absence_waits_and_only_approval_cancels_it(
    agent: TestClient, mine: str, access: str, worker: TestClient, session: Session
) -> None:
    absence = made(
        agent,
        mine,
        "request_absence",
        absence={"start_at": a_time(10), "end_at": a_time(20), "reason": "vacation"},
    )
    [waiting] = listed(agent, access, "pending_absences")
    assert waiting["id"] == absence

    decided = tool(
        agent,
        access,
        "decide_absence",
        absence_id=absence,
        version=waiting["version"],
        approve=True,
    )
    assert not decided.get("isError"), decided
    asked = seen_by(agent, mine, "request_cancel_absence", absence_id=absence)
    session.expire_all()
    assert session.get(Absence, absence) is not None
    approve(worker, asked["action_id"])

    session.expire_all()
    assert session.get(Absence, absence) is None


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        (
            "create_site",
            {
                "site": {
                    "name": "x",
                    "to_takeoff_minutes": 1,
                    "flight_minutes": 1,
                    "to_end_minutes": 1,
                }
            },
        ),
        ("create_tool", {"tool": {"name": "x", "color": "#112233"}}),
        ("pending_absences", {}),
        ("pending_readings", {}),
        ("decide_absence", {"absence_id": 1, "version": 1, "approve": True}),
        ("decide_reading", {"reading_id": 1, "version": 1, "approve": True}),
        ("request_retire_tool", {"tool_id": 1}),
        ("request_retire_vehicle", {"vehicle_id": 1}),
        ("request_delete_shift_type", {"type_id": 1}),
        ("request_approve_swap", {"swap_id": 1, "replacement_id": 1}),
    ],
)
def test_a_workers_agent_is_refused_the_managers_tools(
    agent: TestClient, mine: str, name: str, arguments: dict[str, Any]
) -> None:
    assert tool(agent, mine, name, **arguments)["isError"]


def test_a_worker_cannot_enter_or_cancel_another_persons_absence(
    agent: TestClient, mine: str, access: str, session: Session
) -> None:
    fields = {"start_at": a_time(10), "end_at": a_time(20), "reason": "vacation"}
    theirs = made(agent, access, "request_absence", absence=fields)
    other = session.get_one(Absence, theirs).employee_id

    named = tool(agent, mine, "request_absence", absence=fields | {"employee_id": other})
    cancel = tool(agent, mine, "request_cancel_absence", absence_id=theirs)

    assert named["isError"]
    assert cancel["isError"]


def test_a_workers_reading_waits_for_a_managers_decision(
    agent: TestClient, mine: str, access: str
) -> None:
    van = next(v["id"] for v in listed(agent, access, "list_vehicles") if not v["retired"])
    reading = made(
        agent, mine, "report_kilometers", vehicle_id=van, km=900_000, confirm_lower=False
    )
    [waiting] = listed(agent, access, "pending_readings")
    assert waiting["id"] == reading

    result = tool(
        agent,
        access,
        "decide_reading",
        reading_id=reading,
        version=waiting["version"],
        approve=True,
    )

    assert not result.get("isError"), result
    assert listed(agent, access, "pending_readings") == []
