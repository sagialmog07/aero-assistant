"""Add week_note: a manager's notes for a week

Revision ID: d4a7e2b9c613
Revises: c8f3a1d5e072
Create Date: 2026-12-16 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4a7e2b9c613"
down_revision: str | Sequence[str] | None = "c8f3a1d5e072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "week_note",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "EXTRACT(DOW FROM week_start) = 0", name=op.f("ck_week_note_week_starts_on_sunday")
        ),
        sa.CheckConstraint("char_length(text) <= 2000", name=op.f("ck_week_note_text_length")),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["employee.id"], name=op.f("fk_week_note_updated_by_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_week_note")),
        sa.UniqueConstraint("week_start", name=op.f("uq_week_note_week_start")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("week_note")
