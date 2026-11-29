"""Limit desired shifts to seven

Revision ID: d48bab5f3e08
Revises: 58160724d496
Create Date: 2026-11-29

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d48bab5f3e08"
down_revision: str | Sequence[str] | None = "58160724d496"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Written by hand: Alembic does not detect new CHECK constraints.
    # An employee may ask for more than their contract, but at most one shift a day.
    op.create_check_constraint(
        op.f("ck_weekly_submission_desired_shifts_at_most_7"),
        "weekly_submission",
        "desired_shifts <= 7",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_weekly_submission_desired_shifts_at_most_7"), "weekly_submission")
