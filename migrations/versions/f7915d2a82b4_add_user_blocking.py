"""Add user blocking

Revision ID: f7915d2a82b4
Revises: 0f3cfc7035c4
Create Date: 2026-11-29 00:31:07.182633

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7915d2a82b4"
down_revision: str | Sequence[str] | None = "0f3cfc7035c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "user_account", sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("user_account", sa.Column("blocked_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_user_account_blocked_by_id_employee"),
        "user_account",
        "employee",
        ["blocked_by_id"],
        ["id"],
    )
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_user_account_block_records_who_and_when"),
        "user_account",
        "(blocked_at IS NULL) = (blocked_by_id IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_user_account_only_approved_blocked"),
        "user_account",
        "blocked_at IS NULL OR employee_id IS NOT NULL",
    )
    op.create_check_constraint(
        op.f("ck_user_account_cannot_block_self"), "user_account", "blocked_by_id <> employee_id"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_user_account_cannot_block_self"), "user_account")
    op.drop_constraint(op.f("ck_user_account_only_approved_blocked"), "user_account")
    op.drop_constraint(op.f("ck_user_account_block_records_who_and_when"), "user_account")
    op.drop_constraint(
        op.f("fk_user_account_blocked_by_id_employee"), "user_account", type_="foreignkey"
    )
    op.drop_column("user_account", "blocked_by_id")
    op.drop_column("user_account", "blocked_at")
