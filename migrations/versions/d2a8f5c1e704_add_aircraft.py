"""Add aircraft

Revision ID: d2a8f5c1e704
Revises: c7e1d4a2b9f3
Create Date: 2026-12-15 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d2a8f5c1e704"
down_revision: str | Sequence[str] | None = "c7e1d4a2b9f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "aircraft",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tool_id", sa.Integer(), nullable=False),
        sa.Column("tail_number", sa.String(), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_by_id", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "trim(tail_number) <> '' AND char_length(tail_number) <= 20",
            name=op.f("ck_aircraft_tail_number_text"),
        ),
        sa.CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name=op.f("ck_aircraft_retirement_records_who_and_when"),
        ),
        sa.ForeignKeyConstraint(
            ["retired_by_id"], ["employee.id"], name=op.f("fk_aircraft_retired_by_id_employee")
        ),
        sa.ForeignKeyConstraint(["tool_id"], ["tool.id"], name=op.f("fk_aircraft_tool_id_tool")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_aircraft")),
    )
    op.create_index(op.f("ix_aircraft_tool_id"), "aircraft", ["tool_id"], unique=False)
    op.create_index(
        "uq_aircraft_tail_number_lower",
        "aircraft",
        [sa.literal_column("lower(tail_number)")],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("aircraft")
