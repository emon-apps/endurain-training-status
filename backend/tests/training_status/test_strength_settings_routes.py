"""The routes of the strength settings: read with their ETag, replaced under If-Match, the equipment checked.

Also the refusal to move a strength session while strength training is switched off.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from typing import get_args
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.crud as ts_crud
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
        read.return_value = ts_schema.StrengthSettingsRead(
            enabled=True, equipment=[], day_a=None, day_b=None, version=0
        )
        response = _client().get(_PATH)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {"enabled": True, "equipment": [], "day_a": None, "day_b": None, "version": 0}
    assert read.call_args.args[0] == MOCK_USER_ID


def test_the_read_carries_the_version_as_etag():
    with patch.object(ts_router.ts_service, "read_strength_settings") as read:
        read.return_value = ts_schema.StrengthSettingsRead(
            enabled=True, equipment=["bench"], day_a=1, day_b=4, version=3
        )
        response = _client().get(_PATH)

    assert response.headers["ETag"] == '"3"'
    assert response.json()["version"] == 3


def test_a_write_without_if_match_is_428_and_the_service_is_not_called():
    with patch.object(ts_router.ts_service, "set_strength_settings") as save:
        response = _client().put(_PATH, json={"enabled": True, "equipment": ["bench"], "day_a": 1, "day_b": 4})

    assert response.status_code == 428
    save.assert_not_called()


def test_a_write_answers_the_new_etag_and_passes_the_tag_read():
    saved = ts_schema.StrengthSettingsRead(enabled=True, equipment=["bench"], day_a=1, day_b=None, version=1)
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH,
            json={"enabled": True, "equipment": ["bench"], "day_a": 1, "day_b": None},
            headers={"If-Match": '"0"'},
        )

    assert response.status_code == 200
    assert response.headers["ETag"] == '"1"'
    assert save.call_args.args[0] == MOCK_USER_ID
    assert save.call_args.kwargs["if_match"] == '"0"'


def test_the_equipment_is_given_to_the_service_once_each_and_sorted():
    saved = ts_schema.StrengthSettingsRead(
        enabled=True, equipment=["barbell", "bench"], day_a=None, day_b=None, version=1
    )
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH,
            json={"enabled": True, "equipment": ["bench", "bench", "barbell"], "day_a": None, "day_b": None},
            headers={"If-Match": '"0"'},
        )

    assert response.status_code == 200
    assert save.call_args.args[1].equipment == ["barbell", "bench"]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"enabled": True, "equipment": [], "day_a": 1}, id="without day_b"),
        pytest.param({"enabled": True, "equipment": [], "day_b": 1}, id="without day_a"),
        pytest.param({"enabled": True, "day_a": None, "day_b": None}, id="without equipment"),
        pytest.param({"equipment": ["bench"], "day_a": None, "day_b": None}, id="without enabled"),
        pytest.param({"enabled": None, "equipment": [], "day_a": None, "day_b": None}, id="enabled null"),
        pytest.param({"enabled": True, "equipment": ["mat"], "day_a": None, "day_b": None}, id="an unknown code"),
        pytest.param({"enabled": True, "equipment": ["bands"], "day_a": None, "day_b": None}, id="the band"),
        pytest.param({"enabled": True, "equipment": [], "day_a": 7, "day_b": None}, id="a weekday out of range"),
        pytest.param({"enabled": False, "equipment": [], "day_a": 3, "day_b": 3}, id="both sessions on the same day"),
        pytest.param({"enabled": True, "equipment": [], "day_a": 1, "day_b": 2}, id="two days running"),
        pytest.param({"enabled": True, "equipment": [], "day_a": 2, "day_b": 1}, id="two days running, b first"),
        pytest.param({"enabled": True, "equipment": [], "day_a": 0, "day_b": 6}, id="Sunday and Monday"),
        pytest.param({"enabled": True, "equipment": [], "day_a": 6, "day_b": 0}, id="Sunday and Monday, b first"),
        pytest.param(
            {"enabled": True, "equipment": [], "day_a": None, "day_b": None, "version": 2}, id="a field it owns"
        ),
    ],
)
def test_a_body_that_does_not_match_is_refused_and_nothing_is_saved(body):
    with patch.object(ts_router.ts_service, "set_strength_settings") as save:
        response = _client().put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    save.assert_not_called()


def _db_holding(row: object | None) -> MagicMock:
    db = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = row
    return db


def test_a_band_stored_before_it_left_the_choices_is_read_without_it():
    row = SimpleNamespace(equipment=["bands", "bench"], day_a=2, day_b=None, enabled=True, version=4)

    assert ts_crud.get_strength_settings(MOCK_USER_ID, _db_holding(row)).equipment == ["bench"]


def test_settings_never_saved_offer_strength_training():
    assert ts_crud.get_strength_settings(MOCK_USER_ID, _db_holding(None)).enabled is True


def test_strength_switched_off_is_given_to_the_service_and_answered():
    saved = ts_schema.StrengthSettingsRead(enabled=False, equipment=["bench"], day_a=1, day_b=None, version=2)
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH,
            json={"enabled": False, "equipment": ["bench"], "day_a": 1, "day_b": None},
            headers={"If-Match": '"1"'},
        )

    assert response.status_code == 200
    assert save.call_args.args[1].enabled is False
    assert response.json()["enabled"] is False


@pytest.mark.parametrize("enabled", [False, True])
def test_the_switch_is_written_to_the_row_and_read_back(enabled):
    row = SimpleNamespace(equipment=["bench"], day_a=2, day_b=None, enabled=not enabled, version=1)
    settings = ts_schema.StrengthSettings(enabled=enabled, equipment=["bench"], day_a=2, day_b=None)

    read = ts_crud.save_strength_settings(MOCK_USER_ID, settings, '"1"', _db_holding(row))

    assert row.enabled is enabled
    assert read.enabled is enabled


@contextmanager
def _moving(enabled: bool) -> Iterator[tuple[TestClient, MagicMock]]:
    lifting = ts_schema.StrengthSettingsRead(enabled=enabled, equipment=[], day_a=None, day_b=None, version=1)
    today = date.today().isoformat()
    offered = {"slot": "a", "day": today, "is_done": False, "move_days": [today]}
    week = {"suggestion": {"strength": {"sessions": [offered]}}}
    with (
        patch.object(ts_router.ts_service, "get_status", return_value=week),
        patch.object(ts_router.ts_service.ts_crud, "get_strength_settings", return_value=lifting),
        patch.object(ts_router.ts_service.ts_crud, "replace_move") as replace,
        patch.object(ts_router.ts_service, "invalidate"),
    ):
        replace.side_effect = lambda user_id, start, role, day, db: ts_schema.Move(id=uuid.uuid4(), role=role, day=day)
        yield _client(), replace


@pytest.mark.parametrize("role", ["strength_a", "strength_b"])
def test_a_strength_session_does_not_move_while_strength_training_is_switched_off(role):
    with _moving(enabled=False) as (client, replace):
        response = client.post("/training_status/moves", json={"role": role, "day": date.today().isoformat()})

    assert response.status_code == 400
    assert "Strength training is turned off" in response.text
    replace.assert_not_called()


@pytest.mark.parametrize(("enabled", "role"), [(False, "main"), (False, "long"), (True, "strength_a")])
def test_a_run_moves_while_strength_is_off_and_a_strength_session_moves_while_on(enabled, role):
    with _moving(enabled=enabled) as (client, replace):
        response = client.post("/training_status/moves", json={"role": role, "day": date.today().isoformat()})

    assert response.status_code == 201
    assert replace.call_args.args[2] == role


def test_two_sessions_a_day_apart_are_saved():
    saved = ts_schema.StrengthSettingsRead(enabled=True, equipment=[], day_a=1, day_b=3, version=1)
    with patch.object(ts_router.ts_service, "set_strength_settings", return_value=saved) as save:
        response = _client().put(
            _PATH, json={"enabled": True, "equipment": [], "day_a": 1, "day_b": 3}, headers={"If-Match": '"0"'}
        )

    assert response.status_code == 200
    assert (save.call_args.args[1].day_a, save.call_args.args[1].day_b) == (1, 3)
