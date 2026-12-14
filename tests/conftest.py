import os
from collections.abc import Callable, Iterator
from datetime import datetime

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from sqlalchemy import create_engine, event, make_url, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Vehicle, VehicleLicense
from tests.factories import SHIFT_CAR_ID

# Optional features are added while the app is imported, so this is set before any test
# imports it: whatever the local .env says, tests see the core app, and a feature's own
# tests add it themselves.
os.environ["SUGGESTIONS_ENABLED"] = "false"

LOCAL_HOSTS = {"localhost", "127.0.0.1"}

# With `pytest -n`, each worker process gets databases of its own, so that no test erases
# what another is reading. The names still end in "_test" (`check_safe_to_erase`).
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "")
if WORKER:
    _url = make_url(get_settings().test_database_url)
    _name = f"{(_url.database or '').removesuffix('_test')}_{WORKER}_test"
    os.environ["TEST_DATABASE_URL"] = _url.set(database=_name).render_as_string(hide_password=False)


@pytest.fixture(autouse=True)
def no_background_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run jobs themselves, whatever the local .env says."""
    monkeypatch.setenv("RUN_JOBS", "false")


@pytest.fixture(autouse=True)
def cheap_password_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real settings make each hash slow on purpose, and most tests create users.

    Same algorithm with the lowest cost, in tests only. `test_passwords.py` checks that
    the app itself keeps the recommended settings.
    """
    cheap = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    monkeypatch.setattr("app.services.people.passwords._hasher", cheap)


def check_safe_to_erase(url: str) -> None:
    """Refuse to erase anything that is not clearly a local test database."""
    parsed = make_url(url)
    if parsed.host not in LOCAL_HOSTS or not (parsed.database or "").endswith("_test"):
        # The URL itself is left out of the message because it contains a password.
        raise RuntimeError("TEST_DATABASE_URL must be a local database whose name ends in '_test'")


def recreate_database(url: str, *, template: str | None = None) -> None:
    """Drop the database and create it again, empty or as a copy of `template`."""
    check_safe_to_erase(url)
    name = make_url(url).database
    source = "" if template is None else f' TEMPLATE "{template}"'

    # A database cannot be dropped while connected to it, so connect to the built-in
    # "postgres" database. DROP and CREATE DATABASE cannot run inside a transaction.
    admin = create_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{name}"{source}'))
    admin.dispose()


def use_database(monkeypatch: pytest.MonkeyPatch, url: str) -> Iterator[str]:
    """Point the app at this database while a test runs."""
    monkeypatch.setenv("DATABASE_URL", url)
    # The engine is cached, so clear it before and after to avoid leaking between tests.
    get_engine.cache_clear()
    yield url
    get_engine().dispose()
    get_engine.cache_clear()


@pytest.fixture(scope="session")
def migrated_template() -> str:
    """The name of a database built by the real migrations, once per test run.

    Copying it is far faster than migrating again for every test. No test connects to it,
    because Postgres cannot copy a database that someone is connected to.
    """
    test_url = make_url(get_settings().test_database_url)
    name = f"{(test_url.database or '').removesuffix('_test')}_template_test"
    url = test_url.set(database=name).render_as_string(hide_password=False)
    recreate_database(url)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("DATABASE_URL", url)
        command.upgrade(Config("alembic.ini"), "head")
    return name


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Recreate the test database from nothing and point the app at it."""
    url = get_settings().test_database_url
    recreate_database(url)
    yield from use_database(monkeypatch, url)


@pytest.fixture
def migrated_database(monkeypatch: pytest.MonkeyPatch, migrated_template: str) -> Iterator[str]:
    """A test database built by the real migrations, the same way production is built."""
    url = get_settings().test_database_url
    recreate_database(url, template=migrated_template)
    yield from use_database(monkeypatch, url)


@pytest.fixture
def session(migrated_database: str) -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


@pytest.fixture
def shift_car(session: Session) -> Vehicle:
    """The saved vehicle that requests creating a shift name."""
    car = Vehicle(
        id=SHIFT_CAR_ID,
        name="shift car",
        plate_number="90-001",
        license_required=VehicleLicense.REGULAR,
    )
    session.add(car)
    session.commit()
    return car


@pytest.fixture
def set_now(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Fix what the app believes the current moment is."""

    def apply(moment: datetime) -> None:
        monkeypatch.setattr("app.local_time.now", lambda: moment)

    # Monday 28 December 2026: the weeks of 3 and 10 January are open to employees.
    apply(datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE))
    return apply


@pytest.fixture
def count_queries(migrated_database: str) -> Callable[[Callable[[], object]], int]:
    """How many statements the app sends to the database while something runs."""

    def count(action: Callable[[], object]) -> int:
        statements: list[str] = []

        def note(connection: object, cursor: object, statement: str, *rest: object) -> None:
            statements.append(statement)

        event.listen(get_engine(), "before_cursor_execute", note)
        try:
            action()
        finally:
            event.remove(get_engine(), "before_cursor_execute", note)
        return len(statements)

    return count
