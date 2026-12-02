"""Garmin Connect routes: account linking, MFA, activity, gear and health sync, and sending the day's workouts."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Request, Response, Security, status

import core.date_range as core_date_range
import core.dependencies as core_dependencies
import core.location as core_location
import core.rate_limit as core_rate_limit
import modules.activities.activity_ingestion.constants as activity_ingestion_constants
import modules.activities.activity_ingestion.schema as activity_ingestion_schema
import modules.auth.dependencies as auth_dependencies
import modules.auth.schema as auth_schema
import modules.garmin.constants as garmin_constants
import modules.garmin.dependencies as garmin_dependencies
import modules.garmin.link_service as garmin_link_service
import modules.garmin.schema as garmin_schema
import modules.garmin.service as garmin_service
import modules.garmin.sync_service as garmin_sync_service
import modules.garmin.workout_service as garmin_workout_service

router = APIRouter()


@router.post(
    "/link",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=garmin_schema.GarminLinkStatus,
    responses=core_location.ACCEPTED_RESPONSE,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["account:integrations"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.SENSITIVE)
def garminconnect_link(
    request: Request,
    response: Response,
    garmin_user: garmin_schema.GarminLogin,
    token_user_id: auth_dependencies.CurrentUserId,
    mfa_codes: garmin_dependencies.GarminMFACodeStoreDep,
    link_states: garmin_dependencies.GarminLinkStateStoreDep,
) -> garmin_schema.GarminLinkStatus:
    """Start linking a Garmin Connect account and return at once.

    The login runs in the background. Poll ``GET /jobs/{job_id}``: when it reports
    ``mfa_required``, submit the code to ``POST /garmin/mfa`` and keep polling until it
    reports ``succeeded`` or ``failed``. A second request while one is running is answered 409 with a
    ``Content-Location`` naming that job.
    """
    link_status = garmin_link_service.start_link(token_user_id, garmin_user, mfa_codes, link_states)
    core_location.set_job_location(response, request, link_status.id, garmin_constants.LINK_POLL_SECONDS)
    return link_status


@router.post(
    "/mfa",
    response_model=None,
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["account:integrations"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.SENSITIVE)
def garminconnect_mfa_code(
    request: Request,
    mfa_request: garmin_schema.MFARequest,
    token_user_id: auth_dependencies.CurrentUserId,
    mfa_codes: garmin_dependencies.GarminMFACodeStoreDep,
    link_states: garmin_dependencies.GarminLinkStateStoreDep,
) -> None:
    """Hand the MFA code to the Garmin Connect login waiting for it."""
    garmin_link_service.submit_mfa_code(token_user_id, mfa_request.mfa_code, mfa_codes, link_states)


@router.post(
    "/activities",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=activity_ingestion_schema.ActivityIngestionJobRead,
    responses=core_location.ACCEPTED_RESPONSE,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.PROVIDER_SYNC)
def garminconnect_retrieve_activities_days(
    request: Request,
    response: Response,
    start_date: date,
    end_date: date,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    storage: core_dependencies.Storage,
) -> activity_ingestion_schema.ActivityIngestionJobRead:
    """Queue a Garmin Connect sync of an explicit date range.

    Returns ``202`` with a job handle; poll ``GET /jobs/{job_id}``
    for the outcome. The range is fetched by a background job, never on this
    request or an API worker thread.
    """
    core_date_range.refuse_reversed_range(start_date, end_date)
    job = garmin_sync_service.request_activities_sync(token_user_id, start_date, end_date, storage, db)
    core_location.set_job_location(response, request, job.id, activity_ingestion_constants.job_poll_seconds(job.kind))
    return job


@router.post(
    "/gear",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=garmin_schema.GarminSyncStatus,
    responses=core_location.ACCEPTED_RESPONSE,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["gears:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.PROVIDER_SYNC)
def garminconnect_retrieve_gear(
    request: Request,
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    sync_states: garmin_dependencies.GarminSyncStateStoreDep,
    rate_limits: garmin_dependencies.GarminRateLimitStoreDep,
) -> garmin_schema.GarminSyncStatus:
    """Queue a sync of the user's Garmin Connect gear; a background job runs it.

    Poll ``GET /jobs/{job_id}`` for the outcome. A second request while one is
    pending is answered 409.
    """
    sync = garmin_sync_service.request_gear_sync(token_user_id, sync_states, rate_limits, db)
    core_location.set_job_location(response, request, sync.id, garmin_constants.SYNC_POLL_SECONDS)
    return sync


@router.post(
    "/health",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=garmin_schema.GarminSyncStatus,
    responses=core_location.ACCEPTED_RESPONSE,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.PROVIDER_SYNC)
def garminconnect_retrieve_health_days(
    request: Request,
    response: Response,
    start_date: date,
    end_date: date,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    sync_states: garmin_dependencies.GarminSyncStateStoreDep,
    rate_limits: garmin_dependencies.GarminRateLimitStoreDep,
) -> garmin_schema.GarminSyncStatus:
    """Queue a sync of the user's Garmin Connect health data for a date range.

    The range must not exceed 31 days; a background job runs it. Poll
    ``GET /jobs/{job_id}`` for the outcome. A second request while one is pending is
    answered 409.
    """
    core_date_range.refuse_reversed_range(start_date, end_date)
    sync = garmin_sync_service.request_health_sync(token_user_id, start_date, end_date, sync_states, rate_limits, db)
    core_location.set_job_location(response, request, sync.id, garmin_constants.SYNC_POLL_SECONDS)
    return sync


@router.post(
    "/workouts/today",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=garmin_schema.GarminSyncStatus,
    responses={
        **core_location.ACCEPTED_RESPONSE,
        status.HTTP_204_NO_CONTENT: {"description": "The same run is already on the Garmin Connect calendar"},
    },
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.PROVIDER_SYNC)
def garminconnect_send_todays_workout(
    request: Request,
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    sync_states: garmin_dependencies.GarminSyncStateStoreDep,
    rate_limits: garmin_dependencies.GarminRateLimitStoreDep,
) -> garmin_schema.GarminSyncStatus | Response:
    """Send the run planned for today to the user's Garmin Connect calendar, so the watch can guide it.

    A background job sends it; poll ``GET /jobs/{job_id}`` for the outcome. Answered 204 when the same run is
    already on the calendar, 400 on a rest or pause day and on the day of the goal race, 409 when Garmin Connect is
    not linked or a send is pending. A run that changed since it was sent replaces the workout sent earlier for today.
    """
    sent = garmin_workout_service.request_send(token_user_id, sync_states, rate_limits, db)
    if sent is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    core_location.set_job_location(response, request, sent.id, garmin_constants.SYNC_POLL_SECONDS)
    return sent


@router.post(
    "/workouts/today/strength/{slot}",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=garmin_schema.GarminSyncStatus,
    responses={
        **core_location.ACCEPTED_RESPONSE,
        status.HTTP_204_NO_CONTENT: {"description": "The same session is already on the Garmin Connect calendar"},
    },
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.PROVIDER_SYNC)
def garminconnect_send_todays_strength_workout(
    request: Request,
    response: Response,
    slot: Literal["a", "b"],
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    sync_states: garmin_dependencies.GarminSyncStateStoreDep,
    rate_limits: garmin_dependencies.GarminRateLimitStoreDep,
) -> garmin_schema.GarminSyncStatus | Response:
    """Send strength session A or B planned for today to the user's Garmin Connect calendar, so the watch can guide it.

    A background job sends it as a strength workout; poll ``GET /jobs/{job_id}`` for the outcome. Answered 204 when
    the same session is already on the calendar, 400 when that session is not planned today or is already done, 409
    when Garmin Connect is not linked or a send, of a run or a session, is pending. A session that changed since it
    was sent replaces the workout sent earlier for it today; the run and the other session of the day are left alone.
    """
    sent = garmin_workout_service.request_strength_send(token_user_id, slot, sync_states, rate_limits, db)
    if sent is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    core_location.set_job_location(response, request, sent.id, garmin_constants.SYNC_POLL_SECONDS)
    return sent


@router.post(
    "/unlink",
    response_model=None,
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["account:integrations"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def garminconnect_unlink(
    request: Request,
    body: auth_schema.StepUpRequest,
    token_user_id: auth_dependencies.CurrentUserId,
    verify_step_up: auth_dependencies.StepUpVerifierDep,
    db: core_dependencies.DbSession,
) -> None:
    """Unlink the user's Garmin Connect account after the user's step-up verification.

    It needs a signed-in session: an API key cannot step up.
    """
    garmin_service.unlink_account(token_user_id, body.step_up, verify_step_up, db)
