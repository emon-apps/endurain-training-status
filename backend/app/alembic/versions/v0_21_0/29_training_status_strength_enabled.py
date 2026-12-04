"""107: training status strength enabled

``training_status_strength_settings.enabled`` says whether strength sessions are suggested at all; the rows already
there keep them suggested.

Revision ID: 3e8b5d1c9f27
Revises: a6d2f9c4e813
Create Date: 2026-12-04 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3e8b5d1c9f27"
down_revision: str | None = "a6d2f9c4e813"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "training_status_strength_settings",
        sa.Column(
            "enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
            comment="Whether strength sessions are suggested",
        ),
    )


def downgrade() -> None:
    op.drop_column("training_status_strength_settings", "enabled")
