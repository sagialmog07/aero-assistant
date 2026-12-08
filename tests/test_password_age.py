"""Every user must replace a password that is older than PASSWORD_MAX_AGE_DAYS."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Employee, PermissionRole, UserAccount
from app.services.people.passwords import is_too_old
from tests.test_auth_api import (  # noqa: F401  (fixtures)
    PASSWORD,
    account,
    change_password,
    client,
    log_in,
)

NEW_PASSWORD = "Another-password!"


def age(session: Session, account: UserAccount, days: int) -> None:  # noqa: F811
    account.password_changed_at = datetime.now(UTC) - timedelta(days=days)
    session.commit()


@pytest.mark.parametrize(("days", "too_old"), [(179, False), (180, True), (400, True)])
def test_the_age_limit(days: int, too_old: bool) -> None:
    assert is_too_old(datetime.now(UTC) - timedelta(days=days), 180) is too_old


def test_zero_turns_the_limit_off() -> None:
    assert not is_too_old(datetime.now(UTC) - timedelta(days=5000), 0)


def test_an_old_password_allows_only_changing_it(
    client: TestClient,  # noqa: F811
    session: Session,
    account: UserAccount,  # noqa: F811
) -> None:
    age(session, account, 181)

    assert log_in(client).json() == {"must_change_password": True}
    assert client.get("/auth/me").json()["code"] == "password_change_required"
    assert client.get("/auth/devices").status_code == 403

    assert change_password(client, new=NEW_PASSWORD).status_code == 204
    assert client.get("/auth/me").status_code == 200
    assert log_in(client, password=NEW_PASSWORD).json() == {"must_change_password": False}


def test_it_also_stops_a_session_that_was_already_open(
    client: TestClient,  # noqa: F811
    session: Session,
    account: UserAccount,  # noqa: F811
) -> None:
    log_in(client)
    assert client.get("/auth/me").status_code == 200

    age(session, account, 181)

    assert client.get("/auth/me").json()["code"] == "password_change_required"


def test_managers_are_not_exempt(
    client: TestClient,  # noqa: F811
    session: Session,
    account: UserAccount,  # noqa: F811
) -> None:
    session.get_one(Employee, account.employee_id).permission_role = PermissionRole.MANAGER
    age(session, account, 181)

    assert log_in(client).json() == {"must_change_password": True}


def test_the_same_password_does_not_count_as_a_change(
    client: TestClient,  # noqa: F811
    session: Session,
    account: UserAccount,  # noqa: F811
) -> None:
    age(session, account, 181)
    log_in(client)

    refused = change_password(client, new=PASSWORD)

    assert refused.status_code == 422
    assert refused.json()["code"] == "weak_password"
    assert client.get("/auth/me").json()["code"] == "password_change_required"
