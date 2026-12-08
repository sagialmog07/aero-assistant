"""Actions of agents that wait for approval

Revision ID: 161511858398
Revises: 811beb57508b
Create Date: 2026-12-08 16:24:44.492325

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "161511858398"
down_revision: str | Sequence[str] | None = "811beb57508b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "agent_action",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("grant_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("arguments", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)",
            name=op.f("ck_agent_action_decided_when_not_pending"),
        ),
        sa.CheckConstraint(
            "trim(kind) <> '' AND char_length(kind) <= 50",
            name=op.f("ck_agent_action_kind_text"),
        ),
        sa.CheckConstraint(
            "char_length(arguments::text) <= 2000",
            name=op.f("ck_agent_action_arguments_length"),
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_agent_action_expires_later")),
        sa.ForeignKeyConstraint(
            ["grant_id"],
            ["agent_grant.id"],
            name=op.f("fk_agent_action_grant_id_agent_grant"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_action")),
    )
    op.create_index(op.f("ix_agent_action_grant_id"), "agent_action", ["grant_id"])
    # One waiting row for the same request of the same connection.
    op.create_index(
        "uq_agent_action_waiting",
        "agent_action",
        ["grant_id", "kind", "arguments"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("agent_action")
