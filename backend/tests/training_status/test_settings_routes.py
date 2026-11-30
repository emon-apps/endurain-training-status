"""The routes of the easy heart rate setting: read with its ETag, written under If-Match."""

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


def test_the_setting_is_read_with_its_version_as_etag():
    read = ts_schema.SettingsRead(easy_hr=142, version=3)
    with patch.object(ts_router.ts_service, "read_settings", return_value=read):
        response = _client().get("/training_status/settings")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert response.json() == {"easy_hr": 142, "version": 3}


def test_saving_the_setting_without_if_match_is_refused_before_the_service():
    with patch.object(ts_router.ts_service, "set_settings") as save:
        response = _client().put("/training_status/settings", json={"easy_hr": 130})

    assert response.status_code == 428
    save.assert_not_called()


def test_saving_the_setting_passes_the_version_read_and_answers_the_new_etag():
    saved = ts_schema.SettingsRead(easy_hr=130, version=1)
    with patch.object(ts_router.ts_service, "set_settings", return_value=saved) as save:
        response = _client().put("/training_status/settings", json={"easy_hr": 130}, headers={"If-Match": '"0"'})

    assert response.status_code == 200
    assert response.headers["ETag"] == '"1"'
    assert response.json() == {"easy_hr": 130, "version": 1}
    assert save.call_args.kwargs["if_match"] == '"0"'


@pytest.mark.parametrize(("method", "scopes"), [("GET", {"health:read"}), ("PUT", {"health:write"})])
def test_the_setting_is_read_and_written_under_the_health_scopes(method, scopes):
    route = next(r for r in ts_router.router.routes if r.path == "/settings" and method in r.methods)

    assert {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []} == scopes
