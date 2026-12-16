"""Add office duties and their assignments

Revision ID: a9d4e7b3c258
Revises: f7c2d9e4a1b6
Create Date: 2026-12-16 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a9d4e7b3c258"
down_revision: str | Sequence[str] | None = "f7c2d9e4a1b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# One person is in one place at a time, shifts and office work together. The database
# compares columns of one table only, so a trigger checks the other table. It takes a lock
# on the person first, so that two writes at the same moment (one in each table) take turns
# and the second one sees the first. The first number names "office overlap" among Postgres
# advisory locks.
CONSTRAINT = 'violates exclusion constraint "ex_office_shift_no_overlap"'
FUNCTION = f"""
CREATE FUNCTION office_shift_overlap_check() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(4417, NEW.employee_id);
    IF TG_TABLE_NAME = 'assignment' THEN
        IF EXISTS (
            SELECT 1 FROM office_assignment o
            WHERE o.employee_id = NEW.employee_id
              AND tstzrange(o.start_at, o.end_at) && tstzrange(NEW.start_at, NEW.end_at)
        ) THEN
            RAISE EXCEPTION 'office work and a shift overlap: %', '{CONSTRAINT}'
                USING ERRCODE = '23P01';
        END IF;
    ELSE
        IF EXISTS (
            SELECT 1 FROM assignment a
            WHERE a.employee_id = NEW.employee_id
              AND tstzrange(a.start_at, a.end_at) && tstzrange(NEW.start_at, NEW.end_at)
        ) THEN
            RAISE EXCEPTION 'office work and a shift overlap: %', '{CONSTRAINT}'
                USING ERRCODE = '23P01';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "office_duty",
        sa.Column("id", sa.Integer(), nullable=False),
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
        sa.Column("headcount", sa.Integer(), nullable=False),
        sa.Column("project_number", sa.String(), nullable=True),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "headcount >= 1 AND headcount <= 20", name=op.f("ck_office_duty_headcount_in_range")
        ),
        sa.CheckConstraint(
            "char_length(project_number) <= 20 AND trim(project_number) <> ''",
            name=op.f("ck_office_duty_project_number_text"),
        ),
        sa.CheckConstraint(
            "end_at > start_at AND end_at - start_at <= interval '24 hours'",
            name=op.f("ck_office_duty_hours_in_order"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_office_duty")),
        sa.UniqueConstraint("id", "start_at", "end_at", name="uq_office_duty_hours"),
    )
    op.create_table(
        "office_assignment",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("office_duty_id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employee.id"], name=op.f("fk_office_assignment_employee_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["office_duty_id", "start_at", "end_at"],
            ["office_duty.id", "office_duty.start_at", "office_duty.end_at"],
            name=op.f("fk_office_assignment_office_duty_id_office_duty"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        postgresql.ExcludeConstraint(
            ("employee_id", "="),
            (sa.text("tstzrange(start_at, end_at)"), "&&"),
            using="gist",
            name="ex_office_assignment_no_overlap",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_office_assignment")),
        sa.UniqueConstraint(
            "office_duty_id",
            "employee_id",
            name=op.f("uq_office_assignment_office_duty_id_employee_id"),
        ),
    )
    op.create_index(
        op.f("ix_office_assignment_employee_id"), "office_assignment", ["employee_id"], unique=False
    )
    op.execute(FUNCTION)
    for table in ("assignment", "office_assignment"):
        op.execute(
            f"CREATE TRIGGER {table}_office_shift_overlap "
            f"BEFORE INSERT OR UPDATE OF employee_id, start_at, end_at ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION office_shift_overlap_check()"
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER assignment_office_shift_overlap ON assignment")
    op.drop_table("office_assignment")  # also drops its trigger
    op.drop_table("office_duty")
    op.execute("DROP FUNCTION office_shift_overlap_check()")
