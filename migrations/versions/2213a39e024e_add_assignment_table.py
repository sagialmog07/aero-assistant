"""Add assignment table

Revision ID: 2213a39e024e
Revises: 9fe39b6610cc
Create Date: 2026-11-27 16:55:50.840529

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "2213a39e024e"
down_revision: str | Sequence[str] | None = "9fe39b6610cc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Lets the exclusion constraint compare a plain number (employee_id) in a GiST index.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    # These must exist before the foreign keys that point at them.
    op.create_unique_constraint(
        op.f("uq_roster_slot_id_shift_demand_id"), "roster_slot", ["id", "shift_demand_id"]
    )
    op.create_unique_constraint(
        op.f("uq_shift_demand_id_report_at_end_at"), "shift_demand", ["id", "report_at", "end_at"]
    )
    op.create_table(
        "assignment",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("roster_slot_id", sa.Integer(), nullable=False),
        sa.Column("shift_demand_id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        postgresql.ExcludeConstraint(
            (sa.column("employee_id"), "="),
            (sa.text("tstzrange(start_at, end_at)"), "&&"),
            using="gist",
            name="ex_assignment_no_overlap",
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employee.id"], name=op.f("fk_assignment_employee_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["roster_slot_id", "shift_demand_id"],
            ["roster_slot.id", "roster_slot.shift_demand_id"],
            name=op.f("fk_assignment_roster_slot_id_roster_slot"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shift_demand_id", "start_at", "end_at"],
            ["shift_demand.id", "shift_demand.report_at", "shift_demand.end_at"],
            name=op.f("fk_assignment_shift_demand_id_shift_demand"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assignment")),
        sa.UniqueConstraint("roster_slot_id", name=op.f("uq_assignment_roster_slot_id")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    # The extension stays: something else in the database may use it by now.
    op.drop_table("assignment")
    op.drop_constraint(op.f("uq_shift_demand_id_report_at_end_at"), "shift_demand", type_="unique")
    op.drop_constraint(op.f("uq_roster_slot_id_shift_demand_id"), "roster_slot", type_="unique")
