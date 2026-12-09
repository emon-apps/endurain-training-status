"""110: training status goal target

``training_status_goals.target_seconds`` holds the time the athlete aims at on the race; the rows already there stay
null, the plan following the prediction.

Revision ID: 9a3f6c1e2d58
Revises: 4b9d2e7f1a36
Create Date: 2026-12-08 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9a3f6c1e2d58"
down_revision: str | None = "4b9d2e7f1a36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "training_status_goals",
        sa.Column(
            "target_seconds",
            sa.Integer(),
            nullable=True,
            comment="Time the athlete aims at in seconds, null to follow the prediction",
        ),
    )


def downgrade() -> None:
    op.drop_column("training_status_goals", "target_seconds")
