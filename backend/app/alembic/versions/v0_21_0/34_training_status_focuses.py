"""112: training status focuses

``training_status_focuses`` holds the quality the athlete chose to work on and for how many weeks, one row per user.

Revision ID: 5e0b7c3a9d12
Revises: d23a6fa40131
Create Date: 2026-12-14 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e0b7c3a9d12"
down_revision: str | None = "d23a6fa40131"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_focuses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the chosen quality belongs"),
        sa.Column("quality", sa.String(length=9), nullable=True, comment="threshold, vo2max or hills"),
        sa.Column("weeks", sa.Integer(), nullable=True, comment="Weeks the choice lasts"),
        sa.Column("first_day", sa.Date(), nullable=True, comment="Monday of the week the choice was saved"),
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
    op.create_index(op.f("ix_training_status_focuses_user_id"), "training_status_focuses", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_focuses_user_id"), table_name="training_status_focuses")
    op.drop_table("training_status_focuses")
