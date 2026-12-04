"""108: training status runs per week

``training_status_session_days.runs_per_week`` holds the number of running days a week the athlete set, 3 to 7; the
rows already there stay null, the number read from their habits.

Revision ID: 7c4e2a9d1b63
Revises: 3e8b5d1c9f27
Create Date: 2026-12-04 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c4e2a9d1b63"
down_revision: str | None = "3e8b5d1c9f27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "training_status_session_days",
        sa.Column(
            "runs_per_week",
            sa.SmallInteger(),
            nullable=True,
            comment="Running days a week set by the athlete, 3 to 7; null to follow their habits",
        ),
    )


def downgrade() -> None:
    op.drop_column("training_status_session_days", "runs_per_week")
