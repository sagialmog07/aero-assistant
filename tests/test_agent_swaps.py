"""Swaps through agents: asking and volunteering run at once, approving waits for the
manager in the app.
"""

# The fixtures are those of the swap and agent tests, imported by name.
# ruff: noqa: F401, F811

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment
from tests.test_agent_planning_approvals import approve
from tests.test_agents import agent, client_of, connect, people, refusal, seen_by, tool, web
from tests.test_scramble import operator
from tests.test_swaps import Crew, clock, crew, office, pytestmark


def test_a_swap_from_request_to_approval(
    agent: TestClient, web: FastAPI, office: TestClient, crew: Crew, session: Session
) -> None:
    other = operator(session, "other")
    session.commit()
    boss = client_of(web, "boss")
    asking = connect(agent, client_of(web, "asker")).access
    helping = connect(agent, client_of(web, "other")).access
    managing = connect(agent, boss).access

    swap = seen_by(agent, asking, "ask_for_swap", swap={"shift_id": crew.shift_id})["id"]
    offered = tool(agent, helping, "volunteer_for_swap", request_id=swap)
    assert not offered.get("isError"), offered
    [listed] = seen_by(agent, managing, "open_swaps")["result"]
    assert listed["volunteers"] == [other.employee_id]
    [own] = seen_by(agent, asking, "open_swaps")["result"]
    assert own["mine"] and own["volunteers"] == []

    wrong = tool(agent, helping, "request_withdraw_swap", swap_id=swap)
    assert "no such thing" in refusal(wrong)

    requested = seen_by(
        agent, managing, "request_approve_swap", swap_id=swap, replacement_id=other.employee_id
    )
    on_shift = select(Assignment.employee_id).where(Assignment.shift_demand_id == crew.shift_id)
    session.expire_all()
    assert session.scalars(on_shift).all() == [crew.asker.employee_id]
    approve(boss, requested["action_id"])

    session.expire_all()
    assert session.scalars(on_shift).all() == [other.employee_id]
