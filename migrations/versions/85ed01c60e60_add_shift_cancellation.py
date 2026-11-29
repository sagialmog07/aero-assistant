"""Add shift cancellation

Revision ID: 85ed01c60e60
Revises: d48bab5f3e08
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "85ed01c60e60"
down_revision: str | Sequence[str] | None = "d48bab5f3e08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "cancelled_assignment",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shift_demand_id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column(
            "job_role",
            sa.Enum(
                "operator", "technician", name="job_role", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "position >= 1", name=op.f("ck_cancelled_assignment_position_at_least_one")
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employee.id"],
            name=op.f("fk_cancelled_assignment_employee_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["shift_demand_id"],
            ["shift_demand.id"],
            name=op.f("fk_cancelled_assignment_shift_demand_id_shift_demand"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cancelled_assignment")),
        sa.UniqueConstraint(
            "shift_demand_id",
            "job_role",
            "position",
            name=op.f("uq_cancelled_assignment_shift_demand_id_job_role_position"),
        ),
    )
    op.create_index(
        op.f("ix_cancelled_assignment_shift_demand_id"),
        "cancelled_assignment",
        ["shift_demand_id"],
        unique=False,
    )
    op.add_column(
        "shift_demand", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("shift_demand", sa.Column("cancelled_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_shift_demand_cancelled_by_id_employee"),
        "shift_demand",
        "employee",
        ["cancelled_by_id"],
        ["id"],
    )
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_shift_demand_cancellation_records_who_and_when"),
        "shift_demand",
        "(cancelled_at IS NULL) = (cancelled_by_id IS NULL)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_shift_demand_cancellation_records_who_and_when"), "shift_demand")
    op.drop_constraint(
        op.f("fk_shift_demand_cancelled_by_id_employee"), "shift_demand", type_="foreignkey"
    )
    op.drop_column("shift_demand", "cancelled_by_id")
    op.drop_column("shift_demand", "cancelled_at")
    op.drop_index(
        op.f("ix_cancelled_assignment_shift_demand_id"), table_name="cancelled_assignment"
    )
    op.drop_table("cancelled_assignment")
