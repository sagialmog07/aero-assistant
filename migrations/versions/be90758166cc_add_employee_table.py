"""Add employee table

Revision ID: be90758166cc
Revises:
Create Date: 2026-11-27 15:03:15.731108

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "be90758166cc"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "employee",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("first_name", sa.String(), nullable=False),
        sa.Column("last_name", sa.String(), nullable=False),
        sa.Column("work_email", sa.String(), nullable=False),
        sa.Column(
            "permission_role",
            sa.Enum(
                "manager",
                "employee",
                name="permission_role",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "driver_license",
            sa.Enum(
                "regular",
                "c1",
                "none",
                name="driver_license",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("shifts_per_week", sa.Integer(), nullable=False),
        sa.Column("is_operator", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_technician", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("operator_2c", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("operator_3b", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("technician_2c", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("technician_3b", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "is_shift_manager", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "is_technical_lead", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "permission_role = 'manager' OR is_operator OR is_technician",
            name=op.f("ck_employee_employee_has_job_role"),
        ),
        sa.CheckConstraint("trim(first_name) <> ''", name=op.f("ck_employee_first_name_not_blank")),
        sa.CheckConstraint("trim(last_name) <> ''", name=op.f("ck_employee_last_name_not_blank")),
        sa.CheckConstraint("trim(work_email) <> ''", name=op.f("ck_employee_work_email_not_blank")),
        sa.CheckConstraint(
            "NOT is_shift_manager OR is_operator",
            name=op.f("ck_employee_is_shift_manager_needs_is_operator"),
        ),
        sa.CheckConstraint(
            "NOT is_technical_lead OR is_technician",
            name=op.f("ck_employee_is_technical_lead_needs_is_technician"),
        ),
        sa.CheckConstraint(
            "NOT operator_2c OR is_operator", name=op.f("ck_employee_operator_2c_needs_is_operator")
        ),
        sa.CheckConstraint(
            "NOT operator_3b OR is_operator", name=op.f("ck_employee_operator_3b_needs_is_operator")
        ),
        sa.CheckConstraint(
            "NOT technician_2c OR is_technician",
            name=op.f("ck_employee_technician_2c_needs_is_technician"),
        ),
        sa.CheckConstraint(
            "NOT technician_3b OR is_technician",
            name=op.f("ck_employee_technician_3b_needs_is_technician"),
        ),
        sa.CheckConstraint(
            "shifts_per_week >= 0", name=op.f("ck_employee_shifts_per_week_not_negative")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee")),
    )
    op.create_index(
        "uq_employee_work_email_lower",
        "employee",
        [sa.literal_column("lower(work_email)")],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_employee_work_email_lower", table_name="employee")
    op.drop_table("employee")
