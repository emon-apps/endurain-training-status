"""109: training status declared level

``training_status_declared_levels`` holds the race time and the VMA the athlete gave, one row per user.

Revision ID: 4b9d2e7f1a36
Revises: 7c4e2a9d1b63
Create Date: 2026-12-07 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4b9d2e7f1a36"
down_revision: str | None = "7c4e2a9d1b63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_declared_levels",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the declared level belongs"),
        sa.Column("race_kind", sa.String(length=10), nullable=True, comment="5k, 10k, half or marathon"),
        sa.Column("race_seconds", sa.Integer(), nullable=True, comment="Time of the race in seconds"),
        sa.Column("race_day", sa.Date(), nullable=True, comment="Day the race was run"),
        sa.Column("vma_kmh", sa.Float(), nullable=True, comment="VMA in km/h"),
        sa.Column("vma_day", sa.Date(), nullable=True, comment="Day the VMA was measured"),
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
    op.create_index(
        op.f("ix_training_status_declared_levels_user_id"), "training_status_declared_levels", ["user_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_declared_levels_user_id"), table_name="training_status_declared_levels")
    op.drop_table("training_status_declared_levels")
