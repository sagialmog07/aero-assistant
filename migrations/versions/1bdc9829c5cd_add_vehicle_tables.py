"""Add vehicle tables

Revision ID: 1bdc9829c5cd
Revises: 6e3f88aa35d4
Create Date: 2026-11-27 16:00:57.790002

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1bdc9829c5cd"
down_revision: str | Sequence[str] | None = "6e3f88aa35d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "vehicle",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("plate_number", sa.String(), nullable=False),
        sa.Column(
            "license_required",
            sa.Enum(
                "regular", "c1", name="license_required", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("trim(name) <> ''", name=op.f("ck_vehicle_name_not_blank")),
        sa.CheckConstraint(
            "trim(plate_number) <> ''", name=op.f("ck_vehicle_plate_number_not_blank")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vehicle")),
    )
    op.create_index(
        "uq_vehicle_plate_number_lower",
        "vehicle",
        [sa.literal_column("lower(plate_number)")],
        unique=True,
    )
    op.create_table(
        "vehicle_km_update",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("km", sa.Integer(), nullable=False),
        sa.Column("submitted_by_id", sa.Integer(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "approved",
                "rejected",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("decided_by_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(status = 'pending' AND decided_by_id IS NULL AND decided_at IS NULL) OR "
            "(status <> 'pending' AND decided_by_id IS NOT NULL AND decided_at IS NOT NULL)",
            name=op.f("ck_vehicle_km_update_decision_matches_status"),
        ),
        sa.CheckConstraint("km >= 0", name=op.f("ck_vehicle_km_update_km_not_negative")),
        sa.ForeignKeyConstraint(
            ["decided_by_id"],
            ["employee.id"],
            name=op.f("fk_vehicle_km_update_decided_by_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by_id"],
            ["employee.id"],
            name=op.f("fk_vehicle_km_update_submitted_by_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"], ["vehicle.id"], name=op.f("fk_vehicle_km_update_vehicle_id_vehicle")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vehicle_km_update")),
    )
    op.create_index(
        op.f("ix_vehicle_km_update_vehicle_id"), "vehicle_km_update", ["vehicle_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_vehicle_km_update_vehicle_id"), table_name="vehicle_km_update")
    op.drop_table("vehicle_km_update")
    op.drop_index("uq_vehicle_plate_number_lower", table_name="vehicle")
    op.drop_table("vehicle")
