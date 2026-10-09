"""11: add training status settings

Revision ID: 5d3a9e7c2b18
Revises: 2f8b6c4e1a07
Create Date: 2026-10-05 16:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "5d3a9e7c2b18"
down_revision: str | None = "2f8b6c4e1a07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="User ID that the settings belong"),
        sa.Column(
            "easy_hr",
            sa.Integer(),
            nullable=True,
            comment="Heart rate up to which the athlete can hold a conversation (bpm)",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_status_settings_user_id"), "training_status_settings", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_settings_user_id"), table_name="training_status_settings")
    op.drop_table("training_status_settings")
