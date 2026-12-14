"""The chosen quality: what a request may say, and how a stored choice reads on a given day."""

from datetime import date
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.crud as ts_crud
import modules.training_status.models as ts_models
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from modules.training_status import suggest
from tests._helpers.auth import MOCK_USER_ID

_PATH = "/training_status/focus"
_MONDAY = date(2026, 12, 7)


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def _put(body: Any) -> tuple[int, MagicMock]:
    saved = ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=1)
    with patch.object(ts_router.ts_service, "set_focus", return_value=saved) as save:
        response = _client().put(_PATH, json=body, headers={"If-Match": '"0"'})
    return response.status_code, save


def _row(quality: str | None, weeks: int | None, first_day: date | None, version: int = 3) -> Any:
    return ts_models.TrainingStatusFocus(quality=quality, weeks=weeks, first_day=first_day, version=version)


def test_a_choice_reads_until_the_sunday_of_its_last_week_and_not_the_day_after():
    row = _row("hills", 2, _MONDAY)

    on_the_last_day = ts_crud._focus_read(row, date(2026, 12, 20))
    the_day_after = ts_crud._focus_read(row, date(2026, 12, 21))

    assert on_the_last_day == ts_schema.FocusRead(quality="hills", weeks=2, last_day=date(2026, 12, 20), version=3)
    assert the_day_after == ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=3)


def test_the_choice_handed_to_the_engine_ends_on_the_same_day_as_the_one_read():
    row = _row("vo2max", 1, _MONDAY)

    assert ts_crud._running_focus(row, date(2026, 12, 13)) == suggest.Focus("vo2max", _MONDAY, 1)
    assert ts_crud._running_focus(row, date(2026, 12, 14)) is None


def test_a_cleared_choice_and_no_row_read_as_no_choice():
    cleared = ts_crud._focus_read(_row(None, None, None, version=5), _MONDAY)
    absent = ts_crud._focus_read(None, _MONDAY)

    assert cleared == ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=5)
    assert absent == ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=0)
    assert ts_crud._running_focus(None, _MONDAY) is None


def test_the_longest_choice_is_one_turn_of_the_cycle():
    assert suggest.FOCUS_MAX_WEEKS == len(suggest.BLOCKS) * suggest.BLOCK_WEEKS == 12


@pytest.mark.parametrize(
    ("body", "handed"),
    [
        pytest.param({"quality": "threshold", "weeks": 1}, ("threshold", 1), id="one-week"),
        pytest.param({"quality": "hills", "weeks": 12}, ("hills", 12), id="twelve-weeks"),
        pytest.param({"quality": None, "weeks": None}, (None, None), id="cleared"),
    ],
)
def test_a_choice_or_its_clearing_is_accepted(body, handed):
    code, save = _put(body)

    assert code == 200
    focus = save.call_args.args[1]
    assert (focus.quality, focus.weeks) == handed


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"quality": "hills", "weeks": None}, id="quality-without-weeks"),
        pytest.param({"quality": None, "weeks": 4}, id="weeks-without-quality"),
        pytest.param({"quality": "hills", "weeks": 0}, id="zero-weeks"),
        pytest.param({"quality": "hills", "weeks": 13}, id="thirteen-weeks"),
        pytest.param({"quality": "speed", "weeks": 4}, id="unknown-quality"),
        pytest.param({"quality": "hills"}, id="weeks-missing"),
        pytest.param({"weeks": 4}, id="quality-missing"),
        pytest.param({"quality": "hills", "weeks": 4, "first_day": "2026-12-07"}, id="server-owned-first-day"),
        pytest.param({"quality": "hills", "weeks": 4, "last_day": "2026-12-13"}, id="server-owned-last-day"),
        pytest.param({"quality": "hills", "weeks": 4, "version": 1}, id="server-owned-version"),
        pytest.param({"quality": "hills", "weeks": 4, "user_id": str(MOCK_USER_ID)}, id="server-owned-user-id"),
    ],
)
def test_a_body_that_is_not_a_choice_is_refused(body):
    code, save = _put(body)

    assert code == 422
    save.assert_not_called()


def test_saving_the_choice_needs_if_match_and_answers_the_new_etag():
    client = _client()
    saved = ts_schema.FocusRead(quality="hills", weeks=3, last_day=date(2026, 12, 27), version=2)
    with patch.object(ts_router.ts_service, "set_focus", return_value=saved) as save:
        missing = client.put(_PATH, json={"quality": "hills", "weeks": 3})
        response = client.put(_PATH, json={"quality": "hills", "weeks": 3}, headers={"If-Match": '"1"'})

    assert missing.status_code == 428
    assert (response.status_code, response.headers["ETag"]) == (200, '"2"')
    assert response.json() == {"quality": "hills", "weeks": 3, "last_day": "2026-12-27", "version": 2}
    assert save.call_count == 1
    assert save.call_args.args[0] == MOCK_USER_ID
    assert save.call_args.kwargs["if_match"] == '"1"'


def test_the_choice_is_read_with_its_version_as_etag():
    with patch.object(ts_router.ts_service, "read_focus") as read:
        read.return_value = ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=4)
        response = _client().get(_PATH)

    assert (response.status_code, response.headers["ETag"]) == (200, '"4"')
    assert response.json() == {"quality": None, "weeks": None, "last_day": None, "version": 4}
    assert read.call_args.args[0] == MOCK_USER_ID


@pytest.mark.parametrize(("method", "scopes"), [("GET", {"activities:read"}), ("PUT", {"activities:write"})])
def test_the_choice_is_read_and_written_under_the_scopes_of_the_state_of_mind(method, scopes):
    def scopes_of(path: str) -> set[str]:
        route = next(r for r in ts_router.router.routes if r.path == path and method in r.methods)
        return {scope for dep in route.dependant.dependencies for scope in dep.own_oauth_scopes or []}

    assert scopes_of("/focus") == scopes_of("/intent") == scopes
