"""101: training status versions

Adds ``version`` to ``training_status_settings``, ``training_status_fatigue`` and ``training_status_activities`` so a
client whose copy is stale is refused instead of silently reverting another client's change. The column starts at 1
on existing rows. ``training_status_fatigue.rating`` becomes nullable.

Revision ID: b7d4e1a93c62
Revises: f3b8d2a6c914
Create Date: 2026-11-29 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d4e1a93c62"
down_revision: str | None = "f3b8d2a6c914"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VERSION_TABLES = ("training_status_settings", "training_status_fatigue", "training_status_activities")


def upgrade() -> None:
    for table in _VERSION_TABLES:
        op.add_column(
            table,
            sa.Column(
                "version",
                sa.Integer(),
                nullable=False,
                server_default="1",
                comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
            ),
        )
    op.alter_column(
        "training_status_fatigue",
        "rating",
        existing_type=sa.Integer(),
        nullable=True,
        existing_comment="1 (fresh) to 5 (exhausted)",
    )


def downgrade() -> None:
    """Drop the version columns and make the rating required again.

    The fatigue rows without a rating are deleted first: ``NOT NULL`` cannot be set while they exist.
    """
    op.execute("DELETE FROM training_status_fatigue WHERE rating IS NULL")
    op.alter_column(
        "training_status_fatigue",
        "rating",
        existing_type=sa.Integer(),
        nullable=False,
        existing_comment="1 (fresh) to 5 (exhausted)",
    )
    for table in reversed(_VERSION_TABLES):
        op.drop_column(table, "version")
