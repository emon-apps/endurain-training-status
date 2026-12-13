"""The routes of the goal race: read with its ETag, replaced under If-Match, refused when it is not a race."""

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

_EMPTY = {"day": None, "kind": None, "distance_m": None, "ascent_m": None, "target_seconds": None}


def _client() -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    return TestClient(app)


def _body(**changes: Any) -> dict[str, Any]:
    body = {"day": (date.today() + timedelta(days=60)).isoformat(), "kind": "half", "distance_m": 21097.5}
    return {"ascent_m": None, "target_seconds": None, **body, **changes}


def _send(body: dict[str, Any]) -> tuple[Any, MagicMock]:
    saved = ts_schema.GoalRead(**_EMPTY, version=1)
    with patch.object(ts_router.ts_service, "set_goal", return_value=saved) as save:
        response = _client().put("/training_status/goal", json=body, headers={"If-Match": '"0"'})
    return response, save


def _put(body: dict[str, Any]) -> tuple[int, MagicMock]:
    response, save = _send(body)
    return response.status_code, save


def test_the_goal_is_read_with_its_etag():
    with patch.object(ts_router.ts_service, "read_goal", return_value=ts_schema.GoalRead(**_EMPTY, version=0)):
        response = _client().get("/training_status/goal")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"0"'
    assert response.json() == {**_EMPTY, "version": 0}


def test_a_saved_goal_is_read_with_its_version_as_etag():
    stored = ts_schema.GoalRead(
        day=date.today(), kind="5k", distance_m=5000.0, ascent_m=None, target_seconds=1200, version=4
    )
    with patch.object(ts_router.ts_service, "read_goal", return_value=stored):
        response = _client().get("/training_status/goal")

    assert response.status_code == 200
    assert response.headers["ETag"] == '"4"'
    assert response.json()["version"] == 4
    assert response.json()["target_seconds"] == 1200


def test_saving_the_goal_needs_if_match_and_answers_the_new_etag():
    client = _client()
    body = _body()
    saved = ts_schema.GoalRead(
        day=date.today(), kind="10k", distance_m=10000.0, ascent_m=None, target_seconds=None, version=3
    )
    with patch.object(ts_router.ts_service, "set_goal", return_value=saved) as save:
        missing = client.put("/training_status/goal", json=body)
        response = client.put("/training_status/goal", json=body, headers={"If-Match": '"2"'})

    assert missing.status_code == 428
    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert save.call_count == 1
    assert save.call_args.args[0] == MOCK_USER_ID
    assert save.call_args.args[1] == ts_schema.Goal(
        day=date.fromisoformat(body["day"]), kind="half", distance_m=21097.5, ascent_m=None, target_seconds=None
    )
    assert save.call_args.kwargs["if_match"] == '"2"'


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: _EMPTY, id="every-field-null-removes-it"),
        pytest.param(lambda: _body(), id="half"),
        pytest.param(lambda: _body(kind="5k", distance_m=5000), id="5k"),
        pytest.param(lambda: _body(kind="10k", distance_m=10000), id="10k"),
        pytest.param(lambda: _body(kind="marathon", distance_m=42195), id="marathon"),
        pytest.param(lambda: _body(kind="trail", distance_m=32000, ascent_m=1500), id="trail"),
        pytest.param(lambda: _body(kind="trail", distance_m=15000, ascent_m=0), id="flat-trail"),
        pytest.param(lambda: _body(day=date.today().isoformat()), id="race-today"),
        pytest.param(lambda: _body(target_seconds=5400), id="half-in-1-h-30"),
        pytest.param(lambda: _body(kind="5k", distance_m=5000, target_seconds=715), id="5k-at-7-m-s"),
        pytest.param(lambda: _body(kind="marathon", distance_m=42195, target_seconds=28130), id="marathon-at-1-5-m-s"),
    ],
)
def test_a_race_or_no_goal_is_accepted(body):
    code, save = _put(body())

    assert code == 200
    save.assert_called_once()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: _body(day=None), id="no-day"),
        pytest.param(lambda: _body(kind=None), id="no-kind"),
        pytest.param(lambda: _body(distance_m=None), id="no-distance"),
        pytest.param(lambda: {**_EMPTY, "kind": "half"}, id="only-a-kind"),
        pytest.param(lambda: {**_EMPTY, "ascent_m": 300}, id="only-a-climb"),
        pytest.param(lambda: _body(day=(date.today() - timedelta(days=1)).isoformat()), id="race-yesterday"),
        pytest.param(lambda: _body(kind="trail", distance_m=32000), id="trail-without-climb"),
        pytest.param(lambda: _body(kind="trail", distance_m=0, ascent_m=500), id="trail-without-distance"),
        pytest.param(lambda: _body(kind="trail", distance_m=32000, ascent_m=-1), id="trail-negative-climb"),
        pytest.param(lambda: _body(ascent_m=200), id="road-race-with-climb"),
        pytest.param(lambda: _body(ascent_m=0), id="road-race-with-flat-climb"),
        pytest.param(lambda: _body(distance_m=15000), id="half-of-15-km"),
        pytest.param(lambda: _body(kind="10k", distance_m=10500), id="10k-of-10-5-km"),
        pytest.param(lambda: _body(kind="5k", distance_m=4999), id="5k-1-m-short"),
        pytest.param(lambda: _body(kind="10k", distance_m=10001), id="10k-1-m-long"),
        pytest.param(lambda: _body(distance_m=21096.5), id="half-1-m-short"),
        pytest.param(lambda: _body(kind="marathon", distance_m=42196), id="marathon-1-m-long"),
        pytest.param(lambda: _body(kind="ultra"), id="unknown-kind"),
        pytest.param(lambda: _body(id="a1000000-0000-4000-8000-000000000031"), id="server-owned-id"),
        pytest.param(lambda: _body(user_id=str(MOCK_USER_ID)), id="server-owned-user-id"),
        pytest.param(lambda: _body(version=1), id="server-owned-version"),
        pytest.param(lambda: _body(created_at="2026-11-30T10:00:00Z"), id="server-owned-created-at"),
        pytest.param(lambda: _body(updated_at="2026-11-30T10:00:00Z"), id="server-owned-updated-at"),
    ],
)
def test_a_body_that_is_not_a_race_is_refused(body):
    code, save = _put(body())

    assert code == 422
    save.assert_not_called()


@pytest.mark.parametrize("missing", list(_EMPTY))
def test_a_goal_without_one_of_its_fields_is_refused(missing):
    body = {field: value for field, value in _body().items() if field != missing}
    code, save = _put(body)

    assert code == 422
    save.assert_not_called()


def test_a_target_time_is_handed_over_with_the_race():
    code, save = _put(_body(target_seconds=5400))

    assert code == 200
    assert save.call_args.args[1].target_seconds == 5400


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: {**_EMPTY, "target_seconds": 5400}, id="time-without-a-race"),
        pytest.param(lambda: _body(kind="trail", distance_m=32000, ascent_m=1500, target_seconds=14400), id="trail"),
        pytest.param(lambda: _body(kind="5k", distance_m=5000, target_seconds=714), id="5k-faster-than-7-m-s"),
        pytest.param(lambda: _body(kind="marathon", distance_m=42195, target_seconds=28131), id="slower-than-1-5-m-s"),
        pytest.param(lambda: _body(target_seconds=0), id="no-time"),
        pytest.param(lambda: _body(target_seconds=5400.5), id="time-not-whole-seconds"),
    ],
)
def test_a_target_time_that_is_not_one_for_the_race_names_its_field(body):
    response, save = _send(body())

    assert response.status_code == 422
    assert [(e["field"], e["type"]) for e in response.json()["errors"]] in (
        [("body.target_seconds", "value_error")],
        [("body.target_seconds", "greater_than")],
        [("body.target_seconds", "int_from_float")],
    )
    save.assert_not_called()


def _road(distance_m: float, **changes: Any) -> dict[str, Any]:
    return _body(kind="road", distance_m=distance_m, **changes)


@pytest.mark.parametrize(
    ("body", "kind", "distance_m"),
    [
        pytest.param(lambda: _road(15000), "road", 15000.0, id="road-15-km"),
        pytest.param(lambda: _road(3000), "road", 3000.0, id="road-3-km"),
        pytest.param(lambda: _road(12500), "road", 12500.0, id="road-12-5-km"),
        pytest.param(lambda: _road(30000), "road", 30000.0, id="road-30-km"),
        pytest.param(lambda: _road(21000), "half", 21097.5, id="road-21-km-is-a-half"),
        pytest.param(lambda: _road(10200), "10k", 10000.0, id="road-10-2-km-is-a-10k"),
        pytest.param(lambda: _road(42195), "marathon", 42195.0, id="road-of-a-marathon-is-a-marathon"),
        pytest.param(lambda: _road(43000), "marathon", 42195.0, id="road-43-km-is-a-marathon"),
        pytest.param(lambda: _road(10290), "10k", 10000.0, id="road-2-9-percent-past-a-10k-is-a-10k"),
        pytest.param(lambda: _road(10310), "road", 10310.0, id="road-3-1-percent-past-a-10k-stays-road"),
        pytest.param(lambda: _road(43400), "marathon", 42195.0, id="road-2-9-percent-past-a-marathon-is-a-marathon"),
        pytest.param(lambda: _road(9710), "10k", 10000.0, id="road-2-9-percent-short-of-a-10k-is-a-10k"),
        pytest.param(lambda: _road(9690), "road", 9690.0, id="road-3-1-percent-short-of-a-10k-stays-road"),
    ],
)
def test_a_road_race_is_saved_at_its_distance_or_as_the_standard_race_within_3_percent(body, kind, distance_m):
    code, save = _put(body())

    assert code == 200
    saved = save.call_args.args[1]
    assert (saved.kind, saved.distance_m, saved.ascent_m) == (kind, distance_m, None)


def test_a_road_race_takes_a_target_time():
    code, save = _put(_road(20000, target_seconds=5400))

    assert code == 200
    saved = save.call_args.args[1]
    assert (saved.kind, saved.distance_m, saved.target_seconds) == ("road", 20000.0, 5400)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: _road(2999), id="road-under-3-km"),
        pytest.param(lambda: _road(44000), id="road-past-a-marathon"),
        pytest.param(lambda: _road(43500), id="road-3-1-percent-past-a-marathon"),
        pytest.param(lambda: _road(100000), id="road-of-100-km"),
        pytest.param(lambda: _road(100000, target_seconds=36000), id="road-of-100-km-with-a-target"),
    ],
)
def test_a_road_race_out_of_3_km_to_a_marathon_names_its_distance(body):
    response, save = _send(body())

    assert response.status_code == 422
    assert [(e["field"], e["type"]) for e in response.json()["errors"]] == [("body.distance_m", "value_error")]
    save.assert_not_called()


def test_a_road_race_has_no_climb():
    code, save = _put(_road(15000, ascent_m=0))

    assert code == 422
    save.assert_not_called()


def test_the_target_time_of_a_road_race_is_bounded_on_its_own_distance():
    fast, fast_save = _send(_road(30000, target_seconds=4400))
    slow, slow_save = _send(_road(15000, target_seconds=10500))

    assert fast.status_code == 200
    assert fast_save.call_args.args[1].target_seconds == 4400
    assert slow.status_code == 422
    assert [(e["field"], e["type"]) for e in slow.json()["errors"]] == [("body.target_seconds", "value_error")]
    slow_save.assert_not_called()


def test_the_target_time_of_a_road_race_brought_to_a_standard_one_is_bounded_on_the_standard_distance():
    # 1.500 m/s over 43.4 km, 1.458 over the marathon it is saved as: saved, it could not be sent back.
    response, save = _send(_road(43400, target_seconds=28933))

    assert response.status_code == 422
    assert [(e["field"], e["type"]) for e in response.json()["errors"]] == [("body.target_seconds", "value_error")]
    save.assert_not_called()


def test_a_saved_road_race_is_read_at_its_own_distance():
    stored = ts_schema.GoalRead(
        day=date.today(), kind="road", distance_m=15000.0, ascent_m=None, target_seconds=4500, version=2
    )
    with patch.object(ts_router.ts_service, "read_goal", return_value=stored):
        response = _client().get("/training_status/goal")

    assert response.status_code == 200
    assert (response.json()["kind"], response.json()["distance_m"]) == ("road", 15000.0)
