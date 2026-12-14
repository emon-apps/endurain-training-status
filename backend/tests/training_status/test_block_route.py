"""A block of four weeks: its finished weeks as the week route gives them, and each session read in one line."""

import copy
import dataclasses
import functools
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

import core.database as core_database
import core.exceptions as core_exceptions
import modules.activities.activity_laps.crud as activity_laps_crud
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from modules.activities.activity_laps.contracts import ActivityLapRef
from modules.training_status import block, status
from modules.training_status import service as ts_service
from modules.training_status.track import Track
from tests._helpers.auth import MOCK_USER_ID

from . import histories
from .helpers import activity
from .test_held_session_route import VO2MAX, _laps, _on_track, _steps
from .test_track_lock import STANDARD

FIRST = date(2026, 3, 4)
SUNDAY = date(2026, 5, 31)
TODAY = date(2026, 6, 1)
OTHER = uuid.UUID("00000000-0000-4000-8000-000000000002")

PAST = date(2026, 4, 20)  # a finished block, to 2026-05-17
CURRENT = date(2026, 5, 18)  # the block of TODAY, in its third week
EARLIER = date(2026, 3, 23)
STRADDLING = date(2026, 2, 23)  # its second week is that of the first activity

SESSION = 9101  # 6 × 2 min, Wednesday of the first week
HILLS = 9102
ON_TRACK = 9103
EVENING = 9104
MORNING = 9105  # the same day as EVENING, earlier
EASY = 9106
UNLABELLED = 9107
RIDE = 9108
THIS_WEEK = 9109  # Tuesday of the second week of the current block
NEXT_DAY = 9110  # the day after that Wednesday

DAYS = {
    SESSION: date(2026, 4, 22),
    HILLS: date(2026, 4, 29),
    ON_TRACK: date(2026, 5, 6),
    EVENING: date(2026, 5, 13),
    MORNING: date(2026, 5, 13),
    EASY: date(2026, 4, 24),
    UNLABELLED: date(2026, 5, 8),
    RIDE: date(2026, 5, 2),
    THIS_WEEK: date(2026, 5, 26),
    NEXT_DAY: date(2026, 5, 28),
}


def _activities() -> list[status.Activity]:
    extra = [
        activity(day, i, minutes=60.0, sport="cycling", sub_sport="road") if i == RIDE else activity(day, i)
        for i, day in DAYS.items()
    ]
    return [*histories.training(FIRST, SUNDAY), *extra]


@functools.cache
def _built() -> tuple[dict[uuid.UUID, dict[str, Any]], dict[str, Any], list[status.Activity]]:
    activities = _activities()
    _, summaries, context = ts_service.compute_status(
        activities, histories.health(SUNDAY), 190.0, "profile", "male", SUNDAY
    )
    return summaries, context, activities


@functools.cache
def _row(day: date) -> dict[str, Any]:
    """The suggestion of a day as the nightly pass keeps it."""
    body, _, _ = ts_service.compute_status(
        [a for a in _activities() if a.day < day], histories.health(day), 190.0, "profile", "male", day
    )
    return ts_schema.Suggestion.model_validate(body["suggestion"]).model_dump(
        mode="json", by_alias=True, exclude_unset=True
    )


def _mondays(start: date) -> list[date]:
    return [start + timedelta(weeks=i) for i in range(4)]


def _at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def _hill_laps() -> list[ActivityLapRef]:
    """8 × 40 s up a hill: 17 m climbed over each 167 m."""
    steps: list[tuple] = [("warmup", 900.0, 2600.0, 150)]
    for i in range(8):
        if i:
            steps.append(("recovery", 90.0, 160.0, 165))
        steps.append(("active", 40.0, 167.0, 172))
    steps.append(("cooldown", 600.0, 1700.0, 150))
    return [
        dataclasses.replace(lap, total_ascent=17 if lap.intensity == "active" else 0)
        for lap in _laps(_at(DAYS[HILLS], 9), steps)
    ]


SIX = _steps(VO2MAX["session"])


class _Clock(date):
    now = TODAY

    @classmethod
    def today(cls) -> date:
        return cls.now


@pytest.fixture
def page():
    """Publish the status; return a getter of the block and week routes, the kept rows by user, the declared pauses
    by user, the users each read was made for, and the calls to the lock and the recording."""
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    client = TestClient(app)
    rows: dict[uuid.UUID, dict[date, dict[str, Any]]] = {MOCK_USER_ID: {}}
    pauses: dict[uuid.UUID, list[ts_schema.Pause]] = {}
    readers: list[uuid.UUID] = []
    calls: dict[str, list[Any]] = {"suggestions": [], "laps": [], "lock": [], "track": []}
    loaded, correction, track_laps, planned = _on_track()
    laps: dict[Any, list[ActivityLapRef]] = {
        SESSION: _laps(_at(DAYS[SESSION], 9), SIX),
        HILLS: _hill_laps(),
        ON_TRACK: track_laps,
        EVENING: _laps(_at(DAYS[EVENING], 18), SIX),
        MORNING: _laps(_at(DAYS[MORNING], 7), _steps(VO2MAX["session"], rep_seconds=300, reps=4)),
        EASY: _laps(_at(DAYS[EASY], 9), [("active", 1500.0, 4500.0, 140), ("active", 1500.0, 4500.0, 141)]),
        UNLABELLED: _laps(_at(DAYS[UNLABELLED], 9), [(None, s, m, b) for _, s, m, b in SIX]),
        RIDE: _laps(_at(DAYS[RIDE], 9), SIX),
        THIS_WEEK: _laps(_at(DAYS[THIS_WEEK], 9), SIX),
        NEXT_DAY: _laps(_at(DAYS[NEXT_DAY], 9), SIX),
    }
    tracks: dict[Any, Track] = {ON_TRACK: loaded}
    locks = {ON_TRACK: correction}

    def kept(user_id: uuid.UUID, first: date, last: date, db: Any) -> dict[date, dict[str, Any]]:
        readers.append(user_id)
        calls["suggestions"].append((first, last))
        return {day: row for day, row in rows.get(user_id, {}).items() if first <= day <= last}

    def declared(user_id: uuid.UUID, db: Any) -> list[ts_schema.Pause]:
        readers.append(user_id)
        return pauses.get(user_id, [])

    def grouped(activity_ids: list[Any], db: Any) -> dict[Any, list[ActivityLapRef]]:
        calls["laps"].append(list(activity_ids))
        return {i: laps.get(i, []) for i in activity_ids}

    def lock(activity_id: Any, db: Any) -> Any:
        calls["lock"].append(activity_id)
        return locks.get(activity_id)

    def owned(activity_id: Any, user_id: uuid.UUID, db: Any) -> Any:
        readers.append(user_id)
        return MagicMock(id=activity_id)

    def recording(a: Any, files: Any, db: Any) -> Track | None:
        calls["track"].append(a.id)
        return tracks.get(a.id)

    def get(start: date | str) -> Any:
        return client.get(f"/training_status/blocks/{start}")

    def week(start: date) -> Any:
        return client.get(f"/training_status/weeks/{start}")

    summaries, context, activities = _built()
    _Clock.now = TODAY
    with (
        patch.object(ts_service, "get_status"),
        patch.object(ts_service, "date", _Clock),
        patch.object(ts_service, "fit_index", return_value={}),
        patch.object(ts_service, "load_track", recording),
        patch.object(activity_laps_crud, "get_activities_lap_refs", grouped),
        patch.object(ts_service.activity_laps_integration, "list_laps_for_derivation", lambda i, db: laps.get(i, [])),
        patch.object(ts_service.activity_track_integration, "get_correction", lock),
        patch.object(ts_service.activity_integration, "get_owned_activity_for_analysis", owned),
        patch.object(ts_service.ts_crud, "get_suggestions", kept),
        patch.object(ts_service.ts_crud, "get_pauses", declared),
        patch.dict(ts_service._summaries),
        patch.dict(ts_service._context),
    ):
        ts_service.publish(MOCK_USER_ID, summaries, context, activities)
        yield {
            "get": get,
            "week": week,
            "rows": rows,
            "pauses": pauses,
            "readers": readers,
            "calls": calls,
            "planned": planned,
        }


def _keep_mondays(rows: dict[uuid.UUID, dict[date, dict[str, Any]]], start: date) -> None:
    rows[MOCK_USER_ID].update({monday: _row(monday) for monday in _mondays(start)})


def test_the_calendar_of_the_tests():
    assert all(block.opens(start) for start in (PAST, CURRENT, EARLIER, STRADDLING))
    assert block.bounds(TODAY) == (CURRENT, date(2026, 6, 14))
    assert block.bounds(PAST) == (PAST, date(2026, 5, 17))


def test_a_finished_block_gives_its_four_weeks_as_the_week_route_and_its_sessions_in_order(page):
    _keep_mondays(page["rows"], PAST)

    response = page["get"](PAST)
    read = list(page["calls"]["suggestions"])

    assert response.status_code == 200
    assert read == [(PAST, date(2026, 5, 17))]
    assert "etag" not in response.headers
    body = response.json()
    assert (body["start_date"], body["end_date"]) == ("2026-04-20", "2026-05-17")
    assert body["block"] == block.name(PAST, [])
    assert [w["start_date"] for w in body["weeks"]] == [m.isoformat() for m in _mondays(PAST)]
    assert body["weeks"] == [page["week"](monday).json() for monday in _mondays(PAST)]
    assert all(w["review"] is not None for w in body["weeks"])
    assert [(s["activity_id"], s["date"]) for s in body["sessions"]] == [
        (SESSION, "2026-04-22"),
        (HILLS, "2026-04-29"),
        (ON_TRACK, "2026-05-06"),
        (MORNING, "2026-05-13"),
        (EVENING, "2026-05-13"),
    ]


def test_a_session_is_read_in_one_line(page):
    _keep_mondays(page["rows"], PAST)

    sessions = {s["activity_id"]: s for s in page["get"](PAST).json()["sessions"]}

    assert sessions[SESSION] == {
        "activity_id": SESSION,
        "date": "2026-04-22",
        "repetitions": 6,
        "shortest_seconds": 120.0,
        "longest_seconds": 120.0,
        "work_seconds": 720.0,
        "work_metres": pytest.approx(720 * 4.8),
        "max_bpm": 175,
        "type": None,
    }
    assert (sessions[MORNING]["repetitions"], sessions[MORNING]["work_seconds"]) == (4, 1200.0)


def test_a_hill_session_has_no_metres_of_work(page):
    _keep_mondays(page["rows"], PAST)

    hills = next(s for s in page["get"](PAST).json()["sessions"] if s["activity_id"] == HILLS)

    assert hills == {
        "activity_id": HILLS,
        "date": "2026-04-29",
        "repetitions": 8,
        "shortest_seconds": 40.0,
        "longest_seconds": 40.0,
        "work_seconds": 320.0,
        "work_metres": None,
        "max_bpm": 172,
        "type": None,
    }


def _plan(rows: dict[uuid.UUID, dict[date, dict[str, Any]]], day: date, planned: dict[str, Any]) -> None:
    """Keep a suggestion for a day whose first day is the one planned."""
    row = copy.deepcopy(_row(PAST))
    row["days"][0] = {**planned, "day": day.isoformat()}
    rows[MOCK_USER_ID][day] = row


LONGER = {**VO2MAX, "session": {**VO2MAX["session"], "rep_seconds": 300}}


@pytest.mark.parametrize(
    ("planned", "types"),
    [
        (VO2MAX, {SESSION: "vo2max"}),
        ({**VO2MAX, "session": {**VO2MAX["session"], "type": "hills"}}, {SESSION: "hills"}),
        ({**VO2MAX, "kind": "easy", "session": None}, {SESSION: None}),
        ({**VO2MAX, "session": None}, {SESSION: None}),
        (LONGER, {SESSION: None}),
        ({**VO2MAX, "kind": "long"}, {SESSION: None}),
        (None, {SESSION: None}),
    ],
    ids=[
        "followed",
        "hills followed",
        "easy run planned",
        "quality without a session",
        "other repetitions planned",
        "long run with blocks",
        "nothing kept",
    ],
)
def test_a_session_has_the_type_kept_for_its_day_only_when_it_followed_it(page, planned, types):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    if planned is not None:
        _plan(rows, DAYS[SESSION], planned)

    sessions = page["get"](PAST).json()["sessions"]

    assert {s["activity_id"]: s["type"] for s in sessions} == {
        SESSION: None,
        HILLS: None,
        ON_TRACK: None,
        MORNING: None,
        EVENING: None,
        **types,
    }
    assert len(page["calls"]["laps"]) == 1


def test_of_two_runs_on_a_day_only_the_one_that_followed_the_session_has_its_type(page):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    _plan(rows, DAYS[EVENING], VO2MAX)

    types = {s["activity_id"]: s["type"] for s in page["get"](PAST).json()["sessions"]}

    assert (types[MORNING], types[EVENING]) == (None, "vo2max")


def test_an_unreadable_row_kept_for_the_day_of_a_session_this_week_is_a_fault(page):
    _Clock.now = date(2026, 5, 27)
    _plan(page["rows"], DAYS[THIS_WEEK], {**VO2MAX, "kind": "sprint"})

    with pytest.raises(ValidationError):
        ts_service.read_block(MOCK_USER_ID, CURRENT, MagicMock())


def test_a_run_without_repetitions_or_of_another_sport_has_no_line(page):
    _keep_mondays(page["rows"], PAST)

    ids = {s["activity_id"] for s in page["get"](PAST).json()["sessions"]}

    assert not ids & {EASY, UNLABELLED, RIDE}
    assert RIDE not in page["calls"]["laps"][0]
    assert {EASY, UNLABELLED} <= set(page["calls"]["laps"][0])


def test_a_session_on_a_locked_track_is_measured_on_the_lane_as_on_its_analysis(page):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    day = copy.deepcopy(_row(DAYS[ON_TRACK]))
    day["days"][0] = {**page["planned"], "day": DAYS[ON_TRACK].isoformat()}
    rows[MOCK_USER_ID][DAYS[ON_TRACK]] = day

    line = next(s for s in page["get"](PAST).json()["sessions"] if s["activity_id"] == ON_TRACK)
    detail = ts_service.activity_detail(MOCK_USER_ID, ON_TRACK, MagicMock())

    assert detail is not None and detail["session"] is not None
    assert line["repetitions"] == 1
    assert line["work_metres"] == pytest.approx(12 * STANDARD.lap_m(4), rel=0.005)
    assert line["work_metres"] == detail["session"]["repetitions"][0]["metres"]


def test_the_recording_is_loaded_only_for_a_session_on_a_locked_track(page):
    _keep_mondays(page["rows"], PAST)

    assert page["get"](PAST).status_code == 200

    assert page["calls"]["track"] == [ON_TRACK]
    assert sorted(page["calls"]["lock"]) == sorted([SESSION, HILLS, ON_TRACK, EVENING, MORNING])


def test_the_block_in_progress_gives_its_finished_weeks_and_the_sessions_run_until_today(page):
    rows = page["rows"]
    _Clock.now = date(2026, 5, 27)
    rows[MOCK_USER_ID][CURRENT] = _row(CURRENT)

    body = page["get"](CURRENT).json()

    assert [w["start_date"] for w in body["weeks"]] == ["2026-05-18"]
    assert body["weeks"] == [page["week"](CURRENT).json()]
    assert [s["activity_id"] for s in body["sessions"]] == [THIS_WEEK]


def test_the_block_in_progress_answers_without_any_row_kept(page):
    response = page["get"](CURRENT)

    assert response.status_code == 200
    body = response.json()
    assert [w["start_date"] for w in body["weeks"]] == ["2026-05-18", "2026-05-25"]
    assert [s["activity_id"] for s in body["sessions"]] == [THIS_WEEK, NEXT_DAY]


def test_a_week_without_its_monday_kept_is_in_the_block_without_a_review(page):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    third = PAST + timedelta(weeks=2)
    del rows[MOCK_USER_ID][third]
    rows[MOCK_USER_ID][third + timedelta(days=1)] = _row(third + timedelta(days=1))

    weeks = page["get"](PAST).json()["weeks"]

    assert len(weeks) == 4
    assert weeks[2]["review"] is None
    assert weeks[2] == page["week"](third).json()
    assert weeks[1]["review"] is not None


def test_a_paused_week_is_in_the_block_as_the_week_route_gives_it(page):
    _keep_mondays(page["rows"], PAST)
    second = PAST + timedelta(weeks=1)
    page["pauses"][MOCK_USER_ID] = [
        ts_schema.Pause(id=uuid.uuid4(), first_day=second + timedelta(days=2), last_day=second + timedelta(days=6)),
    ]

    weeks = page["get"](PAST).json()["weeks"]

    assert weeks[1]["review"] is None
    assert weeks[1] == page["week"](second).json()
    assert weeks[0]["review"] is not None


def test_a_week_before_the_first_activity_is_not_in_the_block(page):
    page["rows"][MOCK_USER_ID][date(2026, 3, 9)] = _row(PAST)

    weeks = page["get"](STRADDLING).json()["weeks"]

    assert [w["start_date"] for w in weeks] == ["2026-03-02", "2026-03-09", "2026-03-16"]


def test_a_block_that_readied_a_race_has_no_name(page):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    named = page["get"](PAST).json()
    race = copy.deepcopy(rows[MOCK_USER_ID][PAST + timedelta(weeks=3)])
    race["goal"] = {"kind": "10k", "phase": "specific"}
    rows[MOCK_USER_ID][PAST + timedelta(weeks=3)] = race

    body = page["get"](PAST).json()

    assert named["block"] is not None
    assert body["block"] is None
    assert {k: v for k, v in body.items() if k != "block"} == {k: v for k, v in named.items() if k != "block"}


def test_a_block_takes_the_quality_its_kept_weeks_worked_on(page):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    other = next(q for q in ("threshold", "vo2max", "hills") if q != block.name(PAST, []))
    for monday in _mondays(PAST):
        chosen = copy.deepcopy(rows[MOCK_USER_ID][monday])
        chosen["week"]["block"] = other
        rows[MOCK_USER_ID][monday] = chosen

    assert page["get"](PAST).json()["block"] == other


def test_a_day_other_than_a_monday_is_refused(page):
    assert page["get"](PAST + timedelta(days=1)).status_code == 422


def test_a_monday_that_does_not_open_a_block_is_not_found(page):
    _keep_mondays(page["rows"], PAST)

    assert page["get"](PAST + timedelta(weeks=1)).status_code == 404
    assert page["get"](PAST).status_code == 200


def test_a_block_to_come_is_not_found(page):
    page["rows"][MOCK_USER_ID][CURRENT + timedelta(weeks=4)] = _row(PAST)

    assert page["get"](CURRENT + timedelta(weeks=4)).status_code == 404


def test_a_past_block_without_any_row_kept_is_not_found(page):
    _keep_mondays(page["rows"], PAST)

    assert page["get"](EARLIER).status_code == 404
    assert page["get"](PAST).status_code == 200


def test_the_block_of_another_user_is_not_read(page):
    rows = page["rows"]
    rows[OTHER] = {monday: _row(PAST) for monday in _mondays(EARLIER)}

    assert page["get"](EARLIER).status_code == 404
    _keep_mondays(rows, PAST)
    assert page["get"](PAST).status_code == 200

    assert set(page["readers"]) == {MOCK_USER_ID}
    own = {a.activity_id for a in _built()[2]}
    assert all(set(ids) <= own for ids in page["calls"]["laps"])


@pytest.mark.parametrize(
    ("spoil", "fault"),
    [
        (lambda row: row["days"][0].update(kind="sprint"), ValidationError),
        (lambda row: row["week"].update(target_why={"code": "whim"}), ValidationError),
        (lambda row: row.pop("days"), KeyError),
        (lambda row: row["days"][3].update(kind="sprint"), ValidationError),
    ],
    ids=["kind of day", "reason of the week", "no days", "kind of a later day"],
)
def test_an_unreadable_kept_row_is_a_fault(page, spoil, fault):
    rows = page["rows"]
    _keep_mondays(rows, PAST)
    row = copy.deepcopy(_row(PAST + timedelta(weeks=1)))
    spoil(row)
    rows[MOCK_USER_ID][PAST + timedelta(weeks=1)] = row

    with pytest.raises(fault):
        ts_service.read_block(MOCK_USER_ID, PAST, MagicMock())
