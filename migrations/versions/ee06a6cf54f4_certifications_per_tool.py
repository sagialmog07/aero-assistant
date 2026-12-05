"""Certifications per tool

Revision ID: ee06a6cf54f4
Revises: 0d6295c1350c
Create Date: 2026-12-05 18:31:46.335051

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ee06a6cf54f4"
down_revision: str | Sequence[str] | None = "0d6295c1350c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The old flag column, the job role it was for and the platform of its tool.
FLAGS = (
    ("operator_2c", "operator", "2c"),
    ("operator_3b", "operator", "3b"),
    ("technician_2c", "technician", "2c"),
    ("technician_3b", "technician", "3b"),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "certification",
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("tool_id", sa.Integer(), nullable=False),
        sa.Column(
            "job_role",
            sa.Enum(
                "operator",
                "technician",
                name="job_role",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employee.id"],
            name=op.f("fk_certification_employee_id_employee"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tool_id"], ["tool.id"], name=op.f("fk_certification_tool_id_tool")
        ),
        sa.PrimaryKeyConstraint(
            "employee_id", "tool_id", "job_role", name=op.f("pk_certification")
        ),
    )
    for column, role, platform in FLAGS:
        op.execute(
            "INSERT INTO certification (employee_id, tool_id, job_role) "
            f"SELECT employee.id, tool.id, '{role}' FROM employee, tool "
            f"WHERE employee.{column} AND tool.legacy_platform = '{platform}'"
        )
        # Dropping a column drops its CHECK with it.
        op.drop_column("employee", column)

    # Nobody holds a certification for a job role they do not have. A CHECK cannot look
    # at another table, so triggers do. Written by hand: Alembic does not detect them.
    # A new certification locks the person's row, so that their role cannot be taken
    # away at the same moment.
    op.execute(
        """
        CREATE FUNCTION certification_needs_role() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM employee
                WHERE id = NEW.employee_id
                  AND CASE NEW.job_role WHEN 'operator' THEN is_operator ELSE is_technician END
                FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'certification_needs_role' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER certification_needs_role BEFORE INSERT OR UPDATE ON certification "
        "FOR EACH ROW EXECUTE FUNCTION certification_needs_role()"
    )
    # Checked when the transaction ends: a role and its certifications are removed in one
    # change, in either order.
    op.execute(
        """
        CREATE FUNCTION employee_keeps_certified_roles() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM certification c JOIN employee e ON e.id = c.employee_id
                WHERE e.id = NEW.id
                  AND NOT CASE c.job_role WHEN 'operator' THEN e.is_operator
                          ELSE e.is_technician END
            ) THEN
                RAISE EXCEPTION 'certification_needs_role' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER employee_keeps_certified_roles "
        "AFTER UPDATE OF is_operator, is_technician ON employee "
        "DEFERRABLE INITIALLY DEFERRED "
        "FOR EACH ROW EXECUTE FUNCTION employee_keeps_certified_roles()"
    )


def downgrade() -> None:
    """Downgrade schema. Certifications for tools other than 2C and 3B are lost."""
    op.execute("DROP TRIGGER employee_keeps_certified_roles ON employee")
    op.execute("DROP FUNCTION employee_keeps_certified_roles()")
    for column, role, platform in FLAGS:
        op.add_column(
            "employee",
            sa.Column(column, sa.Boolean(), server_default=sa.false(), nullable=False),
        )
        op.execute(
            f"UPDATE employee SET {column} = true FROM certification c JOIN tool t "
            "ON t.id = c.tool_id WHERE c.employee_id = employee.id "
            f"AND c.job_role = '{role}' AND t.legacy_platform = '{platform}'"
        )
        op.create_check_constraint(
            op.f(f"ck_employee_{column}_needs_is_{role}"),
            "employee",
            f"NOT {column} OR is_{role}",
        )
    op.drop_table("certification")  # also drops its trigger
    op.execute("DROP FUNCTION certification_needs_role()")
