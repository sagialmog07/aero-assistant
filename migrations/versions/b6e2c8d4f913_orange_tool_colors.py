"""Orange tool colors: 2C dark orange, 3B light orange

Revision ID: b6e2c8d4f913
Revises: a9d4e7b3c258
Create Date: 2026-12-16 18:00:00.000000

Only a color still at its first value changes, so a color a manager chose stays.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b6e2c8d4f913"
down_revision: str | Sequence[str] | None = "a9d4e7b3c258"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Name, first color, new color.
CHANGES = [("2C", "#7c2d12", "#c2410c"), ("3B", "#ffb020", "#fdba74")]

RECOLOR = sa.text(
    "UPDATE tool SET color = :new, version = version + 1 WHERE name = :name AND color = :old"
)


def upgrade() -> None:
    for name, first, new in CHANGES:
        op.execute(RECOLOR.bindparams(name=name, old=first, new=new))


def downgrade() -> None:
    for name, first, new in CHANGES:
        op.execute(RECOLOR.bindparams(name=name, old=new, new=first))
