"""The analysis of a user's activities against real PostgreSQL: what is pending, what is stored, who is refreshed.

Each read the analysis makes has a case that fails when it comes back empty: the athlete's heart rate, each
activity's own columns, its streams, its earlier analysis, the lock it was analysed with, and the users with
activities.
"""

import contextlib
import dataclasses
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import fitdecode
import pytest
import sqlalchemy.exc as sa_exc
from sqlalchemy import select

import core.exceptions as core_exceptions
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity_laps.models as lap_models
import modules.activities.activity_streams.constants as stream_constants
import modules.activities.activity_streams.models as stream_models
import modules.training_status.crud as ts_crud
import modules.training_status.models as ts_models
import modules.training_status.service as ts_service
import modules.users.users.models as users_models
from modules.training_status import analysis, suggest, track
from tests._helpers.db import ensure_user, recorded_statements
from tests.activities.activity_track.synthetic import STANDARD, session

_USER = uuid.UUID(int=31)
_OTHER = uuid.UUID(int=32)
_IDLE = uuid.UUID(int=33)
_HR_MAX = 190
_HR_FROM = 400
_FIT_PATH = "/nowhere/original.fit"
_DETAIL_KEYS = {
    "stopped_share",
    "hr_seconds",
    "gap_seconds",
    "fast_seconds",
    "repetition_seconds",
    "efforts",
    "effort_hr",
    "blocks",
    "hr_flags",
    "speed_flags",
    "sharp_turns",
    "temperature",
}
_PRIVACY_FLAGS = (
    "hide_start_time",
    "hide_location",
    "hide_map",
    "hide_hr",
    "hide_power",
    "hide_cadence",
    "hide_elevation",
    "hide_speed",
    "hide_pace",
    "hide_laps",
    "hide_workout_sets_steps",
    "hide_gear",
)


@pytest.fixture(autouse=True)
def _not_running():
    yield
    ts_service._running.clear()
    ts_service._passing.clear()


def _start(days_ago: int, hour: int = 10) -> datetime:
    day = date.today() - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def _activity(
    factory,
    user_id: uuid.UUID,
    start: datetime,
    *,
    activity_type: int = 1,
    seconds: float = 1800.0,
    distance: int = 6000,
    elevation_gain: int | None = None,
    timezone: str = "UTC",
) -> uuid.UUID:
    with factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=user_id,
                name="Session",
                distance=distance,
                activity_type=activity_type,
                start_time=start.isoformat(),
                end_time=(start + timedelta(seconds=seconds)).isoformat(),
                timezone=timezone,
                total_elapsed_time=seconds,
                total_timer_time=seconds,
                elevation_gain=elevation_gain,
                visibility=0,
                **{flag: False for flag in _PRIVACY_FLAGS},
            ),
            db,
        )
        db.commit()
        assert activity.id is not None
        return activity.id


def _recording() -> dict[str, dict[float, float]]:
    """Eight laps of a track at 4 m/s between a walk in and a walk out at 1 m/s, with a steady heart rate.

    The heart rate starts late, so that its score and the speed's differ.
    """
    times, lat, lon, walk = session(STANDARD, lane=3, laps=8, speed=4.0)
    return {
        "lat": {float(t): float(a) for t, a in zip(times, lat, strict=True)},
        "lon": {float(t): float(o) for t, o in zip(times, lon, strict=True)},
        "speed": {float(t): 4.0 if walk <= t < times[-1] - walk else 1.0 for t in times},
        "hr": {float(t): 150.0 for t in times if t >= _HR_FROM},
    }


def _streams(factory, activity_id: uuid.UUID, start: datetime) -> None:
    recording = _recording()
    stamp = {t: (start + timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%S") for t in recording["lat"]}
    with factory() as db:
        db.add(
            stream_models.ActivityStreams(
                activity_id=activity_id,
                stream_type=stream_constants.STREAM_TYPE_MAP,
                stream_waypoints=[
                    {"time": stamp[t], "lat": recording["lat"][t], "lon": recording["lon"][t]} for t in stamp
                ],
            )
        )
        db.add(
            stream_models.ActivityStreams(
                activity_id=activity_id,
                stream_type=stream_constants.STREAM_TYPE_SPEED,
                stream_waypoints=[{"time": stamp[t], "vel": recording["speed"][t]} for t in stamp],
            )
        )
        db.add(
            stream_models.ActivityStreams(
                activity_id=activity_id,
                stream_type=stream_constants.STREAM_TYPE_HR,
                stream_waypoints=[{"time": stamp[t], "hr": hr} for t, hr in recording["hr"].items()],
            )
        )
        db.commit()


def _analysis(
    factory,
    user_id: uuid.UUID,
    activity_id: uuid.UUID,
    *,
    engine_version: int = analysis.ENGINE_VERSION,
    failed_attempts: int = 0,
    analysed_at: datetime | None = None,
    track_lock_id: uuid.UUID | None = None,
    is_race: bool | None = None,
) -> None:
    with factory() as db:
        db.add(
            ts_models.TrainingStatusActivity(
                activity_id=activity_id,
                user_id=user_id,
                engine_version=engine_version,
                analysed_at=analysed_at or datetime.now(UTC),
                failed_attempts=failed_attempts,
                track_lock_id=track_lock_id,
                is_race=is_race,
                day=date.today(),
                sport="running",
                hr_source="strap",
                minutes=30.0,
                moving_seconds=1800,
                distance=6000.0,
                ascent=0.0,
                hr_score=1.0,
                speed_score=1.0,
                gap_factor=1.0,
            )
        )
        db.commit()


def _rows(factory, user_id: uuid.UUID = _USER) -> dict[uuid.UUID, ts_models.TrainingStatusActivity]:
    with factory() as db:
        rows = db.scalars(
            select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.user_id == user_id)
        ).all()
    return {row.activity_id: row for row in rows}


def _locks(locks: dict[uuid.UUID, uuid.UUID]):
    return patch.object(ts_service.activity_track_integration, "get_lock_ids", lambda user_id, db: dict(locks))


def test_pending_is_every_activity_without_an_up_to_date_analysis_newest_first(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    two_days_ago = datetime.now(UTC) - timedelta(days=2)
    lock_kept, lock_old, lock_new, lock_gone, lock_first = (uuid.uuid4() for _ in range(5))
    # inserted out of order, so that only the sort puts them newest first
    oldest = _activity(pg_factory, _USER, _start(9))
    unanalysed = _activity(pg_factory, _USER, _start(1))
    old_version = _activity(pg_factory, _USER, _start(2))
    failed_before = _activity(pg_factory, _USER, _start(3))
    failed_today = _activity(pg_factory, _USER, _start(4))
    failed_out = _activity(pg_factory, _USER, _start(5))
    done = _activity(pg_factory, _USER, _start(6))
    relocked = _activity(pg_factory, _USER, _start(7))
    unlocked = _activity(pg_factory, _USER, _start(8))
    same_lock = _activity(pg_factory, _USER, _start(10))
    last_try = _activity(pg_factory, _USER, _start(11))
    newly_locked = _activity(pg_factory, _USER, _start(12))
    done_long_ago = _activity(pg_factory, _USER, _start(13))
    _activity(pg_factory, _OTHER, _start(1, hour=11))
    _analysis(pg_factory, _USER, old_version, engine_version=analysis.ENGINE_VERSION - 1)
    _analysis(pg_factory, _USER, failed_before, failed_attempts=1, analysed_at=two_days_ago)
    _analysis(pg_factory, _USER, failed_today, failed_attempts=1)
    _analysis(pg_factory, _USER, failed_out, failed_attempts=ts_service.MAX_ATTEMPTS, analysed_at=two_days_ago)
    _analysis(pg_factory, _USER, done)
    _analysis(pg_factory, _USER, relocked, track_lock_id=lock_old)
    _analysis(pg_factory, _USER, unlocked, track_lock_id=lock_gone)
    _analysis(pg_factory, _USER, same_lock, track_lock_id=lock_kept)
    _analysis(pg_factory, _USER, last_try, failed_attempts=ts_service.MAX_ATTEMPTS - 1, analysed_at=two_days_ago)
    # analysed before it was locked
    _analysis(pg_factory, _USER, newly_locked)
    _analysis(pg_factory, _USER, done_long_ago, analysed_at=two_days_ago)

    with _locks({relocked: lock_new, same_lock: lock_kept, newly_locked: lock_first}), pg_factory() as db:
        pending = ts_service.pending_ids(_USER, db)

    assert pending == [unanalysed, old_version, failed_before, relocked, unlocked, oldest, last_try, newly_locked]


@pytest.fixture
def athlete(pg_factory) -> None:
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).max_heart_rate = _HR_MAX
        db.commit()


def _unreadable(result: analysis.ActivityAnalysis) -> analysis.ActivityAnalysis:
    raise ValueError("unreadable recording")


def _analyse(
    pg_factory,
    locks: dict[uuid.UUID, uuid.UUID],
    files: dict[uuid.UUID, str] | None = None,
    broken: datetime | None = None,
    fault: Callable[[analysis.ActivityAnalysis], analysis.ActivityAnalysis] = _unreadable,
) -> dict[str, list[Any]]:
    """Run the background analysis on the test database; the FIT file and its reading are synthetic.

    The activity started at ``broken`` has its analysis passed through ``fault``, which raises or spoils it.
    """
    seen: dict[str, list[Any]] = {"hr_max": [], "read_fit": [], "results": []}
    analyse = analysis.analyse

    def spy(loaded: track.Track, hr_max: float) -> analysis.ActivityAnalysis:
        seen["hr_max"].append(hr_max)
        if broken is not None and loaded.start.astimezone(UTC) == broken:
            return fault(analyse(loaded, hr_max))
        result = analyse(loaded, hr_max)
        seen["results"].append(result)
        return result

    def read_fit(path: str, start: datetime, end: datetime | None, multi_only: bool = False) -> track.Track | None:
        seen["read_fit"].append((path, start, end, multi_only))
        return track.from_streams(start, "running", "generic", _recording())

    with (
        patch.object(ts_service, "SessionLocal", pg_factory),
        patch.object(ts_service, "fit_index", lambda: dict(files or {})),
        patch.object(ts_service.track, "read_fit", read_fit),
        patch.object(ts_service.analysis, "analyse", spy),
        _locks(locks),
    ):
        ts_service.analyse_pending(_USER)
    return seen


def test_each_pending_activity_is_analysed_and_stored(pg_factory, athlete):
    streamed_start = _start(3)
    streamed = _activity(pg_factory, _USER, streamed_start)
    _streams(pg_factory, streamed, streamed_start)
    # 13:00 UTC is already the next day at UTC+14
    manual_start = _start(5, hour=13)
    manual = _activity(
        pg_factory,
        _USER,
        manual_start,
        activity_type=4,
        seconds=1800.5,
        distance=12345,
        elevation_gain=210,
        timezone="Pacific/Kiritimati",
    )
    stale = _activity(pg_factory, _USER, _start(6))
    _analysis(
        pg_factory,
        _USER,
        stale,
        engine_version=analysis.ENGINE_VERSION - 1,
        failed_attempts=2,
        analysed_at=datetime.now(UTC) - timedelta(days=2),
        is_race=True,
    )
    lock = uuid.uuid4()

    seen = _analyse(pg_factory, {streamed: lock})
    rows = _rows(pg_factory)

    assert set(rows) == {streamed, manual, stale}
    assert seen["hr_max"] == [float(_HR_MAX)]
    for row in rows.values():
        assert row.engine_version == analysis.ENGINE_VERSION
        assert row.failed_attempts == 0
        assert set(row.details) == _DETAIL_KEYS
    assert rows[streamed].day == streamed_start.date()
    assert (rows[streamed].sport, rows[streamed].sub_sport) == ("running", "generic")
    assert rows[streamed].hr_source == "optical"
    (computed,) = seen["results"]
    assert computed.hr_score != computed.speed_score
    stored = rows[streamed]
    for column in ("hr_score", "speed_score", "gap_factor", "minutes", "moving_seconds", "distance", "ascent"):
        assert getattr(stored, column) == getattr(computed, column), column
    assert rows[streamed].track_lock_id == lock
    # no streams of its own, and none of its neighbour's
    assert rows[manual].day == manual_start.date() + timedelta(days=1)
    assert (rows[manual].sport, rows[manual].sub_sport, rows[manual].hr_source) == ("cycling", "road", "none")
    assert rows[manual].minutes == pytest.approx(1800.5 / 60)
    assert rows[manual].moving_seconds == 1800
    assert (rows[manual].distance, rows[manual].ascent) == (12345, 210)
    assert rows[manual].track_lock_id is None
    # the earlier analysis is replaced in place: what the athlete said about the run stays
    assert rows[stale].is_race is True
    assert rows[stale].day == _start(6).date()

    with _locks({streamed: lock}), pg_factory() as db:
        assert ts_service.pending_ids(_USER, db) == []


def _hill_laps(factory, activity_id: uuid.UUID, start: datetime) -> None:
    """A warm-up, eight hill repetitions of 40 s with 40 s of recovery between them, a cool-down."""
    steps = [("warmup", 1500), *[("active" if i % 2 == 0 else "recovery", 40) for i in range(15)], ("cooldown", 600)]
    with factory() as db:
        at = start
        for intensity, seconds in steps:
            db.add(
                lap_models.ActivityLaps(
                    activity_id=activity_id,
                    start_time=at,
                    total_elapsed_time=seconds,
                    total_timer_time=seconds,
                    intensity=intensity,
                )
            )
            at += timedelta(seconds=seconds)
        db.commit()


def test_hill_repetitions_labelled_by_the_watch_reach_the_day_as_a_session(pg_factory, athlete):
    start = _start(2)
    hills = _activity(pg_factory, _USER, start)
    _streams(pg_factory, hills, start)
    _hill_laps(pg_factory, hills, start)
    plain = _activity(pg_factory, _USER, _start(3))

    _analyse(pg_factory, {})
    rows = _rows(pg_factory)
    assert rows[hills].details["repetition_seconds"] == pytest.approx(320.0)
    assert rows[plain].details["repetition_seconds"] == 0.0

    with patch.object(ts_service, "fit_index", dict), pg_factory() as db:
        activities, _, _ = ts_service.load_inputs(_USER, db)
    (read,) = [a for a in activities if a.activity_id == hills]
    parts = {a.activity_id: {"load": 40.0, "high": 32.6, "fast_seconds": 29.0} for a in activities}
    day = suggest.gather([read], parts, start.date() + timedelta(days=1))[start.date()]
    assert day.repetitions == pytest.approx(320.0)
    assert day.hard


def test_an_original_file_is_read_in_place_of_the_streams(pg_factory, athlete):
    start = _start(2)
    activity_id = _activity(pg_factory, _USER, start, activity_type=2, seconds=1500.0)

    seen = _analyse(pg_factory, {}, files={activity_id: _FIT_PATH})
    row = _rows(pg_factory)[activity_id]

    assert seen["read_fit"] == [(_FIT_PATH, start, start + timedelta(seconds=1500.0), True)]
    assert all(stamp.tzinfo is not None and stamp.utcoffset() == timedelta(0) for stamp in seen["read_fit"][0][1:3])
    assert (row.sport, row.sub_sport, row.hr_source) == ("running", "trail", "optical")
    assert row.failed_attempts == 0


def test_a_failed_analysis_counts_an_attempt_and_spares_the_others(pg_factory, athlete):
    broken_start = _start(2)
    broken = _activity(pg_factory, _USER, broken_start)
    _streams(pg_factory, broken, broken_start)
    sound_start = _start(3)
    sound = _activity(pg_factory, _USER, sound_start)
    _streams(pg_factory, sound, sound_start)

    _analyse(pg_factory, {}, broken=broken_start)
    rows = _rows(pg_factory)

    assert rows[broken].failed_attempts == 1
    assert rows[broken].engine_version == analysis.ENGINE_VERSION
    assert rows[broken].hr_source == "none"
    assert set(rows[broken].details) == _DETAIL_KEYS
    assert rows[sound].failed_attempts == 0
    assert rows[sound].hr_source == "optical"

    # tried again on a later day, not twice the same day
    _analyse(pg_factory, {}, broken=broken_start)
    assert _rows(pg_factory)[broken].failed_attempts == 1


def _analysed_yesterday(factory, activity_id: uuid.UUID) -> None:
    with factory() as db:
        row = db.scalars(
            select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.activity_id == activity_id)
        ).one()
        row.analysed_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()


def test_a_failing_activity_is_tried_again_on_later_days_up_to_the_ceiling(pg_factory, athlete):
    start = _start(2)
    retried = _activity(pg_factory, _USER, start)
    _streams(pg_factory, retried, start)
    _analysis(pg_factory, _USER, retried, failed_attempts=1, analysed_at=datetime.now(UTC) - timedelta(days=1))

    _analyse(pg_factory, {}, broken=start)
    assert _rows(pg_factory)[retried].failed_attempts == 2

    _analysed_yesterday(pg_factory, retried)
    _analyse(pg_factory, {}, broken=start)
    assert _rows(pg_factory)[retried].failed_attempts == 3

    _analysed_yesterday(pg_factory, retried)
    with _locks({}), pg_factory() as db:
        assert retried not in ts_service.pending_ids(_USER, db)


def _flag(factory, activity_id: uuid.UUID) -> int:
    """Mark a run as a race kept out of the efforts through the ORM, as the athlete does, and return its version."""
    with factory() as db:
        row = db.scalars(
            select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.activity_id == activity_id)
        ).one()
        row.is_race, row.ignore_effort = True, True
        db.commit()
        return row.version


@pytest.mark.parametrize("failed", [False, True], ids=["analysed", "failed"])
def test_an_analysis_made_again_leaves_the_version_and_what_the_athlete_said(pg_factory, athlete, failed):
    start = _start(2)
    activity_id = _activity(pg_factory, _USER, start)
    _streams(pg_factory, activity_id, start)
    _analysis(pg_factory, _USER, activity_id, engine_version=analysis.ENGINE_VERSION - 1)
    version = _flag(pg_factory, activity_id)
    assert version > 1

    _analyse(pg_factory, {}, broken=start if failed else None)
    row = _rows(pg_factory)[activity_id]

    assert row.engine_version == analysis.ENGINE_VERSION
    assert row.failed_attempts == (1 if failed else 0)
    assert (row.version, row.is_race, row.ignore_effort) == (version, True, True)


def test_saved_lap_speeds_leave_the_version_and_the_other_details(pg_factory, athlete):
    activity_id = _activity(pg_factory, _USER, _start(2))
    _analysis(pg_factory, _USER, activity_id)
    with pg_factory() as db:
        row = db.scalars(
            select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.activity_id == activity_id)
        ).one()
        row.details = {"stopped_share": 0.25, "lap_speeds": {"old": 1.0}}
        db.commit()
        version = row.version
    assert version > 1

    with pg_factory() as db:
        ts_crud.save_lap_speeds(_USER, activity_id, {"lap": 3.5}, db)
        db.commit()
    row = _rows(pg_factory)[activity_id]

    assert row.version == version
    assert row.details == {"stopped_share": 0.25, "lap_speeds": {"lap": 3.5}}


def test_lap_speeds_are_not_saved_on_someone_else_s_analysis(pg_factory, athlete):
    ensure_user(pg_factory, _OTHER)
    activity_id = _activity(pg_factory, _USER, _start(2))
    _analysis(pg_factory, _USER, activity_id)

    with pg_factory() as db:
        with pytest.raises(core_exceptions.NotFoundError, match="Activity analysis not found"):
            ts_crud.save_lap_speeds(_OTHER, activity_id, {"lap": 3.5}, db)
        db.commit()

    assert _rows(pg_factory)[activity_id].details is None


def test_without_a_profile_maximum_the_heart_rate_comes_from_the_age(pg_factory):
    born = date(1990, 6, 15)
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).birthdate = born
        db.commit()
    start = _start(2)
    activity_id = _activity(pg_factory, _USER, start)
    _streams(pg_factory, activity_id, start)

    seen = _analyse(pg_factory, {})

    expected, source = ts_service.hr_max_for(SimpleNamespace(max_heart_rate=None, birthdate=born))
    assert source == "age"
    assert seen["hr_max"] == [expected]


def test_a_second_pass_during_the_search_of_the_first_is_left_out(pg_factory, athlete):
    activity_id = _activity(pg_factory, _USER, _start(1))
    searches: list[uuid.UUID] = []
    stored: list[uuid.UUID] = []
    search = ts_service.pending_ids
    store = ts_service.store_analysis

    def searching(user_id: uuid.UUID, db: Any) -> list[uuid.UUID]:
        searches.append(user_id)
        if len(searches) == 1:
            ts_service.analyse_pending(_USER)
        return search(user_id, db)

    def storing(activity: Any, *args: Any, **kwargs: Any) -> None:
        stored.append(activity.id)
        store(activity, *args, **kwargs)

    with patch.object(ts_service, "pending_ids", searching), patch.object(ts_service, "store_analysis", storing):
        _analyse(pg_factory, {})

    assert searches == [_USER]
    assert stored == [activity_id]


def test_a_pass_leaves_the_next_one_free_to_start(pg_factory, athlete):
    _analyse(pg_factory, {})
    assert _USER not in ts_service._running

    first = _activity(pg_factory, _USER, _start(1))
    _analyse(pg_factory, {})
    assert _USER not in ts_service._running
    assert set(_rows(pg_factory)) == {first}

    second = _activity(pg_factory, _USER, _start(2))
    _analyse(pg_factory, {})
    assert set(_rows(pg_factory)) == {first, second}


def test_an_unknown_user_is_left_alone(pg_factory):
    _analyse(pg_factory, {})
    assert _rows(pg_factory) == {}


def test_every_user_with_an_activity_is_refreshed(pg_factory):
    for user_id in (_USER, _OTHER, _IDLE):
        ensure_user(pg_factory, user_id)
    _activity(pg_factory, _USER, _start(1))
    _activity(pg_factory, _USER, _start(2))
    _activity(pg_factory, _OTHER, _start(1))
    analysed: list[uuid.UUID] = []
    prepared: list[uuid.UUID] = []

    with (
        patch.object(ts_service, "SessionLocal", pg_factory),
        patch.object(ts_service, "analyse_pending", analysed.append),
        patch.object(ts_service, "get_status", lambda user_id, db: prepared.append(user_id)),
    ):
        ts_service.refresh_all()

    assert sorted(analysed) == sorted([_USER, _OTHER])
    assert sorted(prepared) == sorted([_USER, _OTHER])


def _three_recorded(
    pg_factory, *, broken_at: int = 0, broken_timezone: str = "UTC"
) -> tuple[datetime, list[uuid.UUID]]:
    """Three recorded activities, in the order the analysis reads them (newest first), and the start of the broken one.

    Args:
        pg_factory: The test database.
        broken_at: Position of the broken activity in that order.
        broken_timezone: Its time zone name.
    """
    starts = [_start(2), _start(3), _start(4)]
    ids = []
    for position, start in enumerate(starts):
        activity_id = _activity(pg_factory, _USER, start, timezone=broken_timezone if position == broken_at else "UTC")
        _streams(pg_factory, activity_id, start)
        ids.append(activity_id)
    return starts[broken_at], ids


def _raising(error: Exception) -> Callable[[analysis.ActivityAnalysis], analysis.ActivityAnalysis]:
    def fault(result: analysis.ActivityAnalysis) -> analysis.ActivityAnalysis:
        raise error

    return fault


def _service_warnings(caplog) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name.endswith("training_status.service") and record.levelno == logging.WARNING
    ]


# The base class of each family the service treats as a data error, so that narrowing one to a subclass shows.
_DATA_ERRORS = [
    fitdecode.FitError("truncated file"),
    OSError("unreadable file"),
    ValueError("no samples"),
    TypeError("missing channel"),
    ArithmeticError("no moving time"),
    LookupError("lap"),
]


@pytest.mark.parametrize("error", _DATA_ERRORS, ids=lambda error: type(error).__name__)
def test_a_data_error_counts_an_attempt_and_the_call_goes_on(pg_factory, athlete, caplog, error):
    broken_start, (broken, *others) = _three_recorded(pg_factory)

    _analyse(pg_factory, {}, broken=broken_start, fault=_raising(error))
    rows = _rows(pg_factory)

    assert rows[broken].failed_attempts == 1
    assert rows[broken].hr_source == "none"
    for activity_id in others:
        assert rows[activity_id].failed_attempts == 0
        assert rows[activity_id].hr_source == "optical"
    (warning,) = _service_warnings(caplog)
    assert warning.exc_info is not None
    assert warning.exc_info[1] is error


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("engine fault"),
        AttributeError("engine fault"),
        sa_exc.OperationalError("SELECT 1", {}, Exception("server closed the connection")),
    ],
    ids=lambda error: type(error).__name__,
)
def test_an_unforeseen_error_is_counted_then_stops_the_call(pg_factory, athlete, error):
    broken_start, (analysed, broken, later) = _three_recorded(pg_factory, broken_at=1)

    with pytest.raises(type(error)):
        _analyse(pg_factory, {}, broken=broken_start, fault=_raising(error))

    assert _USER not in ts_service._running
    rows = _rows(pg_factory)
    assert set(rows) == {analysed, broken}
    # the activity analysed before it in the same batch is kept
    assert (rows[analysed].failed_attempts, rows[analysed].hr_source) == (0, "optical")
    assert rows[broken].failed_attempts == 1
    assert rows[broken].engine_version == analysis.ENGINE_VERSION

    # counted, so the next call skips it and reaches the one after
    _analyse(pg_factory, {}, broken=broken_start, fault=_raising(error))
    rows = _rows(pg_factory)
    assert rows[broken].failed_attempts == 1
    assert (rows[later].failed_attempts, rows[later].hr_source) == (0, "optical")


@pytest.mark.parametrize(
    "spoiled",
    [{"sport": None}, {"sport": "x" * 51}],
    ids=["not-null-refused", "too-long-refused"],
)
def test_a_row_the_database_refuses_counts_an_attempt_and_the_call_goes_on(pg_factory, athlete, spoiled):
    broken_start, (broken, *others) = _three_recorded(pg_factory)

    _analyse(pg_factory, {}, broken=broken_start, fault=lambda result: dataclasses.replace(result, **spoiled))
    rows = _rows(pg_factory)

    assert rows[broken].failed_attempts == 1
    assert (rows[broken].sport, rows[broken].hr_source) == ("running", "none")
    for activity_id in others:
        assert rows[activity_id].failed_attempts == 0
        assert rows[activity_id].hr_source == "optical"


@pytest.mark.parametrize("timezone", ["America", "../x", "é" * 250])
def test_an_unreadable_time_zone_does_not_keep_a_failure_from_being_counted(pg_factory, athlete, timezone):
    broken_start, (broken, *others) = _three_recorded(pg_factory, broken_timezone=timezone)

    _analyse(pg_factory, {}, broken=broken_start)
    rows = _rows(pg_factory)

    assert rows[broken].failed_attempts == 1
    assert rows[broken].day == broken_start.date()
    for activity_id in others:
        assert rows[activity_id].failed_attempts == 0


def _refresh_two_users(pg_factory, *, analysis_error=None, status_error=None) -> dict[str, list[uuid.UUID]]:
    """Refresh two users with activities, the first one seen raising the errors given."""
    for user_id in (_USER, _OTHER):
        ensure_user(pg_factory, user_id)
        _activity(pg_factory, user_id, _start(1))
    seen: dict[str, list[uuid.UUID]] = {"analysed": [], "prepared": []}

    def analyse(user_id: uuid.UUID) -> None:
        seen["analysed"].append(user_id)
        if analysis_error is not None and len(seen["analysed"]) == 1:
            raise analysis_error

    def status(user_id: uuid.UUID, db) -> None:
        seen["prepared"].append(user_id)
        if status_error is not None and len(seen["prepared"]) == 1:
            raise status_error

    with (
        patch.object(ts_service, "SessionLocal", pg_factory),
        patch.object(ts_service, "analyse_pending", analyse),
        patch.object(ts_service, "get_status", status),
    ):
        ts_service.refresh_all()
    return seen


@pytest.mark.parametrize("error", _DATA_ERRORS, ids=lambda error: type(error).__name__)
def test_a_user_whose_status_fails_on_a_data_error_does_not_stop_the_next(pg_factory, error):
    seen = _refresh_two_users(pg_factory, status_error=error)

    assert sorted(seen["analysed"]) == sorted([_USER, _OTHER])
    assert sorted(seen["prepared"]) == sorted([_USER, _OTHER])


def test_a_user_whose_analysis_fails_on_a_data_error_does_not_stop_the_next(pg_factory):
    seen = _refresh_two_users(pg_factory, analysis_error=PermissionError("FIT folder not readable"))

    first, second = seen["analysed"]
    assert {first, second} == {_USER, _OTHER}
    assert seen["prepared"] == [second]


def test_an_error_outside_the_data_errors_leaves_the_refresh(pg_factory):
    with pytest.raises(sa_exc.IntegrityError):
        _refresh_two_users(pg_factory, status_error=sa_exc.IntegrityError("INSERT", {}, Exception("duplicate key")))


def _pending_statements(pg_factory, user_id: uuid.UUID, count: int) -> int:
    ensure_user(pg_factory, user_id)
    ids = [_activity(pg_factory, user_id, _start(days)) for days in range(count)]
    for activity_id in ids[::2]:
        _analysis(pg_factory, user_id, activity_id)
    with pg_factory() as db, recorded_statements(pg_factory) as statements:
        pending = ts_service.pending_ids(user_id, db)
    assert pending == ids[1::2]
    return len(statements)


def test_the_queries_of_the_pending_list_do_not_grow_with_the_activities(pg_factory):
    few = _pending_statements(pg_factory, _USER, 2)
    many = _pending_statements(pg_factory, _OTHER, 20)

    # the locks, the analysed locks, the owner's activities, the up to date analyses
    assert few == many == 4


def _analysis_statements(pg_factory, count: int) -> int:
    for days in range(count):
        start = _start(days, hour=6)
        _streams(pg_factory, _activity(pg_factory, _USER, start), start)
    with (
        recorded_statements(pg_factory) as statements,
        patch.object(ts_service, "SessionLocal", pg_factory),
        patch.object(ts_service, "fit_index", dict),
    ):
        ts_service.analyse_pending(_USER)
    assert len(_rows(pg_factory)) >= count
    return len(statements)


def test_the_queries_of_the_analysis_per_activity_do_not_grow_with_the_activities(pg_factory, athlete):
    # each call analyses only what the previous ones left, so its cost is its own count of activities
    none = _analysis_statements(pg_factory, 0)
    one = _analysis_statements(pg_factory, 1)
    three = _analysis_statements(pg_factory, 3)

    per_activity = one - none
    assert per_activity == 8
    assert three - none == 3 * per_activity


_FOURTH = uuid.UUID(int=34)


def test_the_refresh_goes_through_every_page_of_users_without_holding_the_page_open(pg_factory):
    for user_id in (_USER, _OTHER, _IDLE, _FOURTH):
        ensure_user(pg_factory, user_id)
    for user_id in (_FOURTH, _USER, _OTHER):
        _activity(pg_factory, user_id, _start(1))
    opened: list[object] = []
    analysed: list[tuple[uuid.UUID, int]] = []
    prepared: list[tuple[uuid.UUID, int]] = []

    @contextlib.contextmanager
    def tracked():
        with pg_factory() as db:
            opened.append(db)
            try:
                yield db
            finally:
                opened.remove(db)

    with (
        patch.object(ts_service, "SessionLocal", tracked),
        patch.object(ts_service, "USER_PAGE", 2),
        patch.object(ts_service, "analyse_pending", lambda user_id: analysed.append((user_id, len(opened)))),
        patch.object(ts_service, "get_status", lambda user_id, db: prepared.append((user_id, len(opened)))),
    ):
        ts_service.refresh_all()

    assert analysed == [(_USER, 0), (_OTHER, 0), (_FOURTH, 0)]
    assert prepared == [(_USER, 1), (_OTHER, 1), (_FOURTH, 1)]
