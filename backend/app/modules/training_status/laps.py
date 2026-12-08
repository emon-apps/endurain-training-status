"""Laps the watch did not label: which ones were run fast."""

import numpy as np

from .hrspeed import gap_speed
from .track import Track

# Share of the one-hour speed from which a lap counts as fast. Judgement of the athlete, checked by replay on
# 4577 laps labelled by the watch: 1.8 % of warm-up, recovery and cool-down laps flagged, 84 % of the work of
# fast sessions found.
FAST_SHARE = 0.95
# Same replay: below 50 m a lap is too few seconds of GPS to tell.
MIN_METRES = 50.0


def flat_speeds(track: Track, bounds: list[tuple[int, int, float, float]]) -> list[float | None]:
    """Mean speed of each lap as if run on the flat, from its own distance and time.

    Args:
        track: The recording the laps belong to.
        bounds: First second, last second (excluded), metres and moving seconds of each lap.

    Returns:
        The speed of each lap in m/s, None for a lap too short to tell.
    """
    gap = gap_speed(track)
    both = np.isfinite(gap) & np.isfinite(track.speed)
    adjusted = np.where(both, gap, np.nan)
    raw = np.where(both, track.speed, np.nan)
    out: list[float | None] = []
    for start, end, distance, seconds in bounds:
        start, end = max(start, 0), min(end, track.n)
        if end - start < 5 or distance <= 0 or seconds <= 0:
            out.append(None)
            continue
        with np.errstate(all="ignore"):
            factor = np.nansum(adjusted[start:end]) / np.nansum(raw[start:end])
        if not np.isfinite(factor):
            factor = 1.0
        out.append(float(distance / seconds * factor))
    return out


def is_fast(speed: float | None, distance: float, hour_speed: float) -> bool:
    """Whether a lap was run fast: long enough to tell, and near the one-hour speed or above.

    Args:
        speed: Flat-equivalent speed of the lap, m/s, None when unknown.
        distance: Metres of the lap.
        hour_speed: The one-hour speed, m/s.

    Returns:
        True for a fast lap.
    """
    return speed is not None and distance >= MIN_METRES and speed >= FAST_SHARE * hour_speed
