"""Shifts use tools

Shifts, shift types and weekly priorities name a tool instead of a platform. Stored copies
of published weeks are not edited: the app still reads the platform they hold.

Revision ID: e62e4ea65581
Revises: ee06a6cf54f4
Create Date: 2026-12-05 18:43:58.157110

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e62e4ea65581"
down_revision: str | Sequence[str] | None = "ee06a6cf54f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Table, old column, new column.
COLUMNS = (
    ("shift_demand", "platform", "tool_id"),
    ("shift_type", "platform", "tool_id"),
    ("schedule_priority", "certification", "certification_tool_id"),
)
# The seeded tools, by id: the first two rows of the table.
BUILT_IN = ((1, "2c"), (2, "3b"))
PRIORITY_COLUMNS = ["week_start", "kind", "employee_id", "shift_demand_id", "day"]


def _fields_match_kind(certification: str) -> str:
    """Each kind of weekly priority fills exactly its own fields."""
    return (
        "(kind = 'person_on_shift' AND employee_id IS NOT NULL"
        f" AND shift_demand_id IS NOT NULL AND day IS NULL AND {certification} IS NULL"
        " AND count IS NULL)"
        " OR (kind = 'person_not_on_day' AND employee_id IS NOT NULL AND day IS NOT NULL"
        f" AND shift_demand_id IS NULL AND {certification} IS NULL AND count IS NULL)"
        " OR (kind = 'certified_on_shift' AND shift_demand_id IS NOT NULL"
        f" AND {certification} IS NOT NULL AND count BETWEEN 1 AND 10"
        " AND employee_id IS NULL AND day IS NULL)"
        " OR (kind = 'not_days_in_a_row' AND employee_id IS NOT NULL"
        " AND shift_demand_id IS NULL"
        f" AND day IS NULL AND {certification} IS NULL AND count IS NULL)"
    )


def _drop_priority_rules() -> None:
    """Both name the certification column."""
    op.drop_constraint(
        op.f("ck_schedule_priority_fields_match_kind"), "schedule_priority", type_="check"
    )
    op.drop_constraint(op.f("uq_schedule_priority_same_wish"), "schedule_priority", type_="unique")


def _add_priority_rules(certification: str) -> None:
    op.create_unique_constraint(
        op.f("uq_schedule_priority_same_wish"),
        "schedule_priority",
        [*PRIORITY_COLUMNS, certification],
        postgresql_nulls_not_distinct=True,
    )
    op.create_check_constraint(
        op.f("ck_schedule_priority_fields_match_kind"),
        "schedule_priority",
        _fields_match_kind(certification),
    )


def upgrade() -> None:
    """Upgrade schema."""
    _drop_priority_rules()
    op.drop_constraint(
        op.f("uq_shift_demand_joint_mission_id_platform"), "shift_demand", type_="unique"
    )
    for table, old, new in COLUMNS:
        op.add_column(table, sa.Column(new, sa.Integer(), nullable=True))
        op.execute(
            f"UPDATE {table} SET {new} = tool.id FROM tool "
            f"WHERE tool.legacy_platform = {table}.{old}"
        )
        # Dropping a column drops the CHECK on it alone.
        op.drop_column(table, old)
        op.create_foreign_key(op.f(f"fk_{table}_{new}_tool"), table, "tool", [new], ["id"])
    for table in ("shift_demand", "shift_type"):
        op.alter_column(table, "tool_id", nullable=False)
        op.create_index(op.f(f"ix_{table}_tool_id"), table, ["tool_id"])
    op.create_unique_constraint(
        op.f("uq_shift_demand_joint_mission_id_tool_id"),
        "shift_demand",
        ["joint_mission_id", "tool_id"],
    )
    _add_priority_rules("certification_tool_id")
    op.drop_column("tool", "legacy_platform")


def downgrade() -> None:
    """Downgrade schema. Fails, changing nothing, if anything uses a tool other than 2C
    and 3B: there would be no platform to give it.
    """
    op.add_column("tool", sa.Column("legacy_platform", sa.String(length=2), nullable=True))
    for tool_id, platform in BUILT_IN:
        op.execute(f"UPDATE tool SET legacy_platform = '{platform}' WHERE id = {tool_id}")
    op.create_unique_constraint(op.f("uq_tool_legacy_platform"), "tool", ["legacy_platform"])
    op.create_check_constraint(
        op.f("ck_tool_legacy_platform"), "tool", "legacy_platform IN ('2c', '3b')"
    )

    others = " UNION ALL ".join(
        f"SELECT 1 FROM {table} JOIN tool ON tool.id = {table}.{new} "
        "WHERE tool.legacy_platform IS NULL"
        for table, _, new in COLUMNS
    )
    op.execute(
        f"DO $$ BEGIN IF EXISTS ({others}) THEN "
        "RAISE EXCEPTION 'a tool other than 2C and 3B is in use'; END IF; END $$"
    )

    _drop_priority_rules()
    op.drop_constraint(
        op.f("uq_shift_demand_joint_mission_id_tool_id"), "shift_demand", type_="unique"
    )
    for table, old, new in COLUMNS:
        op.add_column(table, sa.Column(old, sa.String(length=2), nullable=True))
        op.execute(
            f"UPDATE {table} SET {old} = tool.legacy_platform FROM tool "
            f"WHERE tool.id = {table}.{new}"
        )
        # Its foreign key and index go with it.
        op.drop_column(table, new)
        name = "priority_certification" if old == "certification" else old
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, f"{old} IN ('2c', '3b')")
    for table in ("shift_demand", "shift_type"):
        op.alter_column(table, "platform", nullable=False)
    op.create_unique_constraint(
        op.f("uq_shift_demand_joint_mission_id_platform"),
        "shift_demand",
        ["joint_mission_id", "platform"],
    )
    _add_priority_rules("certification")
