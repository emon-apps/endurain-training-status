"""Routes of the training status: the status itself, fatigue, settings, pauses, the week plan and run flags."""

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, Security, status
from sqlalchemy import select

import core.dependencies as core_dependencies
import core.etag as core_etag
import core.rate_limit as core_rate_limit
import modules.auth.dependencies as auth_dependencies
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service

router = APIRouter()


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.TrainingStatus,
    response_model_exclude_unset=True,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_training_status(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """Training status of the authenticated user. Activities not analysed yet are processed in the background."""
    result = ts_service.get_status(token_user_id, db)
    if result["activities_pending"]:
        background_tasks.add_task(ts_service.analyse_pending, token_user_id)
    return result


@router.put(
    "/fatigue",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.FatigueRating,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
def set_fatigue_rating(
    payload: ts_schema.FatigueRating,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Rate how tired the athlete felt on a day, or clear the rating with null."""
    row = db.execute(
        select(ts_models.TrainingStatusFatigue).where(
            ts_models.TrainingStatusFatigue.user_id == token_user_id,
            ts_models.TrainingStatusFatigue.date == payload.date,
        )
    ).scalar_one_or_none()
    if payload.rating is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(ts_models.TrainingStatusFatigue(user_id=token_user_id, date=payload.date, rating=payload.rating))
    else:
        row.rating = payload.rating
    db.commit()
    ts_service.invalidate(token_user_id)
    return {"date": payload.date.isoformat(), "rating": payload.rating}


@router.post(
    "/pauses",
    status_code=status.HTTP_201_CREATED,
    response_model=ts_schema.Pause,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
def create_pause(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.Pause:
    """Declare a pause from today: injury, illness or holidays.

    No run is suggested and the status does not count the days off as a loss of form. The pause ends by hand or
    on the eve of the next run. 409 while one lasts.
    """
    return ts_service.start_pause(token_user_id, db)


@router.post(
    "/pauses/{pause_id}/end",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
def end_pause(
    pause_id: uuid.UUID,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> None:
    """End a pause yesterday, so that today's run is suggested again. A pause declared today is removed."""
    ts_service.end_pause(token_user_id, pause_id, db)


@router.get(
    "/session-days",
    response_model=ts_schema.SessionDaysRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_session_days(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.SessionDaysRead:
    """The weekday the athlete prefers for each kind of session, with its ETag. Version 0 until first saved."""
    days = ts_service.read_session_days(token_user_id, db)
    core_etag.set_etag(response, days.version)
    return days


@router.put(
    "/session-days",
    response_model=ts_schema.SessionDaysRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_session_days(
    request: Request,
    response: Response,
    payload: ts_schema.SessionDays,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.SessionDaysRead:
    """Replace the preferred session days. The suggestion puts each kind of session on its day when it can."""
    days = ts_service.set_session_days(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, days.version)
    return days


@router.post(
    "/moves",
    status_code=status.HTTP_201_CREATED,
    response_model=ts_schema.Move,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def create_move(
    request: Request,
    payload: ts_schema.MoveCreate,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.Move:
    """Move a session of this week to a day from today to Sunday, in place of an earlier move of it.

    The other days are planned around it. A day that must stay easy (signs of fatigue, recovery) keeps the
    session off; the day then says so.
    """
    return ts_service.create_move(token_user_id, payload, db)


@router.post(
    "/moves/{move_id}/cancel",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def cancel_move(
    request: Request,
    move_id: uuid.UUID,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> None:
    """Put a moved session back on the day the plan gives it."""
    ts_service.cancel_move(token_user_id, move_id, db)


@router.put(
    "/settings",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.Settings,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
def set_settings(
    payload: ts_schema.Settings,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Save what the athlete tells the module about themselves: the heart rate up to which talking stays easy."""
    row = db.execute(
        select(ts_models.TrainingStatusSettings).where(ts_models.TrainingStatusSettings.user_id == token_user_id)
    ).scalar_one_or_none()
    if row is None:
        row = ts_models.TrainingStatusSettings(user_id=token_user_id)
        db.add(row)
    row.easy_hr = payload.easy_hr
    db.commit()
    ts_service.invalidate(token_user_id)
    return {"easy_hr": payload.easy_hr}


@router.put(
    "/activities/{activity_id}/race",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.RaceFlagResult,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
def set_race_flag(
    activity_id: uuid.UUID,
    payload: ts_schema.RaceFlag,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Mark a run as a race or not, or let the engine decide with null."""
    row = db.execute(
        select(ts_models.TrainingStatusActivity).where(
            ts_models.TrainingStatusActivity.user_id == token_user_id,
            ts_models.TrainingStatusActivity.activity_id == activity_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    row.is_race = payload.is_race
    db.commit()
    ts_service.invalidate(token_user_id)
    return {"activity_id": activity_id, "is_race": payload.is_race}


@router.put(
    "/activities/{activity_id}/effort",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.EffortFlagResult,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
def set_effort_flag(
    activity_id: uuid.UUID,
    payload: ts_schema.EffortFlag,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Keep a run out of the efforts that set the level, or take it back in."""
    row = db.execute(
        select(ts_models.TrainingStatusActivity).where(
            ts_models.TrainingStatusActivity.user_id == token_user_id,
            ts_models.TrainingStatusActivity.activity_id == activity_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    row.ignore_effort = payload.ignored
    db.commit()
    ts_service.invalidate(token_user_id)
    return {"activity_id": activity_id, "ignored": payload.ignored}


@router.get(
    "/activities",
    status_code=status.HTTP_200_OK,
    response_model=list[ts_schema.ActivitySummary],
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def search_activities(
    search: str,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> list[dict[str, Any]]:
    """Runs matching a name or a date (YYYY-MM-DD prefix), to mark races older than the recent list."""
    return ts_service.search_runs(token_user_id, search, db)


@router.get(
    "/activities/{activity_id}",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.ActivityDetail,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_training_status_activity(
    activity_id: uuid.UUID,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Contribution of one activity to each kind of work, with its stretches above critical speed."""
    detail = ts_service.activity_detail(token_user_id, activity_id, db)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    return detail


@router.get(
    "/activities/{activity_id}/laps",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.LapLabels,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_lap_labels(
    activity_id: uuid.UUID,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Laps run fast, for a run without a programmed workout."""
    labels = ts_service.lap_labels(token_user_id, activity_id, db)
    if labels is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    return labels
