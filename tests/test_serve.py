"""The production entry point: API under /api, the built frontend everywhere else."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.serve import create_app

PAGE = "<!doctype html><title>Aero-Assistant</title>"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(PAGE)
    (dist / "sw.js").write_text("// service worker")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside the web folder")
    return TestClient(create_app(dist))


def test_the_api_lives_under_api(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_an_unknown_api_address_is_an_api_error_not_the_page(client: TestClient) -> None:
    response = client.get("/api/nothing-here")
    assert response.status_code == 404
    assert response.json() == {"code": "not_found"}


@pytest.mark.parametrize("address", ["/", "/login", "/weeks/current/plan"])
def test_page_addresses_return_the_page(client: TestClient, address: str) -> None:
    response = client.get(address)
    assert response.status_code == 200
    assert response.text == PAGE
    assert response.headers["cache-control"] == "no-cache"


def test_built_assets_are_cached_for_good(client: TestClient) -> None:
    response = client.get("/assets/index-abc123.js")
    assert response.text == "console.log(1)"
    assert "immutable" in response.headers["cache-control"]


def test_the_service_worker_is_checked_every_time(client: TestClient) -> None:
    assert client.get("/sw.js").headers["cache-control"] == "no-cache"


def test_a_missing_asset_is_not_answered_with_the_page(client: TestClient) -> None:
    assert client.get("/assets/index-old999.js").status_code == 404


def test_files_outside_the_web_folder_are_not_served(client: TestClient) -> None:
    for address in ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"]:
        assert "outside the web folder" not in client.get(address).text


def test_the_forged_request_check_still_applies_under_api(client: TestClient) -> None:
    response = client.post("/api/auth/logout", headers={"Origin": "https://evil.example.com"})
    assert response.status_code == 403
    assert response.json() == {"code": "cross_site_request"}
    own = client.post(
        "/api/auth/login", headers={"Origin": get_settings().app_origin}, content="x=1"
    )
    assert own.json() == {"code": "json_required"}
