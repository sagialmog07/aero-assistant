"""Actions an agent asked for that wait for approval in the app (D22): nothing runs without
the person's yes, and the yes covers only what they were shown.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.db import get_engine
from app.models import (
    AgentAction,
    ApprovalStatus,
    AuditEntry,
    Employee,
    Notification,
    PermissionRole,
    RosterPublication,
    UserAccount,
)
from app.services import agent_access, agent_actions, cleanup
from app.services.people.permissions import NotAManagerError
from tests.approvals import approve_all_through_the_api
from tests.test_access import connected_agent
from tests.test_shifts_api import WEEK, create
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK_START = str(WEEK)
ARGUMENTS = {"week_start": WEEK_START}


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass


@pytest.fixture
def boss(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)


@pytest.fixture
def office(boss: UserAccount, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.fixture
def grant(session: Session, boss: UserAccount) -> int:
    return connected_agent(session, boss)


def ask(session: Session, grant: int, **arguments: Any) -> int:
    """The agent asks to publish the week, as a tool will."""
    action = agent_actions.request(session, grant, "publish_week", ARGUMENTS | arguments)
    session.commit()
    return action.id


def listed(office: TestClient) -> list[dict[str, Any]]:
    response = office.get("/agent-actions")
    assert response.status_code == 200
    found: list[dict[str, Any]] = response.json()
    return found


def approve(office: TestClient, action_id: int, fingerprint: str | None = None) -> Any:
    if fingerprint is None:
        fingerprint = listed(office)[0]["fingerprint"]
    body = {"fingerprint": fingerprint}
    return office.post(f"/agent-actions/{action_id}/approve", json=body)


def published(session: Session) -> int:
    """How many times the week was published."""
    session.expire_all()
    row = session.scalar(select(RosterPublication))
    return 0 if row is None else row.version


def status_of(session: Session, action_id: int) -> ApprovalStatus:
    session.expire_all()
    return session.get_one(AgentAction, action_id).status


def audit_of(session: Session) -> list[str]:
    query = select(AuditEntry.action).order_by(AuditEntry.id)
    return [name for name in session.scalars(query) if name.startswith(("agent_a", "roster_p"))]


def test_asking_does_nothing_until_the_person_approves(
    office: TestClient, session: Session, grant: int
) -> None:
    action_id = ask(session, grant)

    assert published(session) == 0
    [shown] = listed(office)
    assert (shown["id"], shown["agent"], shown["address"]) == (action_id, "Helper", "agent.example")
    assert "10.01.2027" in shown["title"]
    assert published(session) == 0  # looking changes nothing

    assert approve(office, action_id).status_code == 204

    assert published(session) == 1
    assert status_of(session, action_id) == ApprovalStatus.APPROVED
    assert listed(office) == []
    assert audit_of(session)[-3:] == [
        "agent_action_requested",
        "roster_published",
        "agent_action_approved",
    ]


def test_an_action_runs_once(office: TestClient, session: Session, grant: int) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    assert approve(office, action_id, fingerprint).status_code == 204

    again = approve(office, action_id, fingerprint)

    assert (again.status_code, again.json()["code"]) == (404, "not_found")
    assert published(session) == 1


def test_two_approvals_at_the_same_moment_publish_once(
    office: TestClient, session: Session, boss: UserAccount, grant: int
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    account_id, employee_id = boss.id, boss.employee_id

    def press(other: Session) -> None:
        person = other.get_one(Employee, employee_id)
        agent_actions.approve(other, account_id, person, action_id, fingerprint)

    def the_second_press() -> None:
        with Session(get_engine()) as other:
            press(other)
            other.commit()

    with Session(get_engine()) as first, ThreadPoolExecutor() as pool:
        press(first)  # holds the locks, not committed
        second = pool.submit(the_second_press)
        with pytest.raises(TimeoutError):
            second.result(timeout=0.5)  # waiting for the first
        first.commit()
        with pytest.raises(agent_actions.UnknownActionError):
            second.result(timeout=5)

    assert published(session) == 1


def test_rejecting_runs_nothing(office: TestClient, session: Session, grant: int) -> None:
    action_id = ask(session, grant)

    assert office.post(f"/agent-actions/{action_id}/reject").status_code == 204

    assert published(session) == 0
    assert status_of(session, action_id) == ApprovalStatus.REJECTED
    assert approve(office, action_id, "0" * 64).status_code == 404
    assert audit_of(session)[-1] == "agent_action_rejected"


def test_an_approval_covers_only_what_was_shown(
    office: TestClient, session: Session, grant: int
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    create(office)  # the week changes after the person looked

    response = approve(office, action_id, fingerprint)

    assert (response.status_code, response.json()["code"]) == (409, "agent_action_changed")
    assert published(session) == 0
    assert status_of(session, action_id) == ApprovalStatus.PENDING
    approve_all_through_the_api(office, WEEK_START)
    assert approve(office, action_id).status_code == 204  # after looking again


def test_a_refusal_of_the_service_leaves_the_action_waiting(
    office: TestClient, session: Session, grant: int
) -> None:
    new_user(session, "dana", operator_2c=True)  # below contract, not approved
    create(office)
    action_id = ask(session, grant)
    assert any("מתחת לחוזה" in line for line in listed(office)[0]["lines"])

    response = approve(office, action_id)

    assert (response.status_code, response.json()["code"]) == (409, "shortfalls_not_approved")
    assert published(session) == 0
    assert status_of(session, action_id) == ApprovalStatus.PENDING
    assert audit_of(session) == ["agent_action_requested"]


def test_an_expired_action_cannot_be_answered_and_can_be_asked_again(
    office: TestClient,
    session: Session,
    grant: int,
    set_now: Callable[[datetime], None],
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    set_now(local_time.now() + agent_actions.LIFETIME)

    assert listed(office) == []
    assert approve(office, action_id, fingerprint).status_code == 404
    assert office.post(f"/agent-actions/{action_id}/reject").status_code == 404
    assert published(session) == 0
    assert ask(session, grant) != action_id


def test_ending_the_connection_ends_what_it_asked(
    office: TestClient, session: Session, grant: int
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    assert office.post(f"/agents/{grant}/disconnect").status_code == 204

    assert listed(office) == []
    assert approve(office, action_id, fingerprint).status_code == 404
    assert published(session) == 0
    with pytest.raises(agent_access.NotAllowedError):
        ask(session, grant)


def test_a_manager_who_lost_the_permission_can_only_reject(
    office: TestClient, session: Session, boss: UserAccount, grant: int
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    person = session.get_one(Employee, boss.employee_id)
    person.permission_role = PermissionRole.EMPLOYEE
    person.is_operator = True  # a worker needs a job role
    session.commit()

    [shown] = listed(office)
    assert (shown["title"], shown["lines"], shown["fingerprint"]) == (None, [], None)
    response = approve(office, action_id, fingerprint)

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")
    assert published(session) == 0
    assert office.post(f"/agent-actions/{action_id}/reject").status_code == 204


def test_a_workers_agent_cannot_ask_for_a_managers_action(session: Session) -> None:
    account = new_user(session, "dana")
    grant = connected_agent(session, account)

    with pytest.raises(NotAManagerError):
        ask(session, grant)

    assert session.scalar(select(AgentAction)) is None


def test_another_manager_sees_and_answers_nothing_of_mine(
    session: Session, grant: int, office: TestClient
) -> None:
    action_id = ask(session, grant)
    fingerprint = listed(office)[0]["fingerprint"]
    new_user(session, "noa", permission_role=PermissionRole.MANAGER)
    with new_client() as other:
        assert log_in(other, "noa").status_code == 200

        assert listed(other) == []
        assert approve(other, action_id, fingerprint).status_code == 404
        assert other.post(f"/agent-actions/{action_id}/reject").status_code == 404

    assert status_of(session, action_id) == ApprovalStatus.PENDING


def test_another_site_cannot_press_approve(
    office: TestClient, session: Session, grant: int
) -> None:
    action_id = ask(session, grant)
    body = {"fingerprint": listed(office)[0]["fingerprint"]}
    headers = {"Origin": "https://evil.example"}

    for verb in ("approve", "reject"):
        url = f"/agent-actions/{action_id}/{verb}"
        response = office.post(url, json=body, headers=headers)
        assert (response.status_code, response.json()["code"]) == (403, "cross_site_request")

    assert published(session) == 0
    assert status_of(session, action_id) == ApprovalStatus.PENDING


@pytest.mark.parametrize(
    ("kind", "arguments"),
    [
        ("delete_everything", ARGUMENTS),
        ("publish_week", {}),
        ("publish_week", {"week_start": "2027-01-11"}),  # a Monday
        ("publish_week", {"week_start": "9999-12-26"}),
        ("publish_week", ARGUMENTS | {"note": "words from the agent"}),
    ],
)
def test_only_known_actions_with_their_own_arguments_are_kept(
    session: Session, grant: int, kind: str, arguments: dict[str, Any]
) -> None:
    with pytest.raises(agent_actions.InvalidActionError):
        agent_actions.request(session, grant, kind, arguments)

    assert session.scalar(select(AgentAction)) is None


def test_asking_again_adds_nothing_and_one_message_is_enough(session: Session, grant: int) -> None:
    first = ask(session, grant)

    assert ask(session, grant) == first
    assert ask(session, grant, week_start="2027-01-17") != first

    messages = list(session.scalars(select(Notification)))
    assert [(m.kind, m.params) for m in messages] == [("agent_action_waiting", {})]
    assert audit_of(session) == ["agent_action_requested"] * 2


def test_the_number_waiting_is_limited(
    session: Session, grant: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_actions, "MAX_WAITING", 2)
    ask(session, grant)
    ask(session, grant, week_start="2027-01-17")

    with pytest.raises(agent_actions.TooManyWaitingError):
        ask(session, grant, week_start="2027-01-24")


@pytest.mark.parametrize(
    "changes",
    [
        {"status": ApprovalStatus.APPROVED},  # decided without a time
        {"decided_at": datetime(2026, 12, 28).astimezone()},  # a time without a decision
        {"kind": " "},
        {"arguments": {"text": "x" * 3000}},
        {"expires_at": datetime(2000, 1, 1).astimezone()},
    ],
)
def test_the_database_refuses_a_row_that_makes_no_sense(
    session: Session, grant: int, changes: dict[str, Any]
) -> None:
    action = session.get_one(AgentAction, ask(session, grant))
    for name, value in changes.items():
        setattr(action, name, value)

    with pytest.raises(IntegrityError):
        session.flush()


def test_old_actions_are_cleaned_away(
    session: Session, grant: int, set_now: Callable[[datetime], None]
) -> None:
    action_id = ask(session, grant)
    just_before = local_time.now() + agent_actions.LIFETIME + agent_actions.KEPT
    set_now(just_before - timedelta(seconds=1))
    assert cleanup.remove_old_data(session)["agent actions"] == 0
    assert session.get(AgentAction, action_id) is not None

    set_now(just_before)

    assert cleanup.remove_old_data(session)["agent actions"] == 1
