"""The release step: the app's database role may read and write data, and nothing more."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.exc import ProgrammingError

from app.release import UnsafeRoleError, main, prepare_app_role
from tests.conftest import WORKER

# Roles are shared by every database of the server, so each parallel worker has its own.
ROLE = f"aero_app_release_{WORKER}test"
# A quote and a percent sign: both must survive being put into the statement.
PASSWORD = "p'ss-100%-Long-enough"


@pytest.fixture
def owner(migrated_database: str) -> Iterator[str]:
    """Roles belong to the whole server, so the test's role is removed afterwards."""
    yield migrated_database
    engine = create_engine(migrated_database)
    with engine.begin() as connection:
        if connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}):
            connection.execute(text(f"DROP OWNED BY {ROLE}"))
            connection.execute(text(f"DROP ROLE {ROLE}"))
    engine.dispose()


def app_url(owner_url: str, password: str = PASSWORD) -> str:
    url = make_url(owner_url).set(username=ROLE, password=password)
    return url.render_as_string(hide_password=False)


def run(engine: Engine, statement: str) -> None:
    with engine.begin() as connection:
        connection.execute(text(statement))


@pytest.fixture
def as_app(owner: str) -> Iterator[Engine]:
    assert prepare_app_role(owner, app_url(owner))
    engine = create_engine(app_url(owner))
    yield engine
    engine.dispose()


def test_the_app_role_reads_and_writes_data(as_app: Engine) -> None:
    run(as_app, "INSERT INTO signup_day (day, used) VALUES ('2027-01-04', 1)")
    run(as_app, "UPDATE signup_day SET used = 2")
    run(as_app, "SELECT * FROM audit_log")
    run(as_app, "DELETE FROM signup_day")


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE intruder (id int)",
        "ALTER TABLE employee ADD COLUMN extra int",
        "DROP TABLE signup_day",
        "TRUNCATE audit_log",
        "ALTER TABLE audit_log DISABLE TRIGGER ALL",
        "UPDATE alembic_version SET version_num = 'x'",
        "CREATE ROLE another",
    ],
)
def test_the_app_role_cannot_change_the_schema(as_app: Engine, statement: str) -> None:
    with pytest.raises(ProgrammingError):
        run(as_app, statement)


def test_tables_of_later_migrations_are_covered(owner: str, as_app: Engine) -> None:
    engine = create_engine(owner)
    run(engine, "CREATE TABLE later (id serial PRIMARY KEY)")
    engine.dispose()

    run(as_app, "INSERT INTO later DEFAULT VALUES")


def test_a_second_release_changes_the_password(owner: str) -> None:
    prepare_app_role(owner, app_url(owner))
    prepare_app_role(owner, app_url(owner, "Another-long-password-1"))

    engine = create_engine(app_url(owner, "Another-long-password-1"))
    run(engine, "SELECT 1")
    engine.dispose()


def test_a_role_that_can_do_more_is_refused(owner: str) -> None:
    prepare_app_role(owner, app_url(owner))
    engine = create_engine(owner)
    run(engine, f"ALTER ROLE {ROLE} CREATEDB")
    engine.dispose()

    with pytest.raises(UnsafeRoleError):
        prepare_app_role(owner, app_url(owner))


def test_one_user_for_both_needs_no_role(owner: str) -> None:
    assert not prepare_app_role(owner, owner)


def test_the_release_never_prints_the_password(
    owner: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MIGRATION_DATABASE_URL", owner)
    monkeypatch.setenv("DATABASE_URL", app_url(owner))
    assert main() == 0

    def broken(*args: object) -> bool:
        raise RuntimeError(PASSWORD)

    monkeypatch.setattr("app.release.prepare_app_role", broken)
    assert main() == 1
    printed = capsys.readouterr()
    assert PASSWORD not in printed.out + printed.err
