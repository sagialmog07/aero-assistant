"""Shifts through a manager's agent: adding and changing run at once, cancelling and
deleting wait for approval, and a worker's agent is refused.
"""

# The fixtures are those of the other agent tests, imported by name.
# ruff: noqa: F401, F811

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, ShiftDemand
from app.services.agent_action_kinds import KINDS
from tests.test_agent_planning import access, boss
from tests.test_agent_planning_approvals import approve
from tests.test_agents import (
    a_time,
    agent,
    clock,
    connect,
    mcp,
    next_week,
    people,
    refusal,
    seen_by,
    tool,
    web,
    worker,
)


def vehicle(agent: TestClient, access: str) -> int:
    content = seen_by(agent, access, "list_vehicles")
    found: int = next(v["id"] for v in content["result"] if not v["retired"])
    return found


def new_shift(agent: TestClient, access: str, hour: int = 2) -> dict[str, Any]:
    tools = seen_by(agent, access, "list_tools")["result"]
    return {
        "tool_id": tools[0]["id"],
        "operators": 1,
        "technicians": 1,
        "location": "base",
        "report_at": a_time(hour),
        "takeoff_at": a_time(hour + 1),
        "landing_at": a_time(hour + 2),
        "end_at": a_time(hour + 3),
        "vehicles": [{"vehicle_id": vehicle(agent, access)}],
    }


def test_a_managers_agent_adds_and_changes_a_shift(
    agent: TestClient, access: str, session: Session
) -> None:
    fields = new_shift(agent, access)
    made = seen_by(agent, access, "create_shift", shift=fields)
    details = seen_by(agent, access, "shift_details", shift_id=made["id"])
    changed = fields | {"location": "north", "version": details["version"]}

    result = tool(agent, access, "change_shift", shift_id=made["id"], shift=changed)

    assert not result.get("isError"), result
    assert seen_by(agent, access, "shift_details", shift_id=made["id"])["location"] == "north"
    again = tool(agent, access, "change_shift", shift_id=made["id"], shift=changed)
    assert "changed since" in refusal(again)
    logged = select(AuditEntry).where(AuditEntry.action == "agent_change").order_by(AuditEntry.id)
    assert [e.after["change"] for e in session.scalars(logged) if e.after] == [
        "shift_created",
        "shift_changed",
    ]


def test_deleting_a_shift_waits_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    shift = seen_by(agent, access, "create_shift", shift=new_shift(agent, access))["id"]

    delete = seen_by(agent, access, "request_delete_shift", shift_id=shift)
    session.expire_all()
    assert session.get(ShiftDemand, shift) is not None
    approve(boss, delete["action_id"])

    session.expire_all()
    assert session.get(ShiftDemand, shift) is None


def test_no_agent_can_cancel_a_shift(agent: TestClient, access: str, boss: TestClient) -> None:
    """A hard rule (D34): cancelling is a manager's, in the app, with a reason of their own."""
    listed = mcp(agent, access, "tools/list", {}).json()["result"]["tools"]
    assert not [t["name"] for t in listed if "cancel_shift" in t["name"]]
    assert "cancel_shift" not in KINDS

    # Asking for it by name anyway gets nothing, and nothing waits for approval.
    shift = seen_by(agent, access, "create_shift", shift=new_shift(agent, access))["id"]
    answer = mcp(
        agent,
        access,
        "tools/call",
        {
            "name": "request_cancel_shift",
            "arguments": {"shift_id": shift, "kind": "cancelled", "note": "x"},
        },
    ).json()
    assert "error" in answer or answer["result"].get("isError")
    assert boss.get("/api/agent-actions").json() == []


def test_a_mission_is_linked_at_once_and_split_only_after_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    tools = [t["id"] for t in seen_by(agent, access, "list_tools")["result"]]
    fields = new_shift(agent, access)
    first = seen_by(agent, access, "create_shift", shift=fields)["id"]
    other = fields | {"tool_id": tools[1]}
    second = seen_by(agent, access, "create_shift", shift=other)["id"]
    mission = seen_by(agent, access, "link_shifts", first_shift_id=first, second_shift_id=second)[
        "id"
    ]

    asked = seen_by(agent, access, "request_unlink_shifts", mission_id=mission)
    approve(boss, asked["action_id"])

    session.expire_all()
    assert session.get_one(ShiftDemand, first).joint_mission_id is None


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("shift_details", {"shift_id": 1}),
        ("list_shift_types", {}),
        ("list_sites", {}),
        ("list_tools", {}),
        ("list_vehicles", {}),
        ("link_shifts", {"first_shift_id": 1, "second_shift_id": 2}),
        ("set_shift_vehicles", {"shift_id": 1, "version": 1, "vehicles": [{"vehicle_id": 1}]}),
        ("request_hide_shift", {"shift_id": 1}),
        ("request_delete_shift", {"shift_id": 1}),
        ("request_unlink_shifts", {"mission_id": 1}),
    ],
)
def test_a_workers_agent_is_refused_the_shift_tools(
    agent: TestClient, worker: TestClient, name: str, arguments: dict[str, Any]
) -> None:
    access = connect(agent, worker).access

    assert "Only a general manager" in refusal(tool(agent, access, name, **arguments))
