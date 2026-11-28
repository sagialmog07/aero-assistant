"""Add audit log

Revision ID: ec10a997871d
Revises: f7915d2a82b4
Create Date: 2026-11-29 01:08:36.426856

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "ec10a997871d"
down_revision: str | Sequence[str] | None = "f7915d2a82b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("subject_type", sa.String(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=True),
        sa.Column("subject_name", sa.String(), nullable=True),
        sa.Column("before", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("after", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.CheckConstraint("trim(action) <> ''", name=op.f("ck_audit_log_action_not_blank")),
        sa.CheckConstraint(
            "trim(subject_type) <> ''", name=op.f("ck_audit_log_subject_type_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["employee.id"], name=op.f("fk_audit_log_actor_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    # Written by hand: append-only. Nothing may be changed. An entry may be deleted only
    # once it is two years old, which is what the nightly cleanup does (spec: retention).
    # This stops application bugs and ordinary queries. Whoever owns the table could drop
    # the triggers, so in production the app's database role will not own it (D9).
    op.execute(
        """
        CREATE FUNCTION audit_log_protect() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.at < now() - interval '2 years' THEN
                    RETURN OLD;
                END IF;
            END IF;
            RAISE EXCEPTION 'audit_log is append-only';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_log_protect_rows BEFORE UPDATE OR DELETE ON audit_log "
        "FOR EACH ROW EXECUTE FUNCTION audit_log_protect()"
    )
    # TRUNCATE empties a table without firing row triggers, so it needs its own.
    op.execute(
        "CREATE TRIGGER audit_log_protect_truncate BEFORE TRUNCATE ON audit_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_log_protect()"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("audit_log")  # also drops its triggers
    op.execute("DROP FUNCTION audit_log_protect()")
