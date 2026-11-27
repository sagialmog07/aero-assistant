"""Add shift type table

Revision ID: 6e3f88aa35d4
Revises: be90758166cc
Create Date: 2026-11-27 15:32:07.774695

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6e3f88aa35d4"
down_revision: str | Sequence[str] | None = "be90758166cc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "shift_type",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "platform",
            sa.Enum("2c", "3b", name="platform", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("operators_required", sa.Integer(), nullable=False),
        sa.Column("technicians_required", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("trim(name) <> ''", name=op.f("ck_shift_type_name_not_blank")),
        sa.CheckConstraint(
            "operators_required >= 1", name=op.f("ck_shift_type_operators_required_at_least_one")
        ),
        sa.CheckConstraint(
            "technicians_required >= 1",
            name=op.f("ck_shift_type_technicians_required_at_least_one"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shift_type")),
    )
    op.create_index(
        "uq_shift_type_name_lower", "shift_type", [sa.literal_column("lower(name)")], unique=True
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_shift_type_name_lower", table_name="shift_type")
    op.drop_table("shift_type")
