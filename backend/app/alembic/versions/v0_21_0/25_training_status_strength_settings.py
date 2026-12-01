"""103: training status strength settings

``training_status_strength_settings`` holds the equipment the athlete has for strength work and the weekday they
picked for each of the two weekly sessions. ``training_status_moves.role`` also names strength session A or B.

Revision ID: 1ffb62f87af4
Revises: 50d3260a45dc
Create Date: 2026-12-01 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1ffb62f87af4"
down_revision: str | None = "50d3260a45dc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_strength_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the strength settings belong"),
        sa.Column(
            "equipment",
            sa.JSON(),
            nullable=False,
            comment="Codes of the equipment at hand, sorted; empty for body weight alone",
        ),
        sa.Column("day_a", sa.SmallInteger(), nullable=True, comment="0 Monday to 6 Sunday"),
        sa.Column("day_b", sa.SmallInteger(), nullable=True, comment="0 Monday to 6 Sunday"),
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
        op.f("ix_training_status_strength_settings_user_id"),
        "training_status_strength_settings",
        ["user_id"],
        unique=True,
    )
    op.alter_column(
        "training_status_moves",
        "role",
        existing_type=sa.String(length=10),
        existing_nullable=False,
        comment="main, upkeep, long, strength_a or strength_b",
        existing_comment="main, upkeep or long",
    )


def downgrade() -> None:
    # The code before this revision reads every stored move against its three run roles and fails on any other.
    op.execute("DELETE FROM training_status_moves WHERE role IN ('strength_a', 'strength_b')")
    op.alter_column(
        "training_status_moves",
        "role",
        existing_type=sa.String(length=10),
        existing_nullable=False,
        comment="main, upkeep or long",
        existing_comment="main, upkeep, long, strength_a or strength_b",
    )
    op.drop_index(op.f("ix_training_status_strength_settings_user_id"), table_name="training_status_strength_settings")
    op.drop_table("training_status_strength_settings")
