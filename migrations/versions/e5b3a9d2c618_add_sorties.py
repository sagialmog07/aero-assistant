"""Add sorties

Revision ID: e5b3a9d2c618
Revises: d2a8f5c1e704
Create Date: 2026-12-16 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e5b3a9d2c618"
down_revision: str | Sequence[str] | None = "d2a8f5c1e704"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _text(column: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"trim({column}) <> '' AND char_length({column}) <= 40",
        name=op.f(f"ck_sortie_{column}_text"),
    )


def upgrade() -> None:
    """Upgrade schema."""
    # Already there from the assignment table; harmless to ask again.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "sortie",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shift_demand_id", sa.Integer(), nullable=False),
        sa.Column("aircraft_id", sa.Integer(), nullable=False),
        sa.Column("manager_id", sa.Integer(), nullable=True),
        sa.Column("operator_id", sa.Integer(), nullable=True),
        sa.Column("technician_id", sa.Integer(), nullable=True),
        sa.Column("takeoff_by_id", sa.Integer(), nullable=True),
        sa.Column("landing_by_id", sa.Integer(), nullable=True),
        sa.Column("payload_type", sa.String(), nullable=False),
        sa.Column("payload_serial", sa.String(), nullable=False),
        sa.Column("takeoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("landing_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gcs_serial", sa.String(), nullable=False),
        sa.Column("antenna_type", sa.String(), nullable=False),
        sa.Column("antenna_serial", sa.String(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        _text("payload_type"),
        _text("payload_serial"),
        _text("gcs_serial"),
        _text("antenna_serial"),
        sa.CheckConstraint(
            "antenna_type IN ('MR', 'LR')", name=op.f("ck_sortie_antenna_type_known")
        ),
        sa.CheckConstraint(
            "landing_at > takeoff_at AND landing_at - takeoff_at <= interval '24 hours'",
            name=op.f("ck_sortie_landing_after_takeoff"),
        ),
        sa.CheckConstraint(
            "operator_id IS NOT NULL OR technician_id IS NOT NULL",
            name=op.f("ck_sortie_has_a_writer"),
        ),
        postgresql.ExcludeConstraint(
            ("aircraft_id", "="),
            (sa.text("tstzrange(takeoff_at, landing_at)"), "&&"),
            using="gist",
            name="ex_sortie_aircraft_no_overlap",
        ),
        sa.ForeignKeyConstraint(
            ["shift_demand_id"],
            ["shift_demand.id"],
            name=op.f("fk_sortie_shift_demand_id_shift_demand"),
        ),
        sa.ForeignKeyConstraint(
            ["aircraft_id"], ["aircraft.id"], name=op.f("fk_sortie_aircraft_id_aircraft")
        ),
        sa.ForeignKeyConstraint(
            ["manager_id"], ["employee.id"], name=op.f("fk_sortie_manager_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"], ["employee.id"], name=op.f("fk_sortie_operator_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["technician_id"], ["employee.id"], name=op.f("fk_sortie_technician_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["takeoff_by_id"], ["employee.id"], name=op.f("fk_sortie_takeoff_by_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["landing_by_id"], ["employee.id"], name=op.f("fk_sortie_landing_by_id_employee")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["employee.id"], name=op.f("fk_sortie_created_by_id_employee")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sortie")),
    )
    op.create_index(op.f("ix_sortie_shift_demand_id"), "sortie", ["shift_demand_id"], unique=False)
    op.create_index(op.f("ix_sortie_aircraft_id"), "sortie", ["aircraft_id"], unique=False)
    op.create_index(op.f("ix_sortie_operator_id"), "sortie", ["operator_id"], unique=False)
    op.create_index(op.f("ix_sortie_technician_id"), "sortie", ["technician_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("sortie")
