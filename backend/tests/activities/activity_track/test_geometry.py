"""Locking a trace on a lane, on synthetic tracks whose truth is known."""

import math

import numpy as np
import pytest

from modules.activities.activity_track import geometry

from .synthetic import STANDARD, moved, session


def test_lap_length_matches_the_standard_track():
    assert STANDARD.lap_m(1) == pytest.approx(400.0, abs=0.05)
    assert STANDARD.lap_m(4) == pytest.approx(400.0 + 2 * math.pi * 3.56, abs=0.05)


def test_a_point_laid_on_the_line_is_found_back_where_it_was():
    s = np.linspace(0, STANDARD.lap_m(1), 50, endpoint=False)
    x, y = geometry._point(s, STANDARD.heading_deg, STANDARD.straight_m, STANDARD.radius_m)
    back, off = geometry._locate(x, y, STANDARD.heading_deg, STANDARD.straight_m, STANDARD.radius_m)
    assert np.allclose(back, s, atol=1e-6)
    assert np.allclose(off, 0, atol=1e-6)


@pytest.mark.parametrize("clockwise", [False, True])
def test_the_distance_run_on_the_lane_is_whole_laps(clockwise):
    day = moved(STANDARD, 6.0, -4.0, 1.0)  # the GPS frame of the day is off by a few metres
    times, lat, lon, start = session(day, lane=4, laps=10, clockwise=clockwise)
    laid = geometry.lay(times, lat, lon, STANDARD, 4)
    assert laid is not None
    assert laid.projection.along_m[-1] == pytest.approx(10 * STANDARD.lap_m(4), rel=0.005)
    # the last steps of the walk in are already beside the lane
    assert abs(times[laid.start] - start) <= 15
    assert abs(times[laid.end] - (start + 10 * STANDARD.lap_m(4) / 4.0)) <= 15
    shift = geometry._Frame(STANDARD.lat, STANDARD.lon).local(np.array(laid.shape.lat), np.array(laid.shape.lon))
    assert math.hypot(shift[0] - 6.0, shift[1] + 4.0) < 1.0


def test_the_gps_distance_is_longer_than_the_lane_when_the_trace_zigzags():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=5, noise_m=2.5)
    laid = geometry.lay(times, lat, lon, STANDARD, 1)
    part = slice(laid.start, laid.end + 1)
    assert geometry.gps_length(lat[part], lon[part]) > laid.projection.along_m[-1] * 1.01


def test_laps_lost_in_a_gps_gap_are_counted_from_the_speed():
    times, lat, lon, start = session(STANDARD, lane=2, laps=8, noise_m=1.0)
    hole = (times > start + 200) & (times < start + 420)  # 220 s without a position, over two laps
    lat[hole], lon[hole] = np.nan, np.nan
    laid = geometry.lay(times, lat, lon, STANDARD, 2)
    assert laid.projection.along_m[-1] == pytest.approx(8 * STANDARD.lap_m(2), rel=0.005)


def test_each_lap_time_is_the_time_of_one_lap_of_the_lane():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=4, speed=5.0, noise_m=1.0)
    laid = geometry.lay(times, lat, lon, STANDARD, 1)
    laps = geometry.lap_times(times[laid.start : laid.end + 1], laid.projection.along_m, STANDARD.lap_m(1))
    assert len(laps) == 4 or (len(laps) == 3 and laid.projection.along_m[-1] < 4 * STANDARD.lap_m(1))
    assert np.allclose(laps[1:3], 80.0, atol=1.5)


def test_speed_follows_the_distance_run_along_the_lane():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=3, speed=4.5, noise_m=1.0)
    laid = geometry.lay(times, lat, lon, STANDARD, 1)
    speed = geometry.speeds(times[laid.start : laid.end + 1], laid.projection.along_m)
    assert np.median(speed) == pytest.approx(4.5, rel=0.03)


def test_points_laid_on_the_lane_sit_on_it():
    times, lat, lon, _ = session(STANDARD, lane=3, laps=2)
    laid = geometry.lay(times, lat, lon, STANDARD, 3)
    frame = geometry._Frame(laid.shape.lat, laid.shape.lon)
    x, y = frame.local(laid.projection.lat, laid.projection.lon)
    radius = laid.shape.radius_m + geometry.lane_offset(3)
    _, off = geometry._locate(x, y, laid.shape.heading_deg, laid.shape.straight_m, radius)
    assert np.abs(off).max() < 0.01


def test_a_trace_that_never_runs_a_lap_on_the_track_is_not_laid():
    times, lat, lon, _ = session(STANDARD, lane=1, laps=0.5)
    assert geometry.lay(times, lat, lon, STANDARD, 1) is None


def test_a_track_far_from_the_trace_is_refused():
    times, lat, lon, _ = session(moved(STANDARD, 500.0, 0.0, 0.0), lane=1, laps=5)
    assert geometry.lay(times, lat, lon, STANDARD, 1) is None


@pytest.mark.parametrize(("lane", "seed"), [(1, 1), (4, 2), (6, 3)])
def test_an_unknown_track_is_learned_from_its_lap_length(lane, seed):
    _, lat, lon, _ = session(STANDARD, lane=lane, laps=6, noise_m=2.0, seed=seed)
    learned = geometry.learn(lat, lon, 400.0, lane)
    assert learned is not None
    frame = geometry._Frame(STANDARD.lat, STANDARD.lon)
    east, north = frame.local(np.array(learned.lat), np.array(learned.lon))
    assert math.hypot(east, north) < 1.5
    assert learned.radius_m == pytest.approx(STANDARD.radius_m, abs=1.0)
    assert learned.lap_m(1) == pytest.approx(400.0, abs=0.01)
    assert (learned.heading_deg - STANDARD.heading_deg) % 180 == pytest.approx(0, abs=1.5) or (
        learned.heading_deg - STANDARD.heading_deg
    ) % 180 == pytest.approx(180, abs=1.5)


def test_no_track_is_learned_from_a_run_that_never_loops():
    frame = geometry._Frame(48.7, 2.2)
    x = np.arange(0, 3000, 3.0)
    lat, lon = frame.geographic(x, np.sin(x / 200) * 50)
    assert geometry.learn(lat, lon, 400.0, 1) is None
