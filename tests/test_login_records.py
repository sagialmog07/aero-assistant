"""The record of logins: what is written, what is not, who may read it, and how it is kept."""

from collections.abc import Callable, Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, LoginRecord, PermissionRole, UserAccount
from app.services import cleanup, login_records
from app.services.limits import address_limit, login_limit
from app.services.login_records import Outcome
from app.services.people import accounts, auth
from app.services.people.permissions import NotAManagerError
from tests.test_users_api import PASSWORD, log_in, new_client, new_user

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)
BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/605.1"


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def dana(session: Session) -> UserAccount:
    return new_user(session, "dana", operator_2c=True)


@pytest.fixture
def boss(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


def stored(session: Session) -> list[LoginRecord]:
    session.expire_all()
    return list(session.scalars(select(LoginRecord).order_by(LoginRecord.id)))


def outcomes(session: Session) -> list[str]:
    return [row.outcome for row in stored(session)]


def fail_login(session: Session, username: str, password: str = "Wrong-password-1!") -> None:
    with pytest.raises(auth.InvalidCredentialsError):
        auth.login(session, username, password, BROWSER)


# What is written


def test_a_login_is_recorded_with_who_and_which_browser(
    session: Session, dana: UserAccount
) -> None:
    auth.login(session, "dana", PASSWORD, BROWSER)
    session.commit()

    (row,) = stored(session)
    assert (row.outcome, row.account_id, row.username) == (Outcome.SUCCESS, dana.id, "dana")
    assert row.user_agent == BROWSER
    assert row.at is not None


def test_a_wrong_password_is_recorded_though_the_login_fails(
    session: Session, dana: UserAccount
) -> None:
    fail_login(session, "dana")

    (row,) = stored(session)
    assert (row.outcome, row.account_id, row.username) == (Outcome.WRONG_PASSWORD, dana.id, "dana")


def test_the_username_is_the_accounts_not_what_was_typed(
    session: Session, dana: UserAccount
) -> None:
    fail_login(session, "  DANA ")

    assert [row.username for row in stored(session)] == ["dana"]


def test_an_unknown_user_is_recorded_without_what_was_typed(session: Session) -> None:
    # People sometimes type their password into the username field.
    fail_login(session, "Hunter2-secret-typed-here")

    (row,) = stored(session)
    assert (row.outcome, row.account_id, row.username) == (Outcome.UNKNOWN_USER, None, None)
    everything = session.execute(text("SELECT login_record::text FROM login_record")).scalar_one()
    assert "Hunter2" not in everything


def test_a_blocked_account_is_recorded_as_blocked(
    session: Session, dana: UserAccount, boss: UserAccount
) -> None:
    dana.blocked_at, dana.blocked_by_id = NOW, boss.employee_id
    session.commit()

    with pytest.raises(auth.BlockedAccountError):
        auth.login(session, "dana", PASSWORD, BROWSER)

    assert outcomes(session) == [Outcome.BLOCKED]


def test_a_deactivated_person_is_recorded_as_deactivated(
    session: Session, dana: UserAccount, boss: UserAccount
) -> None:
    assert dana.employee_id is not None
    person = session.get_one(Employee, dana.employee_id)
    person.deactivated_at, person.deactivated_by_id = NOW, boss.employee_id
    session.commit()

    with pytest.raises(auth.DeactivatedAccountError):
        auth.login(session, "dana", PASSWORD, BROWSER)

    assert outcomes(session) == [Outcome.DEACTIVATED]


def test_a_pending_sign_up_is_recorded_as_pending(session: Session) -> None:
    accounts.sign_up(
        session,
        first_name="New",
        last_name="Person",
        work_email="new@example.com",
        username="new",
        password=PASSWORD,
    )
    session.commit()

    with pytest.raises(auth.PendingAccountError):
        auth.login(session, "new", PASSWORD, BROWSER)

    assert outcomes(session) == [Outcome.PENDING]


def test_a_long_browser_name_is_cut(session: Session, dana: UserAccount) -> None:
    auth.login(session, "dana", PASSWORD, "x" * 1000)
    session.commit()

    (row,) = stored(session)
    assert row.user_agent is not None and len(row.user_agent) == 300


def test_a_login_that_is_not_committed_leaves_no_record(
    session: Session, dana: UserAccount
) -> None:
    # The record and the session are saved together or not at all.
    auth.login(session, "dana", PASSWORD, BROWSER)
    session.rollback()

    assert stored(session) == []


# What is not written


def test_attempts_turned_away_by_the_lock_are_not_recorded(
    session: Session, dana: UserAccount
) -> None:
    for _ in range(login_limit.MAX_ATTEMPTS):
        fail_login(session, "dana")
    assert len(stored(session)) == login_limit.MAX_ATTEMPTS

    for _ in range(3):
        with pytest.raises(login_limit.LoginLockedError):
            auth.login(session, "dana", PASSWORD, BROWSER)

    # Otherwise anyone could fill the table by knocking on a locked user.
    assert len(stored(session)) == login_limit.MAX_ATTEMPTS


def test_attempts_turned_away_by_the_address_limit_are_not_recorded(
    session: Session, dana: UserAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        address_limit, "LOGIN", address_limit.Limit("login", 1, address_limit.LOGIN.window)
    )
    with new_client() as client:
        first = log_in(client, "dana", "Wrong-password-1!")
        second = log_in(client, "dana", "Wrong-password-1!")

    assert (first.status_code, second.status_code) == (401, 429)
    assert outcomes(session) == [Outcome.WRONG_PASSWORD]


def test_the_record_has_no_network_address_or_password(session: Session, dana: UserAccount) -> None:
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200

    columns = session.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = 'login_record'")
    ).scalars()
    assert sorted(columns) == ["account_id", "at", "id", "outcome", "user_agent", "username"]
    everything = session.execute(text("SELECT login_record::text FROM login_record")).scalar_one()
    assert PASSWORD not in everything


# How it is kept


def test_a_record_cannot_be_changed(session: Session, dana: UserAccount) -> None:
    fail_login(session, "dana")

    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("UPDATE login_record SET outcome = 'success'"))
    session.rollback()


def test_a_recent_record_cannot_be_deleted_or_truncated(
    session: Session, dana: UserAccount
) -> None:
    fail_login(session, "dana")

    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("DELETE FROM login_record"))
    session.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("TRUNCATE login_record"))
    session.rollback()
    assert len(stored(session)) == 1


def test_a_record_stays_when_its_account_is_deleted(session: Session, dana: UserAccount) -> None:
    fail_login(session, "dana")

    session.delete(dana)
    session.commit()

    (row,) = stored(session)
    assert row.username == "dana"


def test_the_nightly_cleanup_removes_only_records_older_than_two_years(
    session: Session, dana: UserAccount
) -> None:
    fail_login(session, "dana")
    session.execute(
        text(
            "INSERT INTO login_record (at, outcome, username) "
            "VALUES (now() - interval '2 years 1 day', 'success', 'old'), "
            "(now() - interval '1 year 11 months', 'success', 'recent')"
        )
    )
    session.commit()

    removed = cleanup.remove_old_data(session)
    session.commit()

    assert removed["login records"] == 1
    assert sorted(str(row.username) for row in stored(session)) == ["dana", "recent"]


# Reading it


@pytest.fixture
def office(boss: UserAccount, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def test_a_manager_reads_the_records_newest_first(
    session: Session, office: TestClient, dana: UserAccount
) -> None:
    fail_login(session, "dana")
    auth.login(session, "dana", PASSWORD, BROWSER)
    session.commit()

    page = office.get("/login-records").json()

    # The manager's own login is the oldest.
    assert [(e["username"], e["outcome"]) for e in page["entries"]] == [
        ("dana", "success"),
        ("dana", "wrong_password"),
        ("boss", "success"),
    ]
    assert page["entries"][0]["user_agent"] == BROWSER
    assert page["next_older_than_id"] is None
    assert set(page["entries"][0]) == {"id", "at", "username", "outcome", "user_agent"}


def test_the_records_come_in_pages(session: Session, office: TestClient) -> None:
    for _ in range(3):
        fail_login(session, "nobody")

    first = office.get("/login-records", params={"limit": 2}).json()
    second = office.get(
        "/login-records", params={"limit": 2, "older_than_id": first["next_older_than_id"]}
    ).json()

    assert [e["outcome"] for e in first["entries"] + second["entries"]] == [
        "unknown_user",
        "unknown_user",
        "unknown_user",
        "success",
    ]
    assert second["next_older_than_id"] is None


def test_the_records_can_be_filtered_by_user_and_outcome(
    session: Session, office: TestClient, dana: UserAccount
) -> None:
    fail_login(session, "dana")
    fail_login(session, "nobody")

    by_user = office.get("/login-records", params={"username": "DANA "}).json()["entries"]
    by_outcome = office.get("/login-records", params={"outcome": "unknown_user"}).json()["entries"]

    assert [e["outcome"] for e in by_user] == ["wrong_password"]
    assert [e["outcome"] for e in by_outcome] == ["unknown_user"]


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"username": ""}, {"username": "x" * 101}, {"outcome": "bad"}],
)
def test_the_inputs_are_limited(office: TestClient, params: dict[str, object]) -> None:
    assert office.get("/login-records", params=params).status_code == 422  # type: ignore[arg-type]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_no_request_changes_the_records(office: TestClient, method: str) -> None:
    assert office.request(method, "/login-records").status_code == 405


def test_a_worker_cannot_read_the_records(session: Session, dana: UserAccount) -> None:
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        response = client.get("/login-records")

    assert response.status_code == 403


def test_nobody_logged_out_can_read_the_records(session: Session) -> None:
    with new_client() as client:
        assert client.get("/login-records").status_code == 401


def test_the_service_checks_permission_too(session: Session, dana: UserAccount) -> None:
    assert dana.employee_id is not None
    with pytest.raises(NotAManagerError):
        login_records.records(session, session.get_one(Employee, dana.employee_id), limit=10)
