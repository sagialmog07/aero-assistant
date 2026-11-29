"""Add session device and last use

Revision ID: ef53bb5d727e
Revises: ec10a997871d
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ef53bb5d727e"
down_revision: str | Sequence[str] | None = "ec10a997871d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Written by hand: a required column needs a value for the sessions that already exist.
    # So it is added empty, filled, and only then made required.
    op.add_column(
        "user_session", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE user_session SET last_used_at = created_at")
    op.alter_column("user_session", "last_used_at", nullable=False)
    op.add_column("user_session", sa.Column("user_agent", sa.String(), nullable=True))
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_user_session_user_agent_length"), "user_session", "length(user_agent) <= 300"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_user_session_user_agent_length"), "user_session")
    op.drop_column("user_session", "user_agent")
    op.drop_column("user_session", "last_used_at")
