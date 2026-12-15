"""Personal agents (D22) are on unless AGENTS_ENABLED is turned off."""

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.serve import create_app
from tests.test_users_api import log_in, new_client, new_user

PAGE = "<!doctype html><title>Aero-Assistant</title>"
AGENT_ADDRESSES = [
    "/.well-known/oauth-authorization-server",
    "/.well-known/oauth-protected-resource",
]


@pytest.fixture
def site(tmp_path: Path) -> Iterator[TestClient]:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(PAGE)
    with TestClient(create_app(dist)) as client:  # `with` also starts what the app runs
        yield client


def test_agents_are_on_by_default(site: TestClient) -> None:
    for address in AGENT_ADDRESSES:
        response = site.get(address)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
    assert site.post("/mcp", json={}).status_code == 401  # asks for a token


def test_with_agents_off_their_addresses_are_not_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTS_ENABLED", "false")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(PAGE)

    with TestClient(create_app(dist)) as client:
        for address in AGENT_ADDRESSES:
            response = client.get(address)
            # Like any unknown address: the web page, never agent metadata.
            assert response.text == PAGE
        assert client.post("/mcp", json={}).status_code == 405
        assert client.post("/register", json={}).status_code == 405
        assert client.get("/api/health").json() == {"status": "ok"}


def _api_paths(agents_enabled: str) -> set[str]:
    code = "from app.main import app; import json; print(json.dumps(list(app.openapi()['paths'])))"
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "AGENTS_ENABLED": agents_enabled},
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parent.parent,
    )
    assert result.returncode == 0, result.stderr
    return set(json.loads(result.stdout.splitlines()[-1]))


def test_the_api_has_the_agent_requests_only_when_agents_are_on() -> None:
    def agent_paths(paths: set[str]) -> set[str]:
        return {path for path in paths if path.startswith(("/agents", "/agent-actions"))}

    assert agent_paths(_api_paths("true"))
    assert agent_paths(_api_paths("false")) == set()
    # Everything else is still there.
    assert "/auth/login" in _api_paths("false")


@pytest.mark.parametrize("setting", ["true", "false"])
def test_the_screens_are_told_whether_agents_are_on(
    session: Session, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    new_user(session, "dana")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("AGENTS_ENABLED", setting)

    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        me = client.get("/auth/me").json()

    assert me["agents_enabled"] is (setting == "true")
