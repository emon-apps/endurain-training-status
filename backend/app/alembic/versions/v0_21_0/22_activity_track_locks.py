"""100: activity track locks

``activity_tracks`` holds the athletics tracks a user has run on and ``activity_track_locks`` the activities locked
on one of their lanes. ``training_status_activities.track_lock_id`` records which lock an analysis read, so that
locking or unlocking an activity has it analysed again.

Revision ID: f3b8d2a6c914
Revises: e2a9c4d61b37
Create Date: 2026-11-27 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3b8d2a6c914"
down_revision: str | None = "e2a9c4d61b37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "activity_tracks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the track belongs"),
        sa.Column("name", sa.String(length=100), nullable=False, comment="Name given by the user"),
        sa.Column("lat", sa.Float(), nullable=False, comment="Latitude of the centre, in degrees"),
        sa.Column("lon", sa.Float(), nullable=False, comment="Longitude of the centre, in degrees"),
        sa.Column(
            "heading_deg",
            sa.Float(),
            nullable=False,
            comment="Direction of the straights, in degrees clockwise from north",
        ),
        sa.Column("straight_m", sa.Float(), nullable=False, comment="Length of one straight, in metres"),
        sa.Column(
            "radius_m",
            sa.Float(),
            nullable=False,
            comment="Radius of the lane 1 measuring line in the bends, in metres",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="When the track was learned",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_activity_tracks_user_id"), "activity_tracks", ["user_id"], unique=False)
    op.create_table(
        "activity_track_locks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("activity_id", sa.Uuid(), nullable=False, comment="Activity that is locked"),
        sa.Column("user_id", sa.Uuid(), nullable=False, comment="User ID that the lock belongs"),
        sa.Column("track_id", sa.Uuid(), nullable=False, comment="Track the activity is locked on"),
        sa.Column("lane", sa.SmallInteger(), nullable=False, comment="Lane run, 1 to 8"),
        sa.Column("lat", sa.Float(), nullable=False, comment="Latitude of the track centre in that day's GPS"),
        sa.Column("lon", sa.Float(), nullable=False, comment="Longitude of the track centre in that day's GPS"),
        sa.Column(
            "heading_deg",
            sa.Float(),
            nullable=False,
            comment="Direction of the straights in that day's GPS, in degrees",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, comment="First position on the track"),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False, comment="Last position on it"),
        sa.Column("distance_m", sa.Float(), nullable=False, comment="Distance run on the lane, in metres"),
        sa.Column("gps_distance_m", sa.Float(), nullable=False, comment="Distance of the same part by GPS, in metres"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="When the activity was locked",
        ),
        sa.ForeignKeyConstraint(["activity_id"], ["activities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["track_id"], ["activity_tracks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_activity_track_locks_activity_id"), "activity_track_locks", ["activity_id"], unique=True)
    op.create_index(op.f("ix_activity_track_locks_track_id"), "activity_track_locks", ["track_id"], unique=False)
    op.create_index(op.f("ix_activity_track_locks_user_id"), "activity_track_locks", ["user_id"], unique=False)
    op.add_column(
        "training_status_activities",
        sa.Column("track_lock_id", sa.Uuid(), nullable=True, comment="Track lock the analysis read, if any"),
    )


def downgrade() -> None:
    op.drop_column("training_status_activities", "track_lock_id")
    op.drop_index(op.f("ix_activity_track_locks_user_id"), table_name="activity_track_locks")
    op.drop_index(op.f("ix_activity_track_locks_track_id"), table_name="activity_track_locks")
    op.drop_index(op.f("ix_activity_track_locks_activity_id"), table_name="activity_track_locks")
    op.drop_table("activity_track_locks")
    op.drop_index(op.f("ix_activity_tracks_user_id"), table_name="activity_tracks")
    op.drop_table("activity_tracks")
