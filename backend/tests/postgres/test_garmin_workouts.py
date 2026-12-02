"""The workouts sent to Garmin Connect keep one row per user, day and kind, against real PostgreSQL."""

import uuid
from datetime import date

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import modules.garmin.crud as garmin_crud
from tests._helpers import alembic_chain
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=41)
_DAY = date(2026, 11, 27)
_BEFORE_KINDS = "1a7ac9e74123"


def test_a_run_and_a_strength_session_of_the_same_day_are_kept_apart(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        garmin_crud.save_sent_workout(_USER, _DAY, "run", 101, "f-run", db)
        garmin_crud.save_sent_workout(_USER, _DAY, "strength_a", 303, "f-a", db)
        garmin_crud.mark_scheduled(_USER, _DAY, "strength_a", 404, db)
        db.commit()

    with pg_factory() as db:
        run = garmin_crud.get_sent_workout(_USER, _DAY, "run", db)
        lifting = garmin_crud.get_sent_workout(_USER, _DAY, "strength_a", db)
        assert garmin_crud.get_sent_workout(_USER, _DAY, "strength_b", db) is None
    assert run is not None and lifting is not None
    assert (run.workout_id, run.is_scheduled, run.scheduled_id, run.fingerprint) == (101, False, None, "f-run")
    assert (lifting.workout_id, lifting.is_scheduled, lifting.scheduled_id) == (303, True, 404)

    with pg_factory() as db:
        garmin_crud.delete_sent_workout(_USER, _DAY, "strength_a", db)
        db.commit()
    with pg_factory() as db:
        assert garmin_crud.get_sent_workout(_USER, _DAY, "strength_a", db) is None
        assert garmin_crud.get_sent_workout(_USER, _DAY, "run", db) is not None


def test_a_second_workout_of_the_same_kind_and_day_is_refused(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        garmin_crud.save_sent_workout(_USER, _DAY, "strength_b", 1, "f", db)
        with pytest.raises(IntegrityError):
            garmin_crud.save_sent_workout(_USER, _DAY, "strength_b", 2, "f", db)


_INSERT_BEFORE_KINDS = sa.text(
    "INSERT INTO garmin_workouts (id, user_id, day, workout_id, fingerprint) "
    "VALUES (gen_random_uuid(), :user_id, :day, :workout_id, 'f')"
)
_INSERT = sa.text(
    "INSERT INTO garmin_workouts (id, user_id, day, kind, workout_id, fingerprint) "
    "VALUES (gen_random_uuid(), :user_id, :day, :kind, :workout_id, 'f')"
)


def test_the_kind_revision_files_the_rows_as_runs_and_its_downgrade_drops_the_strength_sessions(upgrade_db):
    alembic_chain.upgrade(upgrade_db, _BEFORE_KINDS)
    ensure_user(sessionmaker(bind=upgrade_db), _USER)
    with upgrade_db.begin() as connection:
        connection.execute(_INSERT_BEFORE_KINDS, {"user_id": _USER, "day": _DAY, "workout_id": 1})

    alembic_chain.upgrade(upgrade_db, "head")
    with upgrade_db.begin() as connection:
        assert connection.execute(sa.text("SELECT workout_id, kind FROM garmin_workouts")).all() == [(1, "run")]
        connection.execute(_INSERT, {"user_id": _USER, "day": _DAY, "kind": "strength_a", "workout_id": 2})
        connection.execute(_INSERT, {"user_id": _USER, "day": _DAY, "kind": "strength_b", "workout_id": 3})

    alembic_chain.downgrade(upgrade_db, _BEFORE_KINDS)
    with upgrade_db.connect() as connection:
        assert connection.execute(sa.text("SELECT workout_id FROM garmin_workouts")).all() == [(1,)]
        with pytest.raises(IntegrityError):
            connection.execute(_INSERT_BEFORE_KINDS, {"user_id": _USER, "day": _DAY, "workout_id": 4})
