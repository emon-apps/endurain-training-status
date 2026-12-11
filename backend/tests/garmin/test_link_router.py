"""Tests for the Garmin Connect link routes."""

import uuid
from datetime import UTC, date, datetime
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jasil.backends.state_memory import MemoryState

import core.database as core_database
import core.exceptions as core_exceptions
import core.job_status as core_job_status
import modules.garmin.constants as garmin_constants
import modules.garmin.dependencies as garmin_dependencies
import modules.garmin.link_state_store as link_state_store
import modules.garmin.mfa_code_store as mfa_code_store
import modules.garmin.rate_limit_store as rate_limit_store
import modules.garmin.schema as garmin_schema
import modules.garmin.sync_state_store as sync_state_store
import modules.training_status.contracts as ts_contracts
from tests._helpers.auth import MOCK_USER_ID

_JOB_ID = uuid.UUID("a1000000-0000-4000-8000-000000000021")
_BODY = {"username": "me@example.com", "password": "pw", "is_cn": False}


def _client(user_id: uuid.UUID = MOCK_USER_ID):
    import modules.auth.dependencies as auth_deps
    import modules.garmin.router as router

    state = MemoryState()
    link_states = link_state_store.GarminLinkStateStore(state=state)
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(router.router, prefix="/garmin")
    app.add_api_route("/jobs/{job_id}", lambda job_id: None, name="read_job")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: user_id
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[auth_deps.get_step_up_verifier] = lambda: lambda step_up, action: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    app.dependency_overrides[garmin_dependencies.get_garmin_link_state_store] = lambda: link_states
    app.dependency_overrides[garmin_dependencies.get_garmin_mfa_code_store] = lambda: mfa_code_store.GarminMFACodeStore(
        state=state
    )
    app.dependency_overrides[garmin_dependencies.get_garmin_sync_state_store] = lambda: (
        sync_state_store.GarminSyncStateStore(state=state)
    )
    return TestClient(app), link_states


@pytest.fixture(autouse=True)
def users_today():
    with patch("modules.garmin.sync_service.users_integration.local_today", return_value=date(2026, 1, 31)):
        yield


@patch("modules.garmin.link_service._link_pool")
def test_link_returns_running_at_once_and_starts_the_login(mock_start):
    client, link_states = _client()

    response = client.post("/garmin/link", json=_BODY)

    assert response.status_code == 202
    body = response.json()
    assert body["kind"] == "garmin_link"
    assert (body["status"], body["error_code"], body["finished_at"], body["mfa_required"]) == (
        "running",
        None,
        None,
        False,
    )
    assert response.headers["Content-Location"] == f"/jobs/{body['id']}"
    assert link_states.current_job(MOCK_USER_ID).id == uuid.UUID(body["id"])
    assert link_states.get(MOCK_USER_ID).status == core_job_status.JobState.RUNNING
    assert mock_start.submit.call_args.args[1:4] == (MOCK_USER_ID, uuid.UUID(body["id"]), "me@example.com")


@patch("modules.garmin.link_service._link_pool")
def test_a_second_link_while_one_runs_is_a_conflict(mock_start):
    client, link_states = _client()
    client.post("/garmin/link", json=_BODY)

    running = link_states.current_job(MOCK_USER_ID)

    response = client.post("/garmin/link", json=_BODY)

    assert response.status_code == 409
    assert response.headers["Content-Location"] == f"/jobs/{running.id}"
    mock_start.submit.assert_called_once()


@patch("modules.garmin.link_service._link_pool")
def test_a_failed_link_can_be_retried(mock_start):
    client, link_states = _client()
    client.post("/garmin/link", json=_BODY)
    link_states.set_status(
        MOCK_USER_ID,
        link_states.current_job(MOCK_USER_ID).id,
        core_job_status.JobState.FAILED,
        garmin_constants.LinkFailure.INCORRECT_MFA,
    )

    assert client.post("/garmin/link", json=_BODY).status_code == 202


def test_an_mfa_code_with_no_login_waiting_is_a_conflict():
    client, link_states = _client()
    link_states.begin(MOCK_USER_ID, conflict="busy")

    assert client.post("/garmin/mfa", json={"mfa_code": "123456"}).status_code == 409


def test_an_mfa_code_is_accepted_while_the_login_waits():
    client, link_states = _client()
    job = link_states.begin(MOCK_USER_ID, conflict="busy")
    link_states.set_status(MOCK_USER_ID, job.id, core_job_status.JobState.RUNNING, mfa_required=True)

    assert client.post("/garmin/mfa", json={"mfa_code": "123456"}).status_code == 204


def test_oversized_credentials_and_codes_are_rejected():
    client, _ = _client()

    assert client.post("/garmin/link", json={**_BODY, "password": "x" * 1000}).status_code == 422
    assert client.post("/garmin/mfa", json={"mfa_code": "1" * 100}).status_code == 422


def test_a_gear_sync_is_queued_not_run_on_the_request():
    client, _ = _client()
    with patch("modules.garmin.sync_service._queue") as queue:
        queue.return_value = garmin_schema.GarminSyncStatus(
            id=_JOB_ID,
            kind="garmin_sync_gear",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            status=garmin_constants.SyncStatus.QUEUED,
        )
        response = client.post("/garmin/gear")

    assert response.status_code == 202
    assert response.headers["Content-Location"] == f"/jobs/{_JOB_ID}"
    assert response.json()["kind"] == "garmin_sync_gear"
    assert response.json()["status"] == "queued"
    queue.assert_called_once()


def test_a_second_gear_sync_while_one_is_pending_is_a_conflict():
    client, _ = _client()
    with (
        patch("modules.garmin.sync_service.core_config.settings", MagicMock(JOBS_ENABLED=False)),
        patch("modules.garmin.sync_service._sync_pool"),
    ):
        first = client.post("/garmin/gear")
        second = client.post("/garmin/gear")

    assert first.status_code == 202
    assert second.status_code == 409


def test_a_health_sync_is_queued_and_names_its_job():
    client, _ = _client()
    with (
        patch("modules.garmin.sync_service.core_config.settings", MagicMock(JOBS_ENABLED=False)),
        patch("modules.garmin.sync_service._sync_pool"),
    ):
        response = client.post("/garmin/health", params={"start_date": "2026-01-01", "end_date": "2026-01-01"})

    body = response.json()
    assert response.status_code == 202
    assert (body["kind"], body["status"]) == ("garmin_sync_health", "queued")
    assert response.headers["Content-Location"] == f"/jobs/{body['id']}"


def test_the_status_routes_are_gone():
    client, _ = _client()

    assert client.get("/garmin/link/status").status_code in (404, 405)
    assert client.get("/garmin/sync/gear").status_code in (404, 405)


def test_a_non_numeric_mfa_code_is_rejected():
    client, _ = _client()

    assert client.post("/garmin/mfa", json={"mfa_code": "12 34!"}).status_code == 422


def test_unlinking_is_a_post_with_a_step_up_body():
    client, _ = _client()
    with patch("modules.garmin.service.unlink_account") as unlink:
        response = client.post("/garmin/unlink", json={"step_up": {"current_password": "pw"}})

    assert response.status_code == 204
    assert response.content == b""
    unlink.assert_called_once()
    assert unlink.call_args.args[1].current_password == "pw"


def test_unlinking_without_a_step_up_is_refused_and_the_delete_route_is_gone():
    client, _ = _client()
    with patch("modules.garmin.service.unlink_account") as unlink:
        assert client.post("/garmin/unlink", json={}).status_code == 422
        assert client.delete("/garmin/link").status_code == 405

    unlink.assert_not_called()


def test_a_reversed_health_range_is_a_validation_error():
    client, _ = _client()

    response = client.post("/garmin/health", params={"start_date": "2026-01-02", "end_date": "2026-01-01"})

    assert response.status_code == 422


def _route_scopes(path: str, method: str) -> set[str]:
    import modules.garmin.router as router

    route = next(r for r in router.router.routes if r.path == path and method in r.methods)
    return {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []}


def test_each_route_requires_the_scope_of_what_it_touches():
    assert _route_scopes("/link", "POST") == {"account:integrations"}
    assert _route_scopes("/unlink", "POST") == {"account:integrations"}
    assert _route_scopes("/mfa", "POST") == {"account:integrations"}
    assert _route_scopes("/activities", "POST") == {"activities:write"}
    assert _route_scopes("/gear", "POST") == {"gears:write"}
    assert _route_scopes("/health", "POST") == {"health:write"}
    assert _route_scopes("/workouts", "POST") == {"activities:write"}
    assert _route_scopes("/workouts/today", "POST") == {"activities:write"}
    assert _route_scopes("/workouts/today/strength/{slot}", "POST") == {"activities:write"}
    assert _route_scopes("/workouts", "GET") == {"activities:read"}
    assert _route_scopes("/workouts/{workout_id}", "GET") == {"activities:read"}
    assert _route_scopes("/workouts/{workout_id}", "DELETE") == {"activities:write"}


def test_sending_todays_workout_is_queued_with_its_job_location():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send") as request_send:
        request_send.return_value = garmin_schema.GarminSyncStatus(
            id=_JOB_ID,
            kind="garmin_sync_workout",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            status=garmin_constants.SyncStatus.QUEUED,
        )
        response = client.post("/garmin/workouts/today")

    assert response.status_code == 202
    assert response.headers["Content-Location"] == f"/jobs/{_JOB_ID}"
    assert "Retry-After" in response.headers
    assert response.json()["kind"] == "garmin_sync_workout"
    assert request_send.call_args.args[:3] == (MOCK_USER_ID, date.today(), "run")


def test_a_workout_already_on_the_calendar_is_answered_without_a_body():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send", return_value=None):
        response = client.post("/garmin/workouts/today")

    assert response.status_code == 204
    assert response.content == b""


def _strength_of_slot(user_id, slot, day, db):
    exercise = ts_contracts.PlannedExercise(
        category="SQUAT", exercise_name="AIR_SQUAT", sets=1, reps=10, per_side=False, rest_seconds=0
    )
    return ts_contracts.PlannedStrength(
        day=day, slot=slot, name=f"Renfo {slot.upper()}", minutes=20, exercises=[exercise]
    )


def test_the_strength_route_of_slot_b_queues_session_b():
    import modules.garmin.workout_service as workout_service

    client, _ = _client()
    client.app.dependency_overrides[garmin_dependencies.get_garmin_rate_limit_store] = lambda: (
        rate_limit_store.GarminRateLimitStore(MemoryState())
    )
    with (
        patch.object(workout_service.garmin_service, "get_linked_user_integrations", return_value=MagicMock()),
        patch.object(workout_service.ts_integration, "strength_of_day", side_effect=_strength_of_slot) as plan,
        patch.object(workout_service.garmin_crud, "get_sent_workout", return_value=None),
        patch.object(workout_service.core_config, "settings", MagicMock(JOBS_ENABLED=False)),
        patch.object(workout_service, "_send_pool") as pool,
    ):
        response = client.post("/garmin/workouts/today/strength/b")

    assert response.status_code == 202
    assert response.headers["Content-Location"] == f"/jobs/{response.json()['id']}"
    assert "Retry-After" in response.headers
    assert response.json()["kind"] == "garmin_sync_workout"
    queued = pool.submit.call_args.args[1]
    assert (queued.run, queued.strength.slot, queued.strength.name) == (None, "b", "Renfo B")
    assert plan.call_args.args[1:3] == ("b", date.today())


def test_a_strength_session_already_on_the_calendar_is_answered_without_a_body():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send", return_value=None) as request:
        response = client.post("/garmin/workouts/today/strength/a")

    assert response.status_code == 204
    assert response.content == b""
    assert request.call_args.args[:3] == (MOCK_USER_ID, date.today(), "strength_a")


@pytest.mark.parametrize(
    ("refusal", "status_code"),
    [
        (core_exceptions.InvalidInputError("No strength session A is planned today"), 400),
        (core_exceptions.ConflictError("Garmin Connect is not linked"), 409),
    ],
)
def test_a_strength_send_refused_is_answered_with_its_status(refusal, status_code):
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send", side_effect=refusal):
        response = client.post("/garmin/workouts/today/strength/a")

    assert response.status_code == status_code


def test_a_strength_slot_other_than_a_or_b_is_a_validation_error():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send") as request:
        response = client.post("/garmin/workouts/today/strength/c")

    assert response.status_code == 422
    request.assert_not_called()


@pytest.mark.parametrize("kind", ["run", "strength_a", "strength_b"])
def test_the_session_of_a_day_to_come_is_queued_with_its_job_location(kind):
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send") as request_send:
        request_send.return_value = garmin_schema.GarminSyncStatus(
            id=_JOB_ID,
            kind="garmin_sync_workout",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            status=garmin_constants.SyncStatus.QUEUED,
        )
        response = client.post("/garmin/workouts", json={"date": "2026-02-01", "kind": kind})

    assert response.status_code == 202
    assert response.headers["Content-Location"] == f"/jobs/{_JOB_ID}"
    assert "Retry-After" in response.headers
    assert response.json()["kind"] == "garmin_sync_workout"
    assert request_send.call_args.args[:3] == (MOCK_USER_ID, date(2026, 2, 1), kind)


def test_a_session_of_a_day_to_come_already_on_the_calendar_is_answered_without_a_body():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send", return_value=None):
        response = client.post("/garmin/workouts", json={"date": "2026-02-01", "kind": "run"})

    assert response.status_code == 204
    assert response.content == b""


@pytest.mark.parametrize(
    ("refusal", "status_code"),
    [
        (core_exceptions.InvalidInputError("No run to send on 2026-02-02"), 400),
        (core_exceptions.ConflictError("Garmin Connect is not linked"), 409),
    ],
)
def test_a_send_of_a_day_to_come_refused_is_answered_with_its_status(refusal, status_code):
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send", side_effect=refusal):
        response = client.post("/garmin/workouts", json={"date": "2026-02-02", "kind": "run"})

    assert response.status_code == status_code


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"date": "2026-02-01"}, id="no-kind"),
        pytest.param({"kind": "run"}, id="no-date"),
        pytest.param({"date": "2026-02-01", "kind": "rest"}, id="unknown-kind"),
        pytest.param({"date": "Saturday", "kind": "run"}, id="not-a-date"),
        pytest.param({"date": "2026-02-01", "kind": "run", "user_id": str(MOCK_USER_ID)}, id="extra-field"),
    ],
)
def test_a_malformed_send_of_a_day_to_come_is_a_validation_error(body):
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_send") as request:
        response = client.post("/garmin/workouts", json=body)

    assert response.status_code == 422
    request.assert_not_called()


_SENT_ID = uuid.UUID("b2000000-0000-4000-8000-000000000042")


def test_the_sessions_sent_are_read_as_a_page():
    client, _ = _client()
    item = {"id": str(_SENT_ID), "date": "2026-02-01", "kind": "strength_b", "state": "outdated"}
    page = garmin_schema.SentWorkoutPage.build([garmin_schema.SentWorkoutRead.model_validate(item)], 1, 1, 25)
    with patch("modules.garmin.workout_service.list_sent", return_value=page) as list_sent:
        response = client.get("/garmin/workouts")

    assert response.status_code == 200
    assert response.json() == {"items": [item], "total": 1, "page": 1, "num_records": 25, "next": None}
    assert list_sent.call_args.args[0] == MOCK_USER_ID


def test_a_send_that_is_not_the_users_is_not_found_by_id():
    client, _ = _client()
    with patch(
        "modules.garmin.workout_service.get_sent", side_effect=core_exceptions.NotFoundError("Workout sent not found")
    ) as get_sent:
        response = client.get(f"/garmin/workouts/{_SENT_ID}")

    assert response.status_code == 404
    assert get_sent.call_args.args[:2] == (MOCK_USER_ID, _SENT_ID)


def test_a_removal_is_queued_with_its_job_location():
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_removal") as request_removal:
        request_removal.return_value = garmin_schema.GarminSyncStatus(
            id=_JOB_ID,
            kind="garmin_sync_workout",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            status=garmin_constants.SyncStatus.QUEUED,
        )
        response = client.delete(f"/garmin/workouts/{_SENT_ID}")

    assert response.status_code == 202
    assert response.headers["Content-Location"] == f"/jobs/{_JOB_ID}"
    assert "Retry-After" in response.headers
    assert response.json()["kind"] == "garmin_sync_workout"
    assert request_removal.call_args.args[:2] == (MOCK_USER_ID, _SENT_ID)


@pytest.mark.parametrize(
    ("refusal", "status_code"),
    [
        (core_exceptions.NotFoundError("Workout sent not found"), 404),
        (core_exceptions.ConflictError("Garmin Connect is not linked"), 409),
        (core_exceptions.JobAlreadyRunningError("A send is already in progress", job_id=_JOB_ID), 409),
    ],
)
def test_a_removal_refused_is_answered_with_its_status(refusal, status_code):
    client, _ = _client()
    with patch("modules.garmin.workout_service.request_removal", side_effect=refusal):
        response = client.delete(f"/garmin/workouts/{_SENT_ID}")

    assert response.status_code == status_code
