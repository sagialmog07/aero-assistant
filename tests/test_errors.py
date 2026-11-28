"""Every error has the same shape and reveals nothing internal (app/api/errors.py)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm.exc import StaleDataError

from app.api import errors
from app.api.errors import ApiError
from app.main import app


def _small_app() -> FastAPI:
    small = FastAPI()
    errors.install(small)

    @small.get("/refused")
    def refused() -> None:
        raise ApiError(409, "already_approved")

    @small.get("/refused-with-details")
    def refused_with_details() -> None:
        raise ApiError(422, "weak_password", {"problems": ["too short"]})

    @small.get("/stale")
    def stale() -> None:
        raise StaleDataError("UPDATE employee SET ... expected to update 1 row(s); 0 were matched")

    @small.get("/crash")
    def crash() -> None:
        raise RuntimeError("password=Secret-123 in SELECT * FROM user_account")

    return small


@pytest.fixture
def client() -> Iterator[TestClient]:
    # Answer with the 500 response instead of raising the error inside the test.
    with TestClient(_small_app(), raise_server_exceptions=False) as client:
        yield client


def test_a_refusal_has_a_code(client: TestClient) -> None:
    response = client.get("/refused")

    assert (response.status_code, response.json()) == (409, {"code": "already_approved"})


def test_a_refusal_may_carry_details(client: TestClient) -> None:
    response = client.get("/refused-with-details")

    assert response.json() == {"code": "weak_password", "details": {"problems": ["too short"]}}


def test_a_stale_write_is_a_conflict(client: TestClient) -> None:
    response = client.get("/stale")

    assert (response.status_code, response.json()) == (409, {"code": "stale_data"})


def test_a_crash_reveals_nothing(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    response = client.get("/crash")

    assert (response.status_code, response.json()) == (500, {"code": "server_error"})
    assert "Secret-123" not in response.text
    # The server log keeps what is needed to fix it.
    assert "unhandled error on GET /crash" in caplog.text


def test_an_unknown_address(client: TestClient) -> None:
    response = client.get("/nothing-here")

    assert (response.status_code, response.json()) == (404, {"code": "not_found"})


def test_a_wrong_method(client: TestClient) -> None:
    response = client.post("/refused")

    assert (response.status_code, response.json()) == (405, {"code": "method_not_allowed"})


def test_invalid_input_names_the_field_but_not_the_value() -> None:
    # The real app, so that its own validation goes through the same format.
    password = "Too-long-" * 200

    with TestClient(app) as client:
        response = client.post("/auth/login", json={"password": password})

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_input",
        "details": {
            "fields": [
                {"field": "body.username", "problem": "missing"},
                {"field": "body.password", "problem": "too_long"},
            ]
        },
    }
    assert "Too-long-" not in response.text
