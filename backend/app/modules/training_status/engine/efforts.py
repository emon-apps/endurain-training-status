"""Best sustained efforts of a run, on grade-adjusted speed."""

import numpy as np

from .hrspeed import gap_speed
from .quality import Quality
from .terrain import gradient
from .track import Track

# Judgement.
DURATIONS_S = (120, 180, 300, 480, 720, 1200, 1800, 2700, 3600, 5400, 7200, 9000, 10800)
MAX_INVALID_SHARE = 0.05
# An effort run mostly on slopes steeper than this says more about the gradient correction than about the
# runner. Judgement; the correction is usually trusted up to 10 to 15 %.
STEEP_GRADE = 0.15
MAX_STEEP_SHARE = 0.5


def best_efforts(
    track: Track, quality: Quality, hr: np.ndarray | None = None
) -> tuple[dict[int, float], dict[int, float]]:
    """Highest mean grade-adjusted speed (m/s) held for each duration, and the mean heart rate over it.

    Pauses count as standing still. A duration gets a heart rate only when it was recorded over that stretch.

    Args:
        track: The recording.
        quality: Validity of each second of the recording.
        hr: Heart rate per second with short gaps filled, or None to leave heart rate out.

    Returns:
        The best speed for each duration in seconds, and the mean heart rate over each of those efforts.
    """
    if not track.is_run:
        return {}, {}
    speed = gap_speed(track)
    valid = quality.speed_ok & quality.grade_ok & quality.moving & ~np.isnan(speed)
    steep = np.abs(gradient(track.ele, track.dist)) > STEEP_GRADE
    paused = ~track.recorded | (track.recorded & ~quality.moving)
    value = np.where(valid, speed, 0.0)
    counted = valid | paused
    cum_value = np.concatenate(([0.0], np.cumsum(value)))
    cum_valid = np.concatenate(([0], np.cumsum(valid)))
    cum_counted = np.concatenate(([0], np.cumsum(counted)))
    cum_steep = np.concatenate(([0], np.cumsum(steep)))
    out = {}
    heart = {}
    for duration in DURATIONS_S:
        if track.n < duration:
            break
        total = cum_value[duration:] - cum_value[:-duration]
        n_valid = cum_valid[duration:] - cum_valid[:-duration]
        n_counted = cum_counted[duration:] - cum_counted[:-duration]
        # Seconds with unusable speed are left out of the mean, within a small allowance.
        acceptable = (duration - n_counted) <= MAX_INVALID_SHARE * duration
        acceptable &= (cum_steep[duration:] - cum_steep[:-duration]) <= MAX_STEEP_SHARE * duration
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(acceptable & (n_valid > 0), total / (n_valid + (n_counted - n_valid)), np.nan)
        if not np.isnan(mean).all():
            start = int(np.nanargmax(mean))
            out[duration] = float(mean[start])
            if hr is not None:
                beats = hr[start : start + duration]
                if np.isnan(beats).mean() <= MAX_INVALID_SHARE:
                    heart[duration] = float(np.nanmean(beats))
    return out, heart
