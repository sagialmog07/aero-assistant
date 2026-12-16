"""Add serviceable to aircraft

Revision ID: c8f3a1d5e072
Revises: b6e2c8d4f913
Create Date: 2026-12-16 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8f3a1d5e072"
down_revision: str | Sequence[str] | None = "b6e2c8d4f913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "aircraft",
        sa.Column("serviceable", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("aircraft", "serviceable")
