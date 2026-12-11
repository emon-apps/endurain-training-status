"""Publish the Garmin Connect domain events through the platform publish facade."""

import uuid
from collections.abc import Callable
from datetime import date

import jasil.publisher as platform_publisher
from sqlalchemy.orm import Session

import core.event_metadata as core_event_metadata
import modules.garmin.constants as garmin_constants
import modules.garmin.events as garmin_events
import modules.training_status.contracts as ts_contracts


def publish_sync_requested(
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    kind: garmin_constants.SyncKind,
    start_date: date | None,
    end_date: date | None,
    db: Session,
    *,
    commit: Callable[[], None],
    source: str,
) -> None:
    """Publish ``garmin.sync_requested`` so a durable worker runs the sync.

    The event is the work, so it is staged in the transactional outbox on ``db`` and a
    staging failure propagates.

    Args:
        user_id: The user whose account to sync.
        job_id: The job the sync records its state against.
        kind: What to pull.
        start_date: First day of the range, for a health sync.
        end_date: Last day of the range, for a health sync.
        db: The session to stage the event on.
        commit: Zero-arg commit callable that ends the caller's transaction.
        source: Who asked for the sync, as recorded on the event.
    """
    payload = garmin_events.SyncRequestedPayload(
        user_id=user_id, job_id=job_id, kind=kind, start_date=start_date, end_date=end_date
    )
    platform_publisher.publish_committing(
        garmin_events.GARMIN_SYNC_REQUESTED,
        payload.model_dump(mode="json"),
        source=source,
        db=db,
        commit=commit,
        metadata={core_event_metadata.META_USER_ID: str(user_id)},
        schema_version=payload.SCHEMA_VERSION,
    )


def publish_workout_send_requested(
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength,
    db: Session,
    *,
    commit: Callable[[], None],
) -> None:
    """Publish ``garmin.workout_send_requested`` so a durable worker sends the workout.

    Args:
        user_id: The user whose account receives the workout.
        job_id: The job the send records its state against.
        planned: The run or strength session to send.
        db: The session to stage the event on.
        commit: Zero-arg commit callable that ends the caller's transaction.
    """
    payload = garmin_events.WorkoutSendRequestedPayload.of(user_id, job_id, planned)
    platform_publisher.publish_committing(
        garmin_events.GARMIN_WORKOUT_SEND_REQUESTED,
        payload.model_dump(mode="json"),
        source=garmin_constants.WORKOUT_SOURCE_API,
        db=db,
        commit=commit,
        metadata={core_event_metadata.META_USER_ID: str(user_id)},
        schema_version=payload.SCHEMA_VERSION,
    )


def publish_workout_removal_requested(
    user_id: uuid.UUID, job_id: uuid.UUID, sent_id: uuid.UUID, db: Session, *, commit: Callable[[], None]
) -> None:
    """Publish ``garmin.workout_removal_requested`` so a durable worker removes the workout.

    Args:
        user_id: The user whose account holds the workout.
        job_id: The job the removal records its state against.
        sent_id: Id of the record of the workout sent.
        db: The session to stage the event on.
        commit: Zero-arg commit callable that ends the caller's transaction.
    """
    payload = garmin_events.WorkoutRemovalRequestedPayload(user_id=user_id, job_id=job_id, sent_id=sent_id)
    platform_publisher.publish_committing(
        garmin_events.GARMIN_WORKOUT_REMOVAL_REQUESTED,
        payload.model_dump(mode="json"),
        source=garmin_constants.WORKOUT_REMOVAL_SOURCE_API,
        db=db,
        commit=commit,
        metadata={core_event_metadata.META_USER_ID: str(user_id)},
        schema_version=payload.SCHEMA_VERSION,
    )
