"""98: garmin workouts

``garmin_workouts`` records the workout Endurain put in a user's Garmin Connect library for a day, so that the
same run is not sent twice and a changed run replaces only the workout Endurain created.

Revision ID: d8e3b5a07c21
Revises: c4a7e2f91d58
Create Date: 2026-11-27 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d8e3b5a07c21"
down_revision: str | None = "c4a7e2f91d58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "garmin_workouts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the workout belongs"),
        sa.Column("day", sa.Date(), nullable=False, comment="Local date the workout is planned for"),
        sa.Column("workout_id", sa.BigInteger(), nullable=False, comment="Garmin Connect workout id"),
        sa.Column(
            "is_scheduled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
            comment="Put on its day in the calendar",
        ),
        sa.Column(
            "scheduled_id",
            sa.BigInteger(),
            nullable=True,
            comment="Garmin Connect calendar entry id, when Garmin answered with one",
        ),
        sa.Column(
            "fingerprint",
            sa.String(length=64),
            nullable=False,
            comment="SHA-256 of the planned run the workout was built from",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "day", name="uq_garmin_workouts_user_day"),
    )
    op.create_index(op.f("ix_garmin_workouts_user_id"), "garmin_workouts", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_garmin_workouts_user_id"), table_name="garmin_workouts")
    op.drop_table("garmin_workouts")
