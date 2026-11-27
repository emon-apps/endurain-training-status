"""Persistence of the workouts Endurain sent to Garmin Connect, one per user and day."""

import uuid
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

import modules.garmin.models as garmin_models
import modules.garmin.schema as garmin_schema
import modules.garmin.serializers as garmin_serializers

_Row = garmin_models.GarminWorkout


def _row(user_id: uuid.UUID, day: date, db: Session) -> _Row | None:
    return db.execute(select(_Row).where(_Row.user_id == user_id, _Row.day == day)).scalar_one_or_none()


def get_sent_workout(user_id: uuid.UUID, day: date, db: Session) -> garmin_schema.SentWorkout | None:
    """Return the workout sent for a user's day.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        db: Database session.

    Returns:
        The sent workout, or None when nothing was sent for that day.
    """
    row = _row(user_id, day, db)
    return garmin_serializers.to_read_schema(row) if row is not None else None


def save_sent_workout(user_id: uuid.UUID, day: date, workout_id: int, fingerprint: str, db: Session) -> None:
    """Stage the workout just uploaded for a day, not scheduled yet.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        workout_id: Its Garmin Connect id.
        fingerprint: Digest of the planned run it was built from.
        db: Database session.
    """
    db.add(_Row(user_id=user_id, day=day, workout_id=workout_id, fingerprint=fingerprint))
    db.flush()


def mark_scheduled(user_id: uuid.UUID, day: date, scheduled_id: int | None, db: Session) -> None:
    """Stage that the workout sent for a day is on the calendar.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        scheduled_id: Garmin Connect id of the calendar entry, or None when Garmin answered without one.
        db: Database session.
    """
    row = _row(user_id, day, db)
    if row is not None:
        row.is_scheduled = True
        row.scheduled_id = scheduled_id
        db.flush()


def delete_sent_workout(user_id: uuid.UUID, day: date, db: Session) -> None:
    """Stage the removal of the workout sent for a day.

    Args:
        user_id: The workout's owner.
        day: The day it was planned for.
        db: Database session.
    """
    db.execute(delete(_Row).where(_Row.user_id == user_id, _Row.day == day))
    db.flush()
