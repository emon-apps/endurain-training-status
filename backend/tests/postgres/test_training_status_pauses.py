"""Declared pauses of the training status against real PostgreSQL: one at a time, ended by a run or by hand."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

import core.exceptions as core_exceptions
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.training_status.crud as ts_crud
import modules.training_status.models as ts_models
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=7)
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


def _run(factory, day: date) -> None:
    """An analysed run of 40 minutes on a day."""
    start = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    with factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=_USER,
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
                user_id=_USER,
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


def _pause_from(factory, first: date) -> uuid.UUID:
    with factory() as db:
        pause = ts_crud.create_pause(_USER, first, db)
        db.commit()
    return pause.id


def _pauses(factory) -> list[tuple[date, date | None]]:
    with factory() as db:
        return [(p.first_day, p.last_day) for p in ts_crud.get_pauses(_USER, db)]


def test_a_second_pause_is_refused_while_one_lasts(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.start_pause(_USER, db)
    with pg_factory() as db, pytest.raises(core_exceptions.ConflictError):
        ts_service.start_pause(_USER, db)
    assert _pauses(pg_factory) == [(date.today(), None)]


def test_a_pause_ended_by_a_run_is_closed_on_its_eve_when_a_new_one_starts(pg_factory):
    ensure_user(pg_factory, _USER)
    today = date.today()
    _pause_from(pg_factory, today - timedelta(days=10))
    _run(pg_factory, today - timedelta(days=10))  # the day it was declared: does not end it
    _run(pg_factory, today - timedelta(days=3))
    with pg_factory() as db:
        ts_service.start_pause(_USER, db)
    assert _pauses(pg_factory) == [(today - timedelta(days=10), today - timedelta(days=4)), (today, None)]


def test_ending_a_pause_keeps_its_past_days_and_removes_one_declared_today(pg_factory):
    ensure_user(pg_factory, _USER)
    today = date.today()
    older = _pause_from(pg_factory, today - timedelta(days=5))
    with pg_factory() as db:
        ts_service.end_pause(_USER, older, db)
    assert _pauses(pg_factory) == [(today - timedelta(days=5), today - timedelta(days=1))]
    with pg_factory() as db, pytest.raises(core_exceptions.ConflictError):
        ts_service.end_pause(_USER, older, db)

    with pg_factory() as db:
        fresh = ts_service.start_pause(_USER, db)
        ts_service.end_pause(_USER, fresh.id, db)
    assert _pauses(pg_factory) == [(today - timedelta(days=5), today - timedelta(days=1))]


def test_a_pause_of_someone_else_is_not_found(pg_factory):
    ensure_user(pg_factory, _USER)
    other = uuid.UUID(int=8)
    ensure_user(pg_factory, other)
    with pg_factory() as db:
        theirs = ts_service.start_pause(other, db)
    with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
        ts_service.end_pause(_USER, theirs.id, db)
