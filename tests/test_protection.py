"""The checks every request that changes data passes through (app/api/protection.py)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api import errors
from app.api.protection import MAX_BODY_BYTES, RequestProtection
from app.main import app

APP_ORIGIN = "https://aero.example.com"


@pytest.fixture(autouse=True)
def app_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    # Whatever a local .env file says.
    monkeypatch.setenv("APP_ORIGIN", APP_ORIGIN)


def _small_app() -> FastAPI:
    """Set up like app/main.py, with two requests that need no database."""
    small = FastAPI()
    small.add_middleware(RequestProtection)
    errors.install(small)

    @small.post("/change")
    @small.put("/change")
    @small.patch("/change")
    @small.delete("/change")
    async def change(request: Request) -> dict[str, bool]:
        await request.body()  # reading the body is where the size limit applies
        return {"changed": True}

    @small.get("/read")
    def read() -> dict[str, bool]:
        return {"read": True}

    return small


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(_small_app()) as client:
        yield client


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example.com"},
        # A sibling subdomain: SameSite=Lax would still send the cookie.
        {"Origin": "https://evil.aero.example.com"},
        {"Origin": "http://aero.example.com"},  # not HTTPS
        {"Origin": "null"},  # sandboxed frames
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        # Origin wins over a trusted-looking Sec-Fetch-Site.
        {"Origin": "https://evil.example.com", "Sec-Fetch-Site": "same-origin"},
    ],
)
def test_a_change_from_another_site_is_refused(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post("/change", headers=headers)

    assert (response.status_code, response.json()) == (403, {"code": "cross_site_request"})


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": APP_ORIGIN},
        {"Origin": "HTTPS://AERO.EXAMPLE.COM"},  # addresses ignore case
        {"Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "none"},  # typed or bookmarked
        {},  # not a browser, so no hijacked cookie
    ],
)
def test_a_change_from_this_app_is_allowed(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/change", headers=headers).status_code == 200


def test_a_trailing_slash_in_the_setting_does_not_matter(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ORIGIN", APP_ORIGIN + "/")

    assert client.post("/change", headers={"Origin": APP_ORIGIN}).status_code == 200


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_every_method_that_changes_data_is_checked(client: TestClient, method: str) -> None:
    response = client.request(method, "/change", headers={"Origin": "https://evil.example.com"})

    assert response.status_code == 403


def test_reading_from_another_site_is_not_refused(client: TestClient) -> None:
    # The browser does not let the other site see the answer, and reading changes nothing.
    response = client.get("/read", headers={"Origin": "https://evil.example.com"})

    assert response.status_code == 200


@pytest.mark.parametrize(
    "content_type",
    ["application/x-www-form-urlencoded", "multipart/form-data; boundary=x", "text/plain"],
)
def test_a_body_that_is_not_json_is_refused(client: TestClient, content_type: str) -> None:
    # These are the formats an HTML form on any website can send.
    response = client.post("/change", content=b"a=1", headers={"Content-Type": content_type})

    assert (response.status_code, response.json()) == (415, {"code": "json_required"})


def test_a_body_without_a_format_is_refused(client: TestClient) -> None:
    response = client.post("/change", content=b"{}")

    assert response.status_code == 415


@pytest.mark.parametrize("content_type", ["application/json", "Application/JSON; charset=utf-8"])
def test_a_json_body_is_allowed(client: TestClient, content_type: str) -> None:
    response = client.post("/change", content=b"{}", headers={"Content-Type": content_type})

    assert response.status_code == 200


def test_a_change_without_a_body_needs_no_format(client: TestClient) -> None:
    assert client.post("/change").status_code == 200


def test_the_real_app_limits_the_body_size(migrated_database: str) -> None:
    body = {"username": "dana", "password": "x" * MAX_BODY_BYTES}

    with TestClient(app) as client:
        response = client.post("/auth/login", json=body)

    assert (response.status_code, response.json()) == (413, {"code": "request_too_large"})


def test_a_body_sent_in_chunks_is_limited_too(client: TestClient) -> None:
    # A chunked body declares no size up front, so it is counted as it arrives.
    def chunks() -> Iterator[bytes]:
        for _ in range(MAX_BODY_BYTES // 1024 + 1):
            yield b" " * 1024

    response = client.post(
        "/change", content=chunks(), headers={"Content-Type": "application/json"}
    )

    assert (response.status_code, response.json()) == (413, {"code": "request_too_large"})


def test_a_declared_size_over_the_limit_is_refused_on_any_method(client: TestClient) -> None:
    headers = {"Content-Length": str(MAX_BODY_BYTES + 1)}

    response = client.get("/read", headers=headers)

    assert (response.status_code, response.json()) == (413, {"code": "request_too_large"})


def test_a_body_within_the_limit_is_allowed(client: TestClient) -> None:
    body = b'"' + b"x" * (MAX_BODY_BYTES - 2) + b'"'

    response = client.post("/change", content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 200
