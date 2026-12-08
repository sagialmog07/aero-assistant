"""The smoke test run after a release passes a healthy site and catches a broken one."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from app.config import Settings
from app.serve import create_app
from scripts import smoke

# The tests run on a developer's machine, whose settings may open the API's description.
needs_docs_off = pytest.mark.skipif(
    Settings().docs_enabled, reason="this machine turned the docs on"
)


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("")
    (tmp_path / "index.html").write_text('<script src="/assets/app.js"></script>')
    return tmp_path


@pytest.fixture
def site(dist: Path, migrated_database: str) -> Iterator[TestClient]:
    with TestClient(create_app(dist)) as client:
        yield client


@needs_docs_off
def test_a_healthy_site_passes(site: TestClient) -> None:
    lines: list[str] = []

    assert smoke.check(site, lines.append) == []
    assert any(line.endswith("/api/health/db") for line in lines)


@needs_docs_off
def test_plain_http_that_is_not_redirected_is_reported(dist: Path, migrated_database: str) -> None:
    with TestClient(create_app(dist), base_url="https://testserver") as site:
        assert smoke.check(site, lambda line: None) == ["plain http is not sent to https"]


def test_a_missing_build_is_reported(dist: Path, migrated_database: str) -> None:
    (dist / "assets" / "app.js").unlink()

    with TestClient(create_app(dist)) as site:
        assert "the page's script does not load" in smoke.check(site, lambda line: None)


def test_an_open_unprotected_site_is_reported() -> None:
    def anything(request: Request) -> PlainTextResponse:
        return PlainTextResponse("hello", headers={"access-control-allow-origin": "*"})

    careless = TestClient(Starlette(routes=[Route("/{path:path}", anything)]))

    wrong = smoke.check(careless, lambda line: None)

    assert "/api/health does not answer ok" in wrong
    assert "the page has no content-security-policy header" in wrong
    assert "another site may read answers" in wrong
    assert "/api/docs is open" in wrong
    assert "/api/users answers without a login" in wrong


def test_an_address_is_required() -> None:
    assert smoke.main([]) == 2
    assert smoke.main(["aero-assistant-staging.onrender.com"]) == 2
