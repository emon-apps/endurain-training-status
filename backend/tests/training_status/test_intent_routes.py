"""The routes of the state of mind: read with its ETag, replaced under If-Match, one of three values."""

from typing import Any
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

_PATH = "/training_status/intent"


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def _put(body: Any) -> tuple[int, MagicMock]:
    saved = ts_schema.IntentRead(intent="normal", version=1)
    with patch.object(ts_router.ts_service, "set_intent", return_value=saved) as save:
        response = _client().put(_PATH, json=body, headers={"If-Match": '"0"'})
    return response.status_code, save


def test_the_state_of_mind_never_saved_is_read_normal_at_version_0():
    with patch.object(ts_router.ts_service, "read_intent") as read:
        read.return_value = ts_schema.IntentRead(intent="normal", version=0)
        response = _client().get(_PATH)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {"intent": "normal", "version": 0}
    assert read.call_args.args[0] == MOCK_USER_ID


def test_a_saved_state_of_mind_is_read_with_its_version_as_etag():
    with patch.object(ts_router.ts_service, "read_intent") as read:
        read.return_value = ts_schema.IntentRead(intent="performance", version=4)
        response = _client().get(_PATH)

    assert response.headers["ETag"] == '"4"'
    assert response.json() == {"intent": "performance", "version": 4}


def test_saving_the_state_of_mind_needs_if_match_and_answers_the_new_etag():
    client = _client()
    saved = ts_schema.IntentRead(intent="maintain", version=3)
    with patch.object(ts_router.ts_service, "set_intent", return_value=saved) as save:
        missing = client.put(_PATH, json={"intent": "maintain"})
        response = client.put(_PATH, json={"intent": "maintain"}, headers={"If-Match": '"2"'})

    assert missing.status_code == 428
    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert response.json() == {"intent": "maintain", "version": 3}
    assert save.call_count == 1
    assert save.call_args.args[:2] == (MOCK_USER_ID, ts_schema.Intent(intent="maintain"))
    assert save.call_args.kwargs["if_match"] == '"2"'


@pytest.mark.parametrize("intent", ["maintain", "normal", "performance"])
def test_each_state_of_mind_is_accepted(intent):
    code, save = _put({"intent": intent})

    assert code == 200
    assert save.call_args.args[1] == ts_schema.Intent(intent=intent)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"intent": "race"}, id="unknown-value"),
        pytest.param({"intent": "Normal"}, id="wrong-case"),
        pytest.param({"intent": None}, id="null"),
        pytest.param({}, id="missing"),
        pytest.param({"intent": "normal", "id": "a1000000-0000-4000-8000-000000000031"}, id="server-owned-id"),
        pytest.param({"intent": "normal", "user_id": str(MOCK_USER_ID)}, id="server-owned-user-id"),
        pytest.param({"intent": "normal", "version": 1}, id="server-owned-version"),
        pytest.param({"intent": "normal", "created_at": "2026-12-01T10:00:00Z"}, id="server-owned-created-at"),
        pytest.param({"intent": "normal", "updated_at": "2026-12-01T10:00:00Z"}, id="server-owned-updated-at"),
    ],
)
def test_a_body_that_is_not_a_state_of_mind_is_refused(body):
    code, save = _put(body)

    assert code == 422
    save.assert_not_called()


@pytest.mark.parametrize(("method", "scopes"), [("GET", {"activities:read"}), ("PUT", {"activities:write"})])
def test_the_state_of_mind_is_read_and_written_under_the_scopes_of_the_goal(method, scopes):
    def scopes_of(path: str) -> set[str]:
        route = next(r for r in ts_router.router.routes if r.path == path and method in r.methods)
        return {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []}

    assert scopes_of("/intent") == scopes_of("/goal") == scopes
