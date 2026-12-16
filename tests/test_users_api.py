from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.main import app
from app.models import Employee, PermissionRole, Tool, UserAccount, UserSession
from app.services.people import accounts
from app.services.rostering import assignments, shifts
from tests.factories import SHIFT_CAR_ID, TOOL_2C, certifications, flies, make_employee

PASSWORD = "Correct-horse"
NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
APPROVAL: dict[str, Any] = {
    "permission_role": "employee",
    "driver_license": "c1",
    "shifts_per_week": 4,
    "is_operator": True,
    "certifications": certifications("operator_2c"),
}


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


def new_user(session: Session, username: str, **employee: Any) -> UserAccount:
    """An approved account with this username and the password PASSWORD."""
    person = make_employee(first_name=username, work_email=f"{username}@example.com", **employee)
    session.add(person)
    session.flush()
    account = accounts._new_pending_account(
        session,
        first_name="A",
        last_name="B",
        work_email=f"{username}.request@example.com",
        username=username,
        password=PASSWORD,
    )
    session.add(account)
    accounts._link(account, person, approved_by_id=None)
    session.commit()
    return account


@pytest.fixture
def boss(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def worker(session: Session) -> UserAccount:
    # A shift manager, who has no general manager permission.
    return new_user(session, "dana", operator_2c=True, is_shift_manager=True)


@pytest.fixture
def pending(session: Session) -> UserAccount:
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


def new_client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def log_in(client: TestClient, username: str, password: str = PASSWORD) -> Response:
    body = {"username": username, "password": password}
    response: Response = client.post("/auth/login", json=body)
    return response


@pytest.fixture
def anonymous(migrated_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        yield client


@pytest.fixture
def office(anonymous: TestClient, boss: UserAccount) -> Iterator[TestClient]:
    """A client logged in as the general manager."""
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


SHIFT_TYPE: dict[str, Any] = {
    "name": "netz",
    "tool_id": 1,
    "operators_required": 3,
    "technicians_required": 2,
}

SITE: dict[str, Any] = {
    "name": "Magen",
    "to_takeoff_minutes": 180,
    "flight_minutes": 540,
    "to_end_minutes": 180,
}

NEW_SHIFT: dict[str, Any] = {
    "tool_id": 1,
    "operators": 2,
    "technicians": 2,
    "location": "base",
    "report_at": "2027-01-12T08:00:00+02:00",
    "takeoff_at": "2027-01-12T09:00:00+02:00",
    "landing_at": "2027-01-12T14:00:00+02:00",
    "end_at": "2027-01-12T16:00:00+02:00",
    "vehicles": [{"vehicle_id": SHIFT_CAR_ID}],
}

PROFILE: dict[str, Any] = APPROVAL | {
    "first_name": "Dana",
    "last_name": "Levi",
    "work_email": "dana.levi@example.com",
    "is_technician": False,
    "is_shift_manager": False,
    "is_technical_lead": False,
    "version": 1,
}

NEW_VEHICLE: dict[str, Any] = {
    "name": "D-Max 334",
    "plate_number": "12-345-67",
    "license_required": "c1",
}

NEW_EVENT: dict[str, Any] = {
    "title": "Safety briefing",
    "start_at": "2027-03-01T08:00:00+02:00",
    "end_at": "2027-03-01T10:00:00+02:00",
}

TOOL: dict[str, Any] = {"name": "Heron", "color": "#1c7ed6"}

OFFICE_DUTY: dict[str, Any] = {
    "job_role": "operator",
    "headcount": 1,
    "start_at": "2027-01-12T09:00:00+02:00",
    "end_at": "2027-01-12T18:00:00+02:00",
}

MANAGER_REQUESTS: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/signups", None),
    ("POST", "/signups/{pending}/approve", APPROVAL),
    ("POST", "/signups/{pending}/reject", None),
    ("GET", "/users", None),
    ("POST", "/users/{user}/reset-password", {"temporary_password": "Temporary-1!"}),
    ("POST", "/users/{user}/block", None),
    ("POST", "/users/{user}/unblock", None),
    ("GET", "/audit-log", None),
    ("GET", "/login-records", None),
    ("GET", "/weeks/{week}/publications", None),
    ("GET", "/weeks/{week}/publications/{number}", None),
    ("POST", "/users/{user}/deactivate", None),
    ("POST", "/users/{user}/reactivate", None),
    (
        "PUT",
        "/weeks/{week}/deadline",
        {"edit_deadline": "2027-01-08T12:00:00+02:00", "version": None},
    ),
    ("GET", "/weeks/{week}/status", None),
    ("GET", "/weeks/{week}/limiting-employees", None),
    ("GET", "/weeks/{week}/office-duties", None),
    ("GET", "/weeks/{week}/recap", None),
    ("POST", "/office-duties", OFFICE_DUTY),
    ("PUT", "/office-duties/{duty}", OFFICE_DUTY | {"version": 1}),
    ("DELETE", "/office-duties/{duty}?version=1", None),
    ("POST", "/office-duties/{duty}/people", {"employee_id": 1}),
    ("DELETE", "/office-duties/{duty}/people/{employee}", None),
    ("GET", "/sites", None),
    ("POST", "/sites", SITE),
    ("PUT", "/sites/{site}", SITE | {"version": 1}),
    ("POST", "/sites/{site}/retire?version=1", None),
    ("POST", "/sites/{site}/restore?version=1", None),
    ("GET", "/tools", None),
    ("POST", "/tools", TOOL),
    ("PUT", "/tools/{tool}", TOOL | {"version": 1}),
    ("POST", "/tools/{tool}/retire?version=1", None),
    ("POST", "/tools/{tool}/restore?version=1", None),
    ("POST", "/aircraft", {"tool_id": 1, "tail_number": "4X-NEW"}),
    ("PUT", "/aircraft/{aircraft_id}", {"tool_id": 1, "tail_number": "4X-NEW", "version": 1}),
    ("POST", "/aircraft/{aircraft_id}/serviceable", {"serviceable": False, "version": 1}),
    ("PUT", "/weeks/{week}/notes", {"text": "x", "version": 0}),
    ("POST", "/aircraft/{aircraft_id}/retire?version=1", None),
    ("POST", "/aircraft/{aircraft_id}/restore?version=1", None),
    ("GET", "/tools/{tool}/certifications", None),
    (
        "PUT",
        "/tools/{tool}/certifications/{user}",
        {"version": 1, "operator": True, "technician": False},
    ),
    ("GET", "/shift-types", None),
    ("POST", "/shift-types", SHIFT_TYPE),
    ("PUT", "/shift-types/{type}", SHIFT_TYPE | {"version": 1}),
    ("DELETE", "/shift-types/{type}?version=1", None),
    ("GET", "/weeks/{week}/shifts", None),
    ("GET", "/shifts/{shift}", None),
    ("POST", "/shifts", NEW_SHIFT),
    ("POST", "/shifts/{shift}/cancel?version=1", {"kind": "cancelled", "note": "סיבה"}),
    ("POST", "/shifts/{shift}/hide?version=1", None),
    ("POST", "/shifts/{shift}/confirm?version=1", None),
    ("POST", "/shifts/{shift}/schedule", {}),
    ("GET", "/shifts/{shift}/free", None),
    ("DELETE", "/shifts/{shift}?version=1", None),
    ("PUT", "/shifts/{shift}", NEW_SHIFT | {"version": 1}),
    ("PUT", "/shifts/{shift}/vehicles", {"version": 1, "vehicles": []}),
    ("DELETE", "/shifts/{shift}/positions/{slot}/person?employee_id=1", None),
    ("POST", "/shifts/{shift}/positions/{slot}/person", {"employee_id": 1}),
    ("POST", "/shifts/{shift}/positions/{slot}/shared-lead", {"employee_id": 1}),
    ("PUT", "/shifts/{shift}/positions/{slot}/lodging", {"employee_id": 1, "lodging": True}),
    ("POST", "/missions", {"shift_ids": [1, 2]}),
    ("DELETE", "/missions/{mission}", None),
    ("GET", "/users/{user}", None),
    ("PUT", "/users/{user}", PROFILE),
    ("POST", "/vehicles", NEW_VEHICLE | {"km": 0}),
    ("PUT", "/vehicles/{vehicle}", NEW_VEHICLE | {"version": 1}),
    ("POST", "/vehicles/{vehicle}/retire?version=1", None),
    ("POST", "/vehicles/{vehicle}/restore?version=1", None),
    ("GET", "/vehicles/retired", None),
    ("GET", "/km-updates/pending", None),
    ("POST", "/km-updates/{update}/approve?version=1", None),
    ("POST", "/km-updates/{update}/reject?version=1", None),
    ("POST", "/calendar/events", NEW_EVENT),
    ("PUT", "/calendar/events/{event}", NEW_EVENT | {"version": 1}),
    ("DELETE", "/calendar/events/{event}?version=1", None),
    ("GET", "/absences/pending", None),
    ("POST", "/absences/{absence}/approve?version=1", None),
    ("POST", "/absences/{absence}/reject?version=1", None),
    ("POST", "/weeks/{week}/schedule", {}),
    ("GET", "/schedule-runs/{run}", None),
    ("POST", "/weeks/{week}/options", None),
    ("POST", "/weeks/{week}/options/apply", {"seed": 1, "fingerprint": "0" * 64}),
    ("GET", "/weeks/{week}/drafts", None),
    ("POST", "/weeks/{week}/drafts", {"name": "x"}),
    ("POST", "/weeks/{week}/drafts/preview", {"draft_ids": [1]}),
    ("POST", "/weeks/{week}/drafts/{draft}/apply", {"fingerprint": "0" * 64}),
    ("DELETE", "/weeks/{week}/drafts/{draft}", None),
    ("GET", "/weeks/{week}/warnings", None),
    ("POST", "/weeks/{week}/publish", None),
    ("GET", "/weeks/{week}/shortfalls", None),
    ("PUT", "/weeks/{week}/shortfalls/{employee}/approval", {"contract": 1, "assignment_ids": []}),
    ("DELETE", "/weeks/{week}/shortfalls/{employee}/approval", None),
    ("GET", "/weeks/{week}/priorities", None),
    ("POST", "/weeks/{week}/priorities", {"kind": "not_days_in_a_row", "employee_id": 1}),
    ("DELETE", "/weeks/{week}/priorities/{priority}", None),
    ("POST", "/swaps/{swap}/approve", {"employee_id": 1}),
]


@pytest.mark.parametrize(("method", "path", "body"), MANAGER_REQUESTS)
def test_only_a_general_manager_may_use_these_requests(
    session: Session,
    anonymous: TestClient,
    boss: UserAccount,
    worker: UserAccount,
    pending: UserAccount,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    url = path.format(
        pending=pending.id,
        user=boss.id,
        week="2027-01-10",
        type=1,
        shift=1,
        slot=1,
        tool=1,
        aircraft_id=1,
        mission=1,
        vehicle=1,
        update=1,
        event=1,
        absence=1,
        employee=1,
        run=1,
        priority=1,
        number=1,
        site=1,
        draft=1,
        swap=1,
        duty=1,
    )

    assert anonymous.request(method, url, json=body).status_code == 401

    log_in(anonymous, "dana")  # a shift manager
    response = anonymous.request(method, url, json=body)

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")
    session.expire_all()
    assert pending.employee_id is None
    assert boss.blocked_at is None
    assert not boss.must_change_password


def test_every_manager_request_is_covered_above() -> None:
    """A new request in the managers' file must be added to MANAGER_REQUESTS."""
    paths = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method, operation in operations.items()
        if "managers" in operation.get("tags", [])
    }
    covered = {
        (
            method,
            path.split("?")[0].format(
                pending="{account_id}",
                user="{account_id}",
                week="{week_start}",
                type="{type_id}",
                shift="{shift_id}",
                slot="{slot_id}",
                tool="{tool_id}",
                aircraft_id="{aircraft_id}",
                mission="{mission_id}",
                vehicle="{vehicle_id}",
                update="{update_id}",
                event="{event_id}",
                absence="{absence_id}",
                employee="{employee_id}",
                run="{run_id}",
                priority="{priority_id}",
                number="{number}",
                site="{site_id}",
                draft="{draft_id}",
                swap="{request_id}",
                duty="{duty_id}",
            ),
        )
        for method, path, _ in MANAGER_REQUESTS
    }

    assert paths == covered


def test_lists_pending_signups(office: TestClient, pending: UserAccount) -> None:
    response = office.get("/signups")

    assert response.json() == {
        "signups": [
            {
                "account_id": pending.id,
                "username": "new",
                "first_name": "New",
                "last_name": "Person",
                "work_email": "new@example.com",
            }
        ],
        "next_after_id": None,
    }


def test_approval_lets_the_new_user_log_in(
    session: Session, office: TestClient, anonymous: TestClient, pending: UserAccount
) -> None:
    response = office.post(f"/signups/{pending.id}/approve", json=APPROVAL)

    assert response.status_code == 200
    employee = session.get_one(Employee, response.json()["employee_id"])
    assert (employee.work_email, employee.flies) == ("new@example.com", flies("operator_2c"))
    assert office.get("/signups").json()["signups"] == []
    assert log_in(anonymous, "new").status_code == 200


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_a_request_is_decided_once(office: TestClient, pending: UserAccount, action: str) -> None:
    office.post(f"/signups/{pending.id}/approve", json=APPROVAL)

    response = office.post(f"/signups/{pending.id}/{action}", json=APPROVAL)

    assert (response.status_code, response.json()["code"]) == (409, "already_approved")


@pytest.mark.parametrize(
    "changes",
    [
        {"is_operator": False},  # an employee needs a job role
        # A certification without its job role.
        {"certifications": certifications("technician_2c")},
        {"certifications": [{"tool_id": 999, "job_role": "operator"}]},
        {"shifts_per_week": -1},
        {"driver_license": "truck"},
    ],
)
def test_approval_refuses_invalid_details(
    session: Session, office: TestClient, pending: UserAccount, changes: dict[str, Any]
) -> None:
    response = office.post(f"/signups/{pending.id}/approve", json=APPROVAL | changes)

    assert response.status_code == 422
    session.expire_all()
    assert pending.employee_id is None


def test_approval_reports_a_taken_email(
    session: Session, office: TestClient, pending: UserAccount
) -> None:
    # The email was given to an employee after this request was sent.
    session.add(make_employee(work_email="new@example.com"))
    session.commit()

    response = office.post(f"/signups/{pending.id}/approve", json=APPROVAL)

    assert (response.status_code, response.json()["code"]) == (409, "email_taken")


def test_rejection_deletes_the_request(
    session: Session, office: TestClient, pending: UserAccount
) -> None:
    assert office.post(f"/signups/{pending.id}/reject").status_code == 204

    assert session.query(UserAccount).filter_by(username="new").count() == 0


def test_lists_users_without_secrets(
    office: TestClient, worker: UserAccount, pending: UserAccount
) -> None:
    users = office.get("/users").json()["users"]

    assert [user["username"] for user in users] == ["boss", "dana"]
    assert set(users[0]) == {
        "account_id",
        "employee_id",
        "username",
        "first_name",
        "last_name",
        "permission_role",
        "blocked",
        "deactivated",
    }


def test_manager_resets_a_password(
    office: TestClient, anonymous: TestClient, worker: UserAccount
) -> None:
    log_in(anonymous, "dana")
    body = {"temporary_password": "Temporary-1!"}

    assert office.post(f"/users/{worker.id}/reset-password", json=body).status_code == 204

    assert anonymous.get("/auth/me").status_code == 401
    assert log_in(anonymous, "dana", "Temporary-1!").json() == {"must_change_password": True}


def test_a_weak_temporary_password_is_refused(office: TestClient, worker: UserAccount) -> None:
    body = {"temporary_password": "1234"}

    response = office.post(f"/users/{worker.id}/reset-password", json=body)

    assert response.status_code == 422
    problems = ["too short", "no capital letter", "no symbol"]
    assert response.json() == {"code": "weak_password", "details": {"problems": problems}}


def test_blocking_logs_out_immediately_and_stops_login(
    session: Session,
    office: TestClient,
    anonymous: TestClient,
    boss: UserAccount,
    worker: UserAccount,
) -> None:
    log_in(anonymous, "dana")

    response = office.post(f"/users/{worker.id}/block")

    assert (response.status_code, response.json()) == (200, {"upcoming_shifts": []})
    assert anonymous.get("/auth/me").status_code == 401
    refused = log_in(anonymous, "dana")
    assert (refused.status_code, refused.json()["code"]) == (403, "account_blocked")
    # Only the owner of the password learns that the user is blocked.
    assert log_in(anonymous, "dana", "Wrong-password").json()["code"] == "invalid_credentials"
    session.expire_all()
    assert worker.blocked_by_id == boss.employee_id
    assert worker.blocked_at is not None
    assert [u["blocked"] for u in office.get("/users").json()["users"]] == [False, True]


def test_a_forged_block_from_another_site_is_refused(
    session: Session,
    office: TestClient,
    worker: UserAccount,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bad website open in the manager's browser cannot block anyone."""
    monkeypatch.setenv("APP_ORIGIN", "https://aero.example.com")

    response = office.post(
        f"/users/{worker.id}/block", headers={"Origin": "https://evil.example.com"}
    )

    assert response.status_code == 403
    session.refresh(worker)
    assert worker.blocked_at is None


def test_a_blocked_account_is_refused_even_with_a_live_session(
    session: Session, anonymous: TestClient, boss: UserAccount, worker: UserAccount
) -> None:
    log_in(anonymous, "dana")
    # As if the session appeared at the very moment of blocking.
    worker.blocked_at, worker.blocked_by_id = NOW, boss.employee_id
    session.commit()

    assert anonymous.get("/auth/me").status_code == 401


def test_unblocking_allows_login_but_keeps_old_sessions_cancelled(
    session: Session, office: TestClient, anonymous: TestClient, worker: UserAccount
) -> None:
    log_in(anonymous, "dana")
    office.post(f"/users/{worker.id}/block")

    assert office.post(f"/users/{worker.id}/unblock").status_code == 204

    assert anonymous.get("/auth/me").status_code == 401
    assert log_in(anonymous, "dana").status_code == 200
    assert session.query(UserSession).filter_by(account_id=worker.id).count() == 2


def test_blocking_keeps_shifts_and_warns_about_upcoming_ones(
    session: Session, office: TestClient, boss: UserAccount, worker: UserAccount
) -> None:
    manager = session.get_one(Employee, boss.employee_id)
    person = session.get_one(Employee, worker.employee_id)
    upcoming = []
    for start in (NOW - timedelta(days=2), NOW + timedelta(days=2)):
        shift = shifts.create_shift(
            session,
            manager,
            location="base",
            report_at=start,
            takeoff_at=start,
            landing_at=start,
            end_at=start + timedelta(hours=8),
            tool=session.get_one(Tool, TOOL_2C),
            operators=1,
            technicians=1,
        )
        slot = next(s for s in shift.slots if s.job_role == "operator")
        assignments.assign(session, manager, slot, person)
        upcoming.append(shift.id)
    session.commit()

    warned = office.post(f"/users/{worker.id}/block").json()["upcoming_shifts"]

    assert [shift["shift_id"] for shift in warned] == upcoming[1:]
    assert len(assignments.upcoming_assignments(session, person.id)) == 1


def test_a_manager_cannot_block_themselves(office: TestClient, boss: UserAccount) -> None:
    response = office.post(f"/users/{boss.id}/block")

    assert (response.status_code, response.json()["code"]) == (400, "cannot_block_self")
    assert office.get("/auth/me").status_code == 200


def test_a_manager_can_block_another_manager(session: Session, office: TestClient) -> None:
    other = new_user(session, "second", permission_role=PermissionRole.MANAGER)

    assert office.post(f"/users/{other.id}/block").status_code == 200


def test_two_managers_cannot_block_each_other(session: Session, boss: UserAccount) -> None:
    other = new_user(session, "second", permission_role=PermissionRole.MANAGER)
    pairs = [(boss.employee_id, other.id), (other.employee_id, boss.id)]

    def attempt(pair: tuple[int | None, int]) -> bool:
        manager_id, target_id = pair
        with Session(get_engine()) as own_session:
            manager = own_session.get_one(Employee, manager_id)
            target = own_session.get_one(UserAccount, target_id)
            try:
                accounts.block(own_session, manager, target)
            except accounts.ManagerBlockedError:
                return False
            own_session.commit()
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, pairs))

    assert sorted(results) == [False, True]


@pytest.mark.parametrize("action", ["reset-password", "block", "unblock"])
@pytest.mark.parametrize("target", ["pending", "unknown"])
def test_user_requests_apply_only_to_users(
    office: TestClient, pending: UserAccount, action: str, target: str
) -> None:
    account_id = pending.id if target == "pending" else 999
    body = {"temporary_password": "Temporary-1!"}

    assert office.post(f"/users/{account_id}/{action}", json=body).status_code == 404


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("blocked_at = now()", "block_records_who_and_when"),
        ("blocked_at = now(), blocked_by_id = employee_id", "cannot_block_self"),
    ],
)
def test_database_rejects_a_bad_block(
    session: Session, worker: UserAccount, change: str, rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE user_account SET {change}"))


def test_database_rejects_blocking_a_pending_account(
    session: Session, boss: UserAccount, pending: UserAccount
) -> None:
    change = f"blocked_at = now(), blocked_by_id = {boss.employee_id}"

    with pytest.raises(IntegrityError, match="only_approved_blocked"):
        session.execute(text(f"UPDATE user_account SET {change} WHERE employee_id IS NULL"))
