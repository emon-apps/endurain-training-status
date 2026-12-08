"""Locking an activity on a track lane against real PostgreSQL: one lock per activity, owner only, re-analysed."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

import core.exceptions as core_exceptions
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity_laps.models as laps_models
import modules.activities.activity_streams.models as stream_models
import modules.activities.activity_track.contracts as track_contracts
import modules.activities.activity_track.integration_service as track_integration
import modules.activities.activity_track.schema as track_schema
import modules.activities.activity_track.service as track_service
import modules.training_status.models as ts_models
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user
from tests.activities.activity_track.synthetic import STANDARD, session, stopped

_USER = uuid.UUID(int=21)
_OTHER = uuid.UUID(int=22)
_START = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)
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


def _track_session(factory, stop_s: float = 0.0) -> uuid.UUID:
    """A run of eight laps of lane 3 between a walk in and a walk out, with one lap of the watch for all of it.

    ``stop_s`` stops the watch that long in the middle of the run, standing still, and gives the lap its pause.
    """
    times, lat, lon, start = session(STANDARD, lane=3, laps=8, speed=4.0)
    times = stopped(times, start + 400, stop_s)
    seconds = float(times[-1])
    stamps = [(_START + timedelta(seconds=float(t))).strftime("%Y-%m-%dT%H:%M:%S") for t in times]
    waypoints = [
        {"time": stamp, "lat": float(a), "lon": float(o)} for stamp, a, o in zip(stamps, lat, lon, strict=True)
    ]
    activity_id = _stored_activity(factory, seconds, waypoints)
    with factory() as db:
        db.add(
            laps_models.ActivityLaps(
                activity_id=activity_id,
                start_time=_START,
                total_elapsed_time=seconds,
                total_timer_time=seconds - stop_s if stop_s else None,
                total_distance=4200,
            )
        )
        db.commit()
    return activity_id


def _stored_activity(factory, seconds: float, waypoints: list[dict] | None) -> uuid.UUID:
    """A public run of the user's, with its map stream when ``waypoints`` is given."""
    with factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=_USER,
                name="Track",
                distance=4200,
                activity_type=1,
                start_time=_START.isoformat(),
                end_time=(_START + timedelta(seconds=seconds)).isoformat(),
                timezone="UTC",
                total_elapsed_time=seconds,
                total_timer_time=seconds,
                visibility=0,
                **{flag: False for flag in _PRIVACY_FLAGS},
            ),
            db,
        )
        if waypoints is not None:
            db.add(stream_models.ActivityStreams(activity_id=activity.id, stream_type=7, stream_waypoints=waypoints))
        db.commit()
    return activity.id


def _analysed(factory, activity_id: uuid.UUID, track_lock_id: uuid.UUID | None) -> None:
    with factory() as db:
        db.add(
            ts_models.TrainingStatusActivity(
                activity_id=activity_id,
                user_id=_USER,
                engine_version=ts_service.analysis.ENGINE_VERSION,
                analysed_at=datetime.now(UTC),
                day=_START.date(),
                sport="running",
                hr_source="strap",
                minutes=30.0,
                moving_seconds=1800,
                distance=4200.0,
                ascent=0.0,
                hr_score=1.0,
                speed_score=1.0,
                gap_factor=1.0,
                track_lock_id=track_lock_id,
            )
        )
        db.commit()


@pytest.fixture
def activity_id(pg_factory) -> uuid.UUID:
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    return _track_session(pg_factory)


def test_a_new_track_is_learned_and_the_activity_locked_on_it(pg_factory, activity_id):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        preview = track_service.preview_lock(activity_id, _USER, request, db)
    with pg_factory() as db:
        assert track_service.list_tracks(_USER, None, 1, 25, db).total == 0  # a preview stores nothing
        created = track_service.create_lock(activity_id, _USER, request, db)

    assert created.distance_m == pytest.approx(8 * STANDARD.lap_m(3), rel=0.005)
    assert created.distance_m == pytest.approx(preview.distance_m)
    assert created.total_distance_m == pytest.approx(4200 - created.gps_distance_m + created.distance_m)
    assert len(created.laps) == 1 and created.laps[0].distance_m == pytest.approx(created.total_distance_m)
    assert len(created.lap_seconds) in (7, 8)

    with pg_factory() as db:
        read = track_service.read_lock(activity_id, _USER, db)
        tracks = track_service.list_tracks(_USER, activity_id, 1, 25, db)
    assert read is not None and read.id == created.id
    assert read.distance_m == pytest.approx(created.distance_m, rel=1e-6)
    assert [(t.name, t.last_lane) for t in tracks.items] == [("Stade", 3)]
    assert tracks.items[0].distance_m is not None and tracks.items[0].distance_m < 100


def test_a_lap_run_all_on_the_track_is_the_lane_distance(pg_factory, activity_id):
    # 200 s at 4 m/s inside the track part, which the watch measured 4 % long
    with pg_factory() as db:
        lap = laps_models.ActivityLaps(
            activity_id=activity_id,
            start_time=_START + timedelta(seconds=500),
            total_elapsed_time=200,
            total_timer_time=200,
            total_distance=832,
        )
        db.add(lap)
        db.commit()
        lap_id = lap.id
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        preview = track_service.preview_lock(activity_id, _USER, request, db)
    inside = next(lap for lap in preview.laps if lap.lap_id == lap_id)
    assert inside.distance_m == pytest.approx(800, rel=0.01)


def test_a_stop_of_the_watch_on_the_track_adds_no_lap(pg_factory):
    ensure_user(pg_factory, _USER)
    activity_id = _track_session(pg_factory, stop_s=160)
    times, lat, lon, start = session(STANDARD, lane=3, laps=8, speed=4.0)
    times = stopped(times, start + 400, 160)
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        created = track_service.create_lock(activity_id, _USER, request, db)
    with pg_factory() as db:
        correction = track_integration.get_correction(activity_id, db)

    assert created.distance_m == pytest.approx(8 * STANDARD.lap_m(3), rel=0.005)
    assert correction is not None
    assert correction.pauses == (
        track_contracts.TrackPause(
            started_at=_START, ended_at=_START + timedelta(seconds=float(times[-1])), seconds=160.0
        ),
    )
    first = (correction.started_at - _START).total_seconds()
    last = (correction.ended_at - _START).total_seconds()
    part = (times >= first) & (times <= last)
    laid = track_integration.lay_on_lane(correction, _START, times[part], lat[part], lon[part])
    assert laid.along_m[-1] == pytest.approx(8 * STANDARD.lap_m(3), rel=0.005)


def test_an_activity_is_locked_once(pg_factory, activity_id):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        created = track_service.create_lock(activity_id, _USER, request, db)
    again = track_schema.TrackLockCreate(track_id=created.track.id, lane=3)
    with pg_factory() as db, pytest.raises(core_exceptions.ConflictError):
        track_service.create_lock(activity_id, _USER, again, db)


def test_only_the_owner_sees_or_changes_the_lock(pg_factory, activity_id):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        track_service.create_lock(activity_id, _USER, request, db)
    for call in (
        lambda db: track_service.read_lock(activity_id, _OTHER, db),
        lambda db: track_service.track_lock_eligibility(activity_id, _OTHER, db),
        lambda db: track_service.delete_lock(activity_id, _OTHER, db),
        lambda db: track_service.preview_lock(activity_id, _OTHER, request, db),
    ):
        with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
            call(db)


def test_removing_the_lock_leaves_the_activity_as_recorded(pg_factory, activity_id):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        track_service.create_lock(activity_id, _USER, request, db)
    with pg_factory() as db:
        track_service.delete_lock(activity_id, _USER, db)
    with pg_factory() as db:
        assert track_service.read_lock(activity_id, _USER, db) is None
        assert activity_crud.get_activity_by_id_from_user_id_or_has_visibility(activity_id, _USER, db).distance == 4200
    with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
        track_service.delete_lock(activity_id, _USER, db)


def test_a_track_far_from_the_activity_is_refused(pg_factory, activity_id):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        created = track_service.create_lock(activity_id, _USER, request, db)
    with pg_factory() as db:
        track_service.delete_lock(activity_id, _USER, db)
    with pg_factory() as db:
        row = db.get(track_service.activity_track_crud.activity_track_models.ActivityTrack, created.track.id)
        row.lat += 0.01  # about a kilometre north
        db.commit()
    with pg_factory() as db, pytest.raises(core_exceptions.InvalidInputError):
        track_service.create_lock(
            activity_id, _USER, track_schema.TrackLockCreate(track_id=created.track.id, lane=3), db
        )


def test_locking_or_unlocking_has_the_activity_analysed_again(pg_factory, activity_id):
    _analysed(pg_factory, activity_id, None)
    with pg_factory() as db:
        assert activity_id not in ts_service.pending_ids(_USER, db)

    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        lock = track_service.create_lock(activity_id, _USER, request, db)
    with pg_factory() as db:
        assert activity_id in ts_service.pending_ids(_USER, db)
        row = db.query(ts_models.TrainingStatusActivity).filter_by(activity_id=activity_id).one()
        row.track_lock_id = lock.id
        db.commit()
    with pg_factory() as db:
        assert activity_id not in ts_service.pending_ids(_USER, db)

    with pg_factory() as db:
        track_service.delete_lock(activity_id, _USER, db)
    with pg_factory() as db:
        assert activity_id in ts_service.pending_ids(_USER, db)


def _unread(*_args, **_kwargs):
    raise AssertionError("a locked activity is answered without its trace")


def test_an_activity_on_a_known_track_is_lockable_once_its_lock_is_removed(pg_factory, activity_id, monkeypatch):
    request = track_schema.TrackLockCreate(new_track=track_schema.NewTrack(name="Stade", lap_m=400.0), lane=3)
    with pg_factory() as db:
        track_service.create_lock(activity_id, _USER, request, db)
    with monkeypatch.context() as patched:
        patched.setattr(track_service, "_trace", _unread)
        patched.setattr(track_service.geometry, "lockable", _unread)
        with pg_factory() as db:
            assert not track_service.track_lock_eligibility(activity_id, _USER, db).eligible
    with pg_factory() as db:
        track_service.delete_lock(activity_id, _USER, db)
    with pg_factory() as db:
        assert track_service.track_lock_eligibility(activity_id, _USER, db).eligible


@pytest.mark.parametrize("waypoints", [None, [{"time": "2026-10-09T10:00:00", "lat": 48.7, "lon": 2.2}]])
def test_an_activity_without_a_trace_is_not_lockable(pg_factory, waypoints):
    ensure_user(pg_factory, _USER)
    activity_id = _stored_activity(pg_factory, 600.0, waypoints)
    with pg_factory() as db:
        assert not track_service.track_lock_eligibility(activity_id, _USER, db).eligible
