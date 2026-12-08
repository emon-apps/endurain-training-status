"""Shape of a running track and the projection of a GPS trace onto one of its lanes.

A track is two straights joined by two half circles. Its shape is that of the lane 1 measuring line: centre,
heading of the straights, length of one straight and radius of the bends. Pure computation: no database, no
network.
"""

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

EARTH_RADIUS_M = 6371008.8
LANE_COUNT = 8
LANE_WIDTH_M = 1.22
# Lane 1 is measured 0.30 m from the kerb, the other lanes 0.20 m from their inner line (World Athletics).
OUTER_LANE_SHIFT_M = 0.10

# A point belongs to the track when it is this close to the chosen lane, across all eight lanes and GPS error.
NEAR_M = 10.0
# Farther than this inside the track part, a point is a step off the track and is ignored.
OFF_TRACK_M = 25.0
# A stretch on the track counts once it covers this share of a lap without a break longer than MAX_BREAK_S.
MIN_LAPS = 0.9
MAX_BREAK_S = 30.0
# Above this gap between two positions, the laps run in between are counted from the speed around it.
GAP_S = 20.0
DEFAULT_SPEED_MS = 3.0
# How far the day's GPS may move the track before the fit is refused.
MAX_SHIFT_M = 15.0
MAX_TURN_DEG = 3.0
# Half width of the window the speed is measured on.
SPEED_HALF_WINDOW_S = 4.0
# A learned shape must stay inside these bounds to be kept.
MIN_RADIUS_M = 15.0
MAX_RADIUS_M = 60.0
MAX_LEARN_RMS_M = 4.0
LEARN_CELL_M = 20.0
# Lap lengths a lane 1 can have: from a small indoor oval to the 400 m standard and a little beyond.
MIN_LAP_M = 150.0
MAX_LAP_M = 500.0
# A loop measured by GPS is longer than its lane, and an outer lane longer than lane 1: the guess looks a little
# past the lengths a lane 1 can have.
LAP_GUESS_SHORT = 0.9
LAP_GUESS_LONG = 1.2
# Two laps are three passes at the same place: a single lap on a track never locked is not recognised.
LAP_GUESS_MIN_LAPS = 2


def lane_offset(lane: int) -> float:
    """Distance from the lane 1 measuring line to the measuring line of ``lane``, in metres."""
    return 0.0 if lane == 1 else (lane - 1) * LANE_WIDTH_M - OUTER_LANE_SHIFT_M


@dataclass(frozen=True)
class Shape:
    """A track, by its lane 1 measuring line.

    Attributes:
        lat: Latitude of the centre, in degrees.
        lon: Longitude of the centre, in degrees.
        heading_deg: Direction of the straights, in degrees clockwise from north.
        straight_m: Length of one straight, in metres.
        radius_m: Radius of the bends, in metres.
    """

    lat: float
    lon: float
    heading_deg: float
    straight_m: float
    radius_m: float

    def lap_m(self, lane: int = 1) -> float:
        """Length of one lap in ``lane``, in metres."""
        return 2 * self.straight_m + 2 * math.pi * (self.radius_m + lane_offset(lane))


@dataclass(frozen=True)
class Projection:
    """A stretch of trace laid on one lane.

    Attributes:
        along_m: Distance run along the lane since the first point, in metres, never decreasing.
        lat: Latitude of each point once laid on the lane.
        lon: Longitude of each point once laid on the lane.
        gaps: Start and end time of each gap in the positions longer than GAP_S, in seconds.
    """

    along_m: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    gaps: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class Pause:
    """Time a watch lap was stopped, somewhere inside it.

    Attributes:
        start: Start of the lap, in seconds on the clock of the times laid.
        end: End of the lap, on the same clock.
        seconds: Time the watch was stopped during the lap.
    """

    start: float
    end: float
    seconds: float


@dataclass(frozen=True)
class Laid:
    """A trace locked on a lane: the track as it sits in that day's GPS, and the stretch run on it.

    Attributes:
        shape: The track moved onto the day's trace.
        start: Index of the first point on the track.
        end: Index of the last point on the track.
        projection: The points from ``start`` to ``end`` laid on the lane as if no lap had a pause, so a stop
            reads as laps run.
    """

    shape: Shape
    start: int
    end: int
    projection: Projection


class _Frame:
    """Metres east and north of the track centre."""

    def __init__(self, lat: float, lon: float) -> None:
        self.lat, self.lon = lat, lon
        self.ky = EARTH_RADIUS_M * math.pi / 180
        self.kx = math.cos(math.radians(lat)) * self.ky

    def local(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (lon - self.lon) * self.kx, (lat - self.lat) * self.ky

    def geographic(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self.lat + y / self.ky, self.lon + x / self.kx


def _axes(heading_deg: float) -> tuple[tuple[float, float], tuple[float, float]]:
    h = math.radians(heading_deg)
    along = (math.sin(h), math.cos(h))
    across = (-math.cos(h), math.sin(h))
    return along, across


def _locate(
    x: np.ndarray, y: np.ndarray, heading_deg: float, straight: float, radius: float
) -> tuple[np.ndarray, np.ndarray]:
    """Position along the line (counter-clockwise from the start of a straight) and signed distance to it.

    The distance is positive outside the line.
    """
    e, n = _axes(heading_deg)
    u = x * e[0] + y * e[1]
    v = x * n[0] + y * n[1]
    half = straight / 2
    lap = 2 * straight + 2 * math.pi * radius
    on_straight = np.abs(u) <= half
    bend_u = u - np.where(u > 0, half, -half)
    rho = np.hypot(bend_u, v)
    angle = np.arctan2(v, bend_u)
    s = np.where(
        on_straight,
        np.where(v < 0, u + half, straight + math.pi * radius + (half - u)),
        np.where(
            u > 0,
            straight + radius * (angle + math.pi / 2),
            2 * straight + math.pi * radius + radius * (np.mod(angle, 2 * math.pi) - math.pi / 2),
        ),
    )
    off = np.where(on_straight, np.abs(v) - radius, rho - radius)
    return np.mod(s, lap), off


def _point(s: np.ndarray, heading_deg: float, straight: float, radius: float) -> tuple[np.ndarray, np.ndarray]:
    """Inverse of ``_locate`` on the line itself."""
    e, n = _axes(heading_deg)
    half = straight / 2
    first_bend = straight + math.pi * radius
    second_straight = 2 * straight + math.pi * radius
    s = np.mod(s, 2 * straight + 2 * math.pi * radius)
    a1 = (s - straight) / radius - math.pi / 2
    a2 = (s - second_straight) / radius + math.pi / 2
    u = np.select(
        [s < straight, s < first_bend, s < second_straight],
        [s - half, half + radius * np.cos(a1), half - (s - first_bend)],
        -half + radius * np.cos(a2),
    )
    v = np.select(
        [s < straight, s < first_bend, s < second_straight],
        [np.full_like(s, -radius), radius * np.sin(a1), np.full_like(s, radius)],
        radius * np.sin(a2),
    )
    return u * e[0] + v * n[0], u * e[1] + v * n[1]


def _wrap(ds: np.ndarray, lap: float) -> np.ndarray:
    return np.mod(ds + lap / 2, lap) - lap / 2


def _gauss_newton(
    residual: Callable[[np.ndarray], np.ndarray], q: np.ndarray, scale: float, iterations: int
) -> np.ndarray:
    """Robust least squares: points far from the line weigh less, so a path beside the track does not pull it."""
    q = q.astype(float)
    for _ in range(iterations):
        r = residual(q)
        w = 1 / np.maximum(1, np.abs(r) / scale)
        jacobian = np.empty((len(r), len(q)))
        for i in range(len(q)):
            dq = np.zeros(len(q))
            dq[i] = 1e-4
            jacobian[:, i] = (residual(q + dq) - r) / 1e-4
        step = np.linalg.lstsq(jacobian * w[:, None], -r * w, rcond=None)[0]
        q += step
        if np.abs(step).max() < 1e-5:
            break
    return q


def _valid(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    return np.isfinite(lat) & np.isfinite(lon)


def align(lat: np.ndarray, lon: np.ndarray, shape: Shape, lane: int) -> Shape | None:
    """The track moved onto the day's trace.

    The GPS frame drifts from one day to the next by a few metres, so the centre and the heading are fitted on
    the points run near the lane; the size stays as it is.

    Returns:
        The moved shape, or ``None`` when too few points run near the lane or the fit moves it too far.
    """
    frame = _Frame(shape.lat, shape.lon)
    ok = _valid(lat, lon)
    x, y = frame.local(lat[ok], lon[ok])
    radius = shape.radius_m + lane_offset(lane)
    _, off = _locate(x, y, shape.heading_deg, shape.straight_m, radius)
    near = np.abs(off) < NEAR_M + MAX_SHIFT_M
    if near.sum() < 30:
        return None
    x, y = x[near], y[near]

    def residual(q: np.ndarray) -> np.ndarray:
        return _locate(x - q[0], y - q[1], shape.heading_deg + q[2], shape.straight_m, radius)[1]

    q = _gauss_newton(residual, np.zeros(3), 1.5, 30)
    inliers = np.abs(residual(q)) < NEAR_M
    if inliers.sum() < 30:
        return None
    x, y = x[inliers], y[inliers]
    q = _gauss_newton(residual, q, 1.5, 30)
    if math.hypot(q[0], q[1]) > MAX_SHIFT_M or abs(q[2]) > MAX_TURN_DEG:
        return None
    lat0, lon0 = frame.geographic(np.array(q[0]), np.array(q[1]))
    return replace(shape, lat=float(lat0), lon=float(lon0), heading_deg=shape.heading_deg + float(q[2]))


def _stretches(times: np.ndarray, s: np.ndarray, near: np.ndarray, lap: float) -> list[tuple[int, int]]:
    """Runs of points near the lane covering at least MIN_LAPS of a lap each, as (first, last) indices."""
    found: list[tuple[int, int]] = []
    idx = np.flatnonzero(near)
    if len(idx) == 0:
        return found
    breaks = np.flatnonzero(np.diff(times[idx]) > MAX_BREAK_S)
    for chunk in np.split(idx, breaks + 1):
        if len(chunk) > 1 and abs(_wrap(np.diff(s[chunk]), lap).sum()) >= MIN_LAPS * lap:
            found.append((int(chunk[0]), int(chunk[-1])))
    return found


def project(
    times: np.ndarray, lat: np.ndarray, lon: np.ndarray, shape: Shape, lane: int, pauses: Sequence[Pause]
) -> Projection:
    """Lay every point on the lane and measure the distance run along it.

    Points without a position or off the track are placed by time between their neighbours. A gap in the
    positions longer than GAP_S is filled with the number of laps the speed around it makes most likely, over
    the part of the gap the watch was running: a stopped watch records no position either, so the pause of the
    laps the gap falls in is taken out of it first, and each second of pause is taken once.
    """
    frame = _Frame(shape.lat, shape.lon)
    radius = shape.radius_m + lane_offset(lane)
    lap = shape.lap_m(lane)
    ok = _valid(lat, lon)
    s = np.full(len(times), np.nan)
    off = np.full(len(times), np.nan)
    x, y = frame.local(lat[ok], lon[ok])
    s[ok], off[ok] = _locate(x, y, shape.heading_deg, shape.straight_m, radius)
    good = np.flatnonzero(ok & (np.abs(np.nan_to_num(off, nan=np.inf)) < OFF_TRACK_M))
    along = np.zeros(len(times))
    if len(good) < 2:
        return Projection(along_m=along, lat=lat.copy(), lon=lon.copy())
    step = _wrap(np.diff(s[good]), lap)
    direction = 1.0 if step.sum() >= 0 else -1.0
    step *= direction
    t_good = times[good]
    gaps = np.diff(t_good)
    left = [pause.seconds for pause in pauses]
    holes = np.flatnonzero(gaps > GAP_S)
    for k in holes:
        stopped = 0.0
        for i, pause in enumerate(pauses):
            if pause.start < t_good[k + 1] and pause.end > t_good[k]:
                taken = min(left[i], gaps[k] - stopped)
                left[i] -= taken
                stopped += taken
        recent = np.flatnonzero((t_good[:-1] >= t_good[k] - 60) & (np.arange(len(step)) < k))
        run = step[recent].sum()
        span = t_good[k] - t_good[recent[0]] if len(recent) else 0.0
        speed = run / span if span > 10 and run > 0 else DEFAULT_SPEED_MS
        step[k] += max(0, round((speed * (gaps[k] - stopped) - step[k]) / lap)) * lap
    cumulative = np.maximum.accumulate(np.concatenate([[0.0], np.cumsum(step)]))
    along = np.interp(times, t_good, cumulative)
    # positions follow the laid distance, so a point off the track lands where the runner was on it
    laid_s = s[good][0] + direction * along
    px, py = _point(laid_s, shape.heading_deg, shape.straight_m, radius)
    plat, plon = frame.geographic(px, py)
    return Projection(
        along_m=along, lat=plat, lon=plon, gaps=tuple((float(t_good[k]), float(t_good[k + 1])) for k in holes)
    )


def lay(times: np.ndarray, lat: np.ndarray, lon: np.ndarray, shape: Shape, lane: int) -> Laid | None:
    """Find the stretch of a trace run on the track and lay it on the lane.

    Returns:
        The laid stretch, or ``None`` when the trace never runs a lap on this track.
    """
    day = align(lat, lon, shape, lane)
    if day is None:
        return None
    frame = _Frame(day.lat, day.lon)
    ok = _valid(lat, lon)
    s = np.full(len(times), np.nan)
    off = np.full(len(times), np.inf)
    x, y = frame.local(lat[ok], lon[ok])
    s[ok], off[ok] = _locate(x, y, day.heading_deg, day.straight_m, day.radius_m + lane_offset(lane))
    found = _stretches(times, s, np.abs(off) < NEAR_M, day.lap_m(lane))
    if not found:
        return None
    start, end = found[0][0], found[-1][1]
    part = slice(start, end + 1)
    return Laid(shape=day, start=start, end=end, projection=project(times[part], lat[part], lon[part], day, lane, ()))


def learn(lat: np.ndarray, lon: np.ndarray, lap_m: float, lane: int) -> Shape | None:
    """The shape of an unknown track, from a trace run on it and the length of its lane 1.

    The track is looked for where the trace goes round most often. Its centre, heading and radius are fitted with
    the lap length held fixed, so the straights follow from the radius.

    Returns:
        The shape, or ``None`` when no plausible track is found.
    """
    ok = _valid(lat, lon)
    if ok.sum() < 60:
        return None
    frame = _Frame(float(np.median(lat[ok])), float(np.median(lon[ok])))
    x, y = frame.local(lat[ok], lon[ok])
    # the track is the place passed most often, which a long stop or a slow walk does not fake
    keys = np.stack([np.floor(x / LEARN_CELL_M), np.floor(y / LEARN_CELL_M)], axis=1)
    entries = keys[np.concatenate([[True], np.any(np.diff(keys, axis=0) != 0, axis=1)])]
    cells, visits = np.unique(entries, axis=0, return_counts=True)
    cx, cy = (cells[np.argmax(visits)] + 0.5) * LEARN_CELL_M
    reach = lap_m / 3
    offset = lane_offset(lane)

    def straight_for(trace_radius: float) -> float:
        return (lap_m - 2 * math.pi * (trace_radius - offset)) / 2

    def residual_of(px: np.ndarray, py: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
        def residual(p: np.ndarray) -> np.ndarray:
            return _locate(px - p[0], py - p[1], p[2], max(straight_for(p[3]), 0.0), p[3])[1]

        return residual

    pick = np.hypot(x - cx, y - cy) < reach
    if pick.sum() < 60:
        return None
    px, py = x[pick], y[pick]
    residual = residual_of(px, py)
    # the heading is searched over, a path beside the track would tilt a principal axis
    starts = [np.array([px.mean(), py.mean(), h, lap_m / (4 + 2 * math.pi)]) for h in range(0, 180, 20)]
    fits = [_gauss_newton(residual, start, 3.0, 25) for start in starts]
    q = max(fits, key=lambda f: int((np.abs(residual(f)) < 4).sum()))
    for refit in range(3):
        if refit:
            pick = np.hypot(x - cx, y - cy) < reach
            if pick.sum() < 60:
                return None
            px, py = x[pick], y[pick]
        q = _gauss_newton(residual_of(px, py), q, 3.0, 60)
        cx, cy = q[0], q[1]
        reach = straight_for(q[3]) / 2 + q[3] + NEAR_M + 5
    inliers = np.abs(residual_of(px, py)(q)) < 6
    px, py = px[inliers], py[inliers]
    if len(px) < 60:
        return None
    q = _gauss_newton(residual_of(px, py), q, 1.5, 60)
    r = residual_of(px, py)(q)
    radius1 = q[3] - offset
    straight = straight_for(q[3])
    if not (MIN_RADIUS_M <= radius1 <= MAX_RADIUS_M) or straight <= 0 or math.sqrt(np.mean(r**2)) > MAX_LEARN_RMS_M:
        return None
    s, _ = _locate(px - q[0], py - q[1], q[2], straight, q[3])
    quarters = np.bincount(np.minimum((4 * s / (2 * straight + 2 * math.pi * q[3])).astype(int), 3), minlength=4)
    if quarters.min() < 0.05 * len(s):
        return None
    lat0, lon0 = frame.geographic(np.array(q[0]), np.array(q[1]))
    return Shape(lat=float(lat0), lon=float(lon0), heading_deg=float(q[2] % 180), straight_m=straight, radius_m=radius1)


def lap_guess(lat: np.ndarray, lon: np.ndarray) -> float | None:
    """Length of the loop a trace goes round most often, by GPS, without knowing it in advance.

    The loop is measured between successive entries into the place the trace enters most often.

    Returns:
        The median of those lengths that a track lap can have, or ``None`` with fewer than two of them.
    """
    ok = _valid(lat, lon)
    if ok.sum() < 60:
        return None
    frame = _Frame(float(np.median(lat[ok])), float(np.median(lon[ok])))
    x, y = frame.local(lat[ok], lon[ok])
    keys = np.stack([np.floor(x / LEARN_CELL_M), np.floor(y / LEARN_CELL_M)], axis=1)
    entered = np.concatenate([[True], np.any(np.diff(keys, axis=0) != 0, axis=1)])
    _, cell, visits = np.unique(keys[entered], axis=0, return_inverse=True, return_counts=True)
    run = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    laps = np.diff(run[np.flatnonzero(entered)[cell.ravel() == np.argmax(visits)]])
    laps = laps[(laps >= LAP_GUESS_SHORT * MIN_LAP_M) & (laps <= LAP_GUESS_LONG * MAX_LAP_M)]
    if len(laps) < LAP_GUESS_MIN_LAPS:
        return None
    return float(np.median(laps))


def lockable(times: np.ndarray, lat: np.ndarray, lon: np.ndarray, tracks: Sequence[Shape]) -> bool:
    """Whether a trace runs a lap on one of the tracks given, or on a loop the size of a track.

    Args:
        times: Seconds of each position.
        lat: Latitudes.
        lon: Longitudes.
        tracks: The known tracks near the trace, nearest first.

    Returns:
        ``True`` when some lane of a known track lays the trace, or else when a track learned from the length of
        the loop it goes round most often lays it on lane 1.
    """
    for shape in tracks:
        for lane in range(1, LANE_COUNT + 1):
            if lay(times, lat, lon, shape, lane) is not None:
                return True
    lap_m = lap_guess(lat, lon)
    if lap_m is None:
        return False
    learned = learn(lat, lon, lap_m, 1)
    return learned is not None and lay(times, lat, lon, learned, 1) is not None


def speeds(times: np.ndarray, along_m: np.ndarray, gaps: Sequence[tuple[float, float]] = ()) -> np.ndarray:
    """Speed along the lane at each point, in metres per second, measured over a window centred on it.

    The window does not cross a gap in the positions: across a stop the distance laid in it is a standstill made
    up by interpolation. A point at the edge of a gap is measured on the side that has positions, a point inside
    it on the gap alone.
    """
    if len(times) < 2:
        return np.zeros(len(times))
    lo = np.maximum(times - SPEED_HALF_WINDOW_S, times[0])
    hi = np.minimum(times + SPEED_HALF_WINDOW_S, times[-1])
    cut_lo, cut_hi = lo, hi
    for start, end in gaps:
        cut_hi = np.minimum(cut_hi, np.where(times <= start, start, np.where(times < end, end, np.inf)))
        cut_lo = np.maximum(cut_lo, np.where(times >= end, end, np.where(times > start, start, -np.inf)))
    # a point alone between two gaps, or between a gap and an end of the part, has no window of its own: it keeps
    # the uncut one, so the page always has a finite speed to serve
    alone = cut_hi <= cut_lo
    lo, hi = np.where(alone, lo, cut_lo), np.where(alone, hi, cut_hi)
    span = hi - lo
    ahead = np.interp(hi, times, along_m)
    behind = np.interp(lo, times, along_m)
    return np.where(span > 0, (ahead - behind) / np.where(span > 0, span, 1), 0.0)


def lap_times(times: np.ndarray, along_m: np.ndarray, lap_m: float) -> list[float]:
    """Time of each full lap of the lane, in seconds, counted from the first point on the track."""
    laps = int(along_m[-1] // lap_m) if len(along_m) else 0
    crossings = np.interp(np.arange(laps + 1) * lap_m, along_m, times)
    return [float(b - a) for a, b in itertools.pairwise(crossings)]


def gps_length(lat: np.ndarray, lon: np.ndarray) -> float:
    """Length of a trace point to point, in metres, skipping missing positions."""
    ok = _valid(lat, lon)
    p, q = np.radians(lat[ok]), np.radians(lon[ok])
    if len(p) < 2:
        return 0.0
    h = np.sin(np.diff(p) / 2) ** 2 + np.cos(p[:-1]) * np.cos(p[1:]) * np.sin(np.diff(q) / 2) ** 2
    return float(2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(h)).sum())
