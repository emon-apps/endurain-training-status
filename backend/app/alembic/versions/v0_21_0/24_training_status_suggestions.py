"""102: training status suggestions

``training_status_suggestions`` holds, per athlete and per day, the suggestion ``GET /training_status`` returned.

Revision ID: 50d3260a45dc
Revises: b7d4e1a93c62
Create Date: 2026-11-30 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "50d3260a45dc"
down_revision: str | None = "b7d4e1a93c62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_suggestions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the suggestion belongs"),
        sa.Column("day", sa.Date(), nullable=False, comment="Local date the suggestion is for"),
        sa.Column(
            "suggestion", postgresql.JSONB(astext_type=sa.Text()), nullable=False, comment="Suggestion of the day"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "day", name="uq_training_status_suggestions_user_day"),
    )
    op.create_index(
        op.f("ix_training_status_suggestions_user_id"), "training_status_suggestions", ["user_id"], unique=False
    )
    op.create_index(op.f("ix_training_status_suggestions_day"), "training_status_suggestions", ["day"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_suggestions_day"), table_name="training_status_suggestions")
    op.drop_index(op.f("ix_training_status_suggestions_user_id"), table_name="training_status_suggestions")
    op.drop_table("training_status_suggestions")
