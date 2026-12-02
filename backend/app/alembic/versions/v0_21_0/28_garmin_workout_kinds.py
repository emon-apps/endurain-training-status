"""106: garmin workout kinds

``garmin_workouts`` keeps one workout per user, day and kind (``run``, ``strength_a``, ``strength_b``), so that
sending a strength session never replaces the run sent for the same day. The rows already there are runs.

Revision ID: a6d2f9c4e813
Revises: 1a7ac9e74123
Create Date: 2026-12-02 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a6d2f9c4e813"
down_revision: str | None = "1a7ac9e74123"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "garmin_workouts",
        sa.Column(
            "kind",
            sa.String(length=16),
            server_default="run",
            nullable=False,
            comment="What the workout holds: run, strength_a or strength_b",
        ),
    )
    op.alter_column("garmin_workouts", "kind", server_default=None)
    op.drop_constraint("uq_garmin_workouts_user_day", "garmin_workouts", type_="unique")
    op.create_unique_constraint("uq_garmin_workouts_user_day_kind", "garmin_workouts", ["user_id", "day", "kind"])


def downgrade() -> None:
    # The strength sessions do not fit the key of one workout per day; their workouts stay in the Garmin library.
    op.execute("DELETE FROM garmin_workouts WHERE kind <> 'run'")
    op.drop_constraint("uq_garmin_workouts_user_day_kind", "garmin_workouts", type_="unique")
    op.create_unique_constraint("uq_garmin_workouts_user_day", "garmin_workouts", ["user_id", "day"])
    op.drop_column("garmin_workouts", "kind")
