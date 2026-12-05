"""Add shift sequence type

Revision ID: 12d095b555d4
Revises: ffa660f854f5
Create Date: 2026-12-05 18:04:18.122259

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "12d095b555d4"
down_revision: str | Sequence[str] | None = "ffa660f854f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Shifts entered before this are air sequences, which the server default fills in.
    op.add_column(
        "shift_demand",
        sa.Column(
            "sequence_type",
            sa.Enum(
                "air", "ground", name="sequence_type", native_enum=False, create_constraint=True
            ),
            server_default="air",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("shift_demand", "sequence_type")
