"""105: training status intents

``training_status_intents`` holds the state of mind the athlete trains in, one row per user.

Revision ID: 1a7ac9e74123
Revises: 5c2f8e1a7d94
Create Date: 2026-12-02 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1a7ac9e74123"
down_revision: str | None = "5c2f8e1a7d94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_intents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the state of mind belongs"),
        sa.Column("intent", sa.String(length=12), nullable=False, comment="maintain, normal or performance"),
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
    op.create_index(op.f("ix_training_status_intents_user_id"), "training_status_intents", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_intents_user_id"), table_name="training_status_intents")
    op.drop_table("training_status_intents")
