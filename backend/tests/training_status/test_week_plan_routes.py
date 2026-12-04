"""The routes of the week plan: preferred session days under If-Match, moves created and cancelled."""

import uuid
from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from tests._helpers.auth import MOCK_USER_ID

_MOVE = uuid.UUID("a1000000-0000-4000-8000-000000000031")


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def test_the_preferred_days_are_read_with_their_etag():
    with patch.object(
        ts_router.ts_service,
        "read_session_days",
        return_value=ts_schema.SessionDaysRead(vo2max=None, threshold=None, hills=None, runs_per_week=None, version=0),
    ):
        response = _client().get("/training_status/session-days")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {"vo2max": None, "threshold": None, "hills": None, "runs_per_week": None, "version": 0}


def test_saving_the_preferred_days_needs_if_match_and_answers_the_new_etag():
    client = _client()
    days = {"vo2max": 1, "threshold": None, "hills": None, "runs_per_week": 5}
    saved = ts_schema.SessionDaysRead(vo2max=1, threshold=None, hills=None, runs_per_week=5, version=1)
    with patch.object(ts_router.ts_service, "set_session_days", return_value=saved) as save:
        missing = client.put("/training_status/session-days", json=days)
        response = client.put("/training_status/session-days", json=days, headers={"If-Match": '"0"'})

    assert missing.status_code == 428
    assert response.status_code == 200
    assert response.headers["ETag"] == '"1"'
    assert save.call_args.kwargs["if_match"] == '"0"'
    assert save.call_args.args[1].runs_per_week == 5
    assert response.json()["runs_per_week"] == 5


def test_a_weekday_out_of_range_is_refused():
    days = {"vo2max": None, "threshold": None, "hills": 7, "runs_per_week": None}
    response = _client().put("/training_status/session-days", json=days, headers={"If-Match": '"0"'})

    assert response.status_code == 422


@pytest.mark.parametrize("runs_per_week", [2, 8])
def test_a_number_of_running_days_out_of_three_to_seven_is_refused(runs_per_week):
    days = {"vo2max": None, "threshold": None, "hills": None, "runs_per_week": runs_per_week}
    with patch.object(ts_router.ts_service, "set_session_days") as save:
        response = _client().put("/training_status/session-days", json=days, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    save.assert_not_called()


@pytest.mark.parametrize("missing", ["vo2max", "threshold", "hills", "runs_per_week"])
def test_preferred_days_without_one_of_the_fields_are_refused(missing):
    fields = {"vo2max": 1, "threshold": 3, "hills": 5, "runs_per_week": 4}
    days = {kind: day for kind, day in fields.items() if kind != missing}
    with patch.object(ts_router.ts_service, "set_session_days") as save:
        response = _client().put("/training_status/session-days", json=days, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    save.assert_not_called()


def test_a_move_is_created_then_cancelled():
    client = _client()
    move = ts_schema.Move(id=_MOVE, role="long", day=date(2026, 11, 28))
    with (
        patch.object(ts_router.ts_service, "create_move", return_value=move) as create,
        patch.object(ts_router.ts_service, "cancel_move") as cancel,
    ):
        created = client.post("/training_status/moves", json={"role": "long", "day": "2026-11-28"})
        cancelled = client.post(f"/training_status/moves/{_MOVE}/cancel")

    assert created.status_code == 201
    assert created.json() == {"id": str(_MOVE), "role": "long", "day": "2026-11-28"}
    assert create.call_args.args[1] == ts_schema.MoveCreate(role="long", day=date(2026, 11, 28))
    assert cancelled.status_code == 204
    cancel.assert_called_once_with(MOCK_USER_ID, _MOVE, cancel.call_args.args[2])


def test_a_strength_session_move_is_created_then_cancelled():
    client = _client()
    move = ts_schema.Move(id=_MOVE, role="strength_a", day=date(2026, 12, 3))
    with (
        patch.object(ts_router.ts_service, "create_move", return_value=move) as create,
        patch.object(ts_router.ts_service, "cancel_move") as cancel,
    ):
        created = client.post("/training_status/moves", json={"role": "strength_a", "day": "2026-12-03"})
        cancelled = client.post(f"/training_status/moves/{_MOVE}/cancel")

    assert created.status_code == 201
    assert created.json() == {"id": str(_MOVE), "role": "strength_a", "day": "2026-12-03"}
    assert create.call_args.args[1] == ts_schema.MoveCreate(role="strength_a", day=date(2026, 12, 3))
    assert cancelled.status_code == 204
    cancel.assert_called_once_with(MOCK_USER_ID, _MOVE, cancel.call_args.args[2])
