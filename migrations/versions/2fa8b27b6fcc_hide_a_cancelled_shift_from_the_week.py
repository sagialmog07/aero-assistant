"""Hide a cancelled shift from the week

Revision ID: 2fa8b27b6fcc
Revises: 837c621b34eb
Create Date: 2026-12-06 17:37:17.140383

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2fa8b27b6fcc"
down_revision: str | Sequence[str] | None = "837c621b34eb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shift_demand", sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("shift_demand", sa.Column("hidden_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_shift_demand_hidden_by_id_employee"),
        "shift_demand",
        "employee",
        ["hidden_by_id"],
        ["id"],
    )
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_shift_demand_hiding_records_who_and_when"),
        "shift_demand",
        "(hidden_at IS NULL) = (hidden_by_id IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_only_cancelled_hidden"),
        "shift_demand",
        "hidden_at IS NULL OR cancelled_at IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_shift_demand_only_cancelled_hidden"), "shift_demand", type_="check")
    op.drop_constraint(
        op.f("ck_shift_demand_hiding_records_who_and_when"), "shift_demand", type_="check"
    )
    op.drop_constraint(
        op.f("fk_shift_demand_hidden_by_id_employee"), "shift_demand", type_="foreignkey"
    )
    op.drop_column("shift_demand", "hidden_by_id")
    op.drop_column("shift_demand", "hidden_at")
