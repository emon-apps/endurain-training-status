"""The workouts sent to Garmin Connect keep one row per user, day and kind, against real PostgreSQL."""

import uuid
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import jasil.testing as jasil_testing
import pytest
import sqlalchemy as sa
from jasil.backends.state_memory import MemoryState
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import core.exceptions as core_exceptions
import modules.auth.schema as auth_schema
import modules.garmin.crud as garmin_crud
import modules.garmin.events as garmin_events
import modules.garmin.models as garmin_models
import modules.garmin.service as garmin_service
import modules.garmin.sync_state_store as garmin_sync_state_store
import modules.garmin.workout_service as garmin_workout_service
from tests._helpers import alembic_chain
from tests._helpers import garmin as garmin_helpers
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=41)
_OTHER = uuid.UUID(int=42)
_DAY = date(2026, 11, 27)
_BEFORE_KINDS = "1a7ac9e74123"
_Workout = garmin_models.GarminWorkout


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


def _send_both(factory) -> None:
    for user_id in (_USER, _OTHER):
        ensure_user(factory, user_id)
    with factory() as db:
        for user_id in (_USER, _OTHER):
            garmin_crud.save_sent_workout(user_id, _DAY, "run", 101, "f-run", db)
            garmin_crud.save_sent_workout(user_id, date(2026, 11, 28), "strength_a", 303, "f-a", db)
            garmin_crud.mark_scheduled(user_id, _DAY, "run", 202, db)
        db.commit()


def _kinds_left(factory, user_id: uuid.UUID) -> set[str]:
    with factory() as db:
        rows = db.execute(sa.select(_Workout.kind).where(_Workout.user_id == user_id)).scalars()
        return set(rows)


def test_unlinking_forgets_the_workouts_sent_to_the_account_and_only_the_users(pg_factory):
    _send_both(pg_factory)
    with (
        pg_factory() as db,
        patch.object(garmin_service.user_integrations_integration, "unlink_garminconnect_account"),
        jasil_testing.capture_audit(),
    ):
        garmin_service.unlink_account(_USER, auth_schema.StepUpVerification(current_password="pw"), MagicMock(), db)

    assert _kinds_left(pg_factory, _USER) == set()
    assert _kinds_left(pg_factory, _OTHER) == {"run", "strength_a"}


def test_a_refused_step_up_forgets_nothing(pg_factory):
    _send_both(pg_factory)
    verify = MagicMock(side_effect=core_exceptions.StepUpFailedError("no"))
    with (
        pg_factory() as db,
        patch.object(garmin_service.user_integrations_integration, "unlink_garminconnect_account"),
        pytest.raises(core_exceptions.StepUpFailedError),
    ):
        garmin_service.unlink_account(_USER, auth_schema.StepUpVerification(current_password="pw"), verify, db)

    assert _kinds_left(pg_factory, _USER) == {"run", "strength_a"}


def test_an_expired_token_unlink_keeps_the_workouts_sent(pg_factory):
    _send_both(pg_factory)
    with (
        pg_factory() as db,
        patch.object(
            garmin_service.user_integrations_integration, "unlink_garminconnect_account_if_token", return_value=True
        ),
        patch.object(
            garmin_service.notifications_integration,
            "create_garmin_token_expired_notification",
            return_value=("n", "ws"),
        ),
        patch.object(garmin_service.notifications_integration, "push_notification"),
        jasil_testing.capture_audit(),
    ):
        garmin_service.unlink_expired_account(_USER, {"di_token": "old"}, db)

    assert _kinds_left(pg_factory, _USER) == {"run", "strength_a"}


def _id_of(factory, user_id: uuid.UUID, day: date, kind: str) -> uuid.UUID:
    with factory() as db:
        return db.execute(
            sa.select(_Workout.id).where(_Workout.user_id == user_id, _Workout.day == day, _Workout.kind == kind)
        ).scalar_one()


def test_the_sends_of_a_range_are_the_users_alone_by_day_then_kind(pg_factory):
    _send_both(pg_factory)
    with pg_factory() as db:
        garmin_crud.save_sent_workout(_USER, date(2026, 11, 26), "run", 1, "before", db)
        garmin_crud.save_sent_workout(_USER, date(2026, 11, 30), "run", 2, "after", db)
        db.commit()

    with pg_factory() as db:
        sent = garmin_crud.list_sent_workouts(_USER, _DAY, date(2026, 11, 29), db)

    assert [(s.day, s.kind, s.workout_id, s.is_scheduled) for s in sent] == [
        (_DAY, "run", 101, True),
        (date(2026, 11, 28), "strength_a", 303, False),
    ]
    assert sent[0].id == _id_of(pg_factory, _USER, _DAY, "run")


def test_a_send_is_read_by_id_by_its_owner_alone(pg_factory):
    _send_both(pg_factory)
    sent_id = _id_of(pg_factory, _USER, _DAY, "run")

    with pg_factory() as db:
        own = garmin_crud.get_sent_workout_by_id(_USER, sent_id, db)
        foreign = garmin_crud.get_sent_workout_by_id(_OTHER, sent_id, db)

    assert own is not None and (own.day, own.kind, own.scheduled_id) == (_DAY, "run", 202)
    assert foreign is None


def test_a_send_taken_off_the_calendar_is_kept_unscheduled_for_its_owner_alone(pg_factory):
    _send_both(pg_factory)

    with pg_factory() as db:
        garmin_crud.mark_unscheduled(_USER, _DAY, "run", db)
        db.commit()
    with pg_factory() as db:
        own = garmin_crud.get_sent_workout(_USER, _DAY, "run", db)
        other = garmin_crud.get_sent_workout(_OTHER, _DAY, "run", db)

    assert own is not None and (own.is_scheduled, own.scheduled_id) == (False, None)
    assert other is not None and (other.is_scheduled, other.scheduled_id) == (True, 202)


def test_a_user_cannot_remove_the_send_of_another(pg_factory):
    _send_both(pg_factory)
    sent_id = _id_of(pg_factory, _USER, _DAY, "run")
    states = garmin_sync_state_store.GarminSyncStateStore(state=MemoryState())

    with (
        pg_factory() as db,
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=MagicMock()),
        patch.object(garmin_workout_service, "_send_pool") as pool,
        jasil_testing.capture_audit() as audit,
        pytest.raises(core_exceptions.NotFoundError),
    ):
        garmin_workout_service.request_removal(_OTHER, sent_id, states, garmin_helpers.rate_limits(), db)

    pool.submit.assert_not_called()
    audit.assert_not_audited("garmin.workout.remove")
    assert _kinds_left(pg_factory, _USER) == {"run", "strength_a"}


def test_a_removal_job_reads_the_send_again_for_its_own_user(pg_factory):
    _send_both(pg_factory)
    sent_id = _id_of(pg_factory, _USER, _DAY, "run")
    states = garmin_sync_state_store.GarminSyncStateStore(state=MemoryState())
    client = MagicMock()

    @contextmanager
    def linked(user_id, rate_limits):
        yield SimpleNamespace(client=client, token={"t": 1})

    def remove_as(user_id: uuid.UUID) -> None:
        job = states.begin(user_id, garmin_workout_service._KIND, conflict="busy")
        payload = garmin_events.WorkoutRemovalRequestedPayload(user_id=user_id, job_id=job.id, sent_id=sent_id)
        garmin_workout_service.run_removal(payload, states, garmin_helpers.rate_limits())

    with (
        patch.object(garmin_workout_service.garmin_service, "linked_session", linked),
        patch.object(garmin_workout_service.core_database, "SessionLocal", pg_factory),
    ):
        remove_as(_OTHER)
        assert _kinds_left(pg_factory, _USER) == {"run", "strength_a"}
        client.delete_workout.assert_not_called()

        remove_as(_USER)

    client.unschedule_workout.assert_called_once_with(202)
    client.delete_workout.assert_called_once_with(101)
    assert _kinds_left(pg_factory, _USER) == {"strength_a"}
    assert _kinds_left(pg_factory, _OTHER) == {"run", "strength_a"}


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
