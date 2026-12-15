"""Add lodging to assignments

Revision ID: f7c2d9e4a1b6
Revises: e5b3a9d2c618
Create Date: 2026-12-16 11:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7c2d9e4a1b6"
down_revision: str | Sequence[str] | None = "e5b3a9d2c618"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "assignment",
        sa.Column("lodging", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("assignment", "lodging")
