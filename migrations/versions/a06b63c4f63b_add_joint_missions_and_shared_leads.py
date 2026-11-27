"""Add joint missions and shared leads

Revision ID: a06b63c4f63b
Revises: 2213a39e024e
Create Date: 2026-11-27 17:28:20.244556

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a06b63c4f63b"
down_revision: str | Sequence[str] | None = "2213a39e024e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# What a shared assignment must have in common with the one it points at.
SHAREABLE_COLUMNS = ["id", "employee_id", "start_at", "end_at", "job_role", "position", "is_shared"]


def _create_overlap_rule(where: str = "") -> None:
    # Written as SQL: Alembic's helper cannot take an expression such as tstzrange().
    op.execute(
        "ALTER TABLE assignment ADD CONSTRAINT ex_assignment_no_overlap EXCLUDE USING gist "
        f"(employee_id WITH =, tstzrange(start_at, end_at) WITH &&) {where}"
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "joint_mission",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_joint_mission")),
    )

    op.add_column("shift_demand", sa.Column("joint_mission_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_shift_demand_joint_mission_id_joint_mission"),
        "shift_demand",
        "joint_mission",
        ["joint_mission_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        op.f("uq_shift_demand_joint_mission_id_platform"),
        "shift_demand",
        ["joint_mission_id", "platform"],
    )

    # The assignment's slot key now includes the role and position. The old foreign key
    # goes first, and the new unique constraint must exist before the new foreign key.
    op.drop_constraint(
        op.f("fk_assignment_roster_slot_id_roster_slot"), "assignment", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_roster_slot_id_shift_demand_id"), "roster_slot", type_="unique")
    op.create_unique_constraint(
        op.f("uq_roster_slot_id_shift_demand_id_job_role_position"),
        "roster_slot",
        ["id", "shift_demand_id", "job_role", "position"],
    )

    # Added as optional, filled from the slot for existing rows, then made required.
    op.add_column("assignment", sa.Column("job_role", sa.String(length=10), nullable=True))
    op.add_column("assignment", sa.Column("position", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE assignment SET job_role = roster_slot.job_role, position = roster_slot.position "
        "FROM roster_slot WHERE roster_slot.id = assignment.roster_slot_id"
    )
    op.alter_column("assignment", "job_role", nullable=False)
    op.alter_column("assignment", "position", nullable=False)
    op.create_check_constraint(
        op.f("ck_assignment_job_role"), "assignment", "job_role IN ('operator', 'technician')"
    )
    op.create_foreign_key(
        op.f("fk_assignment_roster_slot_id_roster_slot"),
        "assignment",
        "roster_slot",
        ["roster_slot_id", "shift_demand_id", "job_role", "position"],
        ["id", "shift_demand_id", "job_role", "position"],
        ondelete="CASCADE",
    )

    op.add_column("assignment", sa.Column("shared_with_id", sa.Integer(), nullable=True))
    op.add_column("assignment", sa.Column("approved_by_id", sa.Integer(), nullable=True))
    op.add_column("assignment", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "assignment",
        sa.Column(
            "is_shared",
            sa.Boolean(),
            sa.Computed("shared_with_id IS NOT NULL", persisted=True),
            nullable=False,
        ),
    )
    op.add_column(
        "assignment",
        sa.Column(
            "target_is_shared", sa.Boolean(), sa.Computed("false", persisted=True), nullable=False
        ),
    )
    op.create_foreign_key(
        op.f("fk_assignment_approved_by_id_employee"),
        "assignment",
        "employee",
        ["approved_by_id"],
        ["id"],
    )
    op.create_unique_constraint(
        op.f("uq_assignment_shared_with_id"), "assignment", ["shared_with_id"]
    )
    op.create_unique_constraint("uq_assignment_shareable", "assignment", SHAREABLE_COLUMNS)
    op.create_foreign_key(
        op.f("fk_assignment_shared_with_id_assignment"),
        "assignment",
        "assignment",
        ["shared_with_id", *SHAREABLE_COLUMNS[1:-1], "target_is_shared"],
        SHAREABLE_COLUMNS,
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_assignment_only_leads_shared"),
        "assignment",
        "shared_with_id IS NULL OR position = 1",
    )
    op.create_check_constraint(
        op.f("ck_assignment_shared_needs_approval"),
        "assignment",
        "(shared_with_id IS NULL AND approved_by_id IS NULL AND approved_at IS NULL) OR "
        "(shared_with_id IS NOT NULL AND approved_by_id IS NOT NULL "
        "AND approved_at IS NOT NULL)",
    )

    # The overlap rule now skips approved shared assignments, and nothing else.
    op.drop_constraint("ex_assignment_no_overlap", "assignment")
    _create_overlap_rule("WHERE (shared_with_id IS NULL)")


def downgrade() -> None:
    """Downgrade schema."""
    # Shared assignments overlap by design, so the stricter rule cannot keep them.
    op.execute("DELETE FROM assignment WHERE shared_with_id IS NOT NULL")
    op.drop_constraint("ex_assignment_no_overlap", "assignment")
    _create_overlap_rule()

    op.drop_constraint(
        op.f("fk_assignment_shared_with_id_assignment"), "assignment", type_="foreignkey"
    )
    op.drop_constraint("uq_assignment_shareable", "assignment", type_="unique")
    op.drop_constraint(
        op.f("fk_assignment_roster_slot_id_roster_slot"), "assignment", type_="foreignkey"
    )
    # Dropping a column also drops the constraints that use only that column.
    for column in (
        "target_is_shared",
        "is_shared",
        "approved_at",
        "approved_by_id",
        "shared_with_id",
        "position",
        "job_role",
    ):
        op.drop_column("assignment", column)

    op.drop_constraint(
        op.f("uq_roster_slot_id_shift_demand_id_job_role_position"), "roster_slot", type_="unique"
    )
    op.create_unique_constraint(
        op.f("uq_roster_slot_id_shift_demand_id"), "roster_slot", ["id", "shift_demand_id"]
    )
    op.create_foreign_key(
        op.f("fk_assignment_roster_slot_id_roster_slot"),
        "assignment",
        "roster_slot",
        ["roster_slot_id", "shift_demand_id"],
        ["id", "shift_demand_id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        op.f("uq_shift_demand_joint_mission_id_platform"), "shift_demand", type_="unique"
    )
    op.drop_constraint(
        op.f("fk_shift_demand_joint_mission_id_joint_mission"), "shift_demand", type_="foreignkey"
    )
    op.drop_column("shift_demand", "joint_mission_id")
    op.drop_table("joint_mission")
