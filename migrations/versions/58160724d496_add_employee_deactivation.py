"""Add employee deactivation

Revision ID: 58160724d496
Revises: ef53bb5d727e
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "58160724d496"
down_revision: str | Sequence[str] | None = "ef53bb5d727e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("employee", sa.Column("deactivated_at", sa.DateTime(timezone=True)))
    op.add_column("employee", sa.Column("deactivated_by_id", sa.Integer()))
    op.create_foreign_key(
        op.f("fk_employee_deactivated_by_id_employee"),
        "employee",
        "employee",
        ["deactivated_by_id"],
        ["id"],
    )
    # Written by hand: Alembic does not detect new CHECK constraints.
    op.create_check_constraint(
        op.f("ck_employee_deactivation_records_who_and_when"),
        "employee",
        "(deactivated_at IS NULL) = (deactivated_by_id IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_employee_cannot_deactivate_self"), "employee", "deactivated_by_id <> id"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_employee_cannot_deactivate_self"), "employee")
    op.drop_constraint(op.f("ck_employee_deactivation_records_who_and_when"), "employee")
    op.drop_constraint(
        op.f("fk_employee_deactivated_by_id_employee"), "employee", type_="foreignkey"
    )
    op.drop_column("employee", "deactivated_by_id")
    op.drop_column("employee", "deactivated_at")
