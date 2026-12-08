"""The routes of the declared level: read with its ETag, replaced under If-Match, refused when it cannot be a level."""

from datetime import date, timedelta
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

_PATH = "/training_status/declared-level"
_EMPTY = {"race_kind": None, "race_seconds": None, "race_day": None, "vma_kmh": None, "vma_day": None}


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def _ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def _body(**changes: Any) -> dict[str, Any]:
    body = {"race_kind": "10k", "race_seconds": 2700, "race_day": _ago(60), "vma_kmh": 16.0, "vma_day": _ago(30)}
    return {**body, **changes}


def _put(body: dict[str, Any]) -> tuple[int, MagicMock]:
    saved = ts_schema.DeclaredLevelRead(**_EMPTY, version=1)
    with patch.object(ts_router.ts_service, "set_declared_level", return_value=saved) as save:
        response = _client().put(_PATH, json=body, headers={"If-Match": '"0"'})
    return response.status_code, save


def test_the_level_never_declared_is_read_empty_at_version_0():
    with patch.object(ts_router.ts_service, "read_declared_level") as read:
        read.return_value = ts_schema.DeclaredLevelRead(**_EMPTY, version=0)
        response = _client().get(_PATH)

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {**_EMPTY, "version": 0}
    assert read.call_args.args[0] == MOCK_USER_ID


def test_a_declared_level_is_read_with_its_version_as_etag():
    stored = ts_schema.DeclaredLevelRead(
        race_kind="half", race_seconds=4955, race_day=date(2025, 6, 8), vma_kmh=None, vma_day=None, version=4
    )
    with patch.object(ts_router.ts_service, "read_declared_level", return_value=stored):
        response = _client().get(_PATH)

    assert response.headers["ETag"] == '"4"'
    assert response.json() == {
        "race_kind": "half",
        "race_seconds": 4955,
        "race_day": "2025-06-08",
        "vma_kmh": None,
        "vma_day": None,
        "version": 4,
    }


def test_saving_the_level_needs_if_match_and_answers_the_new_etag():
    client = _client()
    body = _body()
    saved = ts_schema.DeclaredLevelRead(**_EMPTY, version=3)
    with patch.object(ts_router.ts_service, "set_declared_level", return_value=saved) as save:
        missing = client.put(_PATH, json=body)
        response = client.put(_PATH, json=body, headers={"If-Match": '"2"'})

    assert missing.status_code == 428
    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert save.call_count == 1
    assert save.call_args.args[0] == MOCK_USER_ID
    assert save.call_args.args[1] == ts_schema.DeclaredLevel(
        race_kind="10k",
        race_seconds=2700,
        race_day=date.fromisoformat(body["race_day"]),
        vma_kmh=16.0,
        vma_day=date.fromisoformat(body["vma_day"]),
    )
    assert save.call_args.kwargs["if_match"] == '"2"'


def test_a_stale_write_is_412():
    stale = core_exceptions.PreconditionFailedError("The declared level was modified by someone else")
    with patch.object(ts_router.ts_service, "set_declared_level", side_effect=stale):
        response = _client().put(_PATH, json=_body(), headers={"If-Match": '"1"'})

    assert response.status_code == 412


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: _EMPTY, id="every-field-null-clears-it"),
        pytest.param(lambda: _body(), id="a-time-and-a-vma"),
        pytest.param(lambda: _body(vma_kmh=None, vma_day=None), id="a-time-alone"),
        pytest.param(lambda: _body(race_kind=None, race_seconds=None, race_day=None), id="a-vma-alone"),
        pytest.param(lambda: _body(race_kind="5k", race_seconds=1080), id="5k"),
        pytest.param(lambda: _body(race_kind="half", race_seconds=4955), id="half"),
        pytest.param(lambda: _body(race_kind="marathon", race_seconds=10267), id="marathon"),
        pytest.param(lambda: _body(race_day=_ago(0), vma_day=_ago(0)), id="today"),
        pytest.param(lambda: _body(race_day=_ago(730), vma_day=_ago(730)), id="two-years-ago"),
        pytest.param(lambda: _body(vma_kmh=8), id="vma-8"),
        pytest.param(lambda: _body(vma_kmh=26), id="vma-26"),
    ],
)
def test_a_level_or_nothing_is_accepted(body):
    code, save = _put(body())

    assert code == 200
    save.assert_called_once()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: _body(race_kind=None), id="time-without-distance"),
        pytest.param(lambda: _body(race_seconds=None), id="time-without-seconds"),
        pytest.param(lambda: _body(race_day=None), id="time-without-day"),
        pytest.param(lambda: {**_EMPTY, "race_kind": "10k"}, id="only-a-distance"),
        pytest.param(lambda: _body(vma_kmh=None), id="vma-without-speed"),
        pytest.param(lambda: _body(vma_day=None), id="vma-without-day"),
        pytest.param(lambda: _body(race_day=_ago(-1)), id="time-tomorrow"),
        pytest.param(lambda: _body(vma_day=_ago(-1)), id="vma-tomorrow"),
        pytest.param(lambda: _body(race_day=_ago(731)), id="time-older-than-two-years"),
        pytest.param(lambda: _body(vma_day=_ago(731)), id="vma-older-than-two-years"),
        pytest.param(lambda: _body(vma_kmh=30), id="vma-30"),
        pytest.param(lambda: _body(vma_kmh=7.9), id="vma-7-9"),
        pytest.param(lambda: _body(race_kind="5k", race_seconds=600), id="5k-faster-than-7-m-s"),
        pytest.param(lambda: _body(race_kind="marathon", race_seconds=8 * 3600), id="marathon-slower-than-1-5-m-s"),
        pytest.param(lambda: _body(race_seconds=0), id="no-time"),
        pytest.param(lambda: _body(race_seconds=2700.5), id="time-not-whole-seconds"),
        pytest.param(lambda: _body(race_kind="trail"), id="trail"),
        pytest.param(lambda: _body(id="a1000000-0000-4000-8000-000000000031"), id="server-owned-id"),
        pytest.param(lambda: _body(user_id=str(MOCK_USER_ID)), id="server-owned-user-id"),
        pytest.param(lambda: _body(version=1), id="server-owned-version"),
    ],
)
def test_a_body_that_cannot_be_a_level_is_refused(body):
    code, save = _put(body())

    assert code == 422
    save.assert_not_called()


@pytest.mark.parametrize("missing", list(_EMPTY))
def test_a_level_without_one_of_its_fields_is_refused(missing):
    body = {field: value for field, value in _body().items() if field != missing}
    code, save = _put(body)

    assert code == 422
    save.assert_not_called()


@pytest.mark.parametrize(("method", "scopes"), [("GET", {"activities:read"}), ("PUT", {"activities:write"})])
def test_the_level_is_read_and_written_under_the_scopes_of_the_goal(method, scopes):
    def scopes_of(path: str) -> set[str]:
        route = next(r for r in ts_router.router.routes if r.path == path and method in r.methods)
        return {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []}

    assert scopes_of("/declared-level") == scopes_of("/goal") == scopes
