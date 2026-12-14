"""A general manager's planning through an agent: it does what the screens do, writes that
an agent did it, and a worker's agent is refused.
"""

# The fixtures are those of test_agents.py, imported by name.
# ruff: noqa: F401, F811

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.applications import Starlette

from app import demo, local_time
from app.models import Assignment, RosterDraft, SchedulePriority, ScheduleRun, WeekDeadline
from tests.test_agents import (
    a_time,
    agent,
    agent_changes,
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


@pytest.fixture
def boss(web: Starlette) -> TestClient:
    return client_of(web, demo.MANAGER)


@pytest.fixture
def access(agent: TestClient, boss: TestClient) -> str:
    return connect(agent, boss).access


def empty_slot(agent: TestClient, access: str) -> int:
    plan = seen_by(agent, access, "week_plan", week_start=next_week())
    slot: int = next(
        p["slot_id"] for s in plan["shifts"] for p in s["positions"] if p["employee_id"] is None
    )
    return slot


def test_a_managers_agent_runs_the_scheduler(
    agent: TestClient,
    access: str,
    session: Session,
) -> None:
    result = seen_by(agent, access, "run_scheduler", week_start=next_week())

    run = session.scalars(select(ScheduleRun).order_by(ScheduleRun.id.desc())).first()
    assert run is not None and result["filled"] == run.filled_count > 0
    assert [(e["change"], e["run_id"]) for e in agent_changes(session)] == [
        ("scheduler_run", run.id)
    ]


def test_a_managers_agent_assigns_a_person_only_where_nothing_needs_confirming(
    agent: TestClient,
    access: str,
    boss: TestClient,
    session: Session,
) -> None:
    slot = empty_slot(agent, access)
    everyone = seen_by(agent, access, "week_status", week_start=next_week())["people"]
    before = len(session.scalars(select(Assignment)).all())

    results = []
    for person in everyone:
        result = tool(
            agent, access, "assign_person", slot_id=slot, employee_id=person["employee_id"]
        )
        results.append(result)
        if not result.get("isError"):
            break

    assert not results[-1].get("isError"), results
    session.expire_all()
    assert len(session.scalars(select(Assignment)).all()) == before + 1
    assert [e["change"] for e in agent_changes(session)] == ["person_assigned"]
    again = tool(
        agent, access, "assign_person", slot_id=slot, employee_id=everyone[0]["employee_id"]
    )
    assert again["isError"]


def test_a_managers_agent_sets_the_deadline_with_the_version_it_read(
    agent: TestClient,
    access: str,
    session: Session,
) -> None:
    week = next_week()
    version = seen_by(agent, access, "week_status", week_start=week)["deadline_version"]
    arguments: dict[str, Any] = {"week_start": week, "edit_deadline": a_time(9)}
    if version is not None:
        arguments["version"] = version

    result = tool(agent, access, "set_deadline", **arguments)

    assert not result.get("isError"), result
    deadline = session.scalars(
        select(WeekDeadline).where(WeekDeadline.week_start == date.fromisoformat(week))
    ).one()
    assert deadline.edit_deadline.astimezone(local_time.LOCAL_ZONE).isoformat() == a_time(9)
    assert "changed since" in refusal(tool(agent, access, "set_deadline", **arguments))


def test_a_managers_agent_adds_a_priority_and_saves_a_draft(
    agent: TestClient,
    access: str,
    session: Session,
) -> None:
    week = next_week()
    person = seen_by(agent, access, "week_status", week_start=week)["people"][0]["employee_id"]
    wish = {"week_start": week, "kind": "person_not_on_day", "employee_id": person, "day": week}

    seen_by(agent, access, "add_priority", **wish)
    seen_by(agent, access, "save_draft", week_start=week, draft_name="From the agent")

    assert "already there" in refusal(tool(agent, access, "add_priority", **wish))
    assert "needs exactly" in refusal(
        tool(agent, access, "add_priority", week_start=week, kind="person_not_on_day")
    )
    taken = tool(agent, access, "save_draft", week_start=week, draft_name="From the agent")
    assert "already has a draft" in refusal(taken)
    assert len(session.scalars(select(SchedulePriority)).all()) == 1
    assert len(session.scalars(select(RosterDraft)).all()) == 1
    assert [e["change"] for e in agent_changes(session)] == ["priority_added", "draft_saved"]


def test_a_managers_agent_enters_a_workers_week(
    agent: TestClient,
    access: str,
    boss: TestClient,
    session: Session,
) -> None:
    week = next_week()
    person = seen_by(agent, access, "week_status", week_start=week)["people"][0]["employee_id"]
    day = (local_time.week_start_of(local_time.today()) + timedelta(days=9)).isoformat()

    made = seen_by(
        agent,
        access,
        "add_constraint",
        start_at=a_time(1, day),
        end_at=a_time(2, day),
        reason="Told by phone",
        employee_id=person,
    )

    screen = boss.get(f"/api/employees/{person}/weeks/{week}").json()["constraints"]
    assert made["id"] in [c["id"] for c in screen]
    assert agent_changes(session)[-1]["employee_id"] == person


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("run_scheduler", {"week_start": None}),
        ("set_deadline", {"week_start": None, "edit_deadline": "2027-01-01T09:00:00+02:00"}),
        ("add_priority", {"week_start": None, "kind": "not_days_in_a_row", "employee_id": 1}),
        ("save_draft", {"week_start": None, "draft_name": "Mine"}),
        ("assign_person", {"slot_id": 1, "employee_id": 1}),
        ("add_preferred_day", {"day": "2027-01-05", "employee_id": 1}),
        ("add_preferred_day", {"day": "2027-01-05", "employee_id": 999999}),
    ],
)
def test_a_workers_agent_is_refused(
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
    assert agent_changes(session) == []
