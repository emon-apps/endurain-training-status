"""111: training status goal road

``training_status_goals.kind`` also names a road race at a distance other than the four standard ones; only the
column comment changes.

Revision ID: d23a6fa40131
Revises: 9a3f6c1e2d58
Create Date: 2026-12-13 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d23a6fa40131"
down_revision: str | None = "9a3f6c1e2d58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "training_status_goals",
        "kind",
        existing_type=sa.String(length=10),
        existing_nullable=True,
        comment="5k, 10k, half, marathon, road or trail",
        existing_comment="5k, 10k, half, marathon or trail",
    )


def downgrade() -> None:
    op.alter_column(
        "training_status_goals",
        "kind",
        existing_type=sa.String(length=10),
        existing_nullable=True,
        comment="5k, 10k, half, marathon or trail",
        existing_comment="5k, 10k, half, marathon, road or trail",
    )
