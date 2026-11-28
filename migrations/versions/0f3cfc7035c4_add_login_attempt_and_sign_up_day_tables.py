"""Add login attempt and sign-up day tables

Revision ID: 0f3cfc7035c4
Revises: d0f30ffe349c
Create Date: 2026-11-29 00:15:27.967375

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0f3cfc7035c4"
down_revision: str | Sequence[str] | None = "d0f30ffe349c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "login_attempt",
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "failed_attempts >= 0", name=op.f("ck_login_attempt_failed_attempts_not_negative")
        ),
        sa.CheckConstraint(
            "username = lower(username)", name=op.f("ck_login_attempt_username_lower_case")
        ),
        sa.PrimaryKeyConstraint("username", name=op.f("pk_login_attempt")),
    )
    op.create_table(
        "signup_day",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("used", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("extra", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("extra >= 0", name=op.f("ck_signup_day_extra_not_negative")),
        sa.CheckConstraint("used >= 0", name=op.f("ck_signup_day_used_not_negative")),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_signup_day")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("signup_day")
    op.drop_table("login_attempt")
