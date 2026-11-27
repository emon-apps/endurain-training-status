"""Small NaN-aware signal helpers shared by the engine."""

import warnings
from collections.abc import Callable

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def rolling(values: np.ndarray, window: int, func: Callable[..., np.ndarray] = np.nanmedian) -> np.ndarray:
    """Centred rolling statistic, same length as the input."""
    if window <= 1 or len(values) == 0:
        return values.astype(float)
    half = window // 2
    padded = np.pad(values.astype(float), (half, window - 1 - half), constant_values=np.nan)
    view = sliding_window_view(padded, window)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return func(view, axis=1)


def rolling_mean(values: np.ndarray, window: int) -> np.ndarray:
    """Centred rolling mean, NaN ignored, same length as the input.

    Args:
        values: Samples, one per second.
        window: Samples in the window.

    Returns:
        The mean around each sample.
    """
    return rolling(values, window, np.nanmean)


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Start and end (exclusive) of each run of True values."""
    if len(mask) == 0:
        return []
    edges = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True))


def keep_long_runs(mask: np.ndarray, min_len: int) -> np.ndarray:
    """Keep only the runs of True values at least min_len samples long.

    Args:
        mask: Samples to keep or drop.
        min_len: Shortest run kept.

    Returns:
        The mask without its shorter runs.
    """
    out = np.zeros_like(mask, dtype=bool)
    for start, end in runs(mask):
        if end - start >= min_len:
            out[start:end] = True
    return out


def dilate(mask: np.ndarray, before: int, after: int | None = None) -> np.ndarray:
    """Widen each run of True values by some samples before it and after it (as many as before by default).

    Args:
        mask: Samples to widen.
        before: Samples added before each run.
        after: Samples added after each run, before when None.

    Returns:
        The widened mask.
    """
    after = before if after is None else after
    out = mask.copy()
    for start, end in runs(mask):
        out[max(0, start - before) : min(len(mask), end + after)] = True
    return out


def sustained(values: np.ndarray, seconds: int, gap: int) -> np.ndarray:
    """Highest level each sample is part of holding for a number of seconds in a row.

    Dips of up to gap seconds are forgiven. Values are positive, one per second, without NaN.
    """
    if len(values) == 0:
        return values.astype(float)
    values = values.astype(float)
    if gap:
        raised = sliding_window_view(np.pad(values, (gap, 0)), gap + 1).max(axis=1)
        values = sliding_window_view(np.pad(raised, (0, gap), constant_values=np.inf), gap + 1).min(axis=1)
    floor = sliding_window_view(np.pad(values, (0, seconds - 1)), seconds).min(axis=1)
    return sliding_window_view(np.pad(floor, (seconds - 1, 0)), seconds).max(axis=1)


def mad_sigma(values: np.ndarray) -> float:
    """Standard deviation estimated from the median absolute deviation, NaN ignored.

    Args:
        values: Samples.

    Returns:
        The estimate, NaN without any sample.
    """
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return float("nan")
    return float(1.4826 * np.median(np.abs(values - np.median(values))))


def robust_line(x: np.ndarray, y: np.ndarray, iterations: int = 5) -> tuple[np.ndarray, float]:
    """Least squares with Huber-like reweighting. x is (n, k); returns coefficients and residual sigma."""
    design = np.column_stack([np.ones(len(y)), x])
    weights = np.ones(len(y))
    coef = np.zeros(design.shape[1])
    sigma = float("nan")
    for _ in range(iterations):
        w = np.sqrt(weights)
        coef, *_ = np.linalg.lstsq(design * w[:, None], y * w, rcond=None)
        resid = y - design @ coef
        sigma = mad_sigma(resid)
        if not sigma or np.isnan(sigma):
            break
        scaled = np.abs(resid) / (1.5 * sigma)
        weights = np.where(scaled <= 1, 1.0, 1.0 / scaled)
    return coef, sigma
