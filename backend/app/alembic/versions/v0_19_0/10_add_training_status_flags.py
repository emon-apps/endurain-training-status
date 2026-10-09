"""10: add ignore_effort and failed_attempts to training status activities

Revision ID: 2f8b6c4e1a07
Revises: 7c1e5a9d3b42
Create Date: 2026-10-05 14:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "2f8b6c4e1a07"
down_revision: str | None = "7c1e5a9d3b42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "training_status_activities",
        sa.Column(
            "ignore_effort",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Set by the user: do not use as a reference effort",
        ),
    )
    op.add_column(
        "training_status_activities",
        sa.Column(
            "failed_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="Analyses that failed in a row; retried a few times on later days",
        ),
    )


def downgrade() -> None:
    op.drop_column("training_status_activities", "failed_attempts")
    op.drop_column("training_status_activities", "ignore_effort")
