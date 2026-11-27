from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine

LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def check_safe_to_erase(url: str) -> None:
    """Refuse to erase anything that is not clearly a local test database."""
    parsed = make_url(url)
    if parsed.host not in LOCAL_HOSTS or not (parsed.database or "").endswith("_test"):
        # The URL itself is left out of the message because it contains a password.
        raise RuntimeError("TEST_DATABASE_URL must be a local database whose name ends in '_test'")


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Recreate the test database from nothing and point the app at it."""
    url = get_settings().test_database_url
    check_safe_to_erase(url)
    name = make_url(url).database

    # A database cannot be dropped while connected to it, so connect to the built-in
    # "postgres" database. DROP and CREATE DATABASE cannot run inside a transaction.
    admin = create_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()

    monkeypatch.setenv("DATABASE_URL", url)
    # The engine is cached, so clear it before and after to avoid leaking between tests.
    get_engine.cache_clear()
    yield url
    get_engine().dispose()
    get_engine.cache_clear()


@pytest.fixture
def migrated_database(empty_database: str) -> str:
    """A test database built by the real migrations, the same way production is built."""
    command.upgrade(Config("alembic.ini"), "head")
    return empty_database


@pytest.fixture
def session(migrated_database: str) -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
