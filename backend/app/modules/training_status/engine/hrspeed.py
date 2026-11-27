"""Personal relation between heart rate and grade-adjusted running speed."""

from dataclasses import dataclass

import numpy as np

from .load import Athlete
from .quality import Quality
from .signal import robust_line, rolling_mean
from .terrain import grade_adjusted_speed, gradient
from .track import Track

# Judgement.
BLOCK_S = 120
WARMUP_S = 480
HR_LAG_S = 25
MIN_SPEED = 2.0
MAX_BLOCK_CV = 0.06


@dataclass
class SteadyBlock:
    """Two minutes run at an even pace, with the heart rate they took."""

    day: int  # days since epoch
    elapsed_min: float
    speed: float  # grade-adjusted, m/s
    hr: float
    temp: float | None


def gap_speed(track: Track) -> np.ndarray:
    """Grade-adjusted speed per second, from the speed smoothed over ten seconds.

    Args:
        track: The recording.

    Returns:
        The speed, m/s.
    """
    grade = gradient(track.ele, track.dist)
    return grade_adjusted_speed(rolling_mean(track.speed, 10), grade)


def steady_blocks(track: Track, quality: Quality) -> list[SteadyBlock]:
    """Two-minute stretches at an even pace, heart rate read slightly later to allow for its lag."""
    if not track.is_run or track.n < WARMUP_S + BLOCK_S:
        return []
    speed = gap_speed(track)
    valid = quality.hr_ok & quality.speed_ok & quality.grade_ok & quality.moving
    day = int(track.start.timestamp() // 86400)
    blocks = []
    for start in range(WARMUP_S, track.n - BLOCK_S - HR_LAG_S, BLOCK_S):
        window = slice(start, start + BLOCK_S)
        if valid[window].mean() < 0.95:
            continue
        v = speed[window]
        mean = np.nanmean(v)
        if not mean > MIN_SPEED or np.nanstd(v) / mean > MAX_BLOCK_CV:
            continue
        lagged = slice(start + HR_LAG_S, start + BLOCK_S + HR_LAG_S)
        if not quality.hr_ok[lagged].all():
            continue
        blocks.append(
            SteadyBlock(
                day=day,
                elapsed_min=start / 60.0,
                speed=float(mean),
                hr=float(np.nanmean(track.hr[lagged])),
                temp=None if np.isnan(track.temp[window]).all() else float(np.nanmean(track.temp[window])),
            )
        )
    return blocks


@dataclass
class HrSpeedModel:
    """Heart rate reserve fraction as a straight line of grade-adjusted speed and time already run."""

    intercept: float
    slope: float  # reserve fraction per m/s
    drift: float  # reserve fraction per minute of running
    sigma: float
    n: int

    def fraction(self, speed: np.ndarray, elapsed_min: np.ndarray) -> np.ndarray:
        """Expected heart rate reserve fraction at each speed and minute of running, held between 0 and 1.

        Args:
            speed: Grade-adjusted speeds, m/s.
            elapsed_min: Minutes already run at each speed.

        Returns:
            The fraction at each speed.
        """
        out = self.intercept + self.slope * speed + self.drift * np.minimum(elapsed_min, 120)
        return np.clip(out, 0.0, 1.0)

    def speed_at(self, fraction: float, elapsed_min: float = 30.0) -> float:
        """Grade-adjusted speed that takes this heart rate reserve fraction after elapsed_min minutes.

        Args:
            fraction: Heart rate reserve fraction.
            elapsed_min: Minutes already run.

        Returns:
            The speed, m/s.
        """
        return (fraction - self.intercept - self.drift * elapsed_min) / self.slope


def fit(blocks: list[SteadyBlock], athlete: Athlete, min_blocks: int = 60) -> HrSpeedModel | None:
    """Fit on blocks recorded with a chest strap; athlete gives the heart rate anchors."""
    if len(blocks) < min_blocks:
        return None
    speed = np.array([b.speed for b in blocks])
    elapsed = np.minimum(np.array([b.elapsed_min for b in blocks]), 120)
    fraction = (np.array([b.hr for b in blocks]) - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest)
    if np.ptp(speed) < 0.5:
        return None
    coef, sigma = robust_line(np.column_stack([speed, elapsed]), fraction)
    if coef[1] <= 0:
        return None
    return HrSpeedModel(float(coef[0]), float(coef[1]), float(coef[2]), float(sigma), len(blocks))


def expected_fraction(track: Track, model: HrSpeedModel) -> np.ndarray:
    """Heart rate reserve fraction that this pace would normally produce, per second."""
    speed = gap_speed(track)
    elapsed = np.arange(track.n) / 60.0
    out = model.fraction(speed, elapsed)
    with np.errstate(invalid="ignore"):
        slow = speed < 1.0
    out[slow | np.isnan(speed)] = np.nan
    return out
