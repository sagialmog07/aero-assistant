from collections.abc import Iterator
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_NAME
from app.main import app
from app.models import DriverLicense, Employee, PermissionRole, UserAccount, UserSession
from app.services.people import accounts
from tests.factories import make_employee

PASSWORD = "Correct-horse"
NEW_PASSWORD = "Battery-staple"


@pytest.fixture
def account(session: Session) -> UserAccount:
    """An approved account for the user "dana"."""
    manager = make_employee(
        work_email="manager@example.com", permission_role=PermissionRole.MANAGER
    )
    session.add(manager)
    session.flush()
    account = accounts.sign_up(
        session,
        first_name="Dana",
        last_name="Levi",
        work_email="dana@example.com",
        username="dana",
        password=PASSWORD,
    )
    accounts.approve(
        session,
        manager,
        account,
        accounts.EmployeeDetails(
            permission_role=PermissionRole.EMPLOYEE,
            driver_license=DriverLicense.REGULAR,
            shifts_per_week=4,
            is_operator=True,
        ),
    )
    session.commit()
    return account


@pytest.fixture
def manager(session: Session, account: UserAccount) -> Employee:
    return session.get_one(Employee, account.approved_by_id)


def new_device() -> TestClient:
    # HTTPS, because the cookie is only sent over a secure connection.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(migrated_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    # Test the production setting, whatever a local .env file says.
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_device() as client:
        yield client


def log_in(client: TestClient, username: str = "dana", password: str = PASSWORD) -> Response:
    body = {"username": username, "password": password}
    response: Response = client.post("/auth/login", json=body)
    return response


def change_password(
    client: TestClient, current: str = PASSWORD, new: str = NEW_PASSWORD
) -> Response:
    body = {"current_password": current, "new_password": new}
    response: Response = client.post("/auth/change-password", json=body)
    return response


def test_log_in_and_ask_who_am_i(client: TestClient, account: UserAccount) -> None:
    response = log_in(client, username=" DANA ")

    assert response.status_code == 200
    assert response.json() == {"must_change_password": False}
    assert client.get("/auth/me").json() == {
        "username": "dana",
        "employee_id": account.employee_id,
        "first_name": "Dana",
        "last_name": "Levi",
        "permission_role": "employee",
        "agents_enabled": True,
    }


def test_the_cookie_is_protected(client: TestClient, account: UserAccount) -> None:
    cookie = log_in(client).headers["set-cookie"].lower()

    for attribute in ("httponly", "secure", "samesite=lax", "max-age=34560000"):
        assert attribute in cookie


def test_each_request_renews_the_cookie(client: TestClient, account: UserAccount) -> None:
    log_in(client)

    assert "max-age=34560000" in client.get("/auth/me").headers["set-cookie"].lower()


def test_only_a_hash_of_the_token_is_stored(
    session: Session, client: TestClient, account: UserAccount
) -> None:
    log_in(client)

    token = client.cookies[COOKIE_NAME]
    stored = session.query(UserSession).one().token_hash
    assert stored == sha256(token.encode()).hexdigest()
    assert token != stored


@pytest.mark.parametrize(
    ("username", "password"), [("dana", "Wrong-password"), ("nobody", PASSWORD)]
)
def test_wrong_username_and_wrong_password_look_the_same(
    session: Session, client: TestClient, account: UserAccount, username: str, password: str
) -> None:
    response = log_in(client, username, password)

    assert response.status_code == 401
    assert response.json() == {"code": "invalid_credentials"}
    assert "set-cookie" not in response.headers
    assert session.query(UserSession).count() == 0


@pytest.mark.parametrize(
    ("password", "code", "detail"),
    [
        (PASSWORD, 403, "pending_approval"),
        # Without the password, nobody learns that the account exists.
        ("Wrong-password", 401, "invalid_credentials"),
    ],
)
def test_a_pending_account_cannot_log_in(
    session: Session, client: TestClient, password: str, code: int, detail: str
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

    response = log_in(client, "new", password)

    assert (response.status_code, response.json()["code"]) == (code, detail)
    assert session.query(UserSession).count() == 0


@pytest.mark.parametrize("token", [None, "made-up-token"])
def test_requests_without_a_valid_session_are_refused(
    client: TestClient, token: str | None
) -> None:
    if token is not None:
        client.cookies.set(COOKIE_NAME, token)

    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/logout").status_code == 401
    assert change_password(client).status_code == 401


def test_log_out_cancels_the_session_at_once(client: TestClient, account: UserAccount) -> None:
    log_in(client)
    token = client.cookies[COOKIE_NAME]

    response = client.post("/auth/logout")

    assert response.status_code == 204
    # Exactly one instruction about the cookie: delete it.
    [instruction] = response.headers.get_list("set-cookie")
    assert "Max-Age=0" in instruction
    assert COOKIE_NAME not in client.cookies
    # A copy of the old cookie no longer works either.
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/auth/me").status_code == 401


def test_a_forged_log_out_from_another_site_is_refused(
    client: TestClient, account: UserAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The browser attaches the cookie, but labels the request with the site that sent it.
    monkeypatch.setenv("APP_ORIGIN", "https://aero.example.com")
    log_in(client)

    response = client.post("/auth/logout", headers={"Origin": "https://evil.example.com"})

    assert (response.status_code, response.json()) == (403, {"code": "cross_site_request"})
    assert client.get("/auth/me").status_code == 200  # still logged in


def test_log_out_leaves_other_devices_logged_in(client: TestClient, account: UserAccount) -> None:
    with new_device() as phone:
        log_in(client)
        log_in(phone)

        client.post("/auth/logout")

        assert phone.get("/auth/me").status_code == 200


def test_changing_the_password_logs_out_other_devices(
    client: TestClient, account: UserAccount
) -> None:
    with new_device() as phone:
        log_in(client)
        log_in(phone)

        assert change_password(client).status_code == 204

        assert client.get("/auth/me").status_code == 200
        assert phone.get("/auth/me").status_code == 401
        assert log_in(phone).status_code == 401
        assert log_in(phone, password=NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize(
    ("current", "new", "code", "detail"),
    [
        ("Wrong-password", NEW_PASSWORD, 400, "wrong_password"),
        (PASSWORD, "Short-1", 422, "weak_password"),
    ],
)
def test_a_refused_password_change(
    client: TestClient,
    account: UserAccount,
    current: str,
    new: str,
    code: int,
    detail: object,
) -> None:
    log_in(client)

    response = change_password(client, current, new)

    assert (response.status_code, response.json()["code"]) == (code, detail)
    assert log_in(client).status_code == 200  # the old password still works


def test_a_manager_reset_logs_the_user_out_everywhere(
    session: Session, client: TestClient, account: UserAccount, manager: Employee
) -> None:
    with new_device() as phone:
        log_in(client)
        log_in(phone)

        accounts.reset_password(session, manager, account, NEW_PASSWORD)
        session.commit()

        assert client.get("/auth/me").status_code == 401
        assert phone.get("/auth/me").status_code == 401


def test_a_temporary_password_allows_only_changing_it(
    session: Session, client: TestClient, account: UserAccount, manager: Employee
) -> None:
    accounts.reset_password(session, manager, account, NEW_PASSWORD)
    session.commit()

    assert log_in(client, password=NEW_PASSWORD).json() == {"must_change_password": True}
    blocked = client.get("/auth/me")
    assert (blocked.status_code, blocked.json()["code"]) == (403, "password_change_required")

    assert change_password(client, NEW_PASSWORD, "Another-one!").status_code == 204
    assert client.get("/auth/me").status_code == 200


def test_a_temporary_password_allows_logging_out(
    session: Session, client: TestClient, account: UserAccount, manager: Employee
) -> None:
    accounts.reset_password(session, manager, account, NEW_PASSWORD)
    session.commit()
    log_in(client, password=NEW_PASSWORD)

    assert client.post("/auth/logout").status_code == 204


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("token_hash = 'raw-token'", "token_hash_length"),
        ("account_id = 999", "fk_user_session_account_id"),
    ],
)
def test_database_rejects_bad_sessions(
    session: Session, client: TestClient, account: UserAccount, change: str, rule: str
) -> None:
    log_in(client)

    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE user_session SET {change}"))
