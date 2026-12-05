"""Add tools

Revision ID: 0d6295c1350c
Revises: 12d095b555d4
Create Date: 2026-12-05 18:17:20.048484

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0d6295c1350c"
down_revision: str | Sequence[str] | None = "12d095b555d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    tool = op.create_table(
        "tool",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("color", sa.String(), nullable=False),
        sa.Column(
            "legacy_platform",
            sa.Enum("2c", "3b", name="legacy_platform", native_enum=False, create_constraint=True),
            nullable=True,
        ),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_by_id", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name=op.f("ck_tool_color_is_hex")),
        sa.CheckConstraint(
            "trim(name) <> '' AND char_length(name) <= 20", name=op.f("ck_tool_name_text")
        ),
        sa.CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name=op.f("ck_tool_retirement_records_who_and_when"),
        ),
        sa.ForeignKeyConstraint(
            ["retired_by_id"], ["employee.id"], name=op.f("fk_tool_retired_by_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool")),
        sa.UniqueConstraint("legacy_platform", name=op.f("uq_tool_legacy_platform")),
    )
    op.create_index(
        "uq_tool_name_lower_in_use",
        "tool",
        [sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("retired_at IS NULL"),
    )
    # The two platforms shifts already use, in the colors the week's columns show them.
    op.bulk_insert(
        tool,
        [
            {"name": "2C", "color": "#7c2d12", "legacy_platform": "2c", "version": 1},
            {"name": "3B", "color": "#ffb020", "legacy_platform": "3b", "version": 1},
        ],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "uq_tool_name_lower_in_use",
        table_name="tool",
        postgresql_where=sa.text("retired_at IS NULL"),
    )
    op.drop_table("tool")
