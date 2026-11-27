"""99: training status week plan

``training_status_session_days`` holds the weekday the athlete prefers for each kind of session, and
``training_status_moves`` the sessions they moved to another day of a week.

Revision ID: e2a9c4d61b37
Revises: d8e3b5a07c21
Create Date: 2026-11-27 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2a9c4d61b37"
down_revision: str | None = "d8e3b5a07c21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_session_days",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the preferred days belong"),
        sa.Column("vo2max_day", sa.SmallInteger(), nullable=True, comment="0 Monday to 6 Sunday"),
        sa.Column("threshold_day", sa.SmallInteger(), nullable=True, comment="0 Monday to 6 Sunday"),
        sa.Column("hills_day", sa.SmallInteger(), nullable=True, comment="0 Monday to 6 Sunday"),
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
        op.f("ix_training_status_session_days_user_id"), "training_status_session_days", ["user_id"], unique=True
    )
    op.create_table(
        "training_status_moves",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the move belongs"),
        sa.Column("week_start", sa.Date(), nullable=False, comment="Monday of the week the move applies to"),
        sa.Column("role", sa.String(length=10), nullable=False, comment="main, upkeep or long"),
        sa.Column("day", sa.Date(), nullable=False, comment="Day the session is moved to"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "week_start", "role", name="uq_training_status_moves_user_week_role"),
    )
    op.create_index(op.f("ix_training_status_moves_user_id"), "training_status_moves", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_moves_user_id"), table_name="training_status_moves")
    op.drop_table("training_status_moves")
    op.drop_index(op.f("ix_training_status_session_days_user_id"), table_name="training_status_session_days")
    op.drop_table("training_status_session_days")
