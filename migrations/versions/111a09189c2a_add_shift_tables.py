"""Add shift tables

Revision ID: 111a09189c2a
Revises: 1bdc9829c5cd
Create Date: 2026-11-27 16:08:36.905270

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "111a09189c2a"
down_revision: str | Sequence[str] | None = "1bdc9829c5cd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "shift_demand",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shift_type_id", sa.Integer(), nullable=True),
        sa.Column(
            "platform",
            sa.Enum("2c", "3b", name="platform", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("location", sa.String(), nullable=False),
        sa.Column("report_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("takeoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("landing_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("trim(location) <> ''", name=op.f("ck_shift_demand_location_not_blank")),
        sa.CheckConstraint(
            "report_at <= takeoff_at AND takeoff_at <= landing_at "
            "AND landing_at <= end_at AND report_at < end_at",
            name=op.f("ck_shift_demand_times_in_order"),
        ),
        sa.ForeignKeyConstraint(
            ["shift_type_id"],
            ["shift_type.id"],
            name=op.f("fk_shift_demand_shift_type_id_shift_type"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shift_demand")),
    )
    op.create_table(
        "roster_slot",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shift_demand_id", sa.Integer(), nullable=False),
        sa.Column(
            "job_role",
            sa.Enum(
                "operator", "technician", name="job_role", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("position >= 1", name=op.f("ck_roster_slot_position_at_least_one")),
        sa.ForeignKeyConstraint(
            ["shift_demand_id"],
            ["shift_demand.id"],
            name=op.f("fk_roster_slot_shift_demand_id_shift_demand"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roster_slot")),
        sa.UniqueConstraint(
            "shift_demand_id",
            "job_role",
            "position",
            name=op.f("uq_roster_slot_shift_demand_id_job_role_position"),
        ),
    )
    op.create_table(
        "shift_vehicle",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shift_demand_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column(
            "license_required",
            sa.Enum(
                "regular", "c1", name="license_required", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shift_demand_id"],
            ["shift_demand.id"],
            name=op.f("fk_shift_vehicle_shift_demand_id_shift_demand"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"], ["vehicle.id"], name=op.f("fk_shift_vehicle_vehicle_id_vehicle")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shift_vehicle")),
        sa.UniqueConstraint(
            "shift_demand_id",
            "vehicle_id",
            name=op.f("uq_shift_vehicle_shift_demand_id_vehicle_id"),
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("shift_vehicle")
    op.drop_table("roster_slot")
    op.drop_table("shift_demand")
