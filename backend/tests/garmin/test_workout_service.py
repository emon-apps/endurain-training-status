"""Sending planned sessions to Garmin Connect, reading what was sent and removing it, with a simulated Garmin client."""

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
import core.pagination as core_pagination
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
    """In-memory stand-in for the table of the workouts sent, one row per user, day and kind.

    Ownership and the day range are the SQL's, checked against PostgreSQL in `tests/postgres/test_garmin_workouts.py`.
    """

    def __init__(self):
        self.rows: dict[tuple[uuid.UUID, date, str], garmin_schema.SentWorkout] = {}

    def get(self, user_id, day, kind, db):
        return self.rows.get((user_id, day, kind))

    def by_id(self, user_id, sent_id, db):
        return next((row for key, row in self.rows.items() if key[0] == user_id and row.id == sent_id), None)

    def between(self, user_id, first_day, last_day, db):
        keys = sorted(k for k in self.rows if k[0] == user_id and first_day <= k[1] <= last_day)
        return [self.rows[k] for k in keys]

    def save(self, user_id, day, kind, workout_id, fingerprint, db):
        self.rows[(user_id, day, kind)] = garmin_schema.SentWorkout(
            id=uuid.uuid4(),
            day=day,
            kind=kind,
            workout_id=workout_id,
            is_scheduled=False,
            scheduled_id=None,
            fingerprint=fingerprint,
        )
        return self.rows[(user_id, day, kind)].id

    def schedule(self, user_id, day, kind, scheduled_id, db):
        row = self.rows[(user_id, day, kind)]
        self.rows[(user_id, day, kind)] = row.model_copy(update={"is_scheduled": True, "scheduled_id": scheduled_id})

    def unschedule(self, user_id, day, kind, db):
        row = self.rows[(user_id, day, kind)]
        self.rows[(user_id, day, kind)] = row.model_copy(update={"is_scheduled": False, "scheduled_id": None})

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
        patch.object(crud, "get_sent_workout_by_id", store.by_id),
        patch.object(crud, "list_sent_workouts", store.between),
        patch.object(crud, "save_sent_workout", store.save),
        patch.object(crud, "mark_scheduled", store.schedule),
        patch.object(crud, "mark_unscheduled", store.unschedule),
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
    real_run, real_strength = ts_integration.run_of_day, ts_integration.strength_of_day
    run = MagicMock(return_value=easy())
    lifting_of_slot = MagicMock(side_effect=lambda user_id, slot, day, db: lifting(slot))
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=MagicMock()),
        patch.object(garmin_workout_service.ts_integration, "run_of_day", run),
        patch.object(garmin_workout_service.ts_integration, "strength_of_day", lifting_of_slot),
        patch.object(garmin_workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=False)),
        patch.object(garmin_workout_service, "_send_pool") as pool,
    ):
        yield SimpleNamespace(
            run=run, strength=lifting_of_slot, pool=pool, real_run=real_run, real_strength=real_strength
        )


def payload(run: ts_contracts.PlannedRun, job_id: uuid.UUID | None = None):
    return garmin_events.WorkoutSendRequestedPayload(user_id=MOCK_USER_ID, job_id=job_id or uuid.uuid4(), run=run)


def strength_payload(plan: ts_contracts.PlannedStrength, job_id: uuid.UUID | None = None):
    return garmin_events.WorkoutSendRequestedPayload(user_id=MOCK_USER_ID, job_id=job_id or uuid.uuid4(), strength=plan)


def send(kind: str, states, day: date = DAY):
    return garmin_workout_service.request_send(
        MOCK_USER_ID, day, kind, states, garmin_helpers.rate_limits(), MagicMock()
    )


def send_run(states, day: date = DAY):
    return send("run", states, day)


def send_strength(slot: str, states, day: date = DAY):
    return send(f"strength_{slot}", states, day)


def queued(states) -> uuid.UUID:
    job = states.begin(MOCK_USER_ID, Kind.WORKOUT, conflict="busy")
    return job.id


# Request


def test_a_send_is_queued_and_audited(request_env, sent, states):
    with jasil_testing.capture_audit() as audit:
        result = send_run(states)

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
        result = send_run(states)

    publish.assert_called_once()
    assert publish.call_args.args[:3] == (MOCK_USER_ID, result.id, easy())
    request_env.pool.submit.assert_not_called()


def test_the_same_run_already_on_the_watch_is_not_sent_again(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy()), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)

    with jasil_testing.capture_audit() as audit:
        result = send_run(states)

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

    result = send_run(states)

    assert result is not None
    assert request_env.pool.submit.call_args.args[1].run == easy()


def test_the_same_run_sent_under_another_name_is_sent_again(request_env, sent, states):
    sent.save(MOCK_USER_ID, DAY, "run", 101, garmin_workout_utils.fingerprint(easy(name="Endurain 35 min")), None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 202, None)

    result = send_run(states)

    assert result is not None
    assert request_env.pool.submit.call_args.args[1].run == easy()


def test_nothing_to_send_on_a_rest_day(request_env, sent, states):
    request_env.run.return_value = None

    with pytest.raises(core_exceptions.InvalidInputError):
        send_run(states)
    request_env.pool.submit.assert_not_called()


def test_nothing_to_send_on_race_day(request_env, sent, states):
    race = {"day": DAY.isoformat(), "kind": "race", "minutes": 0, "session": None, "distance_km": 10.0}
    status = {"suggestion": {"day": DAY.isoformat(), "days": [race]}}
    request_env.run.side_effect = request_env.real_run

    runner = SimpleNamespace(preferred_language="en")
    with (
        patch.object(ts_integration.ts_service, "get_status", return_value=status),
        patch.object(ts_integration.users_integration, "require_user", return_value=runner),
        pytest.raises(core_exceptions.InvalidInputError),
    ):
        send_run(states)
    request_env.pool.submit.assert_not_called()


def test_a_send_needs_a_linked_account(request_env, sent, states):
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=None),
        pytest.raises(core_exceptions.ConflictError),
    ):
        send_run(states)
    request_env.run.assert_not_called()


def test_a_second_send_while_one_runs_is_refused(request_env, sent, states):
    send_run(states)

    with pytest.raises(core_exceptions.JobAlreadyRunningError):
        send_run(states)


# Days to come

YESTERDAY = date(2026, 11, 26)
SATURDAY, SUNDAY, NEXT_MONDAY = date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)


def planned_day(day: date, kind: str, minutes: int) -> dict:
    return {"day": day.isoformat(), "kind": kind, "minutes": minutes, "session": None, "distance_km": None}


@pytest.fixture
def week(request_env):
    """The real reading of the week from Friday `DAY`: easy runs Friday and Saturday, renfo A Saturday, B Sunday.

    Yesterday and next Monday carry an easy run not done, as no status the engine builds does, so that only the
    window from today to Sunday keeps them from being sent.
    """
    days = [
        planned_day(YESTERDAY, "easy", 25),
        planned_day(DAY, "easy", 35),
        planned_day(SATURDAY, "easy", 50),
        planned_day(SUNDAY, "rest", 0),
        planned_day(NEXT_MONDAY, "easy", 45),
    ]
    sessions = [
        {"slot": slot, "is_done": False, **strength.content(slot, 8, [], "threshold", False), "day": day.isoformat()}
        for slot, day in (("a", SATURDAY), ("b", SUNDAY))
    ]
    status = {"suggestion": {"day": DAY.isoformat(), "days": days, "strength": {"sessions": sessions}}}
    request_env.run.side_effect = request_env.real_run
    request_env.strength.side_effect = request_env.real_strength
    ts, users = ts_integration.ts_service, ts_integration.users_integration
    with (
        patch.object(ts, "get_status", return_value=status),
        patch.object(ts, "read_strength_settings", return_value=SimpleNamespace(equipment=[])),
        patch.object(users, "require_user", return_value=SimpleNamespace(preferred_language="en")),
    ):
        yield status


def test_the_run_of_a_day_to_come_is_sent_and_put_on_that_day(request_env, week, linked, sent, states):
    send_run(states, SATURDAY)

    job = request_env.pool.submit.call_args.args[1]
    assert job.run == ts_contracts.PlannedRun(
        day=SATURDAY, kind="easy", name="Easy run", steps=[ts_contracts.PlannedStep(kind="run", seconds=50 * 60)]
    )
    garmin_workout_service.run_send(job, states, garmin_helpers.rate_limits())
    linked.schedule_workout.assert_called_once_with(101, "2026-11-28")
    assert set(sent.rows) == {(MOCK_USER_ID, SATURDAY, "run")}


@pytest.mark.parametrize(("slot", "day"), [("a", SATURDAY), ("b", SUNDAY)])
def test_the_strength_session_of_a_day_to_come_is_sent_and_put_on_that_day(
    request_env, week, linked, sent, states, slot, day
):
    send_strength(slot, states, day)

    job = request_env.pool.submit.call_args.args[1]
    assert (job.run, job.strength.slot, job.strength.day) == (None, slot, day)
    garmin_workout_service.run_send(job, states, garmin_helpers.rate_limits())
    linked.schedule_workout.assert_called_once_with(303, day.isoformat())
    assert set(sent.rows) == {(MOCK_USER_ID, day, f"strength_{slot}")}


@pytest.mark.parametrize(
    ("kind", "day"),
    [
        pytest.param("run", NEXT_MONDAY, id="after-sunday"),
        pytest.param("run", YESTERDAY, id="past"),
        pytest.param("run", SUNDAY, id="rest-day"),
        pytest.param("strength_a", SUNDAY, id="session-given-another-day"),
    ],
)
def test_a_day_without_a_session_to_send_of_that_kind_is_refused(request_env, week, sent, states, kind, day):
    with pytest.raises(core_exceptions.InvalidInputError):
        send(kind, states, day)
    request_env.pool.submit.assert_not_called()


@pytest.mark.parametrize(("slot", "day"), [("a", YESTERDAY), ("b", NEXT_MONDAY)], ids=["past", "after-sunday"])
def test_a_strength_session_outside_today_to_sunday_is_refused(request_env, week, sent, states, slot, day):
    # As with the runs, no status the engine builds gives a session not done on such a day: only the window refuses it.
    session = next(s for s in week["suggestion"]["strength"]["sessions"] if s["slot"] == slot)
    session["day"] = day.isoformat()

    with pytest.raises(core_exceptions.InvalidInputError):
        send_strength(slot, states, day)
    request_env.pool.submit.assert_not_called()


# Job


def test_a_first_send_uploads_stores_then_schedules(linked, sent, states):
    job_id = queued(states)

    garmin_workout_service.run_send(payload(easy(), job_id), states, garmin_helpers.rate_limits())

    uploaded = linked.upload_running_workout.call_args.args[0]
    assert uploaded.workoutName == "Easy run"
    linked.schedule_workout.assert_called_once_with(101, "2026-11-27")
    linked.delete_workout.assert_not_called()
    assert sent.rows[(MOCK_USER_ID, DAY, "run")].model_dump(exclude={"id"}) == {
        "day": DAY,
        "kind": "run",
        "workout_id": 101,
        "is_scheduled": True,
        "scheduled_id": 202,
        "fingerprint": garmin_workout_utils.fingerprint(easy()),
    }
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
    assert send_run(states) is None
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
    send_run(states)

    with pytest.raises(core_exceptions.JobAlreadyRunningError):
        send_strength("a", states)


def test_the_run_route_sends_no_strength_session_on_a_rest_day(request_env, sent, states):
    today = DAY.isoformat()
    rest = {"day": today, "kind": "rest", "minutes": 0, "session": None, "distance_km": None}
    session_a = {"slot": "a", "is_done": False, **strength.content("a", 8, [], "threshold", False), "day": today}
    status = {"suggestion": {"day": today, "days": [rest], "strength": {"sessions": [session_a]}}}
    request_env.run.side_effect = request_env.real_run

    runner = SimpleNamespace(preferred_language="en")
    with (
        patch.object(ts_integration.ts_service, "get_status", return_value=status),
        patch.object(ts_integration.users_integration, "require_user", return_value=runner),
        pytest.raises(core_exceptions.InvalidInputError),
    ):
        send_run(states)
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
    assert list(sent.rows) == [(MOCK_USER_ID, DAY, "strength_a")]
    assert sent.rows[(MOCK_USER_ID, DAY, "strength_a")].model_dump(exclude={"id"}) == {
        "day": DAY,
        "kind": "strength_a",
        "workout_id": 303,
        "is_scheduled": True,
        "scheduled_id": 202,
        "fingerprint": garmin_workout_utils.fingerprint(lifting("a")),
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


# What is on the watch


def send_for_real(request_env, states, kind: str, day: date) -> None:
    """Send a session of the `week` as the page does, and run the job over the simulated client."""
    send(kind, states, day)
    garmin_workout_service.run_send(request_env.pool.submit.call_args.args[1], states, garmin_helpers.rate_limits())


def on_the_watch() -> dict[tuple[date, str], str]:
    page = garmin_workout_service.list_sent(MOCK_USER_ID, core_pagination.PageParams(1, 25), MagicMock())
    assert page.total == len(page.items)
    return {(item.date, item.kind): item.state for item in page.items}


def test_a_session_sent_reads_current_until_the_session_of_its_day_changes(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "run", SATURDAY)
    assert on_the_watch() == {(SATURDAY, "run"): "current"}

    week["suggestion"]["days"][2]["minutes"] = 60

    assert on_the_watch() == {(SATURDAY, "run"): "outdated"}


def test_a_strength_session_moved_to_another_day_leaves_the_one_sent_outdated(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "strength_a", SATURDAY)
    assert on_the_watch() == {(SATURDAY, "strength_a"): "current"}

    week["suggestion"]["strength"]["sessions"][0]["day"] = SUNDAY.isoformat()

    assert on_the_watch() == {(SATURDAY, "strength_a"): "outdated"}


def test_a_pause_declared_over_the_day_sent_leaves_it_outdated(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "run", SATURDAY)

    week["suggestion"]["days"][2] = planned_day(SATURDAY, "pause", 0)

    assert on_the_watch() == {(SATURDAY, "run"): "outdated"}


def test_a_session_uploaded_but_never_put_on_the_calendar_reads_outdated(request_env, week, linked, sent, states):
    linked.schedule_workout.side_effect = garminconnect.GarminConnectConnectionError("down")

    with pytest.raises(garminconnect.GarminConnectConnectionError):
        send_for_real(request_env, states, "run", SATURDAY)

    assert sent.rows[(MOCK_USER_ID, SATURDAY, "run")].is_scheduled is False
    assert on_the_watch() == {(SATURDAY, "run"): "outdated"}


def test_updating_a_session_that_never_reached_the_calendar_only_puts_it_there(request_env, week, linked, sent, states):
    linked.schedule_workout.side_effect = garminconnect.GarminConnectConnectionError("down")
    with pytest.raises(garminconnect.GarminConnectConnectionError):
        send_for_real(request_env, states, "run", SATURDAY)
    linked.schedule_workout.side_effect = None

    send_for_real(request_env, states, "run", SATURDAY)

    linked.upload_running_workout.assert_called_once()
    assert linked.schedule_workout.call_count == 2
    assert on_the_watch() == {(SATURDAY, "run"): "current"}
    assert send_run(states, SATURDAY) is None


def test_the_run_of_a_day_already_run_is_no_longer_read(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "run", DAY)
    send_for_real(request_env, states, "run", SATURDAY)

    week["suggestion"]["days"][1]["is_done"] = True

    assert on_the_watch() == {(SATURDAY, "run"): "current"}


def test_a_strength_session_done_is_no_longer_read(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "strength_a", SATURDAY)
    send_for_real(request_env, states, "run", SATURDAY)

    week["suggestion"]["strength"]["sessions"][0]["is_done"] = True

    assert on_the_watch() == {(SATURDAY, "run"): "current"}


def test_a_strength_session_done_on_another_day_leaves_the_one_sent_outdated(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "strength_a", SATURDAY)

    session = week["suggestion"]["strength"]["sessions"][0]
    session["is_done"], session["day"] = True, YESTERDAY.isoformat()

    assert on_the_watch() == {(SATURDAY, "strength_a"): "outdated"}


def test_only_the_days_from_today_to_sunday_are_read(request_env, week, sent, states):
    for day in (YESTERDAY, DAY, SUNDAY, NEXT_MONDAY):
        sent.save(MOCK_USER_ID, day, "run", 1, "f", None)

    assert on_the_watch() == {(DAY, "run"): "outdated", (SUNDAY, "run"): "outdated"}


def test_a_read_pages_what_it_keeps(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "run", DAY)
    send_for_real(request_env, states, "run", SATURDAY)
    send_for_real(request_env, states, "strength_a", SATURDAY)
    week["suggestion"]["days"][1]["is_done"] = True

    page = garmin_workout_service.list_sent(MOCK_USER_ID, core_pagination.PageParams(2, 1), MagicMock())

    assert (page.total, page.page, page.next) == (2, 2, None)
    assert [(item.date, item.kind) for item in page.items] == [(SATURDAY, "strength_a")]


def test_one_send_is_read_by_its_id_with_its_state(request_env, week, linked, sent, states):
    send_for_real(request_env, states, "run", SATURDAY)
    sent_id = sent.rows[(MOCK_USER_ID, SATURDAY, "run")].id

    read = garmin_workout_service.get_sent(MOCK_USER_ID, sent_id, MagicMock())

    assert read == garmin_schema.SentWorkoutRead(id=sent_id, date=SATURDAY, kind="run", state="current")
    with pytest.raises(core_exceptions.NotFoundError):
        garmin_workout_service.get_sent(uuid.uuid4(), sent_id, MagicMock())


# Removal


def remove(request_env, states, sent_id: uuid.UUID):
    return garmin_workout_service.request_removal(
        MOCK_USER_ID, sent_id, states, garmin_helpers.rate_limits(), MagicMock()
    )


def run_removal(request_env, states) -> None:
    job = request_env.pool.submit.call_args.args[1]
    assert isinstance(job, garmin_events.WorkoutRemovalRequestedPayload)
    garmin_workout_service.run_removal(job, states, garmin_helpers.rate_limits())


def test_a_removal_takes_the_workout_off_the_calendar_and_out_of_the_library_then_forgets_it(
    request_env, week, linked, sent, states
):
    send_for_real(request_env, states, "run", SATURDAY)
    sent_id = sent.rows[(MOCK_USER_ID, SATURDAY, "run")].id

    with jasil_testing.capture_audit() as audit:
        result = remove(request_env, states, sent_id)

    assert (result.kind, result.status) == ("garmin_sync_workout", Status.QUEUED)
    entry = audit.assert_audited(
        garmin_audit_actions.WORKOUT_REMOVE.id,
        target_type="user",
        target_id=str(MOCK_USER_ID),
        target_owner_id=str(MOCK_USER_ID),
    )
    assert entry.details == {"kind": "run"}
    run_removal(request_env, states)
    linked.unschedule_workout.assert_called_once_with(202)
    linked.delete_workout.assert_called_once_with(101)
    assert sent.rows == {}
    assert on_the_watch() == {}
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


def test_a_workout_never_put_on_the_calendar_is_removed_from_the_library(request_env, sent, linked, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "strength_b", 77, "f", None)

    with jasil_testing.capture_audit() as audit:
        remove(request_env, states, sent_id)
    run_removal(request_env, states)

    assert audit.assert_audited(garmin_audit_actions.WORKOUT_REMOVE.id).details == {"kind": "strength"}
    linked.unschedule_workout.assert_not_called()
    linked.delete_workout.assert_called_once_with(77)
    assert sent.rows == {}


def test_a_workout_already_deleted_on_garmin_is_still_forgotten(request_env, sent, linked, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "run", 55, "f", None)
    sent.schedule(MOCK_USER_ID, DAY, "run", 66, None)
    linked.unschedule_workout.side_effect = garminconnect.GarminConnectNotFoundError("404")
    linked.delete_workout.side_effect = garminconnect.GarminConnectNotFoundError("404")

    remove(request_env, states, sent_id)
    run_removal(request_env, states)

    assert sent.rows == {}
    assert states.get(MOCK_USER_ID, Kind.WORKOUT).status == Status.SUCCEEDED


def test_a_workout_taken_off_the_calendar_but_left_in_the_library_stays_and_reads_outdated(
    request_env, week, linked, sent, states
):
    send_for_real(request_env, states, "run", SATURDAY)
    sent_id = sent.rows[(MOCK_USER_ID, SATURDAY, "run")].id
    linked.delete_workout.side_effect = garminconnect.GarminConnectConnectionError("down")

    remove(request_env, states, sent_id)
    with pytest.raises(garminconnect.GarminConnectConnectionError):
        run_removal(request_env, states)

    linked.unschedule_workout.assert_called_once_with(202)
    row = sent.rows[(MOCK_USER_ID, SATURDAY, "run")]
    assert (row.is_scheduled, row.scheduled_id) == (False, None)
    assert on_the_watch() == {(SATURDAY, "run"): "outdated"}


def test_a_removal_delivered_twice_does_nothing_the_second_time(request_env, sent, linked, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "run", 55, "f", None)
    remove(request_env, states, sent_id)
    job = request_env.pool.submit.call_args.args[1]
    garmin_workout_service.run_removal(job, states, garmin_helpers.rate_limits())

    garmin_workout_service.run_removal(job, states, garmin_helpers.rate_limits())

    linked.delete_workout.assert_called_once_with(55)


def test_a_removal_while_a_send_is_queued_is_refused(request_env, sent, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "run", 55, "f", None)
    send_run(states)
    request_env.pool.submit.reset_mock()

    with pytest.raises(core_exceptions.JobAlreadyRunningError):
        remove(request_env, states, sent_id)

    request_env.pool.submit.assert_not_called()
    assert set(sent.rows) == {(MOCK_USER_ID, DAY, "run")}


def test_a_removal_is_published_for_a_worker_with_durable_jobs(request_env, sent, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "run", 55, "f", None)
    with (
        patch.object(garmin_workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=True)),
        patch.object(garmin_workout_service.garmin_event_publishers, "publish_workout_removal_requested") as publish,
    ):
        result = remove(request_env, states, sent_id)

    assert publish.call_args.args[:3] == (MOCK_USER_ID, result.id, sent_id)
    request_env.pool.submit.assert_not_called()


def test_a_removal_needs_a_linked_account(request_env, sent, states):
    sent_id = sent.save(MOCK_USER_ID, DAY, "run", 55, "f", None)
    with (
        patch.object(garmin_workout_service.garmin_service, "get_linked_user_integrations", return_value=None),
        pytest.raises(core_exceptions.ConflictError),
    ):
        remove(request_env, states, sent_id)
    request_env.pool.submit.assert_not_called()


def test_an_unknown_send_is_not_found(request_env, sent, states):
    with (
        jasil_testing.capture_audit() as audit,
        pytest.raises(core_exceptions.NotFoundError),
    ):
        remove(request_env, states, uuid.uuid4())

    audit.assert_not_audited(garmin_audit_actions.WORKOUT_REMOVE.id)
    request_env.pool.submit.assert_not_called()
