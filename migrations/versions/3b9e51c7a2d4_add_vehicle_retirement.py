"""Add vehicle retirement

Revision ID: 3b9e51c7a2d4
Revises: 85ed01c60e60
Create Date: 2026-11-30

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3b9e51c7a2d4"
down_revision: str | Sequence[str] | None = "85ed01c60e60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("vehicle", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("vehicle", sa.Column("retired_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_vehicle_retired_by_id_employee"),
        "vehicle",
        "employee",
        ["retired_by_id"],
        ["id"],
    )
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_vehicle_retirement_records_who_and_when"),
        "vehicle",
        "(retired_at IS NULL) = (retired_by_id IS NULL)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_vehicle_retirement_records_who_and_when"), "vehicle")
    op.drop_constraint(op.f("fk_vehicle_retired_by_id_employee"), "vehicle", type_="foreignkey")
    op.drop_column("vehicle", "retired_by_id")
    op.drop_column("vehicle", "retired_at")
