"""The move from platforms to tools keeps what every shift and shift type flies with."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import get_engine

BEFORE = "ee06a6cf54f4"
SHIFT = (
    "INSERT INTO shift_demand (location, report_at, takeoff_at, landing_at, end_at, version, "
    "platform) VALUES ('base', '2027-01-12 08:00+02', '2027-01-12 09:00+02', "
    "'2027-01-12 14:00+02', '2027-01-12 16:00+02', 1, '3b')"
)
TYPE = (
    "INSERT INTO shift_type (name, operators_required, technicians_required, version, platform) "
    "VALUES ('netz', 1, 1, 1, '2c')"
)


def run(statement: str) -> None:
    with get_engine().begin() as connection:
        connection.execute(text(statement))


def one(statement: str) -> str:
    with get_engine().connect() as connection:
        return str(connection.execute(text(statement)).scalar_one())


def test_platforms_become_tools_and_come_back(empty_database: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, BEFORE)
    run(SHIFT)
    run(TYPE)

    command.upgrade(config, "head")

    for table, name in (("shift_demand", "3B"), ("shift_type", "2C")):
        assert one(f"SELECT t.name FROM {table} s JOIN tool t ON t.id = s.tool_id") == name

    command.downgrade(config, BEFORE)

    assert one("SELECT platform FROM shift_demand") == "3b"
    assert one("SELECT platform FROM shift_type") == "2c"


def test_going_back_is_refused_while_another_tool_is_used(empty_database: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    run("INSERT INTO tool (name, color, version) VALUES ('Heron', '#1c7ed6', 1)")
    run(
        "INSERT INTO shift_type (name, operators_required, technicians_required, version, "
        "tool_id) SELECT 'netz', 1, 1, 1, id FROM tool WHERE name = 'Heron'"
    )

    with pytest.raises(DBAPIError, match="other than 2C and 3B"):
        command.downgrade(config, BEFORE)

    assert one("SELECT count(*) FROM shift_type WHERE tool_id IS NOT NULL") == "1"
