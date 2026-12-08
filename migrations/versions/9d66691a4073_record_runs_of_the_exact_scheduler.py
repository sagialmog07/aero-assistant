"""Record runs of the exact scheduler

Revision ID: 9d66691a4073
Revises: 161511858398
Create Date: 2026-12-08 17:53:09.178402

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9d66691a4073"
down_revision: str | Sequence[str] | None = "161511858398"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The names of the algorithm a run may record. Alembic does not notice a changed CHECK, so
# this is written by hand.
NAME = op.f("ck_schedule_run_algorithm")


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(NAME, "schedule_run", type_="check")
    op.create_check_constraint(NAME, "schedule_run", "algorithm IN ('greedy', 'exact')")


def downgrade() -> None:
    """Downgrade schema. Runs of the exact scheduler are relabelled, not removed."""
    op.execute("UPDATE schedule_run SET algorithm = 'greedy' WHERE algorithm = 'exact'")
    op.drop_constraint(NAME, "schedule_run", type_="check")
    op.create_check_constraint(NAME, "schedule_run", "algorithm IN ('greedy')")
