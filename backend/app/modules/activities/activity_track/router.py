"""Authenticated routes for activity track locks: the user's tracks, and the lock of an activity."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Security, status

import core.dependencies as core_dependencies
import core.pagination as core_pagination
import core.rate_limit as core_rate_limit
import modules.activities.activity.dependencies as activity_dependencies
import modules.activities.activity_track.schema as activity_track_schema
import modules.activities.activity_track.service as activity_track_service
import modules.auth.dependencies as auth_dependencies

router = APIRouter()


@router.get(
    "/activity-tracks",
    response_model=activity_track_schema.TrackPage,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def list_activity_tracks(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    page: core_pagination.ListPage,
    near_activity_id: Annotated[uuid.UUID | None, Query()] = None,
) -> activity_track_schema.TrackPage:
    """Return one page of the tracks the user has run on.

    With `near_activity_id`, only the tracks that activity passes within 300 m of, nearest first, each with its
    distance to the activity.
    """
    return activity_track_service.list_tracks(token_user_id, near_activity_id, page.page_number, page.num_records, db)


@router.get(
    "/activities/{activity_id}/track-lock",
    response_model=activity_track_schema.TrackLockRead | None,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_activity_track_lock(
    activity_id: activity_dependencies.ActivityId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> activity_track_schema.TrackLockRead | None:
    """Return the lock of one of the user's activities on a track lane, with its distance, laps and laid trace.

    `null` when the activity is not locked.
    """
    return activity_track_service.read_lock(activity_id, token_user_id, db)


@router.get(
    "/activities/{activity_id}/track-lock/eligibility",
    response_model=activity_track_schema.TrackLockEligibility,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.EXPENSIVE_READ)
def read_activity_track_lock_eligibility(
    request: Request,
    activity_id: activity_dependencies.ActivityId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> activity_track_schema.TrackLockEligibility:
    """Tell whether one of the user's activities can be locked on a track lane now.

    `eligible` is true when the activity runs a lap on one of the user's tracks, or on a loop the size of a track,
    and false when it has no GPS trace or is already locked.
    """
    return activity_track_service.track_lock_eligibility(activity_id, token_user_id, db)


@router.post(
    "/activities/{activity_id}/track-lock/preview",
    response_model=activity_track_schema.TrackLockPreview,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def preview_activity_track_lock(
    request: Request,
    activity_id: activity_dependencies.ActivityId,
    lock: activity_track_schema.TrackLockCreate,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> activity_track_schema.TrackLockPreview:
    """Work out what locking one of the user's activities on a track lane gives, without storing anything.

    Refused when the activity has no GPS trace, when no track of the given length is found in it, or when it runs
    no lap on the track.
    """
    return activity_track_service.preview_lock(activity_id, token_user_id, lock, db)


@router.post(
    "/activities/{activity_id}/track-lock",
    response_model=activity_track_schema.TrackLockRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def create_activity_track_lock(
    request: Request,
    activity_id: activity_dependencies.ActivityId,
    lock: activity_track_schema.TrackLockCreate,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> activity_track_schema.TrackLockRead:
    """Lock one of the user's activities on a track lane; a new track is learned from the activity first.

    The activity itself is not changed. A conflict when it is already locked: remove the lock to lock it again.
    """
    return activity_track_service.create_lock(activity_id, token_user_id, lock, db)


@router.delete(
    "/activities/{activity_id}/track-lock",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def delete_activity_track_lock(
    request: Request,
    activity_id: activity_dependencies.ActivityId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> None:
    """Remove the lock of one of the user's activities: it reads as it was recorded again."""
    activity_track_service.delete_lock(activity_id, token_user_id, db)
