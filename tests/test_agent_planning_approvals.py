"""Planning actions an agent asks for: nothing changes until the person approves in the app,
and a worker's agent can ask only about their own entries.
"""

# The fixtures are those of the other agent tests, imported by name.
# ruff: noqa: F401, F811

from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.applications import Starlette

from app import demo
from app.models import (
    AgentAction,
    Assignment,
    ContractShortfallApproval,
    DayPreference,
    Employee,
    EmployeeConstraint,
    PermissionRole,
    RosterDraft,
    SchedulePriority,
    ShiftDemand,
    Tool,
)
from app.services.rostering import missions, shifts
from tests.test_agent_planning import access, boss
from tests.test_agents import (
    a_time,
    agent,
    client_of,
    clock,
    connect,
    next_week,
    people,
    refusal,
    seen_by,
    tool,
    web,
    worker,
)


def count(session: Session, model: Any) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


def approve(screen: TestClient, action_id: int) -> None:
    [shown] = [a for a in screen.get("/api/agent-actions").json() if a["id"] == action_id]
    assert shown["title"] and shown["lines"], shown
    url = f"/api/agent-actions/{action_id}/approve"
    answer = screen.post(url, json={"fingerprint": shown["fingerprint"]})
    assert answer.status_code == 204, answer.text


def ask_and_approve(
    agent: TestClient,
    access: str,
    screen: TestClient,
    session: Session,
    name: str,
    model: Any,
    change: int,
    **arguments: Any,
) -> None:
    before = count(session, model)
    asked = seen_by(agent, access, name, **arguments)
    assert count(session, model) == before  # asking changes nothing
    approve(screen, asked["action_id"])
    assert count(session, model) == before + change


def filled_position(agent: TestClient, access: str) -> dict[str, int]:
    seen_by(agent, access, "run_scheduler", week_start=next_week())
    plan = seen_by(agent, access, "week_plan", week_start=next_week())
    return next(
        {"shift_id": s["shift_id"], "slot_id": p["slot_id"], "employee_id": p["employee_id"]}
        for s in plan["shifts"]
        for p in s["positions"]
        if p["employee_id"] is not None
    )


def test_removing_a_person_waits_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    place = filled_position(agent, access)

    ask_and_approve(agent, access, boss, session, "request_remove_person", Assignment, -1, **place)


def test_drafts_are_applied_and_deleted_only_after_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    week = next_week()
    place = filled_position(agent, access)
    seen_by(agent, access, "save_draft", week_start=week, draft_name="Full")
    ask_and_approve(agent, access, boss, session, "request_remove_person", Assignment, -1, **place)
    [draft] = seen_by(agent, access, "saved_drafts", week_start=week)["drafts"]
    which = {"week_start": week, "draft_id": draft["id"]}

    ask_and_approve(agent, access, boss, session, "request_apply_draft", Assignment, 1, **which)
    ask_and_approve(agent, access, boss, session, "request_delete_draft", RosterDraft, -1, **which)


def test_priorities_and_shortfall_approvals_wait_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    week = next_week()
    short = seen_by(agent, access, "week_shortfalls", week_start=week)["people"][0]
    person = short["employee_id"]
    added = seen_by(
        agent,
        access,
        "add_priority",
        week_start=week,
        kind="not_days_in_a_row",
        employee_id=person,
    )

    ask_and_approve(
        agent,
        access,
        boss,
        session,
        "request_remove_priority",
        SchedulePriority,
        -1,
        week_start=week,
        priority_id=added["id"],
    )
    tick = {"week_start": week, "employee_id": person}
    ask_and_approve(
        agent,
        access,
        boss,
        session,
        "request_approve_shortfall",
        ContractShortfallApproval,
        1,
        **tick,
    )
    ask_and_approve(
        agent,
        access,
        boss,
        session,
        "request_remove_shortfall_approval",
        ContractShortfallApproval,
        -1,
        **tick,
    )


def test_a_worker_deletes_their_own_entries_only_after_approval(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    constraint = seen_by(
        agent, access, "add_constraint", start_at=a_time(8), end_at=a_time(9), reason="Gone"
    )
    day = seen_by(agent, access, "add_preferred_day", day=next_week())

    ask_and_approve(
        agent,
        access,
        worker,
        session,
        "request_delete_constraint",
        EmployeeConstraint,
        -1,
        constraint_id=constraint["id"],
    )
    ask_and_approve(
        agent,
        access,
        worker,
        session,
        "request_delete_preferred_day",
        DayPreference,
        -1,
        preference_id=day["id"],
    )


def test_what_changed_after_asking_cannot_be_approved(
    agent: TestClient, worker: TestClient, session: Session
) -> None:
    access = connect(agent, worker).access
    made = seen_by(
        agent, access, "add_constraint", start_at=a_time(8), end_at=a_time(9), reason="Early"
    )
    asked = seen_by(agent, access, "request_delete_constraint", constraint_id=made["id"])
    [shown] = worker.get("/api/agent-actions").json()
    seen_by(
        agent,
        access,
        "change_constraint",
        constraint_id=made["id"],
        version=made["version"],
        start_at=a_time(10),
        end_at=a_time(11),
        reason="Later",
    )
    before = count(session, EmployeeConstraint)

    url = f"/api/agent-actions/{asked['action_id']}/approve"
    answer = worker.post(url, json={"fingerprint": shown["fingerprint"]})

    assert (answer.status_code, answer.json()["code"]) == (409, "agent_action_changed")
    assert count(session, EmployeeConstraint) == before


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("request_remove_person", {"shift_id": 1, "slot_id": 1, "employee_id": 1}),
        ("request_share_lead", {"shift_id": 1, "slot_id": 1, "employee_id": 1}),
        ("request_remove_priority", {"week_start": None, "priority_id": 1}),
        ("request_apply_draft", {"week_start": None, "draft_id": 1}),
        ("request_delete_draft", {"week_start": None, "draft_id": 1}),
        ("request_approve_shortfall", {"week_start": None, "employee_id": 1}),
        ("request_remove_shortfall_approval", {"week_start": None, "employee_id": 1}),
    ],
)
def test_a_workers_agent_cannot_ask_for_a_managers_action(
    agent: TestClient,
    worker: TestClient,
    session: Session,
    name: str,
    arguments: dict[str, Any],
) -> None:
    access = connect(agent, worker).access
    if "week_start" in arguments:
        arguments = arguments | {"week_start": next_week()}

    result = tool(agent, access, name, **arguments)

    assert "Only a general manager" in refusal(result)
    assert count(session, AgentAction) == 0


def test_somebody_elses_entry_looks_missing(
    agent: TestClient, worker: TestClient, web: Starlette, session: Session
) -> None:
    mine = connect(agent, worker).access
    made = seen_by(
        agent, mine, "add_constraint", start_at=a_time(8), end_at=a_time(9), reason="Mine"
    )
    theirs = connect(agent, client_of(web, "worker2")).access

    existing = tool(agent, theirs, "request_delete_constraint", constraint_id=made["id"])
    missing = tool(agent, theirs, "request_delete_constraint", constraint_id=999999)

    assert refusal(existing) == refusal(missing)
    assert count(session, AgentAction) == 0


def test_a_shared_lead_waits_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    manager = session.scalars(
        select(Employee).where(Employee.permission_role == PermissionRole.MANAGER)
    ).one()
    report = datetime.fromisoformat(a_time(3))
    tools = session.scalars(select(Tool).order_by(Tool.id).limit(2)).all()
    first, second = (
        shifts.create_shift(
            session,
            manager,
            location="base",
            tool=tool_of_shift,
            operators=1,
            technicians=1,
            report_at=report,
            takeoff_at=report + timedelta(hours=1),
            landing_at=report + timedelta(hours=2),
            end_at=report + timedelta(hours=3),
        )
        for tool_of_shift in tools
    )
    missions.link_shifts(session, manager, first, second)
    session.commit()

    def lead_of(shift: ShiftDemand) -> int:
        return next(s.id for s in shift.slots if s.job_role.value == "operator")

    people = seen_by(agent, access, "week_status", week_start=next_week())["people"]
    for person in people:
        result = tool(
            agent,
            access,
            "assign_person",
            slot_id=lead_of(first),
            employee_id=person["employee_id"],
        )
        if result.get("isError"):
            continue
        found = tool(
            agent,
            access,
            "request_share_lead",
            shift_id=second.id,
            slot_id=lead_of(second),
            employee_id=person["employee_id"],
        )
        assert not found.get("isError"), found
        break
    else:
        pytest.fail("nobody in the demonstration could lead")
    before = count(session, Assignment)

    approve(boss, found["structuredContent"]["action_id"])

    assert count(session, Assignment) == before + 1
