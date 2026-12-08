"""A recording locked on a track lane is read on the lane: distance, speed and positions of the part on it."""

import uuid
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from modules.activities.activity_track import contracts, geometry
from modules.training_status import hrspeed, service, track
from modules.training_status.track import Track
from tests.activities.activity_track.synthetic import STANDARD, session, stopped

START = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)


def recording(
    laps: float, speed: float, stop: tuple[float, float] | None = None, noise_m: float = 2.0
) -> tuple[Track, float]:
    """A watch recording of ``laps`` laps of lane 4, whose distance and speed run 2 % long.

    ``stop`` stops the watch, seconds after the first step on the track and for how long: the seconds it was stopped
    are not recorded and hold nothing, as a file read from the watch.
    """
    times, fix_lat, fix_lon, on_track = session(STANDARD, lane=4, laps=laps, speed=speed, noise_m=noise_m)
    step = np.concatenate([[0.0], np.hypot(np.diff(fix_lat) * 111_195, np.diff(fix_lon) * 73_430)])
    if stop is not None:
        times = stopped(times, on_track + stop[0], stop[1])
    n = int(times[-1]) + 1

    def watch(values: np.ndarray) -> np.ndarray:
        return track.resample(times, values, n)

    def steady(value: float) -> np.ndarray:
        return watch(np.full(len(times), value))

    loaded = Track(
        start=START,
        sport="running",
        sub_sport="generic",
        hr_source="strap",
        hr=steady(150.0),
        speed=steady(speed * 1.02),
        dist=watch(np.cumsum(step) * 1.02),
        ele=steady(0.0),
        cad=steady(170.0),
        lat=watch(fix_lat),
        lon=watch(fix_lon),
        temp=steady(15.0),
        recorded=~np.isnan(watch(times)),
    )
    return loaded, on_track


def streamed(loaded: Track) -> Track:
    """The same recording rebuilt from its stored streams, as when the original file is gone."""
    kept = np.flatnonzero(loaded.recorded)
    channels = {"hr": loaded.hr, "speed": loaded.speed, "lat": loaded.lat, "lon": loaded.lon}
    streams = {
        name: {float(t): float(values[t]) for t in kept if not np.isnan(values[t])} for name, values in channels.items()
    }
    rebuilt = track.from_streams(START, "running", "generic", streams)
    assert rebuilt is not None
    return rebuilt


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


@pytest.mark.parametrize("source", ["file", "streams"])
def test_a_stop_of_the_watch_on_the_track_keeps_the_speed_around_it(source):
    loaded, on_track = recording(laps=12, speed=4.2, stop=(500, 90), noise_m=0.05)
    if source == "streams":
        loaded = streamed(loaded)
    lap = contracts.TrackPause(
        started_at=START + timedelta(seconds=on_track + 400),
        ended_at=START + timedelta(seconds=on_track + 690),
        seconds=90,
    )
    correction = lock_of(loaded, (lap,))
    first = int((correction.started_at - START).total_seconds())
    last = int((correction.ended_at - START).total_seconds())
    stop = np.flatnonzero(~loaded.recorded[first : last + 1]) + first
    assert len(stop) == 90

    service.lay_track_part(loaded, correction)

    smoothed = hrspeed.gap_speed(loaded)
    around = np.concatenate([np.arange(stop[0] - 5, stop[0]), np.arange(stop[-1] + 1, stop[-1] + 6)])
    assert smoothed[around] == pytest.approx(np.full(10, 4.2), rel=0.05)
    assert np.isnan(loaded.speed[stop]).all()
    assert np.isnan(loaded.lat[stop]).all()
    assert np.isnan(loaded.lon[stop]).all()
    assert np.isfinite(loaded.dist[first : last + 1]).all()
    assert np.all(np.diff(loaded.dist[first : last + 1]) >= 0)


def test_a_second_recorded_without_a_position_gets_the_speed_on_the_lane():
    loaded, on_track = recording(laps=12, speed=4.2, noise_m=0.05)
    lost = slice(int(on_track) + 300, int(on_track) + 360)  # the GPS lost while running, the watch still recording
    loaded.lat[lost], loaded.lon[lost], loaded.speed[lost] = np.nan, np.nan, np.nan
    correction = lock_of(loaded)

    service.lay_track_part(loaded, correction)

    assert loaded.speed[lost] == pytest.approx(np.full(60, 4.2), rel=0.05)
    assert np.isfinite(loaded.lat[lost]).all()
    assert np.isfinite(loaded.lon[lost]).all()
