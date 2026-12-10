"""The security audit log, the last-manager check and the emergency commands."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import cli
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import (
    Absence,
    AuditEntry,
    Employee,
    JobRole,
    LoginAttempt,
    PermissionRole,
    UserAccount,
    UserSession,
    VehicleLicense,
)
from app.services import audit, calendar, vehicles
from app.services.limits import login_limit, signup_limit
from app.services.people import accounts, auth
from app.services.people.certifications import Grant
from app.services.people.permissions import NotAManagerError
from app.services.planning import submissions
from tests.factories import TOOL_2C
from tests.test_users_api import APPROVAL, PASSWORD, log_in, new_client, new_user

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)
WEEK = date(2027, 1, 3)
VACATION = datetime(2027, 3, 1, 8, 0, tzinfo=LOCAL_ZONE)
TEMPORARY = "Temporary-1!"
DETAILS = accounts.EmployeeDetails(
    **(APPROVAL | {"certifications": frozenset({Grant(TOOL_2C, JobRole.OPERATOR)})})
)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def boss_account(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def boss(session: Session, boss_account: UserAccount) -> Employee:
    return session.get_one(Employee, boss_account.employee_id)


@pytest.fixture
def dana(session: Session) -> UserAccount:
    return new_user(session, "dana")


@pytest.fixture
def dana_employee(session: Session, dana: UserAccount) -> Employee:
    return session.get_one(Employee, dana.employee_id)


def logged(session: Session) -> list[AuditEntry]:
    return list(session.scalars(select(AuditEntry).order_by(AuditEntry.id)))


def only_entry(session: Session) -> AuditEntry:
    [entry] = logged(session)
    return entry


def sign_up(session: Session) -> UserAccount:
    account = accounts.sign_up(
        session,
        first_name="New",
        last_name="Person",
        work_email="new@example.com",
        username="new",
        password=PASSWORD,
    )
    session.commit()
    return account


# What is recorded


def test_approving_a_signup_is_recorded(session: Session, boss: Employee) -> None:
    account = sign_up(session)

    employee = accounts.approve(session, boss, account, DETAILS)
    session.commit()

    entry = only_entry(session)
    assert (entry.action, entry.actor_id) == (audit.Action.SIGNUP_APPROVED, boss.id)
    assert (entry.subject_id, entry.subject_name) == (account.id, "new")
    assert entry.before == {"status": "pending"}
    assert entry.after is not None
    assert entry.after["employee_id"] == employee.id
    assert entry.after["permission_role"] == "employee"
    assert entry.after["certifications"] == ["operator 2C"]


def test_a_rejected_signup_keeps_the_username_only(session: Session, boss: Employee) -> None:
    account = sign_up(session)
    account_id = account.id

    accounts.reject(session, boss, account)
    session.commit()

    entry = only_entry(session)
    assert (entry.action, entry.subject_id, entry.subject_name) == (
        audit.Action.SIGNUP_REJECTED,
        account_id,
        "new",
    )
    stored = session.execute(text("SELECT audit_log::text FROM audit_log")).scalar_one()
    assert "Person" not in stored
    assert "new@example.com" not in stored


def test_a_password_reset_never_records_the_password(
    session: Session, boss: Employee, dana: UserAccount
) -> None:
    accounts.reset_password(session, boss, dana, TEMPORARY)
    session.commit()

    entry = only_entry(session)
    assert (entry.action, entry.subject_name) == (audit.Action.PASSWORD_RESET, "dana")
    assert entry.before == {"must_change_password": False}
    assert entry.after == {"must_change_password": True}
    stored = session.execute(text("SELECT audit_log::text FROM audit_log")).scalar_one()
    assert TEMPORARY not in stored
    assert "argon2" not in stored


def test_blocking_and_unblocking_are_recorded_once_each(
    session: Session, boss: Employee, dana: UserAccount
) -> None:
    accounts.unblock(session, boss, dana)  # not blocked: nothing happens
    accounts.block(session, boss, dana)
    accounts.block(session, boss, dana)
    accounts.unblock(session, boss, dana)
    accounts.unblock(session, boss, dana)
    session.commit()

    assert [(entry.action, entry.after) for entry in logged(session)] == [
        (audit.Action.USER_BLOCKED, {"blocked": True}),
        (audit.Action.USER_UNBLOCKED, {"blocked": False}),
    ]


def test_unlocking_is_recorded(session: Session, boss: Employee) -> None:
    for _ in range(login_limit.MAX_ATTEMPTS):
        login_limit.count_attempt(session, "Dana")

    login_limit.unlock(session, boss, "DANA")

    entry = only_entry(session)
    assert (entry.action, entry.subject_name) == (audit.Action.LOGIN_UNLOCKED, "dana")
    assert entry.before is not None
    assert entry.before["failed_attempts"] == 5
    assert entry.before["locked_until"] is not None
    assert session.query(LoginAttempt).count() == 0


def test_unlocking_a_name_with_no_attempts_records_nothing(
    session: Session, boss: Employee
) -> None:
    login_limit.unlock(session, boss, "dana")

    assert logged(session) == []


def test_opening_signup_places_is_recorded(session: Session, boss: Employee) -> None:
    signup_limit.open_more_places(session, boss)
    signup_limit.open_more_places(session, boss)
    session.commit()

    assert [(entry.subject_name, entry.before, entry.after) for entry in logged(session)] == [
        ("2026-12-28", {"limit": 50}, {"limit": 60}),
        ("2026-12-28", {"limit": 60}, {"limit": 70}),
    ]


def test_setting_and_moving_a_deadline_is_recorded(session: Session, boss: Employee) -> None:
    first = NOW + timedelta(days=1)
    second = NOW + timedelta(days=2)

    submissions.set_deadline(session, boss, WEEK, first)
    submissions.set_deadline(session, boss, WEEK, first)  # unchanged
    submissions.set_deadline(session, boss, WEEK, second)
    session.commit()

    one, two = logged(session)
    assert (one.subject_name, one.before) == ("2027-01-03", None)
    assert two.before is not None and two.after is not None
    assert datetime.fromisoformat(two.before["edit_deadline"]) == first
    assert datetime.fromisoformat(two.after["edit_deadline"]) == second


@pytest.mark.parametrize(
    ("decision", "action"),
    [
        (vehicles.approve_km, audit.Action.KM_APPROVED),
        (vehicles.reject_km, audit.Action.KM_REJECTED),
    ],
)
def test_deciding_on_a_km_update_is_recorded(
    session: Session,
    boss: Employee,
    dana_employee: Employee,
    decision: Callable[..., None],
    action: audit.Action,
) -> None:
    vehicle = vehicles.create_vehicle(
        session,
        boss,
        name="D-Max",
        plate_number="1",
        license_required=VehicleLicense.C1,
        km=1000,
    )
    update = vehicles.submit_km(session, dana_employee, vehicle.id, 1200)
    session.commit()
    before = len(logged(session))  # adding the vehicle records the manager's own reading

    decision(session, boss, update)
    session.commit()

    [entry] = logged(session)[before:]
    assert (entry.action, entry.actor_id, entry.subject_id) == (action, boss.id, update.id)
    assert entry.before == {"status": "pending"}
    assert entry.after is not None
    assert entry.after["km"] == 1200


def test_a_managers_own_km_reading_is_recorded(session: Session, boss: Employee) -> None:
    vehicle = vehicles.create_vehicle(
        session,
        boss,
        name="D-Max",
        plate_number="1",
        license_required=VehicleLicense.C1,
        km=1000,
    )
    vehicles.submit_km(session, boss, vehicle.id, 900)
    session.commit()

    assert [entry.action for entry in logged(session)] == [audit.Action.KM_APPROVED] * 2


def request_absence(session: Session, actor: Employee, owner: Employee) -> Absence:
    return calendar.add_absence(
        session,
        actor,
        employee_id=owner.id,
        start_at=VACATION,
        end_at=VACATION + timedelta(days=3),
        reason="surgery",
        details="private-detail",
    )


@pytest.mark.parametrize(
    ("decision", "action", "status"),
    [
        (calendar.approve_absence, audit.Action.ABSENCE_APPROVED, "approved"),
        (calendar.reject_absence, audit.Action.ABSENCE_REJECTED, "rejected"),
    ],
)
def test_deciding_on_an_absence_is_recorded_without_the_reason(
    session: Session,
    boss: Employee,
    dana_employee: Employee,
    decision: Callable[..., None],
    action: audit.Action,
    status: str,
) -> None:
    absence = request_absence(session, dana_employee, dana_employee)
    assert logged(session) == []  # a request is not a sensitive action

    decision(session, boss, absence)
    session.commit()

    entry = only_entry(session)
    assert (entry.action, entry.subject_id) == (action, absence.id)
    assert entry.after is not None
    assert (entry.after["status"], entry.after["employee_id"]) == (status, dana_employee.id)
    stored = session.execute(text("SELECT audit_log::text FROM audit_log")).scalar_one()
    assert "surgery" not in stored
    assert "private-detail" not in stored


def test_a_manager_adding_and_cancelling_an_absence_is_recorded(
    session: Session, boss: Employee, dana_employee: Employee
) -> None:
    absence = request_absence(session, boss, dana_employee)
    calendar.cancel_absence(session, boss, absence)
    session.commit()

    added, cancelled = logged(session)
    assert added.action == audit.Action.ABSENCE_APPROVED
    assert cancelled.action == audit.Action.ABSENCE_CANCELLED
    assert cancelled.before is not None
    assert cancelled.before["status"] == "approved"
    assert cancelled.after is None


def test_a_worker_cancelling_their_own_request_is_not_recorded(
    session: Session, dana_employee: Employee
) -> None:
    absence = request_absence(session, dana_employee, dana_employee)
    calendar.cancel_absence(session, dana_employee, absence)

    assert logged(session) == []


def test_the_first_manager_is_recorded_as_made_on_the_server(session: Session) -> None:
    accounts.create_first_manager(
        session,
        first_name="Noa",
        last_name="Cohen",
        work_email="noa@example.com",
        username="noa",
        password=PASSWORD,
    )
    session.commit()

    entry = only_entry(session)
    assert (entry.action, entry.actor_id) == (audit.Action.FIRST_MANAGER_CREATED, None)


def test_a_refused_action_records_nothing(
    session: Session, dana_employee: Employee, boss_account: UserAccount
) -> None:
    with pytest.raises(NotAManagerError):
        accounts.block(session, dana_employee, boss_account)
    with pytest.raises(NotAManagerError):
        accounts.reset_password(session, dana_employee, boss_account, TEMPORARY)
    session.commit()

    assert logged(session) == []


def test_if_the_entry_cannot_be_saved_the_action_does_not_happen(
    session: Session, boss: Employee, dana: UserAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = audit.record

    def broken(*args: Any, **kwargs: Any) -> None:
        real(*args, **kwargs)
        for entry in session.new:
            entry.action = " "  # the database refuses a blank action

    monkeypatch.setattr(audit, "record", broken)

    with pytest.raises(IntegrityError, match="action_not_blank"):
        accounts.block(session, boss, dana)
        session.commit()
    session.rollback()

    assert dana.blocked_at is None


# The database protects the log


@pytest.fixture
def entry(session: Session, boss: Employee) -> AuditEntry:
    signup_limit.open_more_places(session, boss)
    session.commit()
    return only_entry(session)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET actor_id = NULL",
        "UPDATE audit_log SET at = now() - interval '3 years'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_the_log_cannot_be_changed(session: Session, entry: AuditEntry, statement: str) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text(statement))
    session.rollback()

    assert len(logged(session)) == 1


def test_only_entries_older_than_two_years_can_be_deleted(
    session: Session, entry: AuditEntry
) -> None:
    for age in ("2 years 1 day", "1 year 364 days"):
        session.execute(
            text(
                "INSERT INTO audit_log (at, action, subject_type) "
                f"VALUES (now() - interval '{age}', 'old', 'week')"
            )
        )
    session.commit()

    session.execute(text("DELETE FROM audit_log WHERE at < now() - interval '2 years'"))
    session.commit()

    assert len(logged(session)) == 2


# Reading the log


@pytest.fixture
def office(
    session: Session, boss_account: UserAccount, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def test_a_manager_reads_the_log_newest_first(
    session: Session, office: TestClient, boss: Employee, dana: UserAccount
) -> None:
    office.post(f"/users/{dana.id}/block")
    office.post(f"/users/{dana.id}/unblock")

    page = office.get("/audit-log").json()

    assert [entry["action"] for entry in page["entries"]] == ["user_unblocked", "user_blocked"]
    assert page["next_older_than_id"] is None
    newest = page["entries"][0]
    assert newest["actor_id"] == boss.id
    assert newest["actor_name"] == f"{boss.first_name} {boss.last_name}"
    assert newest["subject_name"] == "dana"


def test_the_log_comes_in_pages(session: Session, office: TestClient, boss: Employee) -> None:
    for _ in range(3):
        signup_limit.open_more_places(session, boss)
    session.commit()

    first = office.get("/audit-log", params={"limit": 2}).json()
    second = office.get(
        "/audit-log", params={"limit": 2, "older_than_id": first["next_older_than_id"]}
    ).json()

    limits = [entry["after"]["limit"] for entry in first["entries"] + second["entries"]]
    assert limits == [80, 70, 60]
    assert second["next_older_than_id"] is None


@pytest.mark.parametrize("limit", [0, 101])
def test_the_page_size_is_limited(office: TestClient, limit: int) -> None:
    assert office.get("/audit-log", params={"limit": limit}).status_code == 422


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_no_request_changes_the_log(office: TestClient, method: str) -> None:
    assert office.request(method, "/audit-log").status_code == 405


def test_the_service_checks_permission_too(session: Session, dana_employee: Employee) -> None:
    with pytest.raises(NotAManagerError):
        audit.entries(session, dana_employee, limit=10)


# At least one general manager


def test_the_only_manager_cannot_be_taken_away(session: Session, boss: Employee) -> None:
    new_user(session, "dana")  # a worker does not count

    with pytest.raises(accounts.LastManagerError):
        accounts.require_another_active_manager(session, boss)


def test_one_of_two_managers_can_be_taken_away(session: Session, boss: Employee) -> None:
    new_user(session, "second", permission_role=PermissionRole.MANAGER)

    accounts.require_another_active_manager(session, boss)


def test_a_blocked_manager_does_not_count(session: Session, boss: Employee) -> None:
    second = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    accounts.block(session, boss, second)
    session.commit()

    with pytest.raises(accounts.LastManagerError):
        accounts.require_another_active_manager(session, boss)


def test_two_removals_at_once_take_turns(session: Session, boss: Employee) -> None:
    second_account = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    accounts.require_another_active_manager(session, boss)  # holds the lock

    def other() -> None:
        with Session(get_engine()) as other_session:
            other_session.execute(text("SET lock_timeout = '500ms'"))
            leaving = other_session.get_one(Employee, second_account.employee_id)
            accounts.require_another_active_manager(other_session, leaving)

    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(other).result()


# Emergency commands


def run(monkeypatch: pytest.MonkeyPatch, command: str, username: str, *passwords: str) -> int:
    typed = iter(passwords)
    monkeypatch.setattr("builtins.input", lambda prompt: username)
    monkeypatch.setattr("app.cli.getpass", lambda prompt: next(typed))
    return cli.main([command])


def test_reset_manager_password(
    session: Session,
    office: TestClient,
    boss_account: UserAccount,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for _ in range(login_limit.MAX_ATTEMPTS):
        login_limit.count_attempt(session, "boss")

    assert run(monkeypatch, "reset-manager-password", " BOSS ", TEMPORARY, TEMPORARY) == 0

    assert office.get("/auth/me").status_code == 401  # logged out everywhere
    session.expire_all()
    assert session.query(UserSession).filter(UserSession.revoked_at.is_(None)).count() == 0
    assert log_in(office, "boss", TEMPORARY).json() == {"must_change_password": True}
    entry = only_entry(session)
    assert (entry.action, entry.actor_id) == (audit.Action.PASSWORD_RESET, None)
    printed = capsys.readouterr()
    assert TEMPORARY not in printed.out + printed.err


def test_unblock_command(session: Session, boss: Employee, monkeypatch: pytest.MonkeyPatch) -> None:
    second = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    accounts.block(session, boss, second)
    session.commit()

    assert run(monkeypatch, "unblock", "second") == 0

    session.expire_all()
    assert second.blocked_at is None
    assert auth.login(session, "second", PASSWORD)
    newest = logged(session)[-1]
    assert (newest.action, newest.actor_id) == (audit.Action.USER_UNBLOCKED, None)


@pytest.mark.parametrize("command", ["reset-manager-password", "unblock"])
@pytest.mark.parametrize("username", ["dana", "nobody"])
def test_the_commands_work_on_managers_only(
    session: Session,
    boss: Employee,
    dana: UserAccount,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    username: str,
) -> None:
    accounts.block(session, boss, dana)
    session.commit()
    old_hash = dana.password_hash

    assert run(monkeypatch, command, username, TEMPORARY, TEMPORARY) == 1

    session.expire_all()
    assert (dana.password_hash, dana.blocked_at is None) == (old_hash, False)
    assert len(logged(session)) == 1  # only the block


@pytest.mark.parametrize(("first", "second"), [(TEMPORARY, PASSWORD), ("weak", "weak")])
def test_a_bad_password_changes_nothing(
    session: Session,
    boss_account: UserAccount,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
    second: str,
) -> None:
    old_hash = boss_account.password_hash

    assert run(monkeypatch, "reset-manager-password", "boss", first, second) == 1

    session.expire_all()
    assert boss_account.password_hash == old_hash
    assert logged(session) == []
