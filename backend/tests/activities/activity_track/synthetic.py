"""Synthetic sessions on a track whose shape is known."""

import numpy as np

from modules.activities.activity_track import geometry

# a 400 m track: kerb radius 36.50 m, lane 1 measured 0.30 m outside it
STANDARD = geometry.Shape(lat=48.70, lon=2.20, heading_deg=30.0, straight_m=84.39, radius_m=36.80)


def moved(shape: geometry.Shape, east_m: float, north_m: float, turn_deg: float) -> geometry.Shape:
    frame = geometry._Frame(shape.lat, shape.lon)
    lat, lon = frame.geographic(np.array(east_m), np.array(north_m))
    return geometry.Shape(float(lat), float(lon), shape.heading_deg + turn_deg, shape.straight_m, shape.radius_m)


def session(
    shape: geometry.Shape,
    lane: int,
    laps: float,
    speed: float = 4.0,
    noise_m: float = 2.0,
    clockwise: bool = False,
    seed: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """A warm-up away from the track, ``laps`` laps in ``lane`` at ``speed``, then a cool-down away from it.

    Returns the times, positions and the time spent on the track before the first track point.
    """
    rng = np.random.default_rng(seed)
    frame = geometry._Frame(shape.lat, shape.lon)
    radius = shape.radius_m + geometry.lane_offset(lane)
    lap = shape.lap_m(lane)
    run = np.arange(0, laps * lap / speed, 1.0)
    s = run * speed * (-1 if clockwise else 1)
    x, y = geometry._point(s, shape.heading_deg, shape.straight_m, radius)
    # warm-up and cool-down 300 m away, walking in a straight line
    away = np.arange(0, 300, 1.0)
    wx = x[0] + 300 - away
    wy = np.full(len(away), y[0])
    cx = x[-1] - away[::-1] - 1
    cy = np.full(len(away), y[-1]) + 300 - away[::-1]
    x = np.concatenate([wx, x, cx]) + rng.normal(0, noise_m, len(away) * 2 + len(run))
    y = np.concatenate([wy, y, cy]) + rng.normal(0, noise_m, len(away) * 2 + len(run))
    lat, lon = frame.geographic(x, y)
    times = np.arange(len(lat), dtype=float)
    return times, lat, lon, float(len(away))


def stopped(times: np.ndarray, at: float, seconds: float) -> np.ndarray:
    """The times of a session whose watch was stopped for ``seconds`` at ``at``: nothing is recorded meanwhile."""
    return np.where(times >= at, times + seconds, times)
