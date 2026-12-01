"""The routes of the strength settings: read with their ETag, replaced under If-Match, the equipment checked."""

from typing import get_args
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from modules.training_status import strength
from tests._helpers.auth import MOCK_USER_ID

_PATH = "/training_status/strength-settings"


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def test_the_equipment_codes_are_those_the_sessions_are_built_from():
    assert set(get_args(ts_schema.EquipmentItem)) == set(strength.EQUIPMENT)


def test_the_settings_never_saved_are_read_empty_at_version_0():
    with patch.object(ts_router.ts_service, "read_strength_settings") as read:
        read.return_value = ts_schema.StrengthSettingsRead(equipment=[], day_a=None, day_b=None, version=0)
        response = _client().get(_PATH)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {"equipment": [], "day_a": None, "day_b": None, "version": 0}
    assert read.call_args.args[0] == MOCK_USER_ID


def test_the_read_carries_the_version_as_etag():
    with patch.object(ts_router.ts_service, "read_strength_settings") as read:
        read.return_value = ts_schema.StrengthSettingsRead(equipment=["bands"], day_a=1, day_b=4, version=3)
        response = _client().get(_PATH)

    assert response.headers["ETag"] == '"3"'
    assert response.json()["version"] == 3


def test_a_write_without_if_match_is_428_and_the_service_is_not_called():
    with patch.object(ts_router.ts_service, "set_strength_settings") as save:
        response = _client().put(_PATH, json={"equipment": ["bands"], "day_a": 1, "day_b": 4})

    assert response.status_code == 428
    save.assert_not_called()


def test_a_write_answers_the_new_etag_and_passes_the_tag_read():
    saved = ts_schema.StrengthSettingsRead(equipment=["bands"], day_a=1, day_b=None, version=1)
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH, json={"equipment": ["bands"], "day_a": 1, "day_b": None}, headers={"If-Match": '"0"'}
        )

    assert response.status_code == 200
    assert response.headers["ETag"] == '"1"'
    assert save.call_args.args[0] == MOCK_USER_ID
    assert save.call_args.kwargs["if_match"] == '"0"'


def test_the_equipment_is_given_to_the_service_once_each_and_sorted():
    saved = ts_schema.StrengthSettingsRead(equipment=["bands", "bench"], day_a=None, day_b=None, version=1)
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH,
            json={"equipment": ["bench", "bench", "bands"], "day_a": None, "day_b": None},
            headers={"If-Match": '"0"'},
        )

    assert response.status_code == 200
    assert save.call_args.args[1].equipment == ["bands", "bench"]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"equipment": [], "day_a": 1}, id="without day_b"),
        pytest.param({"equipment": [], "day_b": 1}, id="without day_a"),
        pytest.param({"day_a": None, "day_b": None}, id="without equipment"),
        pytest.param({"equipment": ["mat"], "day_a": None, "day_b": None}, id="an unknown code"),
        pytest.param({"equipment": [], "day_a": 7, "day_b": None}, id="a weekday out of range"),
        pytest.param({"equipment": [], "day_a": 3, "day_b": 3}, id="both sessions on the same day"),
        pytest.param({"equipment": [], "day_a": None, "day_b": None, "version": 2}, id="a field it owns"),
    ],
)
def test_a_body_that_does_not_match_is_refused_and_nothing_is_saved(body):
    with patch.object(ts_router.ts_service, "set_strength_settings") as save:
        response = _client().put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    save.assert_not_called()
