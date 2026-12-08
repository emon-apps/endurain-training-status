"""Locking a trace on a lane, on synthetic tracks whose truth is known."""

import math

import numpy as np
import pytest

from modules.activities.activity_track import geometry

from .synthetic import STANDARD, moved, session, stopped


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


def laid_with(times, lat, lon, pauses):
    """Eight laps of lane 1 at 4 m/s, laid with the pauses of the watch."""
    laid = geometry.lay(times, lat, lon, STANDARD, 1)
    assert laid is not None
    part = slice(laid.start, laid.end + 1)
    return geometry.project(times[part], lat[part], lon[part], laid.shape, 1, pauses).along_m[-1]


def test_a_stop_of_the_watch_adds_no_lap():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    times = stopped(times, start + 500, 160)  # standing still, the watch stopped: 161 s without a position
    pauses = [geometry.Pause(start + 400, start + 760, 160)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_a_gap_in_a_lap_without_pause_is_filled_from_the_speed():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    hole = (times > start + 400) & (times < start + 560)  # 160 s without a position, running
    lat[hole], lon[hole] = np.nan, np.nan
    pauses = [geometry.Pause(start + 300, start + 700, 0)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_a_pause_is_taken_out_of_one_gap_only():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    hole = (times > start + 500) & (times < start + 660)  # the GPS lost while running, after the stop
    lat[hole], lon[hole] = np.nan, np.nan
    times = stopped(times, start + 300, 160)
    pauses = [geometry.Pause(start + 200, start + 860, 160)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_two_stops_in_one_lap_share_its_pause():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    times = stopped(times, start + 500, 80)
    times = stopped(times, start + 300, 100)
    pauses = [geometry.Pause(start + 200, start + 880, 180)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_a_gap_longer_than_the_pause_is_filled_for_the_rest():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    hole = (times >= start + 300) & (times < start + 520)  # the GPS still lost when running again
    lat[hole], lon[hole] = np.nan, np.nan
    times = stopped(times, start + 300, 80)
    pauses = [geometry.Pause(start + 200, start + 780, 80)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_a_stop_across_two_laps_takes_the_pause_of_both():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    times = stopped(times, start + 390, 160)  # the lap button pressed while standing still
    pauses = [geometry.Pause(start, start + 470, 80), geometry.Pause(start + 470, start + 960, 80)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


def test_a_gap_takes_no_pause_from_another_lap():
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, noise_m=1.0)
    hole = (times > start + 100) & (times < start + 260)  # the GPS lost while running in the first lap
    lat[hole], lon[hole] = np.nan, np.nan
    for at in reversed(range(450, 690, 30)):  # the next lap waits at eight lights, too short to leave a gap
        times = stopped(times, start + at, 15)
    pauses = [geometry.Pause(start, start + 400, 0), geometry.Pause(start + 400, start + 920, 120)]
    assert laid_with(times, lat, lon, pauses) == pytest.approx(8 * STANDARD.lap_m(1), rel=0.005)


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


def run_on_lane(stop_s: float | None, every: int = 1, form: str = "page"):
    """The track part of eight laps of lane 1 at 4 m/s, a position every ``every`` seconds.

    ``stop_s`` stops the watch that long, 500 s after the first step on the track. The page form keeps the times
    of the positions; the grid form puts them on whole seconds, NaN where there is none, as the engine does.
    """
    times, lat, lon, start = session(STANDARD, lane=1, laps=8, speed=4.0, noise_m=0.05)
    times, lat, lon = times[::every], lat[::every], lon[::every]
    pauses = []
    if stop_s is not None:
        times = stopped(times, start + 500, stop_s)
        pauses = [geometry.Pause(start + 400, start + 600 + stop_s, stop_s)]
    laid = geometry.lay(times, lat, lon, STANDARD, 1)
    assert laid is not None
    part = slice(laid.start, laid.end + 1)
    times, lat, lon = times[part], lat[part], lon[part]
    if form == "grid":
        grid = np.arange(times[0], times[-1] + 1)
        on = np.searchsorted(grid, times)
        grid_lat, grid_lon = np.full(len(grid), np.nan), np.full(len(grid), np.nan)
        grid_lat[on], grid_lon[on] = lat, lon
        times, lat, lon = grid, grid_lat, grid_lon
    return times, lat, lon, laid.shape, pauses, start


@pytest.mark.parametrize("form", ["page", "grid"])
def test_the_speed_beside_a_stop_of_the_watch_is_the_speed_run(form):
    times, lat, lon, shape, pauses, start = run_on_lane(stop_s=90, form=form)
    projection = geometry.project(times, lat, lon, shape, 1, pauses)
    speed = geometry.speeds(times, projection.along_m, projection.gaps)
    # the last position before the stop is at start + 499, the first after it at start + 590
    before = (times >= start + 496) & (times <= start + 499)
    after = (times >= start + 590) & (times <= start + 593)
    assert before.sum() == after.sum() == 4
    assert speed[before] == pytest.approx(np.full(4, 4.0), rel=0.05)
    assert speed[after] == pytest.approx(np.full(4, 4.0), rel=0.05)


@pytest.mark.parametrize("every", [1, 4])
@pytest.mark.parametrize("form", ["page", "grid"])
def test_a_run_without_a_stop_keeps_its_speeds(form, every):
    times, lat, lon, shape, pauses, _ = run_on_lane(stop_s=None, every=every, form=form)
    projection = geometry.project(times, lat, lon, shape, 1, pauses)
    assert projection.gaps == ()
    assert np.array_equal(
        geometry.speeds(times, projection.along_m, projection.gaps), geometry.speeds(times, projection.along_m)
    )


@pytest.mark.parametrize("stop_s", [None, 90])
def test_the_distance_laid_beside_a_stop_is_left_as_it_was(stop_s):
    times, lat, lon, shape, pauses, _ = run_on_lane(stop_s=stop_s)
    along = geometry.project(times, lat, lon, shape, 1, pauses).along_m
    # read before the speed was cut at the gaps; the stop adds no distance
    assert (float(along[-1]), float(along.sum())) == pytest.approx((3194.5350370538636, 1277222.5672085895), abs=1e-6)


def test_the_speed_between_two_close_gaps_is_measured_between_them():
    # 4 m/s, with two gaps of positions six seconds apart that cover one second of running each
    times = np.concatenate([np.arange(0.0, 11), np.arange(40.0, 46), np.arange(80.0, 91)])
    along = 4.0 * np.arange(len(times))
    assert geometry.speeds(times, along, ((10.0, 40.0), (45.0, 80.0))) == pytest.approx(np.full(len(times), 4.0))


def test_a_point_alone_beside_a_gap_keeps_the_uncut_window():
    # a single position at each end of the part, each on its own side of a gap
    times = np.concatenate([[0.0], np.arange(30.0, 41), [70.0]])
    along = 4.0 * np.arange(len(times))
    cut = geometry.speeds(times, along, ((0.0, 30.0), (40.0, 70.0)))
    assert np.isfinite(cut).all()
    assert cut[[0, -1]] == pytest.approx(geometry.speeds(times, along)[[0, -1]])
    assert cut[1:-1] == pytest.approx(np.full(len(times) - 2, 4.0))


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
