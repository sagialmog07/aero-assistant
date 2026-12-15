"""Add the kind and the description of a cancellation

Revision ID: c7e1d4a2b9f3
Revises: b41c7e2a9d05
Create Date: 2026-12-15 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7e1d4a2b9f3"
down_revision: str | Sequence[str] | None = "b41c7e2a9d05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Both may be empty, so the previous version, which writes neither, keeps working (D34).
    op.add_column("shift_demand", sa.Column("cancel_kind", sa.String(), nullable=True))
    op.add_column("shift_demand", sa.Column("cancel_note", sa.String(), nullable=True))
    op.create_check_constraint(
        op.f("ck_shift_demand_cancel_kind_only_if_cancelled"),
        "shift_demand",
        "cancel_kind IS NULL OR cancelled_at IS NOT NULL",
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_cancel_kind_and_note_together"),
        "shift_demand",
        "(cancel_kind IS NULL) = (cancel_note IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_cancel_kind_known"),
        "shift_demand",
        "cancel_kind IN ('within_12', 'within_24', 'cancelled')",
    )
    op.create_check_constraint(
        op.f("ck_shift_demand_cancel_note_text"),
        "shift_demand",
        "char_length(cancel_note) <= 100 AND trim(cancel_note) <> ''",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_shift_demand_cancel_note_text"), "shift_demand", type_="check")
    op.drop_constraint(op.f("ck_shift_demand_cancel_kind_known"), "shift_demand", type_="check")
    op.drop_constraint(
        op.f("ck_shift_demand_cancel_kind_and_note_together"), "shift_demand", type_="check"
    )
    op.drop_constraint(
        op.f("ck_shift_demand_cancel_kind_only_if_cancelled"), "shift_demand", type_="check"
    )
    op.drop_column("shift_demand", "cancel_note")
    op.drop_column("shift_demand", "cancel_kind")
