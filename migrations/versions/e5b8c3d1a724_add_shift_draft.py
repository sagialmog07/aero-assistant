"""Add draft_at to shift_demand: a shift added after publication is a draft

Revision ID: e5b8c3d1a724
Revises: d4a7e2b9c613
Create Date: 2026-12-17 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5b8c3d1a724"
down_revision: str | Sequence[str] | None = "d4a7e2b9c613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shift_demand", sa.Column("draft_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("shift_demand", sa.Column("draft_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_shift_demand_draft_by_id_employee"),
        "shift_demand",
        "employee",
        ["draft_by_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_draft_records_who_and_when"),
        "shift_demand",
        "(draft_at IS NULL) = (draft_by_id IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_scramble_is_not_draft"),
        "shift_demand",
        "NOT (is_scramble AND draft_at IS NOT NULL)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_shift_demand_scramble_is_not_draft"), "shift_demand")
    op.drop_constraint(op.f("ck_shift_demand_draft_records_who_and_when"), "shift_demand")
    op.drop_constraint(op.f("fk_shift_demand_draft_by_id_employee"), "shift_demand")
    op.drop_column("shift_demand", "draft_by_id")
    op.drop_column("shift_demand", "draft_at")
