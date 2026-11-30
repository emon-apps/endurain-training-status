"""The routes of a run's race and effort flags: written under If-Match, the run read with its ETag."""

import uuid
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

_RUN = uuid.UUID(int=77)
_FLAGS = [
    ("race", "set_race_flag", {"is_race": True}, ts_schema.RaceFlagResult(activity_id=_RUN, is_race=True, version=4)),
    (
        "effort",
        "set_effort_flag",
        {"ignored": True},
        ts_schema.EffortFlagResult(activity_id=_RUN, ignored=True, version=4),
    ),
]


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


@pytest.mark.parametrize(("flag", "service", "body", "saved"), _FLAGS)
def test_a_flag_without_if_match_is_refused_before_the_service(flag, service, body, saved):
    with patch.object(ts_router.ts_service, service, return_value=saved) as save:
        response = _client().put(f"/training_status/activities/{_RUN}/{flag}", json=body)

    assert response.status_code == 428
    save.assert_not_called()


@pytest.mark.parametrize(("flag", "service", "body", "saved"), _FLAGS)
def test_a_flag_passes_the_version_read_and_answers_the_new_etag(flag, service, body, saved):
    with patch.object(ts_router.ts_service, service, return_value=saved) as save:
        response = _client().put(f"/training_status/activities/{_RUN}/{flag}", json=body, headers={"If-Match": '"3"'})

    assert response.status_code == 200
    assert response.headers["ETag"] == '"4"'
    assert response.json() == {"activity_id": str(_RUN), **body, "version": 4}
    assert save.call_args.kwargs["if_match"] == '"3"'


def _detail(version: int) -> dict:
    return {
        "activity_id": _RUN,
        "day": "2026-11-20",
        "name": "Tempo",
        "sport": "running",
        "sub_sport": "generic",
        "minutes": 50.0,
        "distance": 10000.0,
        "ascent": 20.0,
        "load": 80.0,
        "method": "strap",
        "uncertainty": 0.1,
        "hr_source": "strap",
        "hr_score": 1.0,
        "speed_score": 1.0,
        "flags": [],
        "hard": False,
        "race": False,
        "is_race": None,
        "ignored": False,
        "low": 60.0,
        "high": 20.0,
        "fast_seconds": 0.0,
        "fast_metres": 0.0,
        "version": version,
        "critical_pace": 240.0,
        "fast_min_seconds": 30,
        "bouts": [],
    }


def test_a_run_is_read_with_the_version_of_its_flags_as_etag():
    with patch.object(ts_router.ts_service, "activity_detail", return_value=_detail(6)):
        response = _client().get(f"/training_status/activities/{_RUN}")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"6"'
    assert response.json()["version"] == 6
