"""Sending the day's run and strength sessions to Garmin Connect, against a simulated Garmin client."""

import uuid
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import garminconnect
import jasil.testing as jasil_testing
import pytest
from jasil.backends.state_memory import MemoryState
from pydantic import ValidationError

import core.exceptions as core_exceptions
import modules.auth.schema as auth_schema
import modules.garmin.audit_actions as garmin_audit_actions
import modules.garmin.constants as garmin_constants
import modules.garmin.crud as garmin_crud
import modules.garmin.events as garmin_events
import modules.garmin.schema as garmin_schema
import modules.garmin.sync_state_store as garmin_sync_state_store
import modules.garmin.workout_service as garmin_workout_service
import modules.garmin.workout_utils as garmin_workout_utils
import modules.training_status.contracts as ts_contracts
import modules.training_status.integration_service as ts_integration
from modules.training_status import strength
from tests._helpers import garmin as garmin_helpers
from tests._helpers.auth import MOCK_USER_ID

DAY = date(2026, 11, 27)
Kind = garmin_constants.SyncKind
Status = garmin_constants.SyncStatus
TODAYS_RUN = ts_integration.todays_run


def easy(minutes: int = 35, name: str = "Easy run") -> ts_contracts.PlannedRun:
    return ts_contracts.PlannedRun(
        day=DAY,
        kind="easy",
        name=name,
        steps=[ts_contracts.PlannedStep(kind="run", seconds=minutes * 60)],
    )


def lifting(slot: str = "a", reps: int = 8) -> ts_contracts.PlannedStrength:
    squat = ts_contracts.PlannedExercise(
        category="SQUAT", exercise_name="AIR_SQUAT", sets=2, reps=reps, per_side=False, rest_seconds=60
    )
    return ts_contracts.PlannedStrength(day=DAY, slot=slot, name=f"Renfo {slot.upper()}", minutes=20, exercises=[squat])


class Sent:
    """In-memory stand-in for the table of the workouts sent, one row per user, day and kind."""

    def __init__(self):
        self.rows: dict[tuple[uuid.UUID, date, str], garmin_schema.SentWorkout] = {}

    def get(self, user_id, day, kind, db):
        return self.rows.get((user_id, day, kind))

    def save(self, user_id, day, kind, workout_id, fingerprint, db):
        self.rows[(user_id, day, kind)] = garmin_schema.SentWorkout(
            day=day, workout_id=workout_id, is_scheduled=False, scheduled_id=None, fingerprint=fingerprint
        )

    def schedule(self, user_id, day, kind, scheduled_id, db):
        row = self.rows[(user_id, day, kind)]
        self.rows[(user_id, day, kind)] = row.model_copy(update={"is_scheduled": True, "scheduled_id": scheduled_id})

    def delete(self, user_id, day, kind, db):
        self.rows.pop((user_id, day, kind), None)

    def delete_all(self, user_id, db):
        self.rows = {key: row for key, row in self.rows.items() if key[0] != user_id}


@pytest.fixture
def sent():
    store = Sent()
    crud = garmin_workout_service.garmin_crud
    with (
        patch.object(crud, "get_sent_workout", store.get),
        patch.object(crud, "save_sent_workout", store.save),
        patch.object(crud, "mark_scheduled", store.schedule),
        patch.object(crud, "delete_sent_workout", store.delete),
        patch.object(garmin_workout_service.core_database, "SessionLocal", MagicMock()),
    ):
        yield store


@pytest.fixture
def states():
    return garmin_sync_state_store.GarminSyncStateStore(state=MemoryState())


@pytest.fixture
def client():
    fake = MagicMock()
    fake.upload_running_workout.return_value = {"workoutId": 101, "workoutName": "Easy run"}
    fake.upload_strength_workout.return_value = {"workoutId": 303, "workoutName": "Renfo A"}
    fake.schedule_workout.return_value = {"workoutScheduleId": 202, "calendarDate": DAY.isoformat()}
    return fake


@pytest.fixture
def linked(client):
    @contextmanager
    def session(user_id, rate_limits):
        yield SimpleNamespace(client=client, token={"t": 1})

    with patch.object(garmin_workout_service.garmin_service, "linked_session", session):
        yield client


@pytest.fixture
def request_env():
    run = MagicMock(return_value=easy())
    lifting_of_slot = MagicMock(side_effect=lambda user_id, slot, db: lifting(slot))
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=MagicMock()),
        patch.object(garmin_workout_service.ts_integration, "todays_run", run),
        patch.object(garmin_workout_service.ts_integration, "todays_strength", lifting_of_slot),
        patch.object(garmin_workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=False)),
        patch.object(garmin_workout_service, "_send_pool") as pool,
    ):
        yield SimpleNamespace(run=run, strength=lifting_of_slot, pool=pool)


def payload(run: ts_contracts.PlannedRun, job_id: uuid.UUID | None = None):
    return garmin_events.WorkoutSendRequestedPayload(user_id=MOCK_USER_ID, job_id=job_id or uuid.uuid4(), run=run)


def strength_payload(plan: ts_contracts.PlannedStrength, job_id: uuid.UUID | None = None):
    return garmin_events.WorkoutSendRequestedPayload(user_id=MOCK_USER_ID, job_id=job_id or uuid.uuid4(), strength=plan)


def send_strength(slot: str, states):
    return garmin_workout_service.request_strength_send(
        MOCK_USER_ID, slot, states, garmin_helpers.rate_limits(), MagicMock()
    )


def queued(states) -> uuid.UUID:
    job = states.begin(MOCK_USER_ID, Kind.WORKOUT, conflict="busy")
    return job.id


# Request


def test_a_send_is_queued_and_audited(request_env, sent, states):
    with jasil_testing.capture_audit() as audit:
        result = garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    assert result.kind == "garmin_sync_workout"
    assert result.status == Status.QUEUED
    job_payload = request_env.pool.submit.call_args.args[1]
    assert (job_payload.run, job_payload.job_id) == (easy(), result.id)
    entry = audit.assert_audited(
        garmin_audit_actions.WORKOUT_SEND.id,
        target_type="user",
        target_id=str(MOCK_USER_ID),
        target_owner_id=str(MOCK_USER_ID),
    )
    assert entry.details == {"kind": "easy"}


def test_a_send_is_published_for_a_worker_with_durable_jobs(request_env, sent, states):
    with (
        patch.object(garmin_workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=True)),
        patch.object(garmin_workout_service.garmin_event_publishers, "publish_workout_send_requested") as publish,
    ):
        result = garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    publish.assert_called_once()
    assert publish.call_args.args[:3] == (MOCK_USER_ID, result.id, easy())
    request_env.pool.submit.assert_not_called()


def test_the_same_run_already_on_the_watch_is_not_sent_again(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)

    with jasil_testing.capture_audit() as audit:
        result = garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    assert result is None
    request_env.pool.submit.assert_not_called()
    audit.assert_not_audited(garmin_audit_actions.WORKOUT_SEND.id)


def test_the_run_sent_before_an_unlink_is_sent_again_to_the_account_linked_after(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)
    with (
        patch.object(garmin_crud, "delete_sent_workouts", sent.delete_all),
        patch.object(
            garmin_workout_service.garmin_service.user_integrations_integration, "unlink_garminconnect_account"
        ),
        jasil_testing.capture_audit(),
    ):
        garmin_workout_service.garmin_service.unlink_account(
            MOCK_USER_ID, auth_schema.StepUpVerification(current_password="pw"), MagicMock(), MagicMock()
        )

    result = garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    assert result is not None
    assert request_env.pool.submit.call_args.args[1].run == easy()


def test_the_same_run_sent_under_another_name_is_sent_again(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy(name="Endurain 35 min")), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)

    result = garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    assert result is not None
    assert request_env.pool.submit.call_args.args[1].run == easy()


def test_nothing_to_send_on_a_rest_day(request_env, sent, states):
    request_env.run.return_value = None

    with pytest.raises(core_exceptions.InvalidInputError):
        garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())
    request_env.pool.submit.assert_not_called()


def test_nothing_to_send_on_race_day(request_env, sent, states):
    race = {"day": DAY.isoformat(), "kind": "race", "minutes": 0, "session": None, "distance_km": 10.0}
    status = {"suggestion": {"day": DAY.isoformat(), "days": [race]}}
    request_env.run.side_effect = TODAYS_RUN

    runner = SimpleNamespace(preferred_language="en")
    with (
        patch.object(ts_integration.ts_service, "get_status", return_value=status),
        patch.object(ts_integration.users_integration, "require_user", return_value=runner),
        pytest.raises(core_exceptions.InvalidInputError),
    ):
        garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())
    request_env.pool.submit.assert_not_called()


def test_a_send_needs_a_linked_account(request_env, sent, states):
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=None),
        pytest.raises(core_exceptions.ConflictError),
    ):
        garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())
    request_env.run.assert_not_called()


def test_a_second_send_while_one_runs_is_refused(request_env, sent, states):
    garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    with pytest.raises(core_exceptions.JobAlreadyRunningError):
        garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())


# Job


def test_a_first_send_uploads_stores_then_schedules(linked, sent, states):
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    uploaded = linked.upload_running_workout.call_args.args[0]
    assert uploaded.workoutName == "Easy run"
    linked.schedule_workout.assert_called_once_with(101, "2026-11-27")
    linked.delete_workout.assert_not_called()
    assert sent.rows[(MOCK_USER_ID, DAY, "run")] == garmin_schema.SentWorkout(
        day=DAY,
        workout_id=101,
        is_scheduled=True,
        scheduled_id=202,
        fingerprint=garmin_workout_utils.fingerprint(easy()),
    )
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


def test_a_changed_run_replaces_only_the_workout_endurain_sent(linked, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 55, garmin_workout_utils.fingerprint(easy(40)), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 66, None)
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    linked.unschedule_workout.assert_called_once_with(66)
    linked.delete_workout.assert_called_once_with(55)
    assert sent.rows[(MOCK_USER_ID, DAY, "run")].workout_id == 101


def test_a_workout_already_removed_on_garmin_does_not_stop_the_replacement(linked, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 55, garmin_workout_utils.fingerprint(easy(40)), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 66, None)
    linked.unschedule_workout.side_effect = garminconnect.GarminConnectNotFoundError("404")
    linked.delete_workout.side_effect = garminconnect.GarminConnectNotFoundError("404")
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    assert sent.rows[(MOCK_USER_ID, DAY, "run")].scheduled_id == 202
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


def test_a_workout_uploaded_but_not_scheduled_is_only_scheduled(linked, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy()), None)
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    linked.upload_running_workout.assert_not_called()
    linked.schedule_workout.assert_called_once_with(101, "2026-11-27")
    assert sent.rows[(MOCK_USER_ID, DAY, "run")].scheduled_id == 202


def test_a_schedule_answer_without_an_id_is_never_scheduled_again(linked, sent, states, request_env):
    linked.schedule_workout.return_value = {}
    garmin_workout_service.run_send(payload(easy(), queued(states)), states, garmin_helpers.rate_limits())

    assert sent.rows[(MOCK_USER_ID, DAY, "run")].is_scheduled is True
    assert garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock()) is None
    garmin_workout_service.run_send(payload(easy(), queued(states)), states, garmin_helpers.rate_limits())
    linked.schedule_workout.assert_called_once()
    linked.upload_running_workout.assert_called_once()


def test_an_upload_answer_without_an_id_records_nothing(linked, sent, states):
    linked.upload_running_workout.return_value = {}

    with pytest.raises(core_exceptions.DependencyFailedError):
        garmin_workout_service.run_send(payload(easy(), queued(states)), states, garmin_helpers.rate_limits())

    assert sent.rows == {}
    linked.schedule_workout.assert_not_called()
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.FAILED


def test_a_rate_limited_send_fails_without_writing(linked, sent, states):
    linked.upload_running_workout.side_effect = garminconnect.GarminConnectTooManyRequestsError("429")
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    assert sent.rows == {}
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.FAILED


def test_a_rejected_token_unlinks_the_account(linked, sent, states):
    linked.upload_running_workout.side_effect = garminconnect.GarminConnectAuthenticationError("401")
    job_id = queued(states)

    with patch.object(garmin_workout_service.garmin_service, "handle_rejected_token") as rejected:
        garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    rejected.assert_called_once()
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.FAILED


def test_an_unlinked_account_sends_nothing(sent, states):
    @contextmanager
    def no_session(user_id, rate_limits):
        yield None

    job_id = queued(states)
    with patch.object(garmin_workout_service.garmin_service, "linked_session", no_session):
        garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.FAILED


# Strength sessions


def test_a_strength_send_queues_the_session_of_its_slot(request_env, sent, states):
    with jasil_testing.capture_audit() as audit:
        result = send_strength("b", states)

    request_env.strength.assert_called_once()
    assert request_env.strength.call_args.args[1] == "b"
    job_payload = request_env.pool.submit.call_args.args[1]
    assert (job_payload.run, job_payload.strength, job_payload.job_id) == (None, lifting("b"), result.id)
    entry = audit.assert_audited(garmin_audit_actions.WORKOUT_SEND.id, target_id=str(MOCK_USER_ID))
    assert entry.details == {"kind": "strength"}


def test_a_strength_send_is_published_for_a_worker_with_durable_jobs(request_env, sent, states):
    with (
        patch.object(garmin_workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=True)),
        patch.object(garmin_workout_service.garmin_event_publishers, "publish_workout_send_requested") as publish,
    ):
        result = send_strength("a", states)

    assert publish.call_args.args[:3] == (MOCK_USER_ID, result.id, lifting("a"))


def test_no_strength_send_when_the_slot_has_no_session_today(request_env, sent, states):
    request_env.strength.side_effect = None
    request_env.strength.return_value = None

    with pytest.raises(core_exceptions.InvalidInputError):
        send_strength("a", states)
    request_env.pool.submit.assert_not_called()


def test_the_same_strength_session_already_on_the_watch_is_not_sent_again(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "strength_a", 303, garmin_workout_utils.fingerprint(lifting("a")), None)
    sent.schedule(MOCK_USER_ID, DAY, "strength_a", 404, None)

    assert send_strength("a", states) is None
    assert send_strength("b", states) is not None


def test_a_run_already_on_the_watch_does_not_hold_back_the_strength_session(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)

    assert send_strength("a", states) is not None


def test_a_strength_send_needs_a_linked_account(request_env, sent, states):
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=None),
        pytest.raises(core_exceptions.ConflictError),
    ):
        send_strength("a", states)
    request_env.strength.assert_not_called()


def test_a_strength_send_while_a_run_is_sent_is_refused(request_env, sent, states):
    garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())

    with pytest.raises(core_exceptions.JobAlreadyRunningError):
        send_strength("a", states)


def test_the_run_route_sends_no_strength_session_on_a_rest_day(request_env, sent, states):
    today = DAY.isoformat()
    rest = {"day": today, "kind": "rest", "minutes": 0, "session": None, "distance_km": None}
    session_a = {"slot": "a", "is_done": False, **strength.content("a", 8, [], "threshold", False), "day": today}
    status = {"suggestion": {"day": today, "days": [rest], "strength": {"sessions": [session_a]}}}
    request_env.run.side_effect = TODAYS_RUN

    runner = SimpleNamespace(preferred_language="en")
    with (
        patch.object(ts_integration.ts_service, "get_status", return_value=status),
        patch.object(ts_integration.users_integration, "require_user", return_value=runner),
        pytest.raises(core_exceptions.InvalidInputError),
    ):
        garmin_workout_service.request_send(MOCK_USER_ID, states, garmin_helpers.rate_limits(), MagicMock())
    request_env.pool.submit.assert_not_called()
    request_env.strength.assert_not_called()


def test_a_first_strength_send_uploads_a_strength_workout_on_its_own_row(linked, sent, states):
    garmin_workout_service.run_send(
        strength_payload(lifting("a"), queued(states)), states, garmin_helpers.rate_limits()
    )

    uploaded = linked.upload_strength_workout.call_args.args[0]
    assert uploaded.workoutName == "Renfo A"
    linked.upload_running_workout.assert_not_called()
    linked.schedule_workout.assert_called_once_with(303, "2026-11-27")
    assert sent.rows == {
        (MOCK_USER_ID, DAY, "strength_a"): garmin_schema.SentWorkout(
            day=DAY,
            workout_id=303,
            is_scheduled=True,
            scheduled_id=202,
            fingerprint=garmin_workout_utils.fingerprint(lifting("a")),
        )
    }
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


def test_a_strength_session_sent_the_day_of_a_run_leaves_the_run_on_garmin(linked, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 55, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 66, None)
    run_row = sent.rows[(MOCK_USER_ID, DAY, "run")]

    garmin_workout_service.run_send(
        strength_payload(lifting("a"), queued(states)), states, garmin_helpers.rate_limits()
    )

    linked.unschedule_workout.assert_not_called()
    linked.delete_workout.assert_not_called()
    linked.upload_running_workout.assert_not_called()
    assert sent.rows[(MOCK_USER_ID, DAY, "run")] == run_row
    assert sent.rows[(MOCK_USER_ID, DAY, "strength_a")].workout_id == 303


def test_sessions_a_and_b_sent_the_same_day_both_stay(linked, sent, states):
    garmin_workout_service.run_send(
        strength_payload(lifting("a"), queued(states)), states, garmin_helpers.rate_limits()
    )
    linked.upload_strength_workout.return_value = {"workoutId": 304}

    garmin_workout_service.run_send(
        strength_payload(lifting("b"), queued(states)), states, garmin_helpers.rate_limits()
    )

    linked.delete_workout.assert_not_called()
    assert {key[2]: row.workout_id for key, row in sent.rows.items()} == {"strength_a": 303, "strength_b": 304}


def test_a_changed_strength_session_replaces_only_its_own_workout(linked, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 55, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 66, None)
    sent.save(MOCK_USER_ID, DAY, "strength_a", 77, garmin_workout_utils.fingerprint(lifting("a", reps=10)), None)
    sent.schedule(MOCK_USER_ID, DAY, "strength_a", 88, None)
    sent.save(MOCK_USER_ID, DAY, "strength_b", 99, garmin_workout_utils.fingerprint(lifting("b")), None)

    garmin_workout_service.run_send(
        strength_payload(lifting("a"), queued(states)), states, garmin_helpers.rate_limits()
    )

    linked.unschedule_workout.assert_called_once_with(88)
    linked.delete_workout.assert_called_once_with(77)
    assert {key[2]: row.workout_id for key, row in sent.rows.items()} == {
        "run": 55,
        "strength_a": 303,
        "strength_b": 99,
    }


def test_a_send_queued_before_strength_sessions_still_runs(linked, sent, states):
    queued_before = {"user_id": str(MOCK_USER_ID), "job_id": str(queued(states)), "run": easy().model_dump(mode="json")}

    old = garmin_events.WorkoutSendRequestedPayload.model_validate(queued_before)
    garmin_workout_service.run_send(old, states, garmin_helpers.rate_limits())

    assert (old.run, old.strength) == (easy(), None)
    linked.upload_running_workout.assert_called_once()
    assert list(sent.rows) == [(MOCK_USER_ID, DAY, "run")]
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


@pytest.mark.parametrize("planned", [{}, {"run": easy(), "strength": lifting()}], ids=["neither", "both"])
def test_a_send_carries_exactly_one_planned_session(planned):
    with pytest.raises(ValidationError, match="exactly one"):
        garmin_events.WorkoutSendRequestedPayload(user_id=MOCK_USER_ID, job_id=uuid.uuid4(), **planned)
