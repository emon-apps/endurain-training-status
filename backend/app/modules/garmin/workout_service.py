"""Send the day's planned run or strength session to the user's Garmin Connect calendar, off the request.

The request checks the account and the session, and answers at once when the same session is already on the
calendar. Otherwise a job uploads the workout, records its id, then schedules it. A day keeps one workout of each
kind (the run, strength A, strength B): a session that changed replaces only the workout Endurain created for its
day and kind; the workouts of past days stay in the user's library.
"""

import uuid
from collections.abc import Callable
from typing import Any, Literal

import garminconnect
import jasil.audit as jasil_audit
from sqlalchemy.orm import Session

import core.config as core_config
import core.database as core_database
import core.exceptions as core_exceptions
import core.logger as core_logger
import core.sync_runner as core_sync_runner
import modules.garmin.audit_actions as garmin_audit_actions
import modules.garmin.constants as garmin_constants
import modules.garmin.crud as garmin_crud
import modules.garmin.event_publishers as garmin_event_publishers
import modules.garmin.events as garmin_events
import modules.garmin.rate_limit_store as garmin_rate_limit_store
import modules.garmin.schema as garmin_schema
import modules.garmin.service as garmin_service
import modules.garmin.sync_state_store as garmin_sync_state_store
import modules.garmin.workout_utils as garmin_workout_utils
import modules.training_status.contracts as ts_contracts
import modules.training_status.integration_service as ts_integration

logger = core_logger.get_logger(__name__)

_send_pool = core_sync_runner.sync_pool("garmin-workout")

_KIND = garmin_constants.SyncKind.WORKOUT


def shutdown_send_pool(*, wait: bool = False) -> None:
    """Stop accepting sends and release the pool threads.

    Args:
        wait: Whether to wait for sends still running.
    """
    _send_pool.shutdown(wait=wait)


def _require_linked(user_id: uuid.UUID, rate_limits: garmin_rate_limit_store.GarminRateLimitStore, db: Session) -> None:
    try:
        linked = garmin_service.get_linked_user_integrations(user_id, db)
    except core_exceptions.NotFoundError:
        linked = None
    if linked is None:
        raise core_exceptions.ConflictError("Garmin Connect is not linked")
    garmin_service.raise_if_rate_limited(user_id, rate_limits)


def request_send(
    user_id: uuid.UUID,
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    db: Session,
) -> garmin_schema.GarminSyncStatus | None:
    """Queue the send of today's planned run to the user's Garmin Connect calendar.

    Args:
        user_id: The user whose run to send.
        states: Shared store of the send's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        db: Database session.

    Returns:
        The queued send's status, or None when the same run is already on the calendar.

    Raises:
        ConflictError: When Garmin Connect is not linked.
        InvalidInputError: When no run is planned today.
        JobAlreadyRunningError: When a send is already pending for the user.
        TooManyRequestsError: When Garmin Connect is rate limiting the account.
    """
    _require_linked(user_id, rate_limits, db)
    run = ts_integration.todays_run(user_id, db)
    if run is None:
        raise core_exceptions.InvalidInputError("No run is planned today")
    return _queue_send(user_id, run, run.kind, states, rate_limits, db)


def request_strength_send(
    user_id: uuid.UUID,
    slot: Literal["a", "b"],
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    db: Session,
) -> garmin_schema.GarminSyncStatus | None:
    """Queue the send of today's strength session A or B to the user's Garmin Connect calendar.

    Args:
        user_id: The user whose session to send.
        slot: Session A or session B.
        states: Shared store of the send's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        db: Database session.

    Returns:
        The queued send's status, or None when the same session is already on the calendar.

    Raises:
        ConflictError: When Garmin Connect is not linked.
        InvalidInputError: When that session is not planned today or is already done.
        JobAlreadyRunningError: When a send, of a run or a session, is already pending for the user.
        TooManyRequestsError: When Garmin Connect is rate limiting the account.
    """
    _require_linked(user_id, rate_limits, db)
    plan = ts_integration.todays_strength(user_id, slot, db)
    if plan is None:
        raise core_exceptions.InvalidInputError(f"No strength session {slot.upper()} is planned today")
    return _queue_send(user_id, plan, "strength", states, rate_limits, db)


def _queue_send(
    user_id: uuid.UUID,
    planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength,
    audited_kind: Literal["easy", "quality", "long", "strength"],
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    db: Session,
) -> garmin_schema.GarminSyncStatus | None:
    kind = garmin_workout_utils.kind(planned)
    sent = garmin_crud.get_sent_workout(user_id, planned.day, kind, db)
    if sent is not None and sent.is_scheduled and sent.fingerprint == garmin_workout_utils.fingerprint(planned):
        logger.debug(
            "The planned workout is already on the Garmin calendar",
            extra=core_logger.context(user_id=user_id, kind=kind),
        )
        return None

    jasil_audit.stage(
        db,
        garmin_audit_actions.WORKOUT_SEND,
        target_type="user",
        target_id=str(user_id),
        target_owner_id=str(user_id),
        details=garmin_audit_actions.WorkoutSendDetails(kind=audited_kind),
    )
    job = core_sync_runner.queue_sync(
        states,
        user_id,
        _KIND,
        "Garmin Connect",
        durable=core_config.settings.JOBS_ENABLED,
        publish=lambda job: garmin_event_publishers.publish_workout_send_requested(
            user_id, job.id, planned, db, commit=db.commit
        ),
        submit=lambda job: _send_pool.submit(
            run_send,
            garmin_events.WorkoutSendRequestedPayload.of(user_id, job.id, planned),
            states,
            rate_limits,
        ),
    )
    # The durable path committed with its event; the in-process one commits the audit row here.
    db.commit()
    logger.info(
        "Garmin Connect workout send queued",
        extra=core_logger.context(user_id=user_id, kind=kind, durable=core_config.settings.JOBS_ENABLED),
    )
    return garmin_schema.GarminSyncStatus.model_validate(
        {**job.envelope(), "status": garmin_constants.SyncStatus.QUEUED}
    )


def _ignore_missing(call: Callable[[int], Any], garmin_id: int) -> None:
    """Remove something on Garmin Connect that the user may already have removed."""
    try:
        call(garmin_id)
    except garminconnect.GarminConnectNotFoundError:
        logger.debug("Already gone from Garmin Connect", extra=core_logger.context(garmin_id=garmin_id))


def _schedule(
    client: garminconnect.Garmin,
    user_id: uuid.UUID,
    payload: garmin_events.WorkoutSendRequestedPayload,
    workout_id: int,
) -> None:
    """Put an uploaded workout on its day and record it, so a later send never schedules it twice."""
    planned = payload.planned
    answer = client.schedule_workout(workout_id, planned.day.isoformat())
    scheduled_id = answer.get("workoutScheduleId") if isinstance(answer, dict) else None
    if scheduled_id is None:
        # Only the key names are logged: the answer carries the user's workout.
        keys = sorted(answer) if isinstance(answer, dict) else type(answer).__name__
        logger.warning(
            "Garmin Connect scheduled the workout without a schedule id", extra=core_logger.context(keys=keys)
        )
    with core_database.SessionLocal() as db:
        garmin_crud.mark_scheduled(
            user_id,
            planned.day,
            garmin_workout_utils.kind(planned),
            int(scheduled_id) if scheduled_id is not None else None,
            db,
        )
        db.commit()
    logger.debug("Garmin Connect workout scheduled", extra=core_logger.context(user_id=user_id))


def _send(client: garminconnect.Garmin, payload: garmin_events.WorkoutSendRequestedPayload) -> None:
    """Replace the workout of the day and kind when it changed, then schedule it. No session stays open over a call."""
    planned = payload.planned
    user_id, day, kind = payload.user_id, planned.day, garmin_workout_utils.kind(planned)
    fingerprint = garmin_workout_utils.fingerprint(planned)
    with core_database.SessionLocal() as db:
        sent = garmin_crud.get_sent_workout(user_id, day, kind, db)
    if sent is not None and sent.fingerprint == fingerprint:
        if not sent.is_scheduled:
            _schedule(client, user_id, payload, sent.workout_id)
        return
    if sent is not None:
        if sent.scheduled_id is not None:
            _ignore_missing(client.unschedule_workout, sent.scheduled_id)
        _ignore_missing(client.delete_workout, sent.workout_id)
        with core_database.SessionLocal() as db:
            garmin_crud.delete_sent_workout(user_id, day, kind, db)
            db.commit()
        logger.debug("Changed Garmin Connect workout removed", extra=core_logger.context(user_id=user_id))
    if isinstance(planned, ts_contracts.PlannedRun):
        answer = client.upload_running_workout(garmin_workout_utils.to_running_workout(planned))
    else:
        answer = client.upload_strength_workout(garmin_workout_utils.to_strength_workout(planned))
    if not isinstance(answer, dict) or answer.get("workoutId") is None:
        raise core_exceptions.DependencyFailedError("Garmin Connect answered a workout upload in an unexpected shape")
    workout_id = int(answer["workoutId"])
    # Recorded before scheduling, so a failure after the upload never leaves a workout Endurain forgot.
    with core_database.SessionLocal() as db:
        garmin_crud.save_sent_workout(user_id, day, kind, workout_id, fingerprint, db)
        db.commit()
    logger.debug("Garmin Connect workout uploaded", extra=core_logger.context(user_id=user_id))
    _schedule(client, user_id, payload, workout_id)


def run_send(
    payload: garmin_events.WorkoutSendRequestedPayload,
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    *,
    will_retry: bool = False,
) -> None:
    """Run one queued send and record its outcome. Blocking; call it from a worker, never a request.

    Args:
        payload: What to send.
        states: Shared store of the send's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        will_retry: Whether a durable worker runs this again if it raises.
    """

    def work() -> bool:
        """Send the workout over the linked account.

        Returns:
            Whether the workout is on the calendar.
        """
        with garmin_service.linked_session(payload.user_id, rate_limits) as session:
            if session is None:
                return False
            try:
                _send(session.client, payload)
            except garminconnect.GarminConnectAuthenticationError as err:
                garmin_service.handle_rejected_token(payload.user_id, session, err)
                return False
        logger.info("Workout sent to Garmin Connect", extra=core_logger.context(user_id=payload.user_id))
        return True

    def record_refusal(err: Exception) -> None:
        """Record a Garmin Connect rate limit for every process.

        Args:
            err: The error that made Garmin Connect or the rate-limit state refuse the send.
        """
        if isinstance(err, garminconnect.GarminConnectTooManyRequestsError):
            garmin_service.rate_limit_error(err, payload.user_id, rate_limits)

    core_sync_runner.run_recorded(
        states,
        payload.user_id,
        _KIND,
        payload.job_id,
        work,
        will_retry=will_retry,
        refusals=(garminconnect.GarminConnectTooManyRequestsError, core_exceptions.TooManyRequestsError),
        on_refused=record_refusal,
    )


def close_dead_lettered_send(
    payload: garmin_events.WorkoutSendRequestedPayload, states: garmin_sync_state_store.GarminSyncStateStore
) -> None:
    """Close a send the runner gave up on, so the user can ask again.

    Args:
        payload: What was to be sent.
        states: Shared store of the send's state.
    """
    core_sync_runner.close_dead_lettered(states, payload.user_id, _KIND, payload.job_id, "Garmin Connect")
