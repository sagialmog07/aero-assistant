"""Add login records

Revision ID: b41c7e2a9d05
Revises: 9d66691a4073
Create Date: 2026-12-15 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b41c7e2a9d05"
down_revision: str | Sequence[str] | None = "9d66691a4073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "login_record",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("user_agent", sa.String(), nullable=True),
        sa.CheckConstraint("trim(outcome) <> ''", name=op.f("ck_login_record_outcome_not_blank")),
        sa.CheckConstraint("length(username) <= 100", name=op.f("ck_login_record_username_length")),
        sa.CheckConstraint(
            "length(user_agent) <= 300", name=op.f("ck_login_record_user_agent_length")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_record")),
    )
    # Listing one user's records, newest first.
    op.create_index("ix_login_record_username_id", "login_record", ["username", "id"])
    # Written by hand: append-only, exactly as the audit log (D9). Nothing may be changed,
    # and a row may be deleted only once it is two years old (regulation 10 keeps access
    # records 24 months; the nightly cleanup removes them then).
    op.execute(
        """
        CREATE FUNCTION login_record_protect() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.at < now() - interval '2 years' THEN
                    RETURN OLD;
                END IF;
            END IF;
            RAISE EXCEPTION 'login_record is append-only';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER login_record_protect_rows BEFORE UPDATE OR DELETE ON login_record "
        "FOR EACH ROW EXECUTE FUNCTION login_record_protect()"
    )
    op.execute(
        "CREATE TRIGGER login_record_protect_truncate BEFORE TRUNCATE ON login_record "
        "FOR EACH STATEMENT EXECUTE FUNCTION login_record_protect()"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("login_record")  # also drops its triggers
    op.execute("DROP FUNCTION login_record_protect()")
