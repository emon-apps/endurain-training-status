"""Send a run or strength session planned from today to Sunday to the user's Garmin Connect calendar, off the request.

The request checks the account and the session, and answers at once when the same session is already on the
calendar. Otherwise a job uploads the workout, records its id, then schedules it. A day keeps one workout of each
kind (the run, strength A, strength B): a session that changed replaces only the workout Endurain created for its
day and kind; the workouts of past days stay in the user's library.

What was sent is read from the records alone, never from Garmin Connect, and is removed only when the user asks:
nothing here changes the calendar when the plan changes.
"""

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Literal

import garminconnect
import jasil.audit as jasil_audit
from sqlalchemy.orm import Session

import core.config as core_config
import core.database as core_database
import core.exceptions as core_exceptions
import core.logger as core_logger
import core.pagination as core_pagination
import core.sync_runner as core_sync_runner
import modules.garmin.audit_actions as garmin_audit_actions
import modules.garmin.constants as garmin_constants
import modules.garmin.crud as garmin_crud
import modules.garmin.event_publishers as garmin_event_publishers
import modules.garmin.events as garmin_events
import modules.garmin.rate_limit_store as garmin_rate_limit_store
import modules.garmin.schema as garmin_schema
import modules.garmin.serializers as garmin_serializers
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
    day: date,
    kind: Literal["run", "strength_a", "strength_b"],
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    db: Session,
) -> garmin_schema.GarminSyncStatus | None:
    """Queue the send of the run or strength session planned for a day to the user's Garmin Connect calendar.

    Args:
        user_id: The user whose session to send.
        day: The day of the session, from today to Sunday.
        kind: The day's run, or strength session A or B.
        states: Shared store of the send's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        db: Database session.

    Returns:
        The queued send's status, or None when the same session is already on the calendar.

    Raises:
        ConflictError: When Garmin Connect is not linked.
        InvalidInputError: When the day carries no such session to send, or is past or after Sunday.
        JobAlreadyRunningError: When a send, of a run or a session, is already pending for the user.
        TooManyRequestsError: When Garmin Connect is rate limiting the account.
    """
    _require_linked(user_id, rate_limits, db)
    if kind == "run":
        run = ts_integration.run_of_day(user_id, day, db)
        if run is None:
            raise core_exceptions.InvalidInputError(f"No run to send on {day.isoformat()}")
        return _queue_send(user_id, run, run.kind, states, rate_limits, db)
    slot: Literal["a", "b"] = "a" if kind == "strength_a" else "b"
    plan = ts_integration.strength_of_day(user_id, slot, day, db)
    if plan is None:
        raise core_exceptions.InvalidInputError(f"No strength session {slot.upper()} to send on {day.isoformat()}")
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
    if sent is not None and garmin_workout_utils.is_current(sent, planned):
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


def _forget(client: garminconnect.Garmin, user_id: uuid.UUID, sent: garmin_schema.SentWorkout) -> None:
    """Take a sent workout off the calendar and out of the library, then forget it; no session spans a call."""
    if sent.scheduled_id is not None:
        _ignore_missing(client.unschedule_workout, sent.scheduled_id)
        # Recorded before the library call, so a failure there never leaves the row read as on the calendar.
        with core_database.SessionLocal() as db:
            garmin_crud.mark_unscheduled(user_id, sent.day, sent.kind, db)
            db.commit()
    _ignore_missing(client.delete_workout, sent.workout_id)
    with core_database.SessionLocal() as db:
        garmin_crud.delete_sent_workout(user_id, sent.day, sent.kind, db)
        db.commit()
    logger.info("Workout removed from Garmin Connect", extra=core_logger.context(user_id=user_id))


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
        _forget(client, user_id, sent)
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


def _run_recorded(
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    act: Callable[[garminconnect.Garmin], None],
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    *,
    will_retry: bool,
) -> None:
    """Run one queued send or removal over the linked account and record its outcome."""

    def work() -> bool:
        """Act over the linked account.

        Returns:
            Whether the work was done.
        """
        with garmin_service.linked_session(user_id, rate_limits) as session:
            if session is None:
                return False
            try:
                act(session.client)
            except garminconnect.GarminConnectAuthenticationError as err:
                garmin_service.handle_rejected_token(user_id, session, err)
                return False
        return True

    def record_refusal(err: Exception) -> None:
        """Record a Garmin Connect rate limit for every process.

        Args:
            err: The error that made Garmin Connect or the rate-limit state refuse the work.
        """
        if isinstance(err, garminconnect.GarminConnectTooManyRequestsError):
            garmin_service.rate_limit_error(err, user_id, rate_limits)

    core_sync_runner.run_recorded(
        states,
        user_id,
        _KIND,
        job_id,
        work,
        will_retry=will_retry,
        refusals=(garminconnect.GarminConnectTooManyRequestsError, core_exceptions.TooManyRequestsError),
        on_refused=record_refusal,
    )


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

    def send(client: garminconnect.Garmin) -> None:
        """Send the workout over the linked account's client."""
        _send(client, payload)
        logger.info("Workout sent to Garmin Connect", extra=core_logger.context(user_id=payload.user_id))

    _run_recorded(payload.user_id, payload.job_id, send, states, rate_limits, will_retry=will_retry)


def close_dead_lettered_send(
    payload: garmin_events.WorkoutSendRequestedPayload, states: garmin_sync_state_store.GarminSyncStateStore
) -> None:
    """Close a send the runner gave up on, so the user can ask again.

    Args:
        payload: What was to be sent.
        states: Shared store of the send's state.
    """
    core_sync_runner.close_dead_lettered(states, payload.user_id, _KIND, payload.job_id, "Garmin Connect")


def _sunday(day: date) -> date:
    return day + timedelta(days=6 - day.weekday())


def list_sent(user_id: uuid.UUID, page: core_pagination.PageParams, db: Session) -> garmin_schema.SentWorkoutPage:
    """Return a page of the sessions sent for the days from today to Sunday whose session is not done yet.

    Reads the records and the training status alone, never Garmin Connect.

    Args:
        user_id: The user whose sends to read.
        page: The paging window.
        db: Database session.

    Returns:
        The sends, by day then kind, each with whether it still holds the session planned.
    """
    week = ts_integration.sessions_to_sunday(user_id, db)
    today = week.today if week is not None else date.today()
    sent = garmin_crud.list_sent_workouts(user_id, today, _sunday(today), db)
    shown = [s for s in sent if week is None or not garmin_workout_utils.is_done(s, week)]
    start = (page.page_number - 1) * page.num_records
    items = [
        garmin_serializers.to_api_read(s, garmin_workout_utils.state(s, week))
        for s in shown[start : start + page.num_records]
    ]
    return garmin_schema.SentWorkoutPage.build(items, len(shown), page.page_number, page.num_records)


def get_sent(user_id: uuid.UUID, sent_id: uuid.UUID, db: Session) -> garmin_schema.SentWorkoutRead:
    """Return one session sent, with whether it still holds the session planned.

    Args:
        user_id: The user asking.
        sent_id: Id of the send.
        db: Database session.

    Returns:
        The send.

    Raises:
        NotFoundError: When no such send is the user's.
    """
    sent = garmin_crud.get_sent_workout_by_id(user_id, sent_id, db)
    if sent is None:
        raise core_exceptions.NotFoundError("Workout sent not found")
    week = ts_integration.sessions_to_sunday(user_id, db)
    return garmin_serializers.to_api_read(sent, garmin_workout_utils.state(sent, week))


def request_removal(
    user_id: uuid.UUID,
    sent_id: uuid.UUID,
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    db: Session,
) -> garmin_schema.GarminSyncStatus:
    """Queue the removal of a session sent from the user's Garmin Connect calendar and library.

    Args:
        user_id: The user asking.
        sent_id: Id of the send.
        states: Shared store of the removal's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        db: Database session.

    Returns:
        The queued removal's status.

    Raises:
        NotFoundError: When no such send is the user's.
        ConflictError: When Garmin Connect is not linked.
        JobAlreadyRunningError: When a send or removal is already pending for the user.
        TooManyRequestsError: When Garmin Connect is rate limiting the account.
    """
    sent = garmin_crud.get_sent_workout_by_id(user_id, sent_id, db)
    if sent is None:
        raise core_exceptions.NotFoundError("Workout sent not found")
    _require_linked(user_id, rate_limits, db)
    jasil_audit.stage(
        db,
        garmin_audit_actions.WORKOUT_REMOVE,
        target_type="user",
        target_id=str(user_id),
        target_owner_id=str(user_id),
        details=garmin_audit_actions.WorkoutRemoveDetails(kind="run" if sent.kind == "run" else "strength"),
    )
    job = core_sync_runner.queue_sync(
        states,
        user_id,
        _KIND,
        "Garmin Connect",
        durable=core_config.settings.JOBS_ENABLED,
        publish=lambda job: garmin_event_publishers.publish_workout_removal_requested(
            user_id, job.id, sent_id, db, commit=db.commit
        ),
        submit=lambda job: _send_pool.submit(
            run_removal,
            garmin_events.WorkoutRemovalRequestedPayload(user_id=user_id, job_id=job.id, sent_id=sent_id),
            states,
            rate_limits,
        ),
    )
    # The durable path committed with its event; the in-process one commits the audit row here.
    db.commit()
    logger.info(
        "Garmin Connect workout removal queued",
        extra=core_logger.context(user_id=user_id, kind=sent.kind, durable=core_config.settings.JOBS_ENABLED),
    )
    return garmin_schema.GarminSyncStatus.model_validate(
        {**job.envelope(), "status": garmin_constants.SyncStatus.QUEUED}
    )


def run_removal(
    payload: garmin_events.WorkoutRemovalRequestedPayload,
    states: garmin_sync_state_store.GarminSyncStateStore,
    rate_limits: garmin_rate_limit_store.GarminRateLimitStore,
    *,
    will_retry: bool = False,
) -> None:
    """Run one queued removal and record its outcome. Blocking; call it from a worker, never a request.

    A send already forgotten, by an earlier delivery of the same removal, leaves nothing to do.

    Args:
        payload: What to remove.
        states: Shared store of the removal's state.
        rate_limits: The shared Garmin Connect rate-limit state.
        will_retry: Whether a durable worker runs this again if it raises.
    """

    def remove(client: garminconnect.Garmin) -> None:
        """Remove the workout over the linked account's client, read again: the request's copy may be stale."""
        with core_database.SessionLocal() as db:
            sent = garmin_crud.get_sent_workout_by_id(payload.user_id, payload.sent_id, db)
        if sent is None:
            return
        _forget(client, payload.user_id, sent)

    _run_recorded(payload.user_id, payload.job_id, remove, states, rate_limits, will_retry=will_retry)


def close_dead_lettered_removal(
    payload: garmin_events.WorkoutRemovalRequestedPayload, states: garmin_sync_state_store.GarminSyncStateStore
) -> None:
    """Close a removal the runner gave up on, so the user can ask again.

    Args:
        payload: What was to be removed.
        states: Shared store of the removal's state.
    """
    core_sync_runner.close_dead_lettered(states, payload.user_id, _KIND, payload.job_id, "Garmin Connect")
