"""Add shift details

Revision ID: ffa660f854f5
Revises: b18afb7769ae
Create Date: 2026-12-05 12:38:07.610584

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ffa660f854f5"
down_revision: str | Sequence[str] | None = "b18afb7769ae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEXTS = (
    ("shift_demand", "project_number", 20),
    ("shift_demand", "notes", 300),
    ("shift_vehicle", "note", 200),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shift_demand", sa.Column("project_number", sa.String(), nullable=True))
    op.add_column("shift_demand", sa.Column("notes", sa.String(), nullable=True))
    op.add_column("shift_vehicle", sa.Column("note", sa.String(), nullable=True))
    # Written by hand: Alembic does not detect new CHECK constraints.
    for table, column, length in TEXTS:
        op.create_check_constraint(
            op.f(f"ck_{table}_{column}_text"),
            table,
            f"char_length({column}) <= {length} AND trim({column}) <> ''",
        )


def downgrade() -> None:
    """Downgrade schema."""
    # Dropping a column drops its CHECK with it.
    op.drop_column("shift_vehicle", "note")
    op.drop_column("shift_demand", "notes")
    op.drop_column("shift_demand", "project_number")
