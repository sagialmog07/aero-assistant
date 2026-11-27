"""Add constraint and preference tables

Revision ID: b4088b454956
Revises: 111a09189c2a
Create Date: 2026-11-27 16:22:30.489271

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4088b454956"
down_revision: str | Sequence[str] | None = "111a09189c2a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "day_preference",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column("last_edited_by_id", sa.Integer(), nullable=False),
        sa.Column("set_by_manager", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "replaced_by_owner", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("replaces_id", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "set_by_manager OR NOT replaced_by_owner",
            name=op.f("ck_day_preference_only_manager_entries_replaced"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employee.id"], name=op.f("fk_day_preference_employee_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["last_edited_by_id"],
            ["employee.id"],
            name=op.f("fk_day_preference_last_edited_by_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["replaces_id"],
            ["day_preference.id"],
            name=op.f("fk_day_preference_replaces_id_day_preference"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_day_preference")),
    )
    op.create_index(
        "uq_day_preference_employee_id_day",
        "day_preference",
        ["employee_id", "day"],
        unique=True,
        postgresql_where=sa.text("NOT replaced_by_owner"),
    )
    op.create_table(
        "employee_constraint",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("details", sa.String(), nullable=True),
        sa.Column("last_edited_by_id", sa.Integer(), nullable=False),
        sa.Column("set_by_manager", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "replaced_by_owner", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("replaces_id", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "trim(reason) <> ''", name=op.f("ck_employee_constraint_reason_not_blank")
        ),
        sa.CheckConstraint(
            "end_at > start_at", name=op.f("ck_employee_constraint_ends_after_start")
        ),
        sa.CheckConstraint(
            "set_by_manager OR NOT replaced_by_owner",
            name=op.f("ck_employee_constraint_only_manager_entries_replaced"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employee.id"],
            name=op.f("fk_employee_constraint_employee_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["last_edited_by_id"],
            ["employee.id"],
            name=op.f("fk_employee_constraint_last_edited_by_id_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["replaces_id"],
            ["employee_constraint.id"],
            name=op.f("fk_employee_constraint_replaces_id_employee_constraint"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee_constraint")),
    )
    op.create_index(
        op.f("ix_employee_constraint_employee_id"),
        "employee_constraint",
        ["employee_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_employee_constraint_employee_id"), table_name="employee_constraint")
    op.drop_table("employee_constraint")
    op.drop_index(
        "uq_day_preference_employee_id_day",
        table_name="day_preference",
        postgresql_where=sa.text("NOT replaced_by_owner"),
    )
    op.drop_table("day_preference")
