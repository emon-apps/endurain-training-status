"""9: add training status tables and overnight hrv

Revision ID: 7c1e5a9d3b42
Revises: a4dd90d4f76e
Create Date: 2026-10-01 21:35:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "7c1e5a9d3b42"
down_revision: str | None = "a4dd90d4f76e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "health_sleep",
        sa.Column(
            "avg_overnight_hrv",
            sa.Integer(),
            nullable=True,
            comment="Average overnight heart rate variability (RMSSD, ms)",
        ),
    )
    op.create_table(
        "training_status_activities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("activity_id", sa.Integer(), nullable=False, comment="Activity the analysis belongs to"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="User ID that the analysis belongs"),
        sa.Column("engine_version", sa.Integer(), nullable=False, comment="Version of the analysis engine"),
        sa.Column("analysed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False, comment="Local date of the activity"),
        sa.Column("sport", sa.String(length=50), nullable=False),
        sa.Column("sub_sport", sa.String(length=50), nullable=True),
        sa.Column("hr_source", sa.String(length=20), nullable=False, comment="strap, optical or none"),
        sa.Column("minutes", sa.Float(), nullable=False, comment="Recorded duration in minutes"),
        sa.Column("moving_seconds", sa.Integer(), nullable=False),
        sa.Column("distance", sa.Float(), nullable=False, comment="Distance in meters"),
        sa.Column("ascent", sa.Float(), nullable=False, comment="Elevation gain in meters"),
        sa.Column("hr_score", sa.Float(), nullable=False, comment="Share of moving time with valid HR"),
        sa.Column("speed_score", sa.Float(), nullable=False, comment="Share of moving time with valid speed"),
        sa.Column("gap_factor", sa.Float(), nullable=False, comment="Grade adjusted speed over raw speed"),
        sa.Column("is_race", sa.Boolean(), nullable=True, comment="Set by the user, null if unknown"),
        sa.Column("details", sa.JSON(), nullable=True, comment="Flags, best efforts and steady blocks"),
        sa.ForeignKeyConstraint(["activity_id"], ["activities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_training_status_activities_activity_id"), "training_status_activities", ["activity_id"], unique=True
    )
    op.create_index(op.f("ix_training_status_activities_user_id"), "training_status_activities", ["user_id"])
    op.create_index(op.f("ix_training_status_activities_day"), "training_status_activities", ["day"])
    op.create_table(
        "training_status_fatigue",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="User ID that the rating belongs"),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False, comment="1 (fresh) to 5 (exhausted)"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "date", name="uq_training_status_fatigue_user_date"),
    )
    op.create_index(op.f("ix_training_status_fatigue_user_id"), "training_status_fatigue", ["user_id"])
    op.create_index(op.f("ix_training_status_fatigue_date"), "training_status_fatigue", ["date"])


def downgrade() -> None:
    op.drop_index(op.f("ix_training_status_fatigue_date"), table_name="training_status_fatigue")
    op.drop_index(op.f("ix_training_status_fatigue_user_id"), table_name="training_status_fatigue")
    op.drop_table("training_status_fatigue")
    op.drop_index(op.f("ix_training_status_activities_day"), table_name="training_status_activities")
    op.drop_index(op.f("ix_training_status_activities_user_id"), table_name="training_status_activities")
    op.drop_index(op.f("ix_training_status_activities_activity_id"), table_name="training_status_activities")
    op.drop_table("training_status_activities")
    op.drop_column("health_sleep", "avg_overnight_hrv")
