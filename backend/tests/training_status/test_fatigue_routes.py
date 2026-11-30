"""The routes of a day's fatigue rating: read with its ETag, written under If-Match, the day in the path."""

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


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def test_the_rating_of_a_day_is_read_with_its_version_as_etag():
    read = ts_schema.FatigueRatingRead(date=date(2026, 11, 20), rating=4, version=3)
    with patch.object(ts_router.ts_service, "read_fatigue_rating", return_value=read) as fetch:
        response = _client().get("/training_status/fatigue/2026-11-20")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert response.json() == {"date": "2026-11-20", "rating": 4, "version": 3}
    assert fetch.call_args.args[:2] == (MOCK_USER_ID, date(2026, 11, 20))


def test_rating_a_day_without_if_match_is_refused_before_the_service():
    with patch.object(ts_router.ts_service, "set_fatigue_rating") as save:
        response = _client().put("/training_status/fatigue/2026-11-20", json={"rating": 3})

    assert response.status_code == 428
    save.assert_not_called()


def test_rating_a_day_passes_the_day_and_the_version_read_and_answers_the_new_etag():
    saved = ts_schema.FatigueRatingRead(date=date(2026, 11, 20), rating=3, version=1)
    with patch.object(ts_router.ts_service, "set_fatigue_rating", return_value=saved) as save:
        response = _client().put("/training_status/fatigue/2026-11-20", json={"rating": 3}, headers={"If-Match": '"0"'})

    assert response.status_code == 200
    assert response.headers["ETag"] == '"1"'
    assert response.json() == {"date": "2026-11-20", "rating": 3, "version": 1}
    assert save.call_args.args[:3] == (MOCK_USER_ID, date(2026, 11, 20), ts_schema.FatigueLevel(rating=3))
    assert save.call_args.kwargs["if_match"] == '"0"'


@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("day", ["2026-13-01", "yesterday"])
def test_a_malformed_day_is_refused_with_422(method, day):
    with (
        patch.object(ts_router.ts_service, "read_fatigue_rating") as fetch,
        patch.object(ts_router.ts_service, "set_fatigue_rating") as save,
    ):
        response = _client().request(
            method, f"/training_status/fatigue/{day}", json={"rating": 3}, headers={"If-Match": '"0"'}
        )

    assert response.status_code == 422
    fetch.assert_not_called()
    save.assert_not_called()


@pytest.mark.parametrize("body", [{}, {"rating": 0}, {"rating": 6}, {"rating": 3, "date": "2026-11-20"}])
def test_a_body_other_than_one_rating_from_1_to_5_or_null_is_refused(body):
    with patch.object(ts_router.ts_service, "set_fatigue_rating") as save:
        response = _client().put("/training_status/fatigue/2026-11-20", json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    save.assert_not_called()


def test_the_day_is_no_longer_taken_from_the_body():
    with patch.object(ts_router.ts_service, "set_fatigue_rating") as save:
        response = _client().put(
            "/training_status/fatigue", json={"date": "2026-11-20", "rating": 3}, headers={"If-Match": '"0"'}
        )

    assert response.status_code == 404
    save.assert_not_called()


@pytest.mark.parametrize(("method", "scopes"), [("GET", {"health:read"}), ("PUT", {"health:write"})])
def test_the_rating_is_read_and_written_under_the_health_scopes(method, scopes):
    route = next(r for r in ts_router.router.routes if r.path == "/fatigue/{day}" and method in r.methods)

    assert {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []} == scopes
