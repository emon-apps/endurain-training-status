"""A recording locked on a track lane is read on the lane: distance, speed and positions of the part on it."""

import uuid
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from modules.activities.activity_track import contracts, geometry
from modules.training_status import service
from modules.training_status.track import Track
from tests.activities.activity_track.synthetic import STANDARD, session, stopped

START = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)


def recording(laps: float, speed: float, stop: tuple[float, float] | None = None) -> tuple[Track, float]:
    """A watch recording of ``laps`` laps of lane 4, whose distance and speed run 2 % long.

    ``stop`` stops the watch, seconds after the first step on the track and for how long.
    """
    times, fix_lat, fix_lon, on_track = session(STANDARD, lane=4, laps=laps, speed=speed, noise_m=2.0)
    step = np.concatenate([[0.0], np.hypot(np.diff(fix_lat) * 111_195, np.diff(fix_lon) * 73_430)])
    if stop is not None:
        times = stopped(times, on_track + stop[0], stop[1])
    n = int(times[-1]) + 1
    lat, lon = np.full(n, np.nan), np.full(n, np.nan)
    lat[times.astype(int)], lon[times.astype(int)] = fix_lat, fix_lon
    loaded = Track(
        start=START,
        sport="running",
        sub_sport="generic",
        hr_source="strap",
        hr=np.full(n, 150.0),
        speed=np.full(n, speed * 1.02),
        dist=np.interp(np.arange(n), times, np.cumsum(step) * 1.02),
        ele=np.zeros(n),
        cad=np.full(n, 170.0),
        lat=lat,
        lon=lon,
        temp=np.full(n, 15.0),
        recorded=np.ones(n, dtype=bool),
    )
    return loaded, on_track


def lock_of(loaded: Track, pauses: tuple[contracts.TrackPause, ...] = ()) -> contracts.TrackCorrection:
    laid = geometry.lay(np.arange(loaded.n, dtype=float), loaded.lat, loaded.lon, STANDARD, 4)
    assert laid is not None
    return contracts.TrackCorrection(
        lock_id=uuid.uuid4(),
        lat=laid.shape.lat,
        lon=laid.shape.lon,
        heading_deg=laid.shape.heading_deg,
        straight_m=laid.shape.straight_m,
        radius_m=laid.shape.radius_m,
        lane=4,
        started_at=START + timedelta(seconds=laid.start),
        ended_at=START + timedelta(seconds=laid.end),
        pauses=pauses,
    )


def test_the_part_on_the_track_is_measured_on_the_lane():
    loaded, _ = recording(laps=12, speed=4.2)
    correction = lock_of(loaded)
    first = int((correction.started_at - START).total_seconds())
    last = int((correction.ended_at - START).total_seconds())
    watch_after = loaded.dist[-1] - loaded.dist[last]

    service.lay_track_part(loaded, correction)

    assert loaded.dist[last] - loaded.dist[first] == pytest.approx(12 * STANDARD.lap_m(4), rel=0.005)
    # the run after the track keeps the watch's own distance
    assert loaded.dist[-1] - loaded.dist[last] == pytest.approx(watch_after, rel=1e-6)
    assert np.all(np.diff(loaded.dist) >= 0)
    assert np.median(loaded.speed[first : last + 1]) == pytest.approx(4.2, rel=0.02)


def test_the_run_before_the_track_is_left_as_recorded():
    loaded, _ = recording(laps=5, speed=4.0)
    before = loaded.dist.copy()
    correction = lock_of(loaded)
    first = int((correction.started_at - START).total_seconds())

    service.lay_track_part(loaded, correction)

    assert np.array_equal(loaded.dist[:first], before[:first])


def test_a_stop_of_the_watch_on_the_track_adds_no_lap():
    loaded, on_track = recording(laps=12, speed=4.2, stop=(500, 160))
    lap = contracts.TrackPause(
        started_at=START + timedelta(seconds=on_track + 400),
        ended_at=START + timedelta(seconds=on_track + 760),
        seconds=160,
    )
    correction = lock_of(loaded, (lap,))
    first = int((correction.started_at - START).total_seconds())
    last = int((correction.ended_at - START).total_seconds())

    service.lay_track_part(loaded, correction)

    assert loaded.dist[last] - loaded.dist[first] == pytest.approx(12 * STANDARD.lap_m(4), rel=0.005)
