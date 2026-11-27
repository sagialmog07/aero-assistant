import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.db import get_engine, get_session
from tests.conftest import check_safe_to_erase


def test_session_connects_to_postgres(empty_database: str) -> None:
    session = next(get_session())

    assert session.execute(text("SELECT 1")).scalar_one() == 1
    session.close()


def test_migrations_apply_on_an_empty_database(empty_database: str) -> None:
    assert inspect(get_engine()).get_table_names() == []

    command.upgrade(Config("alembic.ini"), "head")

    assert "employee" in inspect(get_engine()).get_table_names()


def test_migrations_can_be_reversed_and_applied_again(migrated_database: str) -> None:
    command.downgrade(Config("alembic.ini"), "base")
    assert inspect(get_engine()).get_table_names() == ["alembic_version"]

    command.upgrade(Config("alembic.ini"), "head")
    assert "employee" in inspect(get_engine()).get_table_names()


def test_models_and_migrations_match(migrated_database: str) -> None:
    # Fails if a table, column or index changed in a model without a migration.
    # Alembic does not compare CHECK constraints; test_employee.py covers those.
    command.check(Config("alembic.ini"))


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://aero:aero@localhost:5432/aero",  # development database
        "postgresql+psycopg://user:pw@db.example.com:5432/aero_test",  # remote server
    ],
)
def test_refuses_to_erase_a_non_test_database(url: str) -> None:
    with pytest.raises(RuntimeError):
        check_safe_to_erase(url)
