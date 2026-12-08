"""What only production needs: security headers, no API description, health, limits and logs."""

import json
import logging
import sys
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.client_address import client_address
from app.api.request_log import JsonLines, configure_logging, request_id
from app.config import Settings
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.main import app
from app.models import AddressAttempt
from app.serve import create_app
from app.services.limits import address_limit

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
SetNow = Callable[[datetime], None]


@pytest.fixture
def site(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>")
    return TestClient(create_app(tmp_path))


@pytest.fixture
def client(migrated_database: str, set_now: SetNow) -> Iterator[TestClient]:
    set_now(NOW)
    with TestClient(app) as client:
        yield client


def log_in(client: TestClient, number: int = 0) -> int:
    body = {"username": f"nobody{number}", "password": "wrong"}
    return int(client.post("/auth/login", json=body).status_code)


@pytest.mark.parametrize("address", ["/", "/login", "/api/health", "/api/nothing"])
def test_every_answer_carries_the_security_headers(site: TestClient, address: str) -> None:
    headers = site.get(address).headers

    assert headers["strict-transport-security"].startswith("max-age=31536000")
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert "script-src 'self';" in headers["content-security-policy"]


def test_api_answers_are_never_stored(site: TestClient) -> None:
    assert site.get("/api/health").headers["cache-control"] == "no-store"
    assert site.get("/login").headers["cache-control"] == "no-cache"


def test_the_api_description_is_off_by_default() -> None:
    assert Settings.model_fields["docs_enabled"].default is False


@pytest.mark.skipif(Settings().docs_enabled, reason="this machine turned the docs on")
def test_no_api_description_is_served(site: TestClient) -> None:
    for address in ["/api/docs", "/api/redoc", "/api/openapi.json"]:
        assert site.get(address).status_code == 404


def test_each_request_gets_its_own_id(site: TestClient) -> None:
    first = site.get("/api/health", headers={"X-Request-ID": "made-up"})
    second = site.get("/api/health")

    assert first.headers["x-request-id"] != "made-up"
    assert first.headers["x-request-id"] != second.headers["x-request-id"]


def test_a_request_is_logged_without_query_or_cookie(
    site: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.requests")
    site.get("/api/health?reason=wedding", headers={"Cookie": "aero_session=secret-token"})

    [record] = [r for r in caplog.records if r.name == "app.requests"]
    fields = record.__dict__["fields"]
    assert (fields["method"], fields["path"], fields["status"]) == ("GET", "/api/health", 200)
    line = JsonLines().format(record)
    assert "wedding" not in line and "secret-token" not in line


def test_a_logged_exception_shows_where_but_never_its_message() -> None:
    token = request_id.set("abc")
    try:
        raise ValueError("reason: wedding")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
        line = json.loads(JsonLines().format(record))
    finally:
        request_id.reset(token)

    assert line["exception"] == "ValueError"
    assert line["request_id"] == "abc"
    assert any("test_production.py" in frame for frame in line["where"])
    assert "wedding" not in json.dumps(line)


def test_the_servers_own_access_log_is_silenced() -> None:
    root, access = logging.getLogger(), logging.getLogger("uvicorn.access")
    before = (root.handlers[:], root.level, access.disabled)
    try:
        configure_logging()
        assert access.disabled
    finally:
        root.handlers, access.disabled = before[0], before[2]
        root.setLevel(before[1])


def test_database_errors_do_not_quote_saved_values(migrated_database: str) -> None:
    assert get_engine().hide_parameters


def test_the_database_check_answers(client: TestClient) -> None:
    assert client.get("/health/db").json() == {"status": "ok"}


def test_the_database_check_fails_when_the_database_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:x@127.0.0.1:1/none")
    get_engine.cache_clear()
    try:
        response = TestClient(app).get("/health/db")
    finally:
        get_engine.cache_clear()

    assert response.status_code == 503
    assert response.json() == {"code": "database_unavailable"}


def test_one_address_cannot_try_many_usernames(client: TestClient, set_now: SetNow) -> None:
    attempts = address_limit.LOGIN.attempts
    assert [log_in(client, n) for n in range(attempts)] == [401] * attempts

    refused = client.post("/auth/login", json={"username": "another", "password": "wrong"})
    assert refused.status_code == 429
    assert refused.json() == {"code": "too_many_attempts"}

    set_now(NOW + address_limit.LOGIN.window)
    assert log_in(client) == 401


def test_a_right_password_gives_its_attempt_back(client: TestClient, session: Session) -> None:
    from tests.test_users_api import PASSWORD, new_user

    new_user(session, "dana")
    for _ in range(address_limit.LOGIN.attempts + 5):
        response = client.post("/auth/login", json={"username": "dana", "password": PASSWORD})
        assert response.status_code == 200

    assert session.scalars(select(AddressAttempt.attempts)).all() == [0]


def test_one_address_cannot_sign_up_endlessly(client: TestClient) -> None:
    def sign_up(number: int) -> tuple[int, str | None]:
        body = {
            "first_name": "A",
            "last_name": "B",
            "work_email": f"p{number}@example.com",
            "username": f"person{number}",
            "password": "weak",  # refused attempts count too
            "accept_terms": True,
        }
        response = client.post("/auth/signup", json=body)
        return response.status_code, response.json().get("code")

    for number in range(address_limit.SIGNUP.attempts):
        assert sign_up(number) == (422, "weak_password")
    assert sign_up(99) == (429, "too_many_signups_here")


def test_old_addresses_are_forgotten(session: Session, set_now: SetNow) -> None:
    set_now(NOW)
    address_limit.count(session, address_limit.LOGIN, "10.0.0.1")
    set_now(NOW + timedelta(hours=1))
    address_limit.count(session, address_limit.LOGIN, "10.0.0.2")

    assert session.scalars(select(AddressAttempt.address)).all() == ["10.0.0.2"]


def request_from(peer: str, forwarded: str | None = None) -> Request:
    headers = [] if forwarded is None else [(b"x-forwarded-for", forwarded.encode())]
    return Request({"type": "http", "headers": headers, "client": (peer, 1)})


@pytest.mark.parametrize(
    ("hops", "forwarded", "expected"),
    [
        ("0", "1.1.1.1", "9.9.9.9"),  # no proxy: the header is only a claim
        ("1", "6.6.6.6, 1.1.1.1", "1.1.1.1"),  # the client wrote the first entry itself
        ("2", "6.6.6.6, 1.1.1.1, 2.2.2.2", "1.1.1.1"),
        ("2", "1.1.1.1", "9.9.9.9"),  # fewer entries than proxies: trust none
        ("1", None, "9.9.9.9"),
        ("1", "2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
    ],
)
def test_only_entries_added_by_trusted_proxies_are_believed(
    monkeypatch: pytest.MonkeyPatch, hops: str, forwarded: str | None, expected: str
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", hops)

    assert client_address(request_from("9.9.9.9", forwarded)) == expected
