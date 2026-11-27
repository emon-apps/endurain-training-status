"""Per-second validity of heart rate and speed, so bad segments can be set aside without discarding the activity."""

from dataclasses import dataclass, field

import numpy as np

from .signal import dilate, keep_long_runs, robust_line, rolling, rolling_mean, runs
from .terrain import gradient, suspect_altitude
from .track import Track

# Thresholds of the checks. Judgement, none is calibrated.
HR_MIN = 35
HR_SPIKE_BPM = 22
HR_FLAT_S = 60
LOCK_MIN_S = 90
SPEED_LIMIT = {"running": 9.0, "walking": 5.0, "hiking": 6.0, "cycling": 30.0}
ACCEL_LIMIT = {"running": 4.0, "walking": 4.0, "hiking": 4.0, "cycling": 6.0}
STRIDE_TOLERANCE = 0.25
STRIDE_MIN_S = 20
STRIDE_HR_RISE = 10  # beats above the usual of the activity, or gained over the stretch, that show a real effort
TURN_ANGLE_DEG = 120


@dataclass
class Quality:
    """Which seconds of a recording have usable heart rate, speed and gradient, and why the others do not."""

    hr_ok: np.ndarray
    speed_ok: np.ndarray
    moving: np.ndarray
    hr_flags: dict[str, int] = field(default_factory=dict)
    speed_flags: dict[str, int] = field(default_factory=dict)
    sharp_turns: int = 0
    # False where the altitude is suspect: the speed stands, its gradient correction does not.
    grade_ok: np.ndarray | None = None

    def __post_init__(self) -> None:
        """Take every gradient as usable when no altitude check was given."""
        if self.grade_ok is None:
            self.grade_ok = np.ones(len(self.moving), dtype=bool)

    @property
    def hr_score(self) -> float:
        """Share of the moving seconds with usable heart rate."""
        base = self.moving.sum()
        return float((self.hr_ok & self.moving).sum() / base) if base else 0.0

    @property
    def speed_score(self) -> float:
        """Share of the moving seconds with usable speed."""
        base = self.moving.sum()
        return float((self.speed_ok & self.moving).sum() / base) if base else 0.0


def moving_mask(track: Track) -> np.ndarray:
    """Seconds recorded while moving, from speed, or from cadence on foot.

    Args:
        track: The recording.

    Returns:
        True for each moving second.
    """
    if track.is_foot:
        with np.errstate(invalid="ignore"):
            return track.recorded & ((track.speed > 0.4) | (track.cad > 60))
    if np.isnan(track.speed).all():
        return track.recorded.copy()
    with np.errstate(invalid="ignore"):
        return track.recorded & (track.speed > 0.8)


def check_hr(track: Track, hr_max: float, moving: np.ndarray) -> tuple[np.ndarray, dict[str, int]]:
    """Seconds with a believable heart rate, and how many seconds each check set aside.

    Args:
        track: The recording.
        hr_max: Maximum heart rate of the athlete.
        moving: Moving seconds.

    Returns:
        The usable seconds and the count of each check that fired.
    """
    hr = track.hr
    present = ~np.isnan(hr)
    flags: dict[str, np.ndarray] = {}
    with np.errstate(invalid="ignore"):
        flags["range"] = present & ((hr < HR_MIN) | (hr > hr_max + 8))

    baseline = rolling(hr, 31)
    with np.errstate(invalid="ignore"):
        spike = present & (np.abs(hr - baseline) > HR_SPIKE_BPM)
    flags["spike"] = dilate(spike, 3)

    step = np.abs(np.diff(hr, prepend=np.nan))
    with np.errstate(invalid="ignore"):
        flat = keep_long_runs(present & (step < 1e-6), HR_FLAT_S)
    speed_sd = rolling(track.speed, HR_FLAT_S, np.nanstd)
    with np.errstate(invalid="ignore"):
        flags["flat"] = flat & moving & (speed_sd > 0.15)

    if track.hr_source == "optical" and track.is_foot:
        flags["cadence_lock"] = cadence_lock(hr, track.cad)
    if track.hr_source == "strap" and track.is_run:
        flags["start_spike"] = start_spike(hr, track.speed, moving)

    flags["missing"] = track.recorded & ~present
    bad = np.zeros(track.n, dtype=bool)
    for mask in flags.values():
        bad |= mask
    return present & ~bad, {name: int(mask.sum()) for name, mask in flags.items() if mask.any()}


def cadence_lock(hr: np.ndarray, cad: np.ndarray) -> np.ndarray:
    """Optical sensors can latch onto step rate. A real heart rate near the cadence does not follow its wiggles."""
    cad_s = rolling_mean(cad, 5)
    diff = hr - cad_s
    with np.errstate(invalid="ignore"):
        close = np.abs(rolling_mean(diff, 30)) <= 4
    diff_sd = rolling(diff, 60, np.nanstd)
    cad_sd = rolling(cad_s, 60, np.nanstd)
    hr_sd = rolling(hr, 60, np.nanstd)
    with np.errstate(invalid="ignore"):
        follows = (diff_sd < 0.6 * np.maximum(cad_sd, hr_sd)) & (cad_sd > 1.0)
    return keep_long_runs(close & follows, LOCK_MIN_S)


def start_spike(hr: np.ndarray, speed: np.ndarray, moving: np.ndarray) -> np.ndarray:
    """A dry strap reads far too high in the first minutes, then settles while pace is unchanged."""
    out = np.zeros(len(hr), dtype=bool)
    horizon = min(len(hr), 600)
    if horizon < 300 or moving[:horizon].sum() < 200:
        return out
    later = np.nanmedian(hr[horizon : horizon + 600]) if len(hr) > horizon + 120 else np.nan
    later_speed = np.nanmedian(speed[horizon : horizon + 600]) if len(hr) > horizon + 120 else np.nan
    if np.isnan(later):
        return out
    early = rolling(hr[:horizon], 15)
    early_speed = rolling_mean(speed[:horizon], 30)
    with np.errstate(invalid="ignore"):
        high = (early > later + 15) & ~(early_speed > 1.1 * later_speed)
    high = keep_long_runs(high, 20)
    if high.any() and np.flatnonzero(high)[0] < 180:
        out[:horizon] = dilate(high, 5)
    return out


def check_speed(track: Track, moving: np.ndarray) -> tuple[np.ndarray, dict[str, int], int]:
    """Seconds with a believable speed, how many seconds each check set aside, and the number of sharp turns.

    Args:
        track: The recording.
        moving: Moving seconds.

    Returns:
        The usable seconds, the count of each check that fired, and the sharp turns.
    """
    speed = track.speed
    present = ~np.isnan(speed)
    flags: dict[str, np.ndarray] = {}
    limit = SPEED_LIMIT.get(track.sport, 30.0)
    accel = np.abs(np.diff(speed, prepend=np.nan))
    with np.errstate(invalid="ignore"):
        flags["range"] = present & (speed > limit)
        flags["jump"] = dilate(present & (accel > ACCEL_LIMIT.get(track.sport, 6.0)), 3)

    baseline = rolling(speed, 11)
    spread = rolling(np.abs(speed - baseline), 61)
    with np.errstate(invalid="ignore"):
        flags["spike"] = present & (np.abs(speed - baseline) > np.maximum(4.5 * spread, 1.0))

    has_position = ~np.isnan(track.lat)
    if has_position.any():
        flags["no_fix"] = track.recorded & moving & ~has_position

    turns = 0
    if track.is_run:
        flags["stride"] = stride_outliers(track, moving)
        with np.errstate(invalid="ignore"):
            flags["no_speed"] = track.recorded & (track.cad > 140) & ~(speed > 0.5)
    if has_position.any():
        turn_mask = sharp_turns(track)
        turns = len(runs(turn_mask))
        flags["turn"] = dilate(turn_mask, 6)

    bad = np.zeros(track.n, dtype=bool)
    for mask in flags.values():
        bad |= mask
    return present & ~bad, {name: int(mask.sum()) for name, mask in flags.items() if mask.any()}, turns


def stride_outliers(track: Track, moving: np.ndarray) -> np.ndarray:
    """Step length is measured by the accelerometer-derived cadence, so it is an independent check on GPS speed."""
    out = np.zeros(track.n, dtype=bool)
    speed = rolling_mean(track.speed, 10)
    cad = rolling_mean(track.cad, 10)
    grade = gradient(track.ele, track.dist)
    with np.errstate(invalid="ignore", divide="ignore"):
        running = moving & (cad > 150) & (speed > 1.5)
        stride = speed / (cad / 60.0)
    if running.sum() < 300:
        return out
    coef, _ = robust_line(np.column_stack([cad[running] - 175, grade[running]]), stride[running])
    expected = coef[0] + coef[1] * (cad - 175) + coef[2] * grade
    with np.errstate(invalid="ignore", divide="ignore"):
        off = running & (np.abs(stride / expected - 1) > STRIDE_TOLERANCE)
    off = keep_long_runs(off, STRIDE_MIN_S)
    if not off.any() or np.isnan(track.hr[moving]).all():
        return off
    # GPS faults are rare and interval sessions common: a longer stride with the heart rate well up is an
    # acceleration, which changes the stride far more than the cadence.
    hr = rolling_mean(track.hr, 10)
    usual = np.nanmedian(track.hr[moving])
    for start, end in runs(off):
        beats = hr[start:end]
        if np.isnan(beats).all() or np.nanmean(stride[start:end]) <= np.nanmean(expected[start:end]):
            continue
        peak = np.nanmax(beats)
        if peak >= usual + STRIDE_HR_RISE or peak - beats[~np.isnan(beats)][0] >= STRIDE_HR_RISE:
            off[start:end] = False
    return off


def sharp_turns(track: Track, lag: int = 6) -> np.ndarray:
    """Seconds where the path turns back by more than TURN_ANGLE_DEG, comparing positions lag seconds apart.

    Args:
        track: The recording.
        lag: Seconds between the positions compared.

    Returns:
        True for each second of a sharp turn.
    """
    out = np.zeros(track.n, dtype=bool)
    if track.n <= 2 * lag:
        return out
    lat0 = np.nanmean(track.lat)
    x = rolling_mean((track.lon - np.nanmean(track.lon)) * 111320 * np.cos(np.radians(lat0)), 5)
    y = rolling_mean((track.lat - lat0) * 110540, 5)
    i = np.arange(lag, track.n - lag)
    ax, ay = x[i] - x[i - lag], y[i] - y[i - lag]
    bx, by = x[i + lag] - x[i], y[i + lag] - y[i]
    na, nb = np.hypot(ax, ay), np.hypot(bx, by)
    with np.errstate(invalid="ignore", divide="ignore"):
        angle = np.degrees(np.arccos(np.clip((ax * bx + ay * by) / (na * nb), -1, 1)))
        out[i] = (angle > TURN_ANGLE_DEG) & (na > 8) & (nb > 8)
    return out


def assess(track: Track, hr_max: float) -> Quality:
    """Run every check on a recording.

    Args:
        track: The recording.
        hr_max: Maximum heart rate of the athlete.

    Returns:
        The validity of each second.
    """
    moving = moving_mask(track)
    hr_ok, hr_flags = check_hr(track, hr_max, moving)
    speed_ok, speed_flags, turns = check_speed(track, moving)
    grade_ok = np.ones(track.n, dtype=bool)
    if track.is_run and not np.isnan(track.ele).all():
        suspect = suspect_altitude(track.ele, track.dist) & moving
        grade_ok = ~suspect
        if suspect.any():
            speed_flags["grade"] = int(suspect.sum())
    return Quality(hr_ok, speed_ok, moving, hr_flags, speed_flags, turns, grade_ok)
