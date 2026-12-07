"""Session load (Banister TRIMP on heart rate reserve) with fallbacks when heart rate cannot be trusted."""

from dataclasses import dataclass

import numpy as np

from .signal import runs

TRIMP_COEF = {"male": (0.64, 1.92), "female": (0.86, 1.67)}  # Banister 1991
# Starting values, never calibrated. Judgement.
SHORT_GAP_S = 30
MIN_HR_SCORE = 0.6

# Relative uncertainty of each method. Orders of magnitude chosen by judgement, not measured.
UNCERTAINTY = {"strap": 0.05, "optical": 0.12, "repaired": 0.12, "pace": 0.20, "typical": 0.40, "assumed": 0.50}


@dataclass(frozen=True)
class Athlete:
    """Heart rate anchors and sex, which set the load of a given heart rate."""

    hr_max: float
    hr_rest: float
    sex: str = "male"


def reserve_fraction(hr: np.ndarray, athlete: Athlete) -> np.ndarray:
    """Share of the heart rate reserve each heart rate stands at, held between 0 and 1.

    Args:
        hr: Heart rates.
        athlete: Heart rate anchors.

    Returns:
        The share of each heart rate.
    """
    return np.clip((hr - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest), 0.0, 1.0)


def trimp_rate(fraction: np.ndarray, sex: str) -> np.ndarray:
    """TRIMP per minute at a given fraction of heart rate reserve."""
    a, b = TRIMP_COEF.get(sex, TRIMP_COEF["male"])
    return fraction * a * np.exp(b * fraction)


def fill_short_gaps(values: np.ndarray, valid: np.ndarray, recorded: np.ndarray) -> np.ndarray:
    """Interpolate across invalid stretches of up to SHORT_GAP_S; longer ones stay empty."""
    out = np.where(valid, values, np.nan)
    good = np.flatnonzero(valid)
    if len(good) < 2:
        return out
    for start, end in runs(recorded & ~valid):
        if end - start <= SHORT_GAP_S and start > good[0] and end <= good[-1]:
            out[start:end] = np.interp(np.arange(start, end), good, values[good])
    return out


def ewma(daily: np.ndarray, tau: float) -> np.ndarray:
    """Exponentially weighted moving average of daily values, with time constant tau in days.

    Args:
        daily: One value per day.
        tau: Time constant, days.

    Returns:
        The average on each day.
    """
    decay = np.exp(-1.0 / tau)
    out = np.zeros(len(daily))
    level = 0.0
    for i, value in enumerate(daily):
        level = decay * level + (1 - decay) * value
        out[i] = level
    return out


def ewma_sigma(daily_sigma: np.ndarray, tau: float) -> np.ndarray:
    """Standard deviation of the weighted average given independent per-day errors."""
    decay = np.exp(-1.0 / tau)
    out = np.zeros(len(daily_sigma))
    variance = 0.0
    for i, sigma in enumerate(daily_sigma):
        variance = decay**2 * variance + (1 - decay) ** 2 * sigma**2
        out[i] = np.sqrt(variance)
    return out
