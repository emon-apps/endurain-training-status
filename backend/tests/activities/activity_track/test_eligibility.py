"""Whether a trace can be locked on a track: on a known track, or on a loop the size of one."""

import numpy as np
import pytest

from modules.activities.activity_track import geometry

from .synthetic import STANDARD, intervals, route, session

# Real GPS drifts slowly; white noise of 2 m a second lengthens the guessed lap far beyond what a watch records,
# so the learned loop is tried at a low noise here and on noisy GPS by the real sessions of test_real_tracks.py.
QUIET_M = 0.3


def _unreachable(*_args, **_kwargs):
    raise AssertionError("the known track should have answered")


def _lap_xy(laps: float) -> tuple[np.ndarray, np.ndarray]:
    """Lane 1 of the standard track gone round ``laps`` times, a point every 4 m, in metres from its centre."""
    along = np.arange(0, laps * STANDARD.lap_m(1), 4.0)
    return geometry._point(along, STANDARD.heading_deg, STANDARD.straight_m, STANDARD.radius_m)


def _lap_points(laps: float) -> tuple[np.ndarray, np.ndarray]:
    """The same positions, without noise, in degrees."""
    return geometry._Frame(STANDARD.lat, STANDARD.lon).geographic(*_lap_xy(laps))


def _across(along_m: float, across_m: float) -> tuple[float, float]:
    """A point in metres east and north of the standard track centre, from its axes."""
    along, across = geometry._axes(STANDARD.heading_deg)
    return along_m * along[0] + across_m * across[0], along_m * along[1] + across_m * across[1]


def test_ten_laps_on_an_unknown_track_are_lockable():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=10, noise_m=QUIET_M)
    assert geometry.lockable(times, lat, lon, [])


@pytest.mark.parametrize("lane", [4, 6])
def test_ten_laps_of_an_outer_lane_on_an_unknown_track_are_lockable(lane):
    times, lat, lon, _ = session(STANDARD, lane=lane, laps=10, noise_m=QUIET_M)
    assert geometry.lockable(times, lat, lon, [])


def test_three_laps_on_an_unknown_track_are_lockable():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=3, noise_m=QUIET_M)
    assert geometry.lockable(times, lat, lon, [])


def test_one_lap_on_an_unknown_track_is_not_lockable():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=1, noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [])


def test_one_lap_on_a_known_track_is_lockable():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=1)
    assert geometry.lockable(times, lat, lon, [STANDARD])


def test_a_known_track_answers_without_learning_one(monkeypatch):
    times, lat, lon, _ = session(STANDARD, lane=5, laps=10)
    monkeypatch.setattr(geometry, "lap_guess", _unreachable)
    monkeypatch.setattr(geometry, "learn", _unreachable)
    assert geometry.lockable(times, lat, lon, [STANDARD])


def test_every_lane_of_a_known_track_is_tried(monkeypatch):
    times, lat, lon, _ = session(STANDARD, lane=geometry.LANE_COUNT, laps=10)
    lay = geometry.lay

    def outermost_only(times, lat, lon, shape, lane):
        return lay(times, lat, lon, shape, lane) if lane == geometry.LANE_COUNT else None

    monkeypatch.setattr(geometry, "lay", outermost_only)
    monkeypatch.setattr(geometry, "lap_guess", _unreachable)
    monkeypatch.setattr(geometry, "learn", _unreachable)
    assert geometry.lockable(times, lat, lon, [STANDARD])


def test_a_long_run_with_one_lap_of_a_known_track_is_lockable():
    x, y = _lap_xy(1)
    waypoints = [(float(x[0]) + 4800, float(y[0])), *zip(x.tolist(), y.tolist(), strict=True)]
    waypoints.append((float(x[-1]), float(y[-1]) + 4800))
    times, lat, lon = route(STANDARD, waypoints, [3.5] + [4.0] * (len(x) - 1) + [3.5], noise_m=2.0)
    assert geometry.lockable(times, lat, lon, [STANDARD])


def test_a_straight_line_is_not_lockable():
    times, lat, lon = route(STANDARD, [(-2500.0, 400.0), (2500.0, 400.0)], [3.5], noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [])


def test_an_out_and_back_is_not_lockable():
    times, lat, lon = route(STANDARD, [(0.0, 400.0), (2500.0, 400.0), (0.0, 400.0)], [3.5, 3.5], noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [])


def test_hill_repeats_on_one_stretch_are_not_lockable():
    waypoints = [(0.0, 400.0)] + [(200.0, 400.0), (0.0, 400.0)] * 10
    times, lat, lon = route(STANDARD, waypoints, [3.0, 4.0] * 10, noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [])


def test_laps_of_a_park_loop_longer_than_a_track_are_not_lockable():
    radius = 800 / (2 * np.pi)
    angles = np.radians(np.arange(0, 5 * 360 + 1, 5.0))
    waypoints = list(zip((radius * np.cos(angles)).tolist(), (600 + radius * np.sin(angles)).tolist(), strict=True))
    times, lat, lon = route(STANDARD, waypoints, [3.5] * (len(waypoints) - 1), noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [])


def test_a_run_beside_a_known_track_is_not_lockable():
    away = STANDARD.radius_m + geometry.lane_offset(geometry.LANE_COUNT) + 50
    times, lat, lon = route(STANDARD, [_across(-1000, -away), _across(1000, -away)], [3.5], noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [STANDARD])


def test_fast_and_slow_laps_on_an_unknown_track_are_lockable():
    times, lat, lon, _ = intervals(STANDARD, lane=1, repeats=10, fast_m=200, easy_m=200, noise_m=QUIET_M)
    assert geometry.lockable(times, lat, lon, [])


def test_strides_up_and_down_a_known_straight_are_not_lockable():
    out, back = _across(-50, -STANDARD.radius_m), _across(50, -STANDARD.radius_m)
    times, lat, lon = route(STANDARD, [out] + [back, out] * 10, [4.0, 1.2] * 10, noise_m=QUIET_M)
    assert not geometry.lockable(times, lat, lon, [STANDARD])


def test_two_laps_are_enough_to_guess_the_lap_and_one_is_not():
    assert geometry.lap_guess(*_lap_points(1.5)) is None
    assert geometry.lap_guess(*_lap_points(2.5)) == pytest.approx(STANDARD.lap_m(1), rel=0.02)


@pytest.mark.parametrize(("loop_m", "guessed"), [(130.0, False), (140.0, True), (590.0, True), (610.0, False)])
def test_a_lap_is_guessed_a_little_past_the_lengths_a_track_has(loop_m, guessed):
    angles = np.arange(0, 2.5 * loop_m, 4.0) / loop_m * 2 * np.pi
    radius = loop_m / (2 * np.pi)
    lat, lon = geometry._Frame(STANDARD.lat, STANDARD.lon).geographic(radius * np.cos(angles), radius * np.sin(angles))
    guess = geometry.lap_guess(lat, lon)
    assert (guess == pytest.approx(loop_m, rel=0.02)) if guessed else guess is None
