"""Activity track ORM models."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, SmallInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class ActivityTrack(Base):
    """An athletics track the user has run on, by its lane 1 measuring line."""

    __tablename__ = "activity_tracks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the track belongs",
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="Name given by the user")
    lat: Mapped[float] = mapped_column(Float, nullable=False, comment="Latitude of the centre, in degrees")
    lon: Mapped[float] = mapped_column(Float, nullable=False, comment="Longitude of the centre, in degrees")
    heading_deg: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Direction of the straights, in degrees clockwise from north"
    )
    straight_m: Mapped[float] = mapped_column(Float, nullable=False, comment="Length of one straight, in metres")
    radius_m: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Radius of the lane 1 measuring line in the bends, in metres"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), comment="When the track was learned"
    )


class ActivityTrackLock(Base):
    """An activity locked on one lane of a track: where the track sat that day and the part run on it."""

    __tablename__ = "activity_track_locks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="Activity that is locked",
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the lock belongs",
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity_tracks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Track the activity is locked on",
    )
    lane: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="Lane run, 1 to 8")
    lat: Mapped[float] = mapped_column(Float, nullable=False, comment="Latitude of the track centre in that day's GPS")
    lon: Mapped[float] = mapped_column(Float, nullable=False, comment="Longitude of the track centre in that day's GPS")
    heading_deg: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Direction of the straights in that day's GPS, in degrees"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment="First position on the track"
    )
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="Last position on it")
    distance_m: Mapped[float] = mapped_column(Float, nullable=False, comment="Distance run on the lane, in metres")
    gps_distance_m: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Distance of the same part by GPS, in metres"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), comment="When the activity was locked"
    )
