import pytest

from app.config import get_settings


def test_database_url_is_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@example:5432/db")

    assert get_settings().database_url == "postgresql://user:pw@example:5432/db"
