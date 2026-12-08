from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, RosterSlot, ShiftDemand, Tool, UserAccount
from app.services.people import accounts, certifications, employees
from app.services.people.certifications import Grant
from app.services.people.permissions import NotAManagerError
from app.services.rostering import assignments, shift_changes
from tests.factories import FLAGS, TOOL_3B, changed_profile, holds
from tests.test_users_api import NEW_SHIFT, PASSWORD, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

# NEW_SHIFT is a 2c shift on 12 January from 08:00 to 16:00.
REPORT = datetime(2027, 1, 12, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Any) -> None:
    pass


@pytest.fixture
def boss(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def aviv(session: Session) -> UserAccount:
    return new_user(session, "aviv", operator_2c=True, operator_3b=True, is_shift_manager=True)


@pytest.fixture
def office(boss: UserAccount, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def employee_of(session: Session, account: UserAccount) -> Employee:
    return session.get_one(Employee, account.employee_id)


def edit(office: TestClient, account: UserAccount, **changes: Any) -> Response:
    """Read the profile and send it back with these changes."""
    body = changed_profile(office.get(f"/users/{account.id}").json(), changes)
    response: Response = office.put(f"/users/{account.id}", json=body)
    return response


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def put_on_shift(office: TestClient, account: UserAccount, session: Session) -> dict[str, Any]:
    """A new 2c shift with this person as its shift manager."""
    shift: dict[str, Any] = office.post("/shifts", json=NEW_SHIFT).json()
    slot = shift["positions"][0]["slot_id"]
    response = office.post(
        f"/shifts/{shift['id']}/positions/{slot}/person",
        json={"employee_id": employee_of(session, account).id},
    )
    assert response.status_code == 200, response.json()
    return shift


def logged(office: TestClient) -> list[tuple[str, Any, Any]]:
    entries = office.get("/audit-log").json()["entries"]
    # Manual roster edits, which some tests make as setup, are left out.
    return [
        (e["action"], e["before"], e["after"])
        for e in entries
        if not e["action"].startswith("roster_")
    ]


def test_a_manager_edits_an_employee(office: TestClient, aviv: UserAccount) -> None:
    response = edit(
        office,
        aviv,
        first_name="  Aviv ",
        work_email="aviv.new@example.com",
        driver_license="regular",
        shifts_per_week=2,
    )

    assert response.status_code == 200, response.json()
    saved = office.get(f"/users/{aviv.id}").json()
    assert saved == response.json()
    assert (saved["first_name"], saved["work_email"]) == ("Aviv", "aviv.new@example.com")
    assert (saved["driver_license"], saved["shifts_per_week"], saved["version"]) == (
        "regular",
        2,
        2,
    )
    # Neither the permission nor a certification changed.
    assert logged(office) == []


def test_permission_and_certification_changes_are_logged(
    office: TestClient, aviv: UserAccount
) -> None:
    assert edit(office, aviv, permission_role="manager", operator_3b=False).status_code == 200

    assert sorted(logged(office)) == [
        (
            "certifications_changed",
            {"certifications": ["operator 2C", "operator 3B"]},
            {"certifications": ["operator 2C"]},
        ),
        (
            "permission_changed",
            {"permission_role": "employee"},
            {"permission_role": "manager"},
        ),
    ]


def test_a_change_based_on_old_data_is_refused(office: TestClient, aviv: UserAccount) -> None:
    old = office.get(f"/users/{aviv.id}").json()
    assert edit(office, aviv, shifts_per_week=2).status_code == 200

    response = office.put(f"/users/{aviv.id}", json=old | {"shifts_per_week": 3})

    assert code(response) == (409, "stale_data")
    assert office.get(f"/users/{aviv.id}").json()["shifts_per_week"] == 2


def test_a_field_left_out_is_refused(office: TestClient, aviv: UserAccount) -> None:
    body = office.get(f"/users/{aviv.id}").json()
    del body["certifications"]

    assert code(office.put(f"/users/{aviv.id}", json=body)) == (422, "invalid_input")


@pytest.mark.parametrize(
    "changes",
    [
        {"first_name": "  "},
        {"last_name": "x" * 1025},
        {"shifts_per_week": -1},
    ],
)
def test_bad_values_are_refused(
    office: TestClient, aviv: UserAccount, changes: dict[str, Any]
) -> None:
    assert code(edit(office, aviv, **changes)) == (422, "invalid_input")


@pytest.mark.parametrize(
    "changes",
    [
        {"is_operator": False},  # certifications left without their job role
        {"technician_2c": True},
    ],
)
def test_a_certification_needs_its_job_role(
    office: TestClient, aviv: UserAccount, changes: dict[str, Any]
) -> None:
    assert code(edit(office, aviv, **changes)) == (422, "invalid_employee_details")


def test_another_persons_email_is_refused(
    session: Session, office: TestClient, aviv: UserAccount
) -> None:
    accounts.sign_up(
        session,
        first_name="New",
        last_name="Person",
        work_email="new@example.com",
        username="new",
        password=PASSWORD,
    )
    session.commit()

    for email in ("BOSS@example.com", "NEW@example.com"):  # an employee's, a sign-up's
        assert code(edit(office, aviv, work_email=email)) == (409, "email_taken")


def test_a_certification_in_use_cannot_be_removed(
    session: Session, office: TestClient, aviv: UserAccount
) -> None:
    shift = put_on_shift(office, aviv, session)

    response = edit(office, aviv, operator_2c=False)

    assert code(response) == (409, "assigned_to_shifts")
    assert [s["shift_id"] for s in response.json()["details"]["shifts"]] == [shift["id"]]
    assert holds(office.get(f"/users/{aviv.id}").json(), "operator_2c")
    assert logged(office) == []
    # The shift manager flag is in use too: the person holds that position.
    assert code(edit(office, aviv, is_shift_manager=False)) == (409, "assigned_to_shifts")
    # Changes the shift does not depend on are fine.
    assert edit(office, aviv, operator_3b=False, shifts_per_week=1).status_code == 200


@pytest.mark.parametrize(
    "later",
    [timedelta(hours=1), timedelta(days=2)],  # in progress, and over
)
def test_a_started_shift_does_not_hold_a_certification(
    session: Session,
    office: TestClient,
    aviv: UserAccount,
    set_now: Callable[[datetime], None],
    later: timedelta,
) -> None:
    put_on_shift(office, aviv, session)
    set_now(REPORT + later)

    assert edit(office, aviv, operator_2c=False).status_code == 200


def test_a_manager_may_demote_themselves_when_another_exists(
    session: Session, office: TestClient, boss: UserAccount
) -> None:
    new_user(session, "second", permission_role=PermissionRole.MANAGER)

    response = edit(office, boss, permission_role="employee", is_operator=True)

    assert response.status_code == 200, response.json()
    # It applies at once, without logging in again.
    assert code(office.get("/users")) == (403, "not_a_manager")


@pytest.mark.parametrize("state", ["none", "blocked", "deactivated"])
def test_the_last_active_manager_cannot_be_demoted(
    session: Session, office: TestClient, boss: UserAccount, state: str
) -> None:
    if state != "none":
        # Another manager who cannot use the app does not count.
        other = new_user(session, "second", permission_role=PermissionRole.MANAGER)
        action = "block" if state == "blocked" else "deactivate"
        assert office.post(f"/users/{other.id}/{action}").status_code == 200

    response = edit(office, boss, permission_role="employee", is_operator=True)

    assert code(response) == (409, "last_manager")
    assert office.get(f"/users/{boss.id}").json()["permission_role"] == "manager"


def test_a_manager_demoted_a_moment_ago_can_change_nothing(
    session: Session, boss: UserAccount, aviv: UserAccount
) -> None:
    manager = employee_of(session, boss)  # read while still a manager
    with Session(get_engine()) as other:
        other.execute(
            text(
                "UPDATE employee SET permission_role = 'employee', is_operator = true "
                "WHERE id = :id"
            ),
            {"id": manager.id},
        )
        other.commit()

    with pytest.raises(NotAManagerError):
        accounts.block(session, manager, aviv)


def profile_of(employee: Employee, **changes: Any) -> employees.Profile:
    names = employees.Profile.__dataclass_fields__
    current = {name: getattr(employee, name) for name in names if name != "certifications"}
    grants = set(certifications.grants_of(employee))
    for flag, (tool_id, role) in FLAGS.items():
        if flag in changes:
            grants.discard(Grant(tool_id, role))
            if changes.pop(flag):
                grants.add(Grant(tool_id, role))
    return employees.Profile(**(current | {"certifications": frozenset(grants)} | changes))


def test_removing_a_certification_waits_for_an_assignment(
    session: Session, office: TestClient, boss: UserAccount, aviv: UserAccount
) -> None:
    shift = office.post("/shifts", json=NEW_SHIFT).json()
    manager, person = employee_of(session, boss), employee_of(session, aviv)
    slot = session.get_one(RosterSlot, shift["positions"][0]["slot_id"])
    assignments.assign(session, manager, slot, person)  # not committed yet

    def remove_it() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            account = other.get_one(UserAccount, aviv.id)
            target = other.get_one(Employee, account.employee_id)
            employees.update(
                other,
                other.get_one(Employee, boss.employee_id),
                account,
                profile_of(target, operator_2c=False),
                version=target.version,
            )

    # Without waiting, it would not see the assignment.
    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(remove_it).result()


def test_a_tool_change_waits_for_a_certification_change(
    session: Session, office: TestClient, boss: UserAccount, aviv: UserAccount
) -> None:
    shift = put_on_shift(office, aviv, session)
    manager, person = employee_of(session, boss), employee_of(session, aviv)
    employees.update(  # not committed yet
        session, manager, aviv, profile_of(person, operator_3b=False), version=person.version
    )

    def change_tool() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            row = other.get_one(ShiftDemand, shift["id"])
            shift_changes.change_shift(
                other,
                other.get_one(Employee, boss.employee_id),
                row,
                shift_changes.Details(
                    tool=other.get_one(Tool, TOOL_3B),
                    location=row.location,
                    report_at=row.report_at,
                    takeoff_at=row.takeoff_at,
                    landing_at=row.landing_at,
                    end_at=row.end_at,
                    operators=2,
                    technicians=2,
                ),
            )

    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(change_tool).result()


def test_everyone_reads_their_own_profile(anonymous_client: TestClient, aviv: UserAccount) -> None:
    assert anonymous_client.get("/me/profile").status_code == 401
    log_in(anonymous_client, "aviv")

    response = anonymous_client.get("/me/profile")

    assert response.status_code == 200
    assert response.json()["first_name"] == "aviv"
    assert response.json()["is_shift_manager"] is True
    assert "version" not in response.json()


@pytest.fixture
def anonymous_client(
    migrated_database: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        yield client


def test_a_waiting_signup_is_not_a_user(
    session: Session, office: TestClient, aviv: UserAccount
) -> None:
    pending = accounts.sign_up(
        session,
        first_name="New",
        last_name="Person",
        work_email="new@example.com",
        username="new",
        password=PASSWORD,
    )
    session.commit()

    for account_id in (pending.id, 999):
        assert code(office.get(f"/users/{account_id}")) == (404, "not_found")
