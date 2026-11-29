"""The four writes of the training status, by their routes, against real PostgreSQL.

Fatigue rating, easy heart rate, race flag and effort flag: what a route answers is read back in a fresh session,
and the cached status of the athlete is dropped once the write is committed.
"""

import uuid
from collections.abc import Callable, Generator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import core.database as core_database
import core.exceptions as core_exceptions
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.auth.dependencies as auth_deps
import modules.training_status.models as ts_models
import modules.training_status.router as ts_router
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=11)
_OTHER = uuid.UUID(int=12)
_PRIVACY_FLAGS = (
    "hide_start_time",
    "hide_location",
    "hide_map",
    "hide_hr",
    "hide_power",
    "hide_cadence",
    "hide_elevation",
    "hide_speed",
    "hide_pace",
    "hide_laps",
    "hide_workout_sets_steps",
    "hide_gear",
)


@pytest.fixture(autouse=True)
def _no_cached_status():
    yield
    ts_service._cache.pop(_USER, None)


def _client(factory) -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: _USER
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None

    # Closed without a commit, as `get_db` does: only what the route committed survives the request.
    def session() -> Generator[Session]:
        with factory() as db:
            yield db

    app.dependency_overrides[core_database.get_db] = session
    return TestClient(app)


def _analysed_run(factory, user_id: uuid.UUID) -> uuid.UUID:
    """An activity of a user with its training status analysis."""
    day = date.today() - timedelta(days=2)
    start = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    ensure_user(factory, user_id)
    with factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=user_id,
                name="Run",
                distance=8000,
                activity_type=1,
                start_time=start.isoformat(),
                end_time=(start + timedelta(minutes=40)).isoformat(),
                timezone="UTC",
                total_elapsed_time=2400.0,
                total_timer_time=2400.0,
                visibility=0,
                **{flag: False for flag in _PRIVACY_FLAGS},
            ),
            db,
        )
        db.add(
            ts_models.TrainingStatusActivity(
                activity_id=activity.id,
                user_id=user_id,
                engine_version=1,
                analysed_at=start,
                day=day,
                sport="running",
                hr_source="strap",
                minutes=40.0,
                moving_seconds=2400,
                distance=8000.0,
                ascent=0.0,
                hr_score=1.0,
                speed_score=1.0,
                gap_factor=1.0,
            )
        )
        db.commit()
        assert activity.id is not None
        return activity.id


def _ratings(factory, user_id: uuid.UUID = _USER) -> list[tuple[date, int]]:
    with factory() as db:
        rows = db.execute(
            select(ts_models.TrainingStatusFatigue).where(ts_models.TrainingStatusFatigue.user_id == user_id)
        ).scalars()
        return [(row.date, row.rating) for row in rows]


def _easy_hrs(factory, user_id: uuid.UUID = _USER) -> list[int | None]:
    with factory() as db:
        rows = db.execute(
            select(ts_models.TrainingStatusSettings).where(ts_models.TrainingStatusSettings.user_id == user_id)
        ).scalars()
        return [row.easy_hr for row in rows]


def _flags(factory, activity_id: uuid.UUID) -> tuple[bool | None, bool]:
    with factory() as db:
        row = db.execute(
            select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.activity_id == activity_id)
        ).scalar_one()
        return row.is_race, row.ignore_effort


def _not_found(path: str) -> dict[str, Any]:
    return {
        "type": "urn:endurain:error:not-found",
        "title": "Not Found",
        "status": 404,
        "detail": "Activity analysis not found",
        "instance": path,
    }


def test_a_fatigue_rating_is_saved_replaced_then_cleared(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    today = date.today()

    saved = client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": 3})
    assert (saved.status_code, saved.json()) == (200, {"date": today.isoformat(), "rating": 3})
    assert _ratings(pg_factory) == [(today, 3)]

    replaced = client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": 5})
    assert (replaced.status_code, replaced.json()) == (200, {"date": today.isoformat(), "rating": 5})
    assert _ratings(pg_factory) == [(today, 5)]

    cleared = client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": None})
    assert (cleared.status_code, cleared.json()) == (200, {"date": today.isoformat(), "rating": None})
    assert _ratings(pg_factory) == []

    again = client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": None})
    assert (again.status_code, again.json()) == (200, {"date": today.isoformat(), "rating": None})
    assert _ratings(pg_factory) == []


def test_ratings_of_two_days_are_kept_apart(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    today = date.today()
    yesterday = today - timedelta(days=1)

    client.put("/training_status/fatigue", json={"date": yesterday.isoformat(), "rating": 2})
    client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": 4})

    assert sorted(_ratings(pg_factory)) == [(yesterday, 2), (today, 4)]


def test_a_rating_of_someone_else_on_the_same_day_is_left_alone(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    today = date.today()
    with pg_factory() as db:
        db.add(ts_models.TrainingStatusFatigue(user_id=_OTHER, date=today, rating=2))
        db.commit()
    client = _client(pg_factory)

    for rating in (4, 5, None):
        response = client.put("/training_status/fatigue", json={"date": today.isoformat(), "rating": rating})
        assert response.status_code == 200
        mine = [] if rating is None else [(today, rating)]
        assert _ratings(pg_factory) == mine
        assert _ratings(pg_factory, _OTHER) == [(today, 2)]


def test_the_easy_heart_rate_of_someone_else_is_left_alone(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        db.add(ts_models.TrainingStatusSettings(user_id=_OTHER, easy_hr=150))
        db.commit()

    response = _client(pg_factory).put("/training_status/settings", json={"easy_hr": 130})

    assert response.status_code == 200
    assert _easy_hrs(pg_factory) == [130]
    assert _easy_hrs(pg_factory, _OTHER) == [150]


def test_the_easy_heart_rate_is_saved_replaced_then_cleared_on_one_row(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    saved = client.put("/training_status/settings", json={"easy_hr": 130})
    assert (saved.status_code, saved.json()) == (200, {"easy_hr": 130})
    assert _easy_hrs(pg_factory) == [130]

    replaced = client.put("/training_status/settings", json={"easy_hr": 140})
    assert (replaced.status_code, replaced.json()) == (200, {"easy_hr": 140})
    assert _easy_hrs(pg_factory) == [140]

    cleared = client.put("/training_status/settings", json={"easy_hr": None})
    assert (cleared.status_code, cleared.json()) == (200, {"easy_hr": None})
    assert _easy_hrs(pg_factory) == [None]


def test_a_run_is_marked_a_race_not_a_race_then_left_to_the_engine(pg_factory):
    activity_id = _analysed_run(pg_factory, _USER)
    client = _client(pg_factory)
    path = f"/training_status/activities/{activity_id}/race"

    for is_race in (True, False, None):
        response = client.put(path, json={"is_race": is_race})
        assert (response.status_code, response.json()) == (200, {"activity_id": str(activity_id), "is_race": is_race})
        assert _flags(pg_factory, activity_id) == (is_race, False)


def test_a_run_is_kept_out_of_the_efforts_then_taken_back(pg_factory):
    activity_id = _analysed_run(pg_factory, _USER)
    client = _client(pg_factory)
    path = f"/training_status/activities/{activity_id}/effort"

    for ignored in (True, False):
        response = client.put(path, json={"ignored": ignored})
        assert (response.status_code, response.json()) == (200, {"activity_id": str(activity_id), "ignored": ignored})
        assert _flags(pg_factory, activity_id) == (None, ignored)


@pytest.mark.parametrize(("flag", "body"), [("race", {"is_race": True}), ("effort", {"ignored": True})])
def test_a_flag_on_a_run_without_analysis_is_not_found(pg_factory, flag, body):
    ensure_user(pg_factory, _USER)
    path = f"/training_status/activities/{uuid.uuid4()}/{flag}"

    response = _client(pg_factory).put(path, json=body)

    assert (response.status_code, response.json()) == (404, _not_found(path))


@pytest.mark.parametrize(("flag", "body"), [("race", {"is_race": True}), ("effort", {"ignored": True})])
def test_a_flag_on_the_run_of_someone_else_is_not_found_and_leaves_it_alone(pg_factory, flag, body):
    ensure_user(pg_factory, _USER)
    theirs = _analysed_run(pg_factory, _OTHER)
    path = f"/training_status/activities/{theirs}/{flag}"

    response = _client(pg_factory).put(path, json=body)

    assert (response.status_code, response.json()) == (404, _not_found(path))
    assert _flags(pg_factory, theirs) == (None, False)


def _fatigue_write(factory) -> tuple[str, dict[str, Any], Callable[[], object], object]:
    today = date.today()
    return (
        "/training_status/fatigue",
        {"date": today.isoformat(), "rating": 4},
        lambda: _ratings(factory),
        [(today, 4)],
    )


def _settings_write(factory) -> tuple[str, dict[str, Any], Callable[[], object], object]:
    return "/training_status/settings", {"easy_hr": 135}, lambda: _easy_hrs(factory), [135]


def _race_write(factory) -> tuple[str, dict[str, Any], Callable[[], object], object]:
    activity_id = _analysed_run(factory, _USER)
    path = f"/training_status/activities/{activity_id}/race"
    return path, {"is_race": False}, lambda: _flags(factory, activity_id), (False, False)


def _effort_write(factory) -> tuple[str, dict[str, Any], Callable[[], object], object]:
    activity_id = _analysed_run(factory, _USER)
    path = f"/training_status/activities/{activity_id}/effort"
    return path, {"ignored": True}, lambda: _flags(factory, activity_id), (None, True)


@pytest.mark.parametrize("write", [_fatigue_write, _settings_write, _race_write, _effort_write])
def test_the_cached_status_is_dropped_once_the_write_is_committed(pg_factory, write):
    ensure_user(pg_factory, _USER)
    path, body, saved, expected = write(pg_factory)
    ts_service._cache[_USER] = ((), {})
    invalidate = ts_service.invalidate
    seen_when_dropped: list[object] = []

    def spy(user_id: uuid.UUID) -> None:
        seen_when_dropped.append(saved())
        invalidate(user_id)

    with patch.object(ts_service, "invalidate", side_effect=spy):
        response = _client(pg_factory).put(path, json=body)

    assert response.status_code == 200
    assert seen_when_dropped == [expected]
    assert _USER not in ts_service._cache


@pytest.mark.parametrize(
    ("write", "missing"), [(_fatigue_write, "rating"), (_settings_write, "easy_hr"), (_race_write, "is_race")]
)
def test_a_put_without_its_nullable_field_is_refused_and_keeps_what_was_saved(pg_factory, write, missing):
    ensure_user(pg_factory, _USER)
    path, body, saved, expected = write(pg_factory)
    client = _client(pg_factory)
    assert client.put(path, json=body).status_code == 200

    response = client.put(path, json={key: value for key, value in body.items() if key != missing})

    assert response.status_code == 422
    assert saved() == expected


@pytest.mark.parametrize("write", [_fatigue_write, _settings_write, _race_write, _effort_write])
def test_a_put_with_an_unknown_field_is_refused_and_writes_nothing(pg_factory, write):
    ensure_user(pg_factory, _USER)
    path, body, saved, _ = write(pg_factory)
    before = saved()

    response = _client(pg_factory).put(path, json={**body, "note": "tired"})

    assert response.status_code == 422
    assert saved() == before
