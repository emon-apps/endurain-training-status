"""Persistence of the workouts Endurain sent to Garmin Connect, one per user, day and kind."""

import uuid
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

import modules.garmin.constants as garmin_constants
import modules.garmin.models as garmin_models
import modules.garmin.schema as garmin_schema
import modules.garmin.serializers as garmin_serializers

_Row = garmin_models.GarminWorkout


def _row(user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, db: Session) -> _Row | None:
    return db.execute(
        select(_Row).where(_Row.user_id == user_id, _Row.day == day, _Row.kind == kind)
    ).scalar_one_or_none()


def get_sent_workout(
    user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, db: Session
) -> garmin_schema.SentWorkout | None:
    """Return the workout of a kind sent for a user's day.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        kind: What it holds.
        db: Database session.

    Returns:
        The sent workout, or None when nothing of that kind was sent for that day.
    """
    row = _row(user_id, day, kind, db)
    return garmin_serializers.to_read_schema(row) if row is not None else None


def list_sent_workouts(
    user_id: uuid.UUID, first_day: date, last_day: date, db: Session
) -> list[garmin_schema.SentWorkout]:
    """Return the workouts sent for a user's days in a range, by day then kind.

    Args:
        user_id: The workouts' owner.
        first_day: First day of the range.
        last_day: Last day of the range, included.
        db: Database session.

    Returns:
        The sent workouts.
    """
    rows = db.execute(
        select(_Row)
        .where(_Row.user_id == user_id, _Row.day >= first_day, _Row.day <= last_day)
        .order_by(_Row.day, _Row.kind)
    ).scalars()
    return [garmin_serializers.to_read_schema(row) for row in rows]


def get_sent_workout_by_id(user_id: uuid.UUID, sent_id: uuid.UUID, db: Session) -> garmin_schema.SentWorkout | None:
    """Return a workout sent for a user, by the id of its record.

    Args:
        user_id: The user asking, who must own it.
        sent_id: Id of the record.
        db: Database session.

    Returns:
        The sent workout, or None when no such record is the user's.
    """
    row = db.execute(select(_Row).where(_Row.id == sent_id, _Row.user_id == user_id)).scalar_one_or_none()
    return garmin_serializers.to_read_schema(row) if row is not None else None


def save_sent_workout(
    user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, workout_id: int, fingerprint: str, db: Session
) -> None:
    """Stage the workout just uploaded for a day, not scheduled yet.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        kind: What it holds.
        workout_id: Its Garmin Connect id.
        fingerprint: Digest of the planned run or strength session it was built from.
        db: Database session.
    """
    db.add(_Row(user_id=user_id, day=day, kind=kind, workout_id=workout_id, fingerprint=fingerprint))
    db.flush()


def mark_scheduled(
    user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, scheduled_id: int | None, db: Session
) -> None:
    """Stage that the workout of a kind sent for a day is on the calendar.

    Args:
        user_id: The workout's owner.
        day: The day it is planned for.
        kind: What it holds.
        scheduled_id: Garmin Connect id of the calendar entry, or None when Garmin answered without one.
        db: Database session.
    """
    row = _row(user_id, day, kind, db)
    if row is not None:
        row.is_scheduled = True
        row.scheduled_id = scheduled_id
        db.flush()


def mark_unscheduled(user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, db: Session) -> None:
    """Stage that the workout of a kind sent for a day is off the calendar, while still in the library.

    Args:
        user_id: The workout's owner.
        day: The day it was planned for.
        kind: What it holds.
        db: Database session.
    """
    row = _row(user_id, day, kind, db)
    if row is not None:
        row.is_scheduled = False
        row.scheduled_id = None
        db.flush()


def delete_sent_workout(user_id: uuid.UUID, day: date, kind: garmin_constants.WorkoutKind, db: Session) -> None:
    """Stage the removal of the workout of a kind sent for a day.

    Args:
        user_id: The workout's owner.
        day: The day it was planned for.
        kind: What it holds.
        db: Database session.
    """
    db.execute(delete(_Row).where(_Row.user_id == user_id, _Row.day == day, _Row.kind == kind))
    db.flush()


def delete_sent_workouts(user_id: uuid.UUID, db: Session) -> None:
    """Stage the removal of every workout sent for a user.

    Args:
        user_id: The workouts' owner.
        db: Database session.
    """
    db.execute(delete(_Row).where(_Row.user_id == user_id))
    db.flush()
