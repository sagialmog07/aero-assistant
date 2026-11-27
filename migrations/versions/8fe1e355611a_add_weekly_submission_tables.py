"""Add weekly submission tables

Revision ID: 8fe1e355611a
Revises: b4088b454956
Create Date: 2026-11-27 16:35:03.325010

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8fe1e355611a"
down_revision: str | Sequence[str] | None = "b4088b454956"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "week_deadline",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("edit_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "EXTRACT(DOW FROM week_start) = 0", name=op.f("ck_week_deadline_week_starts_on_sunday")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_week_deadline")),
        sa.UniqueConstraint("week_start", name=op.f("uq_week_deadline_week_start")),
    )
    op.create_table(
        "weekly_submission",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("desired_shifts", sa.Integer(), nullable=True),
        sa.Column("manager_desired_shifts", sa.Integer(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "EXTRACT(DOW FROM week_start) = 0",
            name=op.f("ck_weekly_submission_week_starts_on_sunday"),
        ),
        sa.CheckConstraint(
            "desired_shifts >= 0", name=op.f("ck_weekly_submission_desired_shifts_not_negative")
        ),
        sa.CheckConstraint(
            "manager_desired_shifts >= 0",
            name=op.f("ck_weekly_submission_manager_desired_shifts_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employee.id"], name=op.f("fk_weekly_submission_employee_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weekly_submission")),
        sa.UniqueConstraint(
            "employee_id", "week_start", name=op.f("uq_weekly_submission_employee_id_week_start")
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("weekly_submission")
    op.drop_table("week_deadline")
