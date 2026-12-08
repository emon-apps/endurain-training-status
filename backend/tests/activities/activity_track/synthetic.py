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
    run = np.arange(0, laps * shape.lap_m(lane) / speed, 1.0)
    return around(shape, lane, run * speed * (-1 if clockwise else 1), noise_m, seed)


def intervals(
    shape: geometry.Shape,
    lane: int,
    repeats: int,
    fast_m: float,
    easy_m: float,
    noise_m: float,
    seed: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Like ``session``, the laps run as ``repeats`` times ``fast_m`` at 5 m/s then ``easy_m`` at 1.5 m/s."""
    along = [0.0]
    for _ in range(repeats):
        for length, speed in ((fast_m, 5.0), (easy_m, 1.5)):
            end = along[-1] + length
            while along[-1] < end:
                along.append(min(end, along[-1] + speed))
    return around(shape, lane, np.array(along), noise_m, seed)


def around(
    shape: geometry.Shape, lane: int, along_m: np.ndarray, noise_m: float, seed: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """One position a second at each distance of ``along_m`` along ``lane``, between a warm-up and a cool-down."""
    rng = np.random.default_rng(seed)
    frame = geometry._Frame(shape.lat, shape.lon)
    radius = shape.radius_m + geometry.lane_offset(lane)
    x, y = geometry._point(along_m, shape.heading_deg, shape.straight_m, radius)
    # warm-up and cool-down 300 m away, walking in a straight line
    away = np.arange(0, 300, 1.0)
    wx = x[0] + 300 - away
    wy = np.full(len(away), y[0])
    cx = x[-1] - away[::-1] - 1
    cy = np.full(len(away), y[-1]) + 300 - away[::-1]
    x = np.concatenate([wx, x, cx]) + rng.normal(0, noise_m, len(away) * 2 + len(along_m))
    y = np.concatenate([wy, y, cy]) + rng.normal(0, noise_m, len(away) * 2 + len(along_m))
    lat, lon = frame.geographic(x, y)
    times = np.arange(len(lat), dtype=float)
    return times, lat, lon, float(len(away))


def route(
    shape: geometry.Shape, waypoints: list[tuple[float, float]], speeds: list[float], noise_m: float, seed: int = 1
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One position a second along straight legs between waypoints, in metres east and north of the track centre.

    Each leg is run at its own speed, in metres per second.
    """
    rng = np.random.default_rng(seed)
    points = []
    for (x0, y0), (x1, y1), speed in zip(waypoints[:-1], waypoints[1:], speeds, strict=True):
        steps = max(1, int(np.hypot(x1 - x0, y1 - y0) / speed))
        points.extend((x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps) for k in range(steps))
    points.append(waypoints[-1])
    xy = np.array(points) + rng.normal(0, noise_m, (len(points), 2))
    lat, lon = geometry._Frame(shape.lat, shape.lon).geographic(xy[:, 0], xy[:, 1])
    return np.arange(len(lat), dtype=float), lat, lon


def stopped(times: np.ndarray, at: float, seconds: float) -> np.ndarray:
    """The times of a session whose watch was stopped for ``seconds`` at ``at``: nothing is recorded meanwhile."""
    return np.where(times >= at, times + seconds, times)
