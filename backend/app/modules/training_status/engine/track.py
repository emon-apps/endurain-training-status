"""Activity recordings normalised to a 1 Hz grid."""

from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any

import fitdecode
import numpy as np

SEMICIRCLE_TO_DEG = 180.0 / 2**31  # FIT unit, definition
MAX_GAP_S = 15  # judgement

FOOT_SPORTS = {"running", "walking", "hiking"}


@dataclass
class Track:
    """One recording on a 1 Hz grid, with its laps and the totals the watch gave."""

    start: datetime
    sport: str
    sub_sport: str
    hr_source: str  # "strap", "optical" or "none"
    # One value per elapsed second, NaN where nothing was recorded.
    hr: np.ndarray
    speed: np.ndarray
    dist: np.ndarray
    ele: np.ndarray
    cad: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    temp: np.ndarray
    recorded: np.ndarray
    laps: list[dict[str, Any]] = field(default_factory=list)
    session: dict[str, Any] = field(default_factory=dict)

    @property
    def n(self) -> int:
        """Number of seconds on the grid."""
        return len(self.recorded)

    @property
    def is_foot(self) -> bool:
        """Whether the sport is done on foot."""
        return self.sport in FOOT_SPORTS

    @property
    def is_run(self) -> bool:
        """Whether the sport is running."""
        return self.sport == "running"


def resample(times: np.ndarray, values: np.ndarray, n: int) -> np.ndarray:
    """Linear interpolation onto whole seconds, leaving gaps longer than MAX_GAP_S empty."""
    out = np.full(n, np.nan)
    ok = ~np.isnan(values)
    if ok.sum() < 2:
        return out
    t, v = times[ok], values[ok]
    grid = np.arange(n, dtype=float)
    out = np.interp(grid, t, v, left=np.nan, right=np.nan)
    idx = np.searchsorted(t, grid, side="right")
    idx = np.clip(idx, 1, len(t) - 1)
    gap = t[idx] - t[idx - 1]
    out[(gap > MAX_GAP_S) & (grid > t[idx - 1])] = np.nan
    return out


def read_fit(
    path: str, start: datetime | None = None, end: datetime | None = None, multi_only: bool = False
) -> Track | None:
    """Read a FIT file, optionally keeping only the records between start and end (multisport files).

    With multi_only the window applies only to a file that holds several sessions.
    """
    rows = []
    laps = []
    session = {}
    sessions = 0
    sport = sub_sport = "generic"
    has_strap = False
    with fitdecode.FitReader(path) as reader:
        for frame in reader:
            if not isinstance(frame, fitdecode.FitDataMessage):
                continue
            name = frame.name
            if name == "record":
                get = partial(frame.get_value, fallback=None)
                cad = get("cadence")
                if cad is not None:
                    cad += get("fractional_cadence") or 0.0
                speed = get("enhanced_speed")
                if speed is None:
                    speed = get("speed")
                ele = get("enhanced_altitude")
                if ele is None:
                    ele = get("altitude")
                rows.append(
                    (
                        get("timestamp"),
                        get("heart_rate"),
                        speed,
                        get("distance"),
                        ele,
                        cad,
                        get("position_lat"),
                        get("position_long"),
                        get("temperature"),
                    )
                )
            elif name == "device_info":
                kind = frame.get_value("antplus_device_type", fallback=None)
                if kind is None:
                    kind = frame.get_value("ble_device_type", fallback=None)
                source = frame.get_value("source_type", fallback=None)
                if str(kind) == "heart_rate" and source != "local":
                    has_strap = True
            elif name == "sport":
                sport = str(frame.get_value("sport", fallback="generic"))
                sub_sport = str(frame.get_value("sub_sport", fallback="generic"))
            elif name == "lap":
                laps.append(
                    {
                        "start": frame.get_value("start_time", fallback=None),
                        "timer": frame.get_value("total_timer_time", fallback=None),
                        "distance": frame.get_value("total_distance", fallback=None),
                        "trigger": str(frame.get_value("lap_trigger", fallback="")),
                        "intensity": str(frame.get_value("intensity", fallback="")),
                    }
                )
            elif name == "session":
                sessions += 1
                for key in (
                    "total_distance",
                    "total_timer_time",
                    "total_elapsed_time",
                    "total_ascent",
                    "avg_heart_rate",
                    "max_heart_rate",
                ):
                    session[key] = frame.get_value(key, fallback=None)
                if sport == "generic":
                    sport = str(frame.get_value("sport", fallback="generic"))
                    sub_sport = str(frame.get_value("sub_sport", fallback="generic"))

    rows = [r for r in rows if r[0] is not None]
    if multi_only and sessions < 2:
        start = end = None
    if start is not None and end is not None:
        rows = [r for r in rows if start <= r[0] <= end]
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: r[0])
    origin = rows[0][0]
    times = np.array([(r[0] - origin).total_seconds() for r in rows])

    def raw(i: int, scale: float = 1.0) -> np.ndarray:
        return np.array([np.nan if r[i] is None else r[i] * scale for r in rows], dtype=float)

    columns = {
        "hr": raw(1),
        "speed": raw(2),
        "dist": raw(3),
        "ele": raw(4),
        "cad": raw(5),
        "lat": raw(6, SEMICIRCLE_TO_DEG),
        "lon": raw(7, SEMICIRCLE_TO_DEG),
        "temp": raw(8),
    }
    track = build(origin, sport, sub_sport, has_strap, times, columns)
    track.laps = [lap for lap in laps if lap["start"] is not None]
    track.session = session
    return track


def build(
    start: datetime, sport: str, sub_sport: str, has_strap: bool, times: np.ndarray, columns: dict[str, np.ndarray]
) -> Track:
    """Build a track from raw samples.

    Args:
        start: Start of the recording.
        sport: Sport, as the FIT file names it.
        sub_sport: Sub-sport, as the FIT file names it.
        has_strap: Whether the heart rate comes from a chest strap.
        times: Seconds since start, sorted.
        columns: One raw value per time for each channel.

    Returns:
        The track.
    """
    keep = np.concatenate(([True], np.diff(times) > 0))
    times = times[keep]
    n = int(times[-1]) + 1
    empty = np.full(len(keep), np.nan)

    def channel(name: str) -> np.ndarray:
        return resample(times, columns.get(name, empty)[keep], n)

    hr = channel("hr")
    hr[hr <= 0] = np.nan
    cad = channel("cad")
    if sport in FOOT_SPORTS:
        cad = cad * 2  # recorded as strides per minute for foot sports
    return Track(
        start=start,
        sport=sport,
        sub_sport=sub_sport,
        hr_source="none" if np.isnan(hr).all() else ("strap" if has_strap else "optical"),
        hr=hr,
        speed=channel("speed"),
        dist=channel("dist"),
        ele=channel("ele"),
        cad=cad,
        lat=channel("lat"),
        lon=channel("lon"),
        temp=channel("temp"),
        recorded=~np.isnan(resample(times, times, n)),
    )


def from_streams(start: datetime, sport: str, sub_sport: str, streams: dict[str, dict[float, float]]) -> Track | None:
    """Build a track from stored streams when the original file is not available.

    streams maps a channel name to {seconds since start: value}. Speed there comes from positions, so the
    distance is rebuilt from it.
    """
    stamps = sorted({t for values in streams.values() for t in values})
    if len(stamps) < 2:
        return None
    times = np.array(stamps, dtype=float)
    columns = {name: np.array([values.get(t, np.nan) for t in stamps], dtype=float) for name, values in streams.items()}
    track = build(start, sport, sub_sport, False, times, columns)
    if np.isnan(track.dist).all() and not np.isnan(track.speed).all():
        track.dist = np.cumsum(np.where(track.recorded, np.nan_to_num(track.speed), 0.0))
    return track
