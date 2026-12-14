"""Tables of the training status: activities, settings, fatigue, pauses, week plan, daily suggestions and strength."""

import uuid
from datetime import date as date_type
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class TrainingStatusActivity(Base):
    """Analysis of one activity: data quality, load and the efforts it contains."""

    __tablename__ = "training_status_activities"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="Activity the analysis belongs to",
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the analysis belongs",
    )
    engine_version: Mapped[int] = mapped_column(Integer, nullable=False, comment="Version of the analysis engine")
    analysed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    day: Mapped[date_type] = mapped_column(nullable=False, index=True, comment="Local date of the activity")
    sport: Mapped[str] = mapped_column(String(50), nullable=False)
    sub_sport: Mapped[str | None] = mapped_column(String(50), nullable=True)
    hr_source: Mapped[str] = mapped_column(String(20), nullable=False, comment="strap, optical or none")
    minutes: Mapped[float] = mapped_column(Float, nullable=False, comment="Recorded duration in minutes")
    moving_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    distance: Mapped[float] = mapped_column(Float, nullable=False, comment="Distance in meters")
    ascent: Mapped[float] = mapped_column(Float, nullable=False, comment="Elevation gain in meters")
    hr_score: Mapped[float] = mapped_column(Float, nullable=False, comment="Share of moving time with valid HR")
    speed_score: Mapped[float] = mapped_column(Float, nullable=False, comment="Share of moving time with valid speed")
    gap_factor: Mapped[float] = mapped_column(Float, nullable=False, comment="Grade adjusted speed over raw speed")
    is_race: Mapped[bool | None] = mapped_column(Boolean, nullable=True, comment="Set by the user, null if unknown")
    ignore_effort: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
        comment="Set by the user: do not use as a reference effort",
    )
    failed_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Analyses that failed in a row; retried a few times on later days",
    )
    track_lock_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True, comment="Track lock the analysis read, if any"
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True, comment="Flags, best efforts and steady blocks"
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    # ``version`` changes only for what the athlete sets (``is_race``, ``ignore_effort``). What the engine derives
    # (``crud.save_analysis``, ``crud.save_lap_speeds``) is written with Core UPDATEs that leave it alone, so a
    # background analysis or the opening of an activity page never fails the athlete's If-Match.
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusSettings(Base):
    """What the athlete tells the module about themselves."""

    __tablename__ = "training_status_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the settings belong",
    )
    easy_hr: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Heart rate up to which the athlete can hold a conversation (bpm)"
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusFatigue(Base):
    """Optional daily self-rating of fatigue."""

    __tablename__ = "training_status_fatigue"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_training_status_fatigue_user_date"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the rating belongs",
    )
    date: Mapped[date_type] = mapped_column(nullable=False, index=True)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="1 (fresh) to 5 (exhausted)")
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusPause(Base):
    """A break from running declared by the athlete: injury, illness, holidays."""

    __tablename__ = "training_status_pauses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the pause belongs",
    )
    first_day: Mapped[date_type] = mapped_column(nullable=False, comment="Local date the pause was declared")
    last_day: Mapped[date_type | None] = mapped_column(
        nullable=True, comment="Last local date of the pause when ended by hand; null while it lasts"
    )


class TrainingStatusSessionDays(Base):
    """The weekday the athlete prefers for each kind of session, and the running days a week they set."""

    __tablename__ = "training_status_session_days"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the preferred days belong",
    )
    vo2max_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0 Monday to 6 Sunday")
    threshold_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0 Monday to 6 Sunday")
    hills_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0 Monday to 6 Sunday")
    runs_per_week: Mapped[int | None] = mapped_column(
        SmallInteger,
        nullable=True,
        comment="Running days a week set by the athlete, 3 to 7; null to follow their habits",
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusStrengthSettings(Base):
    """Whether strength sessions are suggested, what the athlete has for them and the weekday picked for each."""

    __tablename__ = "training_status_strength_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the strength settings belong",
    )
    equipment: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, comment="Codes of the equipment at hand, sorted; empty for body weight alone"
    )
    day_a: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0 Monday to 6 Sunday")
    day_b: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, comment="0 Monday to 6 Sunday")
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
        comment="Whether strength sessions are suggested",
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusGoal(Base):
    """The race the athlete aims at; every race field null once the goal is removed."""

    __tablename__ = "training_status_goals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the goal belongs",
    )
    day: Mapped[date_type | None] = mapped_column(nullable=True, comment="Day of the race")
    kind: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="5k, 10k, half, marathon, road or trail"
    )
    distance_m: Mapped[float | None] = mapped_column(Float, nullable=True, comment="Distance in meters")
    ascent_m: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Positive climb of a trail in meters, null for a road race"
    )
    target_seconds: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Time the athlete aims at in seconds, null to follow the prediction"
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusDeclaredLevel(Base):
    """A race time and a VMA the athlete gave, each with its day; every field null once cleared."""

    __tablename__ = "training_status_declared_levels"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the declared level belongs",
    )
    race_kind: Mapped[str | None] = mapped_column(String(10), nullable=True, comment="5k, 10k, half or marathon")
    race_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="Time of the race in seconds")
    race_day: Mapped[date_type | None] = mapped_column(nullable=True, comment="Day the race was run")
    vma_kmh: Mapped[float | None] = mapped_column(Float, nullable=True, comment="VMA in km/h")
    vma_day: Mapped[date_type | None] = mapped_column(nullable=True, comment="Day the VMA was measured")
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusIntent(Base):
    """The state of mind the athlete trains in, which sets how far a usual week is raised."""

    __tablename__ = "training_status_intents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the state of mind belongs",
    )
    intent: Mapped[str] = mapped_column(String(12), nullable=False, comment="maintain, normal or performance")
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusFocus(Base):
    """The quality the athlete chose to work on, and for how many weeks; every field null when none was chosen."""

    __tablename__ = "training_status_focuses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="User ID that the chosen quality belongs",
    )
    quality: Mapped[str | None] = mapped_column(String(9), nullable=True, comment="threshold, vo2max or hills")
    weeks: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="Weeks the choice lasts")
    first_day: Mapped[date_type | None] = mapped_column(
        nullable=True, comment="Monday of the week the choice was saved"
    )
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
        default=1,
        comment="Optimistic-concurrency counter, surfaced to clients as the ETag",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class TrainingStatusMove(Base):
    """A session the athlete moved to another day of one week."""

    __tablename__ = "training_status_moves"
    __table_args__ = (
        UniqueConstraint("user_id", "week_start", "role", name="uq_training_status_moves_user_week_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the move belongs",
    )
    week_start: Mapped[date_type] = mapped_column(nullable=False, comment="Monday of the week the move applies to")
    role: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="main, upkeep, long, strength_a or strength_b"
    )
    day: Mapped[date_type] = mapped_column(nullable=False, comment="Day the session is moved to")


class TrainingStatusSuggestion(Base):
    """The suggestion of one day, as ``GET /training_status`` returned it."""

    __tablename__ = "training_status_suggestions"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_training_status_suggestions_user_day"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the suggestion belongs",
    )
    day: Mapped[date_type] = mapped_column(nullable=False, index=True, comment="Local date the suggestion is for")
    # JSONB because ``json`` has no equality operator in PostgreSQL, and an upsert rewrites the row only when the
    # suggestion differs from the stored one.
    suggestion: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, comment="Suggestion of the day"
    )
