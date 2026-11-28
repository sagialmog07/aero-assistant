"""Add user account table

Revision ID: 6db2a0b393ff
Revises: a06b63c4f63b
Create Date: 2026-11-27 17:46:46.467796

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6db2a0b393ff"
down_revision: str | Sequence[str] | None = "a06b63c4f63b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "user_account",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column(
            "must_change_password", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("requested_first_name", sa.String(), nullable=True),
        sa.Column("requested_last_name", sa.String(), nullable=True),
        sa.Column("requested_email", sa.String(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=True),
        sa.Column("approved_by_id", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "trim(requested_first_name) <> '' AND trim(requested_last_name) <> '' "
            "AND trim(requested_email) <> ''",
            name=op.f("ck_user_account_requested_details_not_blank"),
        ),
        sa.CheckConstraint("trim(username) <> ''", name=op.f("ck_user_account_username_not_blank")),
        sa.CheckConstraint(
            "(employee_id IS NULL AND requested_first_name IS NOT NULL "
            "AND requested_last_name IS NOT NULL AND requested_email IS NOT NULL "
            "AND approved_by_id IS NULL AND approved_at IS NULL) OR "
            "(employee_id IS NOT NULL AND requested_first_name IS NULL "
            "AND requested_last_name IS NULL AND requested_email IS NULL "
            "AND approved_at IS NOT NULL)",
            name=op.f("ck_user_account_pending_or_approved"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_id"],
            ["employee.id"],
            name=op.f("fk_user_account_approved_by_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employee.id"], name=op.f("fk_user_account_employee_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_account")),
        sa.UniqueConstraint("employee_id", name=op.f("uq_user_account_employee_id")),
    )
    op.create_index(
        "uq_user_account_requested_email_lower",
        "user_account",
        [sa.literal_column("lower(requested_email)")],
        unique=True,
    )
    op.create_index(
        "uq_user_account_username_lower",
        "user_account",
        [sa.literal_column("lower(username)")],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_user_account_username_lower", table_name="user_account")
    op.drop_index("uq_user_account_requested_email_lower", table_name="user_account")
    op.drop_table("user_account")
