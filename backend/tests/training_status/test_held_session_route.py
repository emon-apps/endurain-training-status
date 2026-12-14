"""The analysis page of a run: the quality session kept for its day, beside what was held on the laps."""

import copy
import functools
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

import core.database as core_database
import core.etag as core_etag
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from modules.activities.activity_laps.contracts import ActivityLapRef
from modules.training_status import service as ts_service
from modules.training_status import status
from modules.training_status.track import Track
from tests._helpers.auth import MOCK_USER_ID

from . import histories
from .helpers import activity, track
from .test_track_lock import STANDARD, lock_of, recording

FIRST = date(2026, 3, 4)
DAY = histories.END  # a Monday
EASY = uuid.UUID("00000000-0000-4000-8000-00000000e001")
SESSION = uuid.UUID("00000000-0000-4000-8000-00000000e002")
REP_SPEED = 4.8
RECOVERY_SPEED = 2.5

# Six times two minutes, two minutes of recovery.
VO2MAX = {
    "day": DAY.isoformat(),
    "is_done": False,
    "kind": "quality",
    "minutes": 47,
    "load": 80,
    "optional": False,
    "session": {
        "type": "vo2max",
        "main": True,
        "reps": 6,
        "rep_seconds": 120,
        "recovery_seconds": 120,
        "pace_slow": 210.0,
        "pace_fast": 202.0,
        "warmup_seconds": 780,
        "cooldown_seconds": 600,
        "seconds": 2820,
    },
    "distance_km": None,
    "km": 9.0,
    "reasons": [],
}


def _activities() -> list[status.Activity]:
    """A run every other day, then on the day shown a short easy run and the session."""
    return [
        *histories.training(FIRST, DAY - timedelta(days=1)),
        activity(DAY, EASY, minutes=20.0, distance=20 * 60 * 3.0),
        activity(DAY, SESSION, minutes=47.0, distance=9000.0, hr_seconds={140: 1500, 172: 1320}),
    ]


@functools.cache
def _built() -> tuple[dict[uuid.UUID, dict[str, Any]], dict[str, Any], list[status.Activity]]:
    activities = _activities()
    body, summaries, context = ts_service.compute_status(
        activities, histories.health(DAY), 190.0, "profile", "male", DAY
    )
    ts_service.stamp_versions(body, summaries, {a.activity_id: 4 for a in activities})
    return summaries, context, activities


@functools.cache
def _engine_row() -> dict[str, Any]:
    """The row the nightly pass keeps for the day, as the route sent it, its first day a quality one."""
    body, _, _ = ts_service.compute_status(
        histories.training(FIRST, DAY - timedelta(days=1)), histories.health(DAY), 190.0, "profile", "male", DAY
    )
    row = ts_schema.Suggestion.model_validate(body["suggestion"]).model_dump(
        mode="json", by_alias=True, exclude_unset=True
    )
    quality = [d for d in row["days"] if d["kind"] == "quality" and d["session"] is not None]
    assert quality, "the week suggested holds a quality session"
    return {**row, "days": [{**quality[0], "day": DAY.isoformat()}]}


def _row(day: dict[str, Any]) -> dict[str, Any]:
    return {"week": {}, "days": [day]}


def _lap(start: datetime, intensity: str | None, seconds: float, metres: float, bpm: int | None) -> ActivityLapRef:
    return ActivityLapRef(
        id=uuid.uuid4(),
        start_time=start,
        total_elapsed_time=Decimal(str(seconds)),
        total_timer_time=Decimal(str(seconds)),
        total_distance=Decimal(str(metres)),
        intensity=intensity,
        max_heart_rate=bpm,
        total_ascent=None,
    )


def _laps(start: datetime, steps: list[tuple[str | None, float, float, int | None]]) -> list[ActivityLapRef]:
    out = []
    for intensity, seconds, metres, bpm in steps:
        out.append(_lap(start, intensity, seconds, metres, bpm))
        start += timedelta(seconds=seconds)
    return out


def _steps(session: dict[str, Any], rep_seconds: float | None = None, reps: int | None = None) -> list[tuple]:
    """The laps of a session followed on the watch: warm-up, repetitions between recoveries, cool-down."""
    rep = rep_seconds or session["rep_seconds"]
    recovery = session["recovery_seconds"] or 90
    steps: list[tuple] = [("warmup", session["warmup_seconds"], session["warmup_seconds"] * 3.0, 140)]
    for i in range(reps or session["reps"]):
        if i:
            steps.append(("recovery", recovery, recovery * RECOVERY_SPEED, 150))
        steps.append(("active", rep, rep * REP_SPEED, 170 + i))
    steps.append(("cooldown", session["cooldown_seconds"], session["cooldown_seconds"] * 3.0, 145))
    return steps


def _expected(day: dict[str, Any]) -> dict[str, Any]:
    session = day["session"]
    recovery = session["recovery_seconds"] or 90
    return {
        "planned": day,
        "warmup_seconds": session["warmup_seconds"],
        "cooldown_seconds": session["cooldown_seconds"],
        "repetitions": [
            {"seconds": session["rep_seconds"], "metres": session["rep_seconds"] * REP_SPEED, "max_bpm": 170 + i}
            for i in range(session["reps"])
        ],
        "recoveries": [{"seconds": recovery, "metres": recovery * RECOVERY_SPEED}] * (session["reps"] - 1),
    }


@pytest.fixture
def page():
    """Publish the status of the day shown; return a getter of the route, the kept rows, and the laps, recordings
    and track locks by activity."""
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    client = TestClient(app)
    rows: dict[date, dict[str, Any]] = {}
    laps: dict[uuid.UUID, list[ActivityLapRef]] = {}
    tracks: dict[uuid.UUID, Track] = {}
    locks: dict[uuid.UUID, Any] = {}

    def kept(user_id: uuid.UUID, first: date, last: date, db: Any) -> dict[date, dict[str, Any]]:
        assert user_id == MOCK_USER_ID
        return {day: row for day, row in rows.items() if first <= day <= last}

    def owned(activity_id: uuid.UUID, user_id: uuid.UUID, db: Any) -> Any:
        return MagicMock(id=activity_id)

    def get(activity_id: uuid.UUID) -> Any:
        return client.get(f"/training_status/activities/{activity_id}")

    summaries, context, activities = _built()
    with (
        patch.object(ts_service, "get_status"),
        patch.object(ts_service, "fit_index", return_value={}),
        patch.object(ts_service.activity_integration, "get_owned_activity_for_analysis", owned),
        patch.object(ts_service, "load_track", lambda a, files, db: tracks.get(a.id) or track(3000, speed=3.0)),
        patch.object(ts_service.activity_laps_integration, "list_laps_for_derivation", lambda i, db: laps.get(i, [])),
        patch.object(ts_service.activity_track_integration, "get_correction", lambda i, db: locks.get(i)),
        patch.object(ts_service.ts_crud, "get_suggestions", kept),
        patch.dict(ts_service._summaries),
        patch.dict(ts_service._context),
    ):
        ts_service.publish(MOCK_USER_ID, summaries, context, activities)
        yield get, rows, laps, tracks, locks


def _without_session(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if k != "session"}


def test_the_session_proposed_and_run_is_given_beside_what_was_held(page):
    get, rows, laps, _, _ = page
    alone = get(SESSION).json()
    rows[DAY] = _row(VO2MAX)
    laps[SESSION] = _laps(track(3000).start, _steps(VO2MAX["session"]))

    response = get(SESSION)

    assert response.status_code == 200
    assert response.headers["etag"] == core_etag.format_etag(_built()[0][SESSION]["version"])
    body = response.json()
    assert body["session"] == _expected(VO2MAX)
    assert _without_session(body) == _without_session(alone)
    assert alone["session"] is None


def test_a_session_with_a_shortened_repetition_is_still_given_with_its_real_length(page):
    get, rows, laps, _, _ = page
    rows[DAY] = _row(VO2MAX)
    steps = _steps(VO2MAX["session"])
    steps[3] = ("active", 95.0, 95.0 * REP_SPEED, 171)
    laps[SESSION] = _laps(track(3000).start, steps)

    held = get(SESSION).json()["session"]

    assert [rep["seconds"] for rep in held["repetitions"]] == [120, 95, 120, 120, 120, 120]


def _easy(day: dict[str, Any]) -> dict[str, Any]:
    return {**day, "kind": "easy", "session": None}


def _long(day: dict[str, Any]) -> dict[str, Any]:
    return {**day, "kind": "long", "distance_km": 18.0}


@pytest.mark.parametrize(
    ("planned", "steps"),
    [
        (None, _steps(VO2MAX["session"])),
        (_easy(VO2MAX), _steps(VO2MAX["session"])),
        (_long(VO2MAX), _steps(VO2MAX["session"])),
        (VO2MAX, _steps(VO2MAX["session"], rep_seconds=480, reps=3)),
        (VO2MAX, [(None, s, m, b) for _, s, m, b in _steps(VO2MAX["session"])]),
        (VO2MAX, []),
    ],
    ids=["no row kept", "easy day", "long run with blocks", "another session", "no labelled lap", "no lap"],
)
def test_nothing_is_set_beside_a_run_that_does_not_compare(page, planned, steps):
    get, rows, laps, _, _ = page
    alone = get(SESSION).json()
    if planned is not None:
        rows[DAY] = _row(planned)
    laps[SESSION] = _laps(track(3000).start, steps)

    response = get(SESSION)

    assert response.status_code == 200
    assert response.json()["session"] is None
    assert response.json() == alone


def test_of_two_runs_on_the_day_only_the_session_is_set_beside_it(page):
    get, rows, laps, _, _ = page
    rows[DAY] = _row(VO2MAX)
    start = track(3000).start
    laps[EASY] = _laps(start, [("active", 400.0, 1200.0, 140), ("active", 400.0, 1200.0, 141)])
    laps[SESSION] = _laps(start + timedelta(hours=8), _steps(VO2MAX["session"]))

    assert get(EASY).json()["session"] is None
    assert get(SESSION).json()["session"] == _expected(VO2MAX)


def test_a_row_kept_before_the_comparison_existed_reads_as_it_was_sent(page):
    get, rows, laps, _, _ = page
    row = _engine_row()
    day = row["days"][0]
    rows[DAY] = row
    laps[SESSION] = _laps(track(3000).start, _steps(day["session"]))

    held = get(SESSION).json()["session"]

    assert held["planned"] == day
    assert held == _expected(day)


@pytest.mark.parametrize(
    ("spoil", "fault"),
    [
        (lambda row: row["days"][0].update(kind="sprint"), ValidationError),
        (lambda row: row["days"][0]["session"].update(type="fartlek"), ValidationError),
        (lambda row: row.update(days=[]), IndexError),
    ],
    ids=["kind of day", "type of session", "empty days"],
)
def test_an_unreadable_kept_row_is_a_fault(page, spoil, fault):
    _, rows, laps, _, _ = page
    row = copy.deepcopy(_row(VO2MAX))
    spoil(row)
    rows[DAY] = row
    laps[SESSION] = _laps(track(3000).start, _steps(VO2MAX["session"]))

    with pytest.raises(fault):
        ts_service.activity_detail(MOCK_USER_ID, SESSION, MagicMock())


def _on_track() -> tuple[Track, Any, list[ActivityLapRef], dict[str, Any]]:
    """A run whose one repetition is the part locked on lane 4, its laps measured by the watch.

    Returns the recording laid on the lane as `load_track` gives it, the lock, the laps and the session planned.
    """
    loaded, _ = recording(laps=12, speed=4.2)
    correction = lock_of(loaded)
    first = int((correction.started_at - loaded.start).total_seconds())
    last = int((correction.ended_at - loaded.start).total_seconds())
    watch = loaded.dist
    laps = _laps(
        loaded.start,
        [
            ("warmup", first, float(watch[first] - watch[0]), 140),
            ("active", last - first, float(watch[last] - watch[first]), 175),
            ("cooldown", loaded.n - last, float(watch[-1] - watch[last]), 150),
        ],
    )
    ts_service.lay_track_part(loaded, correction)
    session = {**VO2MAX["session"], "reps": 1, "rep_seconds": last - first, "recovery_seconds": 0}
    return loaded, correction, laps, {**VO2MAX, "session": session}


def test_a_repetition_on_a_locked_track_is_measured_on_the_lane(page):
    get, rows, laps, tracks, locks = page
    tracks[SESSION], locks[SESSION], laps[SESSION], planned = _on_track()
    rows[DAY] = _row(planned)
    watch = float(laps[SESSION][1].total_distance or 0)

    held = get(SESSION).json()["session"]

    assert len(held["repetitions"]) == 1
    assert held["repetitions"][0]["metres"] == pytest.approx(12 * STANDARD.lap_m(4), rel=0.005)
    assert abs(watch / (12 * STANDARD.lap_m(4)) - 1) > 0.02


def test_the_flat_speed_of_a_lap_on_a_locked_track_is_still_read_on_the_lane():
    loaded, correction, laps, _ = _on_track()
    activity_ref = MagicMock(id=SESSION)

    with (
        patch.object(ts_service, "fit_index", return_value={}),
        patch.object(ts_service, "load_track", return_value=loaded),
        patch.object(ts_service.activity_track_integration, "get_correction", return_value=correction),
    ):
        speeds = ts_service.lap_flat_speeds(activity_ref, laps, MagicMock())

    warmup, rep, cooldown = laps
    seconds = float(rep.total_timer_time or 0)
    assert speeds[str(rep.id)] == pytest.approx(12 * STANDARD.lap_m(4) / seconds, rel=0.005)
    assert speeds[str(warmup.id)] == pytest.approx(
        float(warmup.total_distance or 0) / float(warmup.total_timer_time or 0), rel=0.005
    )
    assert speeds[str(cooldown.id)] == pytest.approx(
        float(cooldown.total_distance or 0) / float(cooldown.total_timer_time or 0), rel=0.005
    )
