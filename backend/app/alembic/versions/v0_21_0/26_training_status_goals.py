"""104: training status goals

``training_status_goals`` holds the race the athlete aims at, one row per user.

Revision ID: 5c2f8e1a7d94
Revises: 1ffb62f87af4
Create Date: 2026-11-30 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c2f8e1a7d94"
down_revision: str | None = "1ffb62f87af4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_goals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the goal belongs"),
        sa.Column("day", sa.Date(), nullable=True, comment="Day of the race"),
        sa.Column("kind", sa.String(length=10), nullable=True, comment="5k, 10k, half, marathon or trail"),
        sa.Column("distance_m", sa.Float(), nullable=True, comment="Distance in meters"),
        sa.Column(
            "ascent_m", sa.Float(), nullable=True, comment="Positive climb of a trail in meters, null for a road race"
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default="1",
            nullable=False,
            comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_status_goals_user_id"), "training_status_goals", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_goals_user_id"), table_name="training_status_goals")
    op.drop_table("training_status_goals")
