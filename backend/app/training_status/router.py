from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Security, status
from sqlalchemy import select
from sqlalchemy.orm import Session

import auth.dependencies as auth_dependencies
import core.database as core_database
import training_status.models as ts_models
import training_status.schema as ts_schema
import training_status.service as ts_service

router = APIRouter()


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=ts_schema.TrainingStatus,
    response_model_exclude_unset=True,
)
def read_training_status(
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
    background_tasks: BackgroundTasks,
) -> dict:
    """Training status of the authenticated user. Activities not analysed yet are processed in the background."""
    result = ts_service.get_status(token_user_id, db)
    if result["activities_pending"]:
        background_tasks.add_task(ts_service.analyse_pending, token_user_id)
    return result


@router.put("/fatigue", status_code=status.HTTP_200_OK, response_model=ts_schema.FatigueRating)
def set_fatigue_rating(
    payload: ts_schema.FatigueRating,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["health:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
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


@router.put("/settings", status_code=status.HTTP_200_OK, response_model=ts_schema.Settings)
def set_settings(
    payload: ts_schema.Settings,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["health:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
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


@router.put("/activities/{activity_id}/race", status_code=status.HTTP_200_OK, response_model=ts_schema.RaceFlagResult)
def set_race_flag(
    activity_id: int,
    payload: ts_schema.RaceFlag,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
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
    "/activities/{activity_id}/effort", status_code=status.HTTP_200_OK, response_model=ts_schema.EffortFlagResult
)
def set_effort_flag(
    activity_id: int,
    payload: ts_schema.EffortFlag,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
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


@router.get("/activities", status_code=status.HTTP_200_OK, response_model=list[ts_schema.ActivitySummary])
def search_activities(
    search: str,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> list[dict]:
    """Runs matching a name or a date (YYYY-MM-DD prefix), to mark races older than the recent list."""
    return ts_service.search_runs(token_user_id, search, db)


@router.get("/activities/{activity_id}", status_code=status.HTTP_200_OK, response_model=ts_schema.ActivityDetail)
def read_activity_detail(
    activity_id: int,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
    """Contribution of one activity to each kind of work, with its stretches above critical speed."""
    detail = ts_service.activity_detail(token_user_id, activity_id, db)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    return detail


@router.get("/activities/{activity_id}/laps", status_code=status.HTTP_200_OK, response_model=ts_schema.LapLabels)
def read_lap_labels(
    activity_id: int,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> dict:
    """Laps run fast, for a run without a programmed workout."""
    labels = ts_service.lap_labels(token_user_id, activity_id, db)
    if labels is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    return labels
