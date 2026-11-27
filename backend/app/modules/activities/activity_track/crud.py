"""Activity track CRUD operations."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

import modules.activities.activity_track.geometry as geometry
import modules.activities.activity_track.models as activity_track_models


@dataclass(frozen=True)
class StoredTrack:
    """A track as stored.

    Attributes:
        id: Track id.
        name: Name given by the user.
        shape: Its lane 1 measuring line.
    """

    id: uuid.UUID
    name: str
    shape: geometry.Shape


@dataclass(frozen=True)
class StoredLock:
    """A lock as stored.

    Attributes:
        id: Lock id.
        activity_id: The activity locked.
        track: The track it is locked on.
        lane: Lane run.
        day_shape: The track moved onto that day's GPS.
        started_at: First position on the track.
        ended_at: Last position on the track.
        distance_m: Distance run on the lane, in metres.
        gps_distance_m: Distance of the same part by GPS, in metres.
        created_at: When it was locked.
    """

    id: uuid.UUID
    activity_id: uuid.UUID
    track: StoredTrack
    lane: int
    day_shape: geometry.Shape
    started_at: datetime
    ended_at: datetime
    distance_m: float
    gps_distance_m: float
    created_at: datetime


def _track(row: activity_track_models.ActivityTrack) -> StoredTrack:
    return StoredTrack(
        id=row.id,
        name=row.name,
        shape=geometry.Shape(row.lat, row.lon, row.heading_deg, row.straight_m, row.radius_m),
    )


def _lock(row: activity_track_models.ActivityTrackLock, stored: StoredTrack) -> StoredLock:
    return StoredLock(
        id=row.id,
        activity_id=row.activity_id,
        track=stored,
        lane=row.lane,
        day_shape=geometry.Shape(row.lat, row.lon, row.heading_deg, stored.shape.straight_m, stored.shape.radius_m),
        started_at=row.started_at,
        ended_at=row.ended_at,
        distance_m=row.distance_m,
        gps_distance_m=row.gps_distance_m,
        created_at=row.created_at,
    )


def get_tracks(user_id: uuid.UUID, db: Session) -> list[StoredTrack]:
    """Return every track of a user, by name.

    Args:
        user_id: The owner.
        db: Database session.

    Returns:
        The tracks.
    """
    model = activity_track_models.ActivityTrack
    rows = db.scalars(select(model).where(model.user_id == user_id).order_by(model.name, model.id))
    return [_track(row) for row in rows]


def get_track(track_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> StoredTrack | None:
    """Return one track of a user.

    Args:
        track_id: The track.
        user_id: The owner.
        db: Database session.

    Returns:
        The track, or ``None`` when it is not the user's.
    """
    model = activity_track_models.ActivityTrack
    row = db.scalar(select(model).where(model.id == track_id, model.user_id == user_id))
    return _track(row) if row is not None else None


def create_track(user_id: uuid.UUID, name: str, shape: geometry.Shape, db: Session) -> StoredTrack:
    """Stage a new track.

    Args:
        user_id: The owner.
        name: Name given by the user.
        shape: Its lane 1 measuring line.
        db: Database session.

    Returns:
        The track.
    """
    row = activity_track_models.ActivityTrack(
        user_id=user_id,
        name=name,
        lat=shape.lat,
        lon=shape.lon,
        heading_deg=shape.heading_deg,
        straight_m=shape.straight_m,
        radius_m=shape.radius_m,
    )
    db.add(row)
    db.flush()
    return _track(row)


def last_lanes(user_id: uuid.UUID, db: Session) -> dict[uuid.UUID, int]:
    """Return the lane of the latest lock on each of a user's tracks.

    Args:
        user_id: The owner.
        db: Database session.

    Returns:
        The lane by track id, for the tracks with a lock.
    """
    model = activity_track_models.ActivityTrackLock
    rows = db.execute(
        select(model.track_id, model.lane).where(model.user_id == user_id).order_by(model.created_at, model.id)
    )
    return {track_id: lane for track_id, lane in rows}


def get_lock(activity_id: uuid.UUID, db: Session) -> StoredLock | None:
    """Return the lock of an activity.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        The lock, or ``None`` when the activity is not locked.
    """
    lock, track = activity_track_models.ActivityTrackLock, activity_track_models.ActivityTrack
    row = db.execute(
        select(lock, track).join(track, track.id == lock.track_id).where(lock.activity_id == activity_id)
    ).one_or_none()
    return _lock(row[0], _track(row[1])) if row is not None else None


def create_lock(
    activity_id: uuid.UUID,
    user_id: uuid.UUID,
    track: StoredTrack,
    lane: int,
    day_shape: geometry.Shape,
    started_at: datetime,
    ended_at: datetime,
    distance_m: float,
    gps_distance_m: float,
    db: Session,
) -> StoredLock:
    """Stage the lock of an activity.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        track: The track.
        lane: Lane run.
        day_shape: The track moved onto that day's GPS.
        started_at: First position on the track.
        ended_at: Last position on the track.
        distance_m: Distance run on the lane, in metres.
        gps_distance_m: Distance of the same part by GPS, in metres.
        db: Database session.

    Returns:
        The lock.
    """
    row = activity_track_models.ActivityTrackLock(
        activity_id=activity_id,
        user_id=user_id,
        track_id=track.id,
        lane=lane,
        lat=day_shape.lat,
        lon=day_shape.lon,
        heading_deg=day_shape.heading_deg,
        started_at=started_at,
        ended_at=ended_at,
        distance_m=distance_m,
        gps_distance_m=gps_distance_m,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return _lock(row, track)


def delete_lock(activity_id: uuid.UUID, db: Session) -> bool:
    """Stage the removal of an activity's lock.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        Whether there was a lock.
    """
    model = activity_track_models.ActivityTrackLock
    result = db.execute(delete(model).where(model.activity_id == activity_id).returning(model.id))
    db.flush()
    return result.first() is not None


def get_lock_ids(user_id: uuid.UUID, db: Session) -> dict[uuid.UUID, uuid.UUID]:
    """Return the lock id of each locked activity of a user.

    Args:
        user_id: The owner.
        db: Database session.

    Returns:
        The lock id by activity id.
    """
    model = activity_track_models.ActivityTrackLock
    return {
        activity_id: lock_id
        for activity_id, lock_id in db.execute(select(model.activity_id, model.id).where(model.user_id == user_id))
    }
