"""Deactivating an employee who left, and bringing them back."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import cli
from app.db import get_engine
from app.models import (
    Assignment,
    AuditEntry,
    Employee,
    PermissionRole,
    UserAccount,
    UserSession,
)
from app.services import audit
from app.services.people import accounts, sessions
from app.services.people.permissions import NotAManagerError
from app.services.planning import submissions
from app.services.rostering import assignments, missions
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_missions import EVERYTHING, REPORT, make_shift, slot_of
from tests.test_users_api import PASSWORD, log_in, new_client, new_user

# The shift made with `start=REPORT` runs from REPORT for eight hours.
BEFORE = REPORT - timedelta(days=3)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(BEFORE)


@pytest.fixture
def boss_account(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def boss(session: Session, boss_account: UserAccount) -> Employee:
    return session.get_one(Employee, boss_account.employee_id)


@pytest.fixture
def aviv_account(session: Session) -> UserAccount:
    return new_user(session, "aviv", **EVERYTHING)


@pytest.fixture
def aviv(session: Session, aviv_account: UserAccount) -> Employee:
    return session.get_one(Employee, aviv_account.employee_id)


def assigned(
    session: Session, boss: Employee, person: Employee, start: datetime = REPORT
) -> Assignment:
    shift = make_shift(session, boss, TOOL_2C, start)
    assignment = assignments.assign(
        session, boss, slot_of(shift), person, confirm_short_break=True, worker_agreed=True
    )
    session.commit()
    return assignment


def deactivate(session: Session, boss: Employee, account: UserAccount) -> list[Assignment]:
    removed = accounts.deactivate(session, boss, account)
    session.commit()
    return removed


def assignments_of(session: Session, person: Employee) -> list[int]:
    query = (
        select(Assignment.shift_demand_id)
        .where(Assignment.employee_id == person.id)
        .order_by(Assignment.start_at)
    )
    return list(session.scalars(query))


# Shifts


def test_future_shifts_are_emptied_and_the_others_kept(
    session: Session,
    boss: Employee,
    aviv: Employee,
    aviv_account: UserAccount,
    set_now: Callable[[datetime], None],
) -> None:
    past = assigned(session, boss, aviv, REPORT - timedelta(days=2)).shift_demand_id
    running = assigned(session, boss, aviv, REPORT).shift_demand_id
    later_today = assigned(session, boss, aviv, REPORT + timedelta(hours=10)).shift_demand_id
    next_week = assigned(session, boss, aviv, REPORT + timedelta(days=7))
    next_week_shift = next_week.shift_demand_id
    set_now(REPORT + timedelta(hours=6))  # in the middle of the running shift

    removed = deactivate(session, boss, aviv_account)

    assert [a.shift_demand_id for a in removed] == [later_today, next_week_shift]
    assert assignments_of(session, aviv) == [past, running]


def test_the_emptied_position_shows_as_missing(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    shift = make_shift(session, boss, TOOL_2C)
    slot = slot_of(shift)
    assignments.assign(session, boss, slot, aviv)
    session.commit()
    assert slot not in assignments.missing_slots(session, shift)

    deactivate(session, boss, aviv_account)

    assert slot in assignments.missing_slots(session, shift)


def test_a_shared_lead_is_removed_from_both_shifts(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    first = make_shift(session, boss, TOOL_2C)
    second = make_shift(session, boss, TOOL_3B)
    missions.link_shifts(session, boss, first, second)
    lead = assignments.assign(session, boss, slot_of(first), aviv)
    missions.share_lead(session, boss, lead, slot_of(second))
    session.commit()

    removed = deactivate(session, boss, aviv_account)

    assert len(removed) == 2
    assert assignments_of(session, aviv) == []


def test_other_people_keep_their_shifts(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    colleague = session.get_one(Employee, new_user(session, "noa", **EVERYTHING).employee_id)
    shift = make_shift(session, boss, TOOL_2C)
    assignments.assign(session, boss, slot_of(shift), aviv)
    assignments.assign(session, boss, slot_of(shift, position=2), colleague)
    session.commit()

    deactivate(session, boss, aviv_account)

    assert assignments_of(session, colleague) == [shift.id]


def test_a_deactivated_person_cannot_be_assigned(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    shift = make_shift(session, boss, TOOL_2C)
    deactivate(session, boss, aviv_account)

    with pytest.raises(assignments.DeactivatedError):
        assignments.assign(session, boss, slot_of(shift), aviv, confirm_unavailable=True)


def test_an_assignment_made_at_the_same_moment_cannot_slip_in(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    shift = make_shift(session, boss, TOOL_2C)
    slot_id = slot_of(shift).id
    accounts.deactivate(session, boss, aviv_account)  # not committed yet

    def assign_elsewhere() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            assignments.assign(
                other,
                other.get_one(Employee, boss.id),
                other.get_one(type(slot_of(shift)), slot_id),
                other.get_one(Employee, aviv.id),
            )

    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(assign_elsewhere).result()


# Access


@pytest.fixture
def https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")


@pytest.fixture
def phone(https: None, aviv_account: UserAccount) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, "aviv").status_code == 200
        yield client


@pytest.fixture
def office(https: None, boss_account: UserAccount) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def test_deactivating_logs_out_at_once_and_stops_login(
    office: TestClient, phone: TestClient, aviv_account: UserAccount
) -> None:
    response = office.post(f"/users/{aviv_account.id}/deactivate")

    assert (response.status_code, response.json()) == (200, {"removed_shifts": []})
    assert phone.get("/auth/me").status_code == 401
    refused = log_in(phone, "aviv")
    assert (refused.status_code, refused.json()["code"]) == (403, "account_deactivated")
    # Only the owner of the password learns the account's state.
    assert log_in(phone, "aviv", "Wrong-password").json()["code"] == "invalid_credentials"
    assert [(u["username"], u["deactivated"]) for u in office.get("/users").json()["users"]] == [
        ("aviv", True),
        ("boss", False),
    ]


def test_the_manager_gets_the_list_of_emptied_shifts(
    session: Session,
    office: TestClient,
    boss: Employee,
    aviv: Employee,
    aviv_account: UserAccount,
) -> None:
    shift_id = assigned(session, boss, aviv).shift_demand_id

    response = office.post(f"/users/{aviv_account.id}/deactivate")

    [shift] = response.json()["removed_shifts"]
    assert shift["shift_id"] == shift_id
    assert datetime.fromisoformat(shift["start_at"]) == REPORT


def test_a_live_session_of_a_deactivated_person_is_refused(
    session: Session,
    phone: TestClient,
    boss: Employee,
    aviv: Employee,
) -> None:
    # As if the session appeared at the very moment of deactivation.
    aviv.deactivated_at, aviv.deactivated_by_id = BEFORE, boss.id
    session.commit()

    assert phone.get("/auth/me").status_code == 401


def test_reactivating_allows_login_but_restores_nothing(
    session: Session,
    office: TestClient,
    phone: TestClient,
    boss: Employee,
    aviv: Employee,
    aviv_account: UserAccount,
) -> None:
    assigned(session, boss, aviv)
    office.post(f"/users/{aviv_account.id}/deactivate")

    response = office.post(f"/users/{aviv_account.id}/reactivate")

    assert response.status_code == 204
    assert phone.get("/auth/me").status_code == 401  # the old session stays cancelled
    assert log_in(phone, "aviv", PASSWORD).status_code == 200
    session.expire_all()
    assert assignments_of(session, aviv) == []
    assigned(session, boss, aviv, REPORT + timedelta(days=7))  # may be assigned again


def test_reactivating_does_not_unblock(
    session: Session, boss: Employee, aviv_account: UserAccount
) -> None:
    accounts.block(session, boss, aviv_account)
    deactivate(session, boss, aviv_account)

    accounts.reactivate(session, boss, aviv_account)
    session.commit()

    assert aviv_account.blocked_at is not None


def test_deactivating_twice_keeps_the_first_record(
    session: Session,
    boss: Employee,
    aviv: Employee,
    aviv_account: UserAccount,
    set_now: Callable[[datetime], None],
) -> None:
    deactivate(session, boss, aviv_account)
    set_now(BEFORE + timedelta(days=1))

    assert deactivate(session, boss, aviv_account) == []

    assert aviv.deactivated_at == BEFORE
    assert len(session.scalars(select(AuditEntry)).all()) == 1


def test_both_actions_are_recorded(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    shift_id = assigned(session, boss, aviv).shift_demand_id
    accounts.reactivate(session, boss, aviv_account)  # nothing to do, nothing recorded
    deactivate(session, boss, aviv_account)
    accounts.reactivate(session, boss, aviv_account)
    session.commit()

    about_the_user = select(AuditEntry).where(AuditEntry.action.not_like("roster_%"))
    entries = session.scalars(about_the_user.order_by(AuditEntry.id)).all()
    assert [(e.action, e.actor_id, e.subject_name, e.after) for e in entries] == [
        (
            audit.Action.USER_DEACTIVATED,
            boss.id,
            "aviv",
            {"deactivated": True, "removed_shift_ids": [shift_id]},
        ),
        (audit.Action.USER_REACTIVATED, boss.id, "aviv", {"deactivated": False}),
    ]


def test_a_deactivated_person_is_not_expected_to_submit(
    session: Session, boss: Employee, aviv: Employee, aviv_account: UserAccount
) -> None:
    week = date(2027, 1, 10)
    assert submissions.submission_status(session, week).missing == [aviv]

    deactivate(session, boss, aviv_account)

    assert submissions.submission_status(session, week).missing == []


# Safety rules


def test_a_manager_cannot_deactivate_themselves(
    office: TestClient, boss_account: UserAccount
) -> None:
    response = office.post(f"/users/{boss_account.id}/deactivate")

    assert (response.status_code, response.json()) == (400, {"code": "cannot_deactivate_self"})


def test_the_last_active_manager_cannot_be_deactivated(
    session: Session, boss: Employee, boss_account: UserAccount
) -> None:
    second = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    second_manager = session.get_one(Employee, second.employee_id)
    boss_account.blocked_at, boss_account.blocked_by_id = BEFORE, second_manager.id
    session.commit()
    third = new_user(session, "third", permission_role=PermissionRole.MANAGER)
    third_manager = session.get_one(Employee, third.employee_id)
    deactivate(session, second_manager, third)

    # "boss" is blocked and "third" has left, so "second" is the only one who can use the app.
    with pytest.raises(accounts.ManagerBlockedError):
        accounts.deactivate(session, boss, second)
    session.rollback()
    with pytest.raises(accounts.ManagerDeactivatedError):
        accounts.deactivate(session, third_manager, second)
    session.rollback()
    with pytest.raises(accounts.LastManagerError):
        accounts.require_another_active_manager(session, second_manager)


@pytest.mark.parametrize("action", [accounts.deactivate, accounts.block])
def test_two_managers_cannot_remove_each_other_at_once(
    session: Session,
    boss: Employee,
    boss_account: UserAccount,
    action: Callable[..., object],
) -> None:
    second = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    second_id, second_employee_id = second.id, second.employee_id
    accounts.deactivate(session, boss, second)  # holds the locks, not committed

    def the_other_way() -> None:
        with Session(get_engine()) as other:
            actor = other.get_one(Employee, second_employee_id)
            action(other, actor, other.get_one(UserAccount, boss_account.id))
            other.commit()

    with ThreadPoolExecutor() as pool:
        waiting = pool.submit(the_other_way)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.5)  # waiting for the first one to finish
        session.commit()
        with pytest.raises(accounts.ManagerDeactivatedError):
            waiting.result(timeout=5)

    session.expire_all()
    assert session.get_one(Employee, boss.id).deactivated_at is None
    assert session.get_one(UserAccount, boss_account.id).blocked_at is None
    assert session.get_one(UserAccount, second_id).employee_id == second_employee_id


def test_only_a_general_manager_may_do_it(
    session: Session, aviv: Employee, boss_account: UserAccount
) -> None:
    with pytest.raises(NotAManagerError):
        accounts.deactivate(session, aviv, boss_account)
    with pytest.raises(NotAManagerError):
        accounts.reactivate(session, aviv, boss_account)


@pytest.mark.parametrize("command", ["reset-manager-password", "unblock"])
def test_the_emergency_commands_refuse_a_deactivated_manager(
    session: Session, boss: Employee, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    second = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    deactivate(session, boss, second)
    monkeypatch.setattr("builtins.input", lambda prompt: "second")
    monkeypatch.setattr("app.cli.getpass", lambda prompt: "Temporary-1!")

    assert cli.main([command]) == 1


def test_cancelling_sessions_is_stored(
    session: Session, boss: Employee, aviv_account: UserAccount
) -> None:
    sessions.create_session(session, aviv_account.id)
    deactivate(session, boss, aviv_account)

    assert session.scalars(select(UserSession.revoked_at)).one() is not None


# The database


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("deactivated_at = now()", "deactivation_records_who_and_when"),
        ("deactivated_at = now(), deactivated_by_id = id", "cannot_deactivate_self"),
    ],
)
def test_database_rejects_a_bad_deactivation(
    session: Session, aviv: Employee, change: str, rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE employee SET {change} WHERE id = {aviv.id}"))
