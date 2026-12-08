"""The user's devices: where they are logged in, and logging one of them out."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import UserAccount, UserSession
from app.services import devices
from app.services.people import accounts, sessions
from tests.test_users_api import PASSWORD, log_in, new_client, new_user

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)
WINDOWS_CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def dana(session: Session) -> UserAccount:
    return new_user(session, "dana")


@pytest.fixture
def noa(session: Session) -> UserAccount:
    return new_user(session, "noa")


def device(username: str, user_agent: str) -> TestClient:
    client = new_client()
    client.headers["User-Agent"] = user_agent
    assert log_in(client, username).status_code == 200
    return client


@pytest.fixture
def https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")


@pytest.fixture
def phone(https: None, dana: UserAccount) -> Iterator[TestClient]:
    with device("dana", IPHONE) as client:
        yield client


@pytest.fixture
def computer(phone: TestClient) -> Iterator[TestClient]:
    with device("dana", WINDOWS_CHROME) as client:
        yield client


def listed(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/auth/devices")
    assert response.status_code == 200
    entries: list[dict[str, Any]] = response.json()
    return entries


def other_device(client: TestClient) -> int:
    [entry] = [entry for entry in listed(client) if not entry["this_device"]]
    return int(entry["id"])


def test_lists_my_devices_and_marks_this_one(computer: TestClient) -> None:
    entries = listed(computer)

    assert [(e["browser"], e["system"], e["this_device"]) for e in entries] == [
        ("Chrome", "Windows", True),
        ("Safari", "iPhone", False),
    ]
    assert datetime.fromisoformat(entries[0]["logged_in_at"]) == NOW
    # Nothing that could be used to log in, and not the raw browser text.
    assert set(entries[0]) == {
        "id",
        "browser",
        "system",
        "logged_in_at",
        "last_used_at",
        "this_device",
    }


def test_logging_out_a_lost_phone_takes_effect_at_once(
    phone: TestClient, computer: TestClient
) -> None:
    response = computer.post(f"/auth/devices/{other_device(computer)}/logout")

    assert response.status_code == 204
    assert phone.get("/auth/me").status_code == 401
    assert computer.get("/auth/me").status_code == 200
    assert [entry["this_device"] for entry in listed(computer)] == [True]


def test_this_device_is_logged_out_with_the_logout_request(computer: TestClient) -> None:
    [mine] = [entry for entry in listed(computer) if entry["this_device"]]

    response = computer.post(f"/auth/devices/{mine['id']}/logout")

    assert (response.status_code, response.json()) == (400, {"code": "current_device"})
    assert computer.get("/auth/me").status_code == 200


def test_nobody_sees_or_logs_out_another_users_device(
    computer: TestClient, phone: TestClient, noa: UserAccount
) -> None:
    danas = [entry["id"] for entry in listed(computer)]
    with device("noa", IPHONE) as stranger:
        assert len(listed(stranger)) == 1

        response = stranger.post(f"/auth/devices/{danas[0]}/logout")

        # The same answer as for an id that does not exist.
        assert (response.status_code, response.json()) == (404, {"code": "not_found"})
        assert stranger.post("/auth/devices/999999/logout").json() == response.json()
    assert computer.get("/auth/me").status_code == 200
    assert phone.get("/auth/me").status_code == 200


def test_a_logged_out_device_cannot_be_logged_out_again(computer: TestClient) -> None:
    lost = other_device(computer)
    computer.post(f"/auth/devices/{lost}/logout")

    assert computer.post(f"/auth/devices/{lost}/logout").status_code == 404


@pytest.mark.parametrize(
    ("method", "path"), [("GET", "/auth/devices"), ("POST", "/auth/devices/1/logout")]
)
def test_needs_a_login(https: None, migrated_database: str, method: str, path: str) -> None:
    with new_client() as anonymous:
        assert anonymous.request(method, path).status_code == 401


def test_a_temporary_password_must_be_replaced_first(
    session: Session, computer: TestClient, dana: UserAccount
) -> None:
    dana.must_change_password = True
    session.commit()

    response = computer.get("/auth/devices")

    assert response.json() == {"code": "password_change_required"}


# "Last used"


def last_used(session: Session) -> datetime:
    session.expire_all()
    return session.scalars(select(UserSession.last_used_at)).one()


@pytest.mark.parametrize(
    ("later", "changes"),
    [(timedelta(minutes=59), False), (timedelta(hours=1), True), (timedelta(days=3), True)],
)
def test_last_use_is_noted_at_most_once_an_hour(
    session: Session,
    phone: TestClient,
    set_now: Callable[[datetime], None],
    later: timedelta,
    changes: bool,
) -> None:
    set_now(NOW + later)

    # A request that only reads still saves the time.
    assert phone.get("/auth/me").status_code == 200

    assert last_used(session) == (NOW + later if changes else NOW)


def test_a_refused_request_does_not_count_as_use(
    session: Session,
    phone: TestClient,
    dana: UserAccount,
    set_now: Callable[[datetime], None],
) -> None:
    dana.blocked_at, dana.blocked_by_id = NOW, new_user(session, "boss").employee_id
    session.commit()
    set_now(NOW + timedelta(days=1))
    query = select(UserSession.last_used_at).where(UserSession.account_id == dana.id)

    assert phone.get("/auth/me").status_code == 401

    session.expire_all()
    assert session.scalars(query).one() == NOW


def test_noting_the_time_does_not_revive_a_cancelled_session(
    session: Session, dana: UserAccount, set_now: Callable[[datetime], None]
) -> None:
    token = sessions.create_session(session, dana.id)
    session.commit()
    mine = sessions.find_session(session, token)
    assert mine is not None
    with Session(get_engine()) as elsewhere:
        accounts.change_password(
            elsewhere,
            elsewhere.get_one(UserAccount, dana.id),
            PASSWORD,
            "Battery-staple",
        )
        elsewhere.commit()
    set_now(NOW + timedelta(days=1))

    sessions.record_use(session, mine)
    session.commit()

    assert sessions.find_session(session, token) is None


# The database


def test_a_long_browser_text_is_cut(session: Session, dana: UserAccount) -> None:
    sessions.create_session(session, dana.id, "x" * 5000)

    stored = session.scalars(select(UserSession)).one()
    assert stored.user_agent == "x" * sessions.USER_AGENT_LENGTH


def test_the_database_limits_the_browser_text(session: Session, dana: UserAccount) -> None:
    sessions.create_session(session, dana.id)
    session.commit()

    with pytest.raises(IntegrityError, match="user_agent_length"):
        session.execute(text("UPDATE user_session SET user_agent = repeat('x', 301)"))


def test_existing_sessions_get_a_last_use_from_the_migration(empty_database: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "ec10a997871d")
    with get_engine().begin() as connection:
        account_id = connection.execute(
            text(
                "INSERT INTO user_account (username, password_hash, requested_first_name, "
                "requested_last_name, requested_email, version) "
                "VALUES ('old', 'hash', 'A', 'B', 'old@example.com', 1) RETURNING id"
            )
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO user_session (account_id, token_hash, created_at) "
                "VALUES (:account, repeat('a', 64), '2026-01-01 10:00+00')"
            ),
            {"account": account_id},
        )

    command.upgrade(config, "head")

    with get_engine().connect() as connection:
        same = connection.execute(
            text("SELECT last_used_at = created_at FROM user_session")
        ).scalar_one()
    assert same is True


# Describing a device


@pytest.mark.parametrize(
    ("user_agent", "browser", "system"),
    [
        (IPHONE, "Safari", "iPhone"),
        (WINDOWS_CHROME, "Chrome", "Windows"),
        (WINDOWS_CHROME + " Edg/131.0.0.0", "Edge", "Windows"),
        (
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36",
            "Chrome",
            "Android",
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.0; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Firefox",
            "Mac",
        ),
        ("curl/8.7.1", None, None),
        ("", None, None),
        (None, None, None),
    ],
)
def test_describes_common_devices(
    user_agent: str | None, browser: str | None, system: str | None
) -> None:
    assert devices.describe(user_agent) == devices.Device(browser=browser, system=system)
