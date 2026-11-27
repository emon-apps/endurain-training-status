"""97: training status pauses

``training_status_pauses`` holds the breaks from running an athlete declares (injury, illness, holidays), so that
no run is suggested during one and the days off are not read as a loss of form.

Revision ID: c4a7e2f91d58
Revises: b3f6d1a9c247
Create Date: 2026-11-27 08:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a7e2f91d58"
down_revision: str | None = "b3f6d1a9c247"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_status_pauses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the pause belongs"),
        sa.Column("first_day", sa.Date(), nullable=False, comment="Local date the pause was declared"),
        sa.Column(
            "last_day",
            sa.Date(),
            nullable=True,
            comment="Last local date of the pause when ended by hand; null while it lasts",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_status_pauses_user_id"), "training_status_pauses", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_pauses_user_id"), table_name="training_status_pauses")
    op.drop_table("training_status_pauses")
