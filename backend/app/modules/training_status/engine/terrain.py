"""Elevation cleaning, gradient and grade-adjusted speed."""

import numpy as np

from .signal import dilate, rolling, rolling_mean

GRADE_WINDOW_S = 30  # judgement
MAX_GRADE = 0.35  # judgement
# Beyond these the altitude is more likely wrong than the hill real. Judgement.
SUSPECT_GRADE = 0.25
SUSPECT_CLIMB_RATE = 3.0  # metres of altitude per second


def minetti_cost(grade: np.ndarray) -> np.ndarray:
    """Energy cost of running on a gradient, J/kg/m (Minetti et al. 2002)."""
    i = np.clip(grade, -0.45, 0.45)
    return 155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + 3.6


def smooth_elevation(ele: np.ndarray) -> np.ndarray:
    """Elevation with spikes removed by a short median, then smoothed over the gradient window.

    Args:
        ele: Elevation per second, metres.

    Returns:
        The smoothed elevation.
    """
    return rolling_mean(rolling(ele, 9), GRADE_WINDOW_S)


def gradient(ele: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """Gradient (rise over run) from smoothed elevation over a 30 s span."""
    smooth = smooth_elevation(ele)
    half = GRADE_WINDOW_S // 2
    n = len(smooth)
    idx = np.arange(n)
    lo, hi = np.clip(idx - half, 0, n - 1), np.clip(idx + half, 0, n - 1)
    rise = smooth[hi] - smooth[lo]
    run = dist[hi] - dist[lo]
    with np.errstate(divide="ignore", invalid="ignore"):
        grade = np.where(run > 15, rise / run, 0.0)
    grade[np.isnan(grade)] = 0.0
    return np.clip(grade, -MAX_GRADE, MAX_GRADE)


def suspect_altitude(ele: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """Seconds where the gradient cannot be trusted: an implausible slope, or altitude jumping around them."""
    with np.errstate(invalid="ignore"):
        steep = np.abs(gradient(ele, dist)) > SUSPECT_GRADE
        jump = np.abs(np.diff(ele, prepend=np.nan)) > SUSPECT_CLIMB_RATE
    # The gradient is smoothed over a window, so a fault also taints the seconds around it.
    return dilate(steep | jump, GRADE_WINDOW_S)


def grade_adjusted_speed(speed: np.ndarray, grade: np.ndarray) -> np.ndarray:
    """Speed on the flat that costs the same energy as this speed on this gradient.

    Args:
        speed: Speed per second, m/s.
        grade: Gradient per second, rise over run.

    Returns:
        The flat-equivalent speed, m/s.
    """
    return speed * minetti_cost(grade) / 3.6


def ascent(ele: np.ndarray, threshold: float = 2.0) -> float:
    """Cumulative climb counted only once a rise exceeds the threshold."""
    smooth = smooth_elevation(ele)
    smooth = smooth[~np.isnan(smooth)]
    if len(smooth) == 0:
        return 0.0
    total = 0.0
    low = high = smooth[0]
    for value in smooth[1:]:
        if value > high:
            high = value
        elif high - value >= threshold:
            if high - low >= threshold:
                total += high - low
            low = high = value
        if value < low and high - low < threshold:
            low = high = value
    if high - low >= threshold:
        total += high - low
    return total
