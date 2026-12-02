import pytest

from app.config import get_settings


@pytest.mark.parametrize(
    "given",
    [
        "postgresql://user:pw@example:5432/db",
        "postgres://user:pw@example:5432/db",
        "postgresql+psycopg://user:pw@example:5432/db",
    ],
)
def test_database_url_is_read_from_environment(monkeypatch: pytest.MonkeyPatch, given: str) -> None:
    monkeypatch.setenv("DATABASE_URL", given)

    assert get_settings().database_url == "postgresql+psycopg://user:pw@example:5432/db"


def test_the_apps_address_comes_from_the_host_unless_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://x.onrender.com")
    monkeypatch.setitem(get_settings().model_config, "env_file", None)
    assert get_settings().app_origin == "https://x.onrender.com"

    monkeypatch.setenv("APP_ORIGIN", "https://crew.example.com")
    assert get_settings().app_origin == "https://crew.example.com"
