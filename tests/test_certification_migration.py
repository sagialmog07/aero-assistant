"""The move from four certification flags to a row per tool and job role keeps everyone's."""

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import get_engine

BEFORE = "0d6295c1350c"
ROWS = (
    "SELECT t.name, c.job_role FROM certification c JOIN tool t ON t.id = c.tool_id "
    "ORDER BY t.name, c.job_role"
)


def test_the_old_flags_become_rows_and_come_back(empty_database: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, BEFORE)
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "INSERT INTO employee (first_name, last_name, work_email, permission_role, "
                "driver_license, shifts_per_week, is_operator, is_technician, operator_2c, "
                "technician_3b, version) VALUES ('a', 'b', 'a@example.com', 'employee', "
                "'c1', 4, true, true, true, true, 1)"
            )
        )

    command.upgrade(config, "head")

    with get_engine().connect() as connection:
        assert [tuple(row) for row in connection.execute(text(ROWS))] == [
            ("2C", "operator"),
            ("3B", "technician"),
        ]

    command.downgrade(config, BEFORE)

    with get_engine().connect() as connection:
        flags = "SELECT operator_2c, operator_3b, technician_2c, technician_3b FROM employee"
        assert tuple(connection.execute(text(flags)).one()) == (True, False, False, True)
