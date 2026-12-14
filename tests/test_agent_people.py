"""Users through a manager's agent: every change waits for approval in the app, and a
worker's agent is refused.
"""

# The fixtures are those of the other agent tests, imported by name.
# ruff: noqa: F401, F811

import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Barrier
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import demo
from app.models import Employee, PermissionRole, UserAccount
from app.services.people import accounts
from tests.test_agent_planning import access, boss
from tests.test_agent_planning_approvals import approve
from tests.test_agents import (
    agent,
    client_of,
    clock,
    connect,
    people,
    refusal,
    seen_by,
    tool,
    web,
    worker,
)


def user_of(agent: TestClient, access: str, session: Session, username: str) -> int:
    account = session.scalars(select(UserAccount).where(UserAccount.username == username)).one()
    listed = seen_by(agent, access, "list_users")["result"]
    assert account.id in [user["account_id"] for user in listed]
    return account.id


def account(session: Session, account_id: int) -> UserAccount:
    session.expire_all()
    return session.get_one(UserAccount, account_id)


def test_blocking_and_deactivating_wait_for_approval(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    who = user_of(agent, access, session, "worker1")

    block = seen_by(agent, access, "request_block_user", account_id=who)
    assert account(session, who).blocked_at is None
    approve(boss, block["action_id"])
    assert account(session, who).blocked_at is not None

    unblock = seen_by(agent, access, "request_unblock_user", account_id=who)
    approve(boss, unblock["action_id"])
    assert account(session, who).blocked_at is None

    deactivate = seen_by(agent, access, "request_deactivate_user", account_id=who)
    approve(boss, deactivate["action_id"])
    employee_id = account(session, who).employee_id
    assert session.get_one(Employee, employee_id).deactivated_at is not None

    reactivate = seen_by(agent, access, "request_reactivate_user", account_id=who)
    approve(boss, reactivate["action_id"])
    session.expire_all()
    assert session.get_one(Employee, employee_id).deactivated_at is None


def test_a_permission_change_waits_and_is_shown_before_and_after(
    agent: TestClient, access: str, boss: TestClient, session: Session
) -> None:
    who = user_of(agent, access, session, "worker1")

    asked = seen_by(
        agent,
        access,
        "request_edit_user",
        account_id=who,
        changes={"permission_role": "manager", "shifts_per_week": 1},
    )
    employee_id = account(session, who).employee_id
    assert session.get_one(Employee, employee_id).permission_role == PermissionRole.EMPLOYEE
    [shown] = [a for a in boss.get("/api/agent-actions").json() if a["id"] == asked["action_id"]]
    assert "תפקיד מערכת: מ-עובד ל-מנהל כללי." in shown["lines"]
    approve(boss, asked["action_id"])

    session.expire_all()
    assert session.get_one(Employee, employee_id).permission_role == PermissionRole.MANAGER


def test_approving_a_signup_waits_for_the_manager(
    agent: TestClient, web: FastAPI, access: str, boss: TestClient, session: Session
) -> None:
    newcomer = {
        "first_name": "new",
        "last_name": "person",
        "work_email": "new@example.com",
        "username": "newcomer",
        "password": "A-long-password-1234",
        "accept_terms": True,
    }
    response = client_of(web).post("/api/auth/signup", json=newcomer)
    assert response.status_code == 201, response.text
    [waiting] = seen_by(agent, access, "list_signups")["result"]

    asked = seen_by(
        agent,
        access,
        "request_approve_signup",
        account_id=waiting["account_id"],
        details={
            "permission_role": "employee",
            "driver_license": "regular",
            "shifts_per_week": 3,
            "is_technician": True,
        },
    )
    assert account(session, waiting["account_id"]).employee_id is None
    approve(boss, asked["action_id"])

    assert account(session, waiting["account_id"]).employee_id is not None


def test_a_manager_cannot_be_asked_to_block_themselves(
    agent: TestClient, access: str, session: Session
) -> None:
    listed = seen_by(agent, access, "list_users")["result"]
    managers = [u for u in listed if u["permission_role"] == "manager"]

    result = tool(agent, access, "request_block_user", account_id=managers[0]["account_id"])

    assert "cannot be done" in refusal(result)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("list_signups", {}),
        ("list_users", {}),
        ("user_details", {"account_id": 1}),
        ("request_reject_signup", {"account_id": 1}),
        ("request_block_user", {"account_id": 1}),
        ("request_deactivate_user", {"account_id": 1}),
        ("request_edit_user", {"account_id": 1, "changes": {"permission_role": "manager"}}),
    ],
)
def test_a_workers_agent_is_refused_everything_about_people(
    agent: TestClient, worker: TestClient, name: str, arguments: dict[str, Any]
) -> None:
    access = connect(agent, worker).access

    assert tool(agent, access, name, **arguments)["isError"]


def test_two_managers_approving_blocks_of_each_other_at_once(
    agent: TestClient,
    web: FastAPI,
    access: str,
    boss: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One wins and the other is refused: no deadlock, and a manager is left."""
    first = user_of(agent, access, session, demo.MANAGER)
    second = user_of(agent, access, session, "worker1")
    promote = seen_by(
        agent,
        access,
        "request_edit_user",
        account_id=second,
        changes={"permission_role": "manager"},
    )
    approve(boss, promote["action_id"])
    other = client_of(web, "worker1")
    pairs = [(boss, access, second), (other, connect(agent, other).access, first)]
    sends = []
    for screen, token, target in pairs:
        asked = seen_by(agent, token, "request_block_user", account_id=target)
        [shown] = [
            a for a in screen.get("/api/agent-actions").json() if a["id"] == asked["action_id"]
        ]
        url = f"/api/agent-actions/{asked['action_id']}/approve"
        sends.append(partial(screen.post, url, json={"fingerprint": shown["fingerprint"]}))

    real = accounts._lock_accounts

    def slow(*args: Any) -> Any:
        locked = real(*args)
        time.sleep(0.3)
        return locked

    monkeypatch.setattr(accounts, "_lock_accounts", slow)
    barrier = Barrier(2)

    def run(send: Any) -> int:
        barrier.wait()
        status: int = send().status_code
        return status

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = sorted(pool.map(run, sends))

    session.expire_all()
    blocked = [a for a in (first, second) if account(session, a).blocked_at is not None]
    assert answers[0] == 204 and answers[1] >= 400 and answers[1] < 500, answers
    assert len(blocked) == 1
