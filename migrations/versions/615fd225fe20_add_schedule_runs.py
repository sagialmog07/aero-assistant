"""Add schedule runs

Revision ID: 615fd225fe20
Revises: 3b9e51c7a2d4
Create Date: 2026-11-30 20:19:49.052351

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "615fd225fe20"
down_revision: str | Sequence[str] | None = "3b9e51c7a2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "schedule_run",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column(
            "algorithm",
            sa.Enum("greedy", name="algorithm", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("run_by_id", sa.Integer(), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filled_count", sa.Integer(), nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        sa.Column("timed_out", sa.Boolean(), nullable=False),
        sa.Column("missing", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "EXTRACT(DOW FROM week_start) = 0", name=op.f("ck_schedule_run_week_starts_on_sunday")
        ),
        sa.CheckConstraint(
            "filled_count >= 0", name=op.f("ck_schedule_run_filled_count_not_negative")
        ),
        sa.CheckConstraint(
            "missing_count >= 0", name=op.f("ck_schedule_run_missing_count_not_negative")
        ),
        sa.CheckConstraint("seed >= 0", name=op.f("ck_schedule_run_seed_not_negative")),
        sa.ForeignKeyConstraint(
            ["run_by_id"], ["employee.id"], name=op.f("fk_schedule_run_run_by_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schedule_run")),
    )
    op.create_index(
        op.f("ix_schedule_run_week_start"), "schedule_run", ["week_start"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_schedule_run_week_start"), table_name="schedule_run")
    op.drop_table("schedule_run")
