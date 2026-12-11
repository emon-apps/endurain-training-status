"""Everything worth keeping from one activity, in a form that does not depend on the athlete's settings."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from itertools import groupby
from typing import Any, Protocol, SupportsFloat

import numpy as np

from . import efforts, hrspeed, quality, terrain
from .load import fill_short_gaps
from .signal import runs, sustained
from .track import Track

ENGINE_VERSION = 12
# Bins of the stored histograms. Definition.
HR_BINS = (30, 231)
SPEED_BIN = 0.1
# Judgement: below 8'20 per km one walks more than one runs. No higher: the readers keep what is above the
# athlete's own 30-minute speed, however slow, and what is cut here is lost to them.
FAST_FROM = 2.0
# Judgement.
SPRINT_LIMIT = 10.5
MAX_SPRINT_GRADE = 0.10
# Fast running counts when held this long, which also leaves out GPS jumps. Judgement.
FAST_MIN_SECONDS = 10
FAST_MERGE_GAP = 3
# Multiple of the 30-minute speed that cannot be held ten seconds: beyond it, a GPS fault. Judgement; a real
# sprint of the reference athlete reached 1.5.
FAST_SPEED_CAP = 2.0
# Definition: the intensities a watch gives the laps of a programmed workout.
WORK_LAPS = ("active", "interval")
REST_LAPS = ("recovery", "rest")
# Judgement: above five minutes the app's repetitions are threshold, or marathon pace in a long run, read by the
# sustained load; its short ones, hills up to 160 s, VO2max 180 s, 5 km pace 240 s, fit under it.
REPETITION_MAX_S = 300


@dataclass
class ActivityAnalysis:
    """What the engine keeps of one activity: totals, histograms, best efforts and data quality."""

    sport: str
    sub_sport: str
    hr_source: str
    minutes: float
    moving_seconds: int
    distance: float
    ascent: float
    hr_score: float
    speed_score: float
    gap_factor: float
    stopped_share: float
    hr_seconds: dict[int, int] = field(default_factory=dict)  # seconds spent at each heart rate
    gap_seconds: dict[int, int] = field(default_factory=dict)  # seconds per 0.1 m/s of grade-adjusted speed
    # seconds per 0.1 m/s of the flat-equivalent speed held for ten seconds or more, fast end only
    fast_seconds: dict[int, int] = field(default_factory=dict)
    efforts: dict[int, float] = field(default_factory=dict)
    effort_hr: dict[int, float] = field(default_factory=dict)  # mean heart rate over each best effort
    blocks: list[list[float | None]] = field(default_factory=list)  # elapsed min, speed, hr, temp
    hr_flags: dict[str, int] = field(default_factory=dict)
    speed_flags: dict[str, int] = field(default_factory=dict)
    sharp_turns: int = 0
    temperature: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """The analysis as a plain dictionary, ready to be stored.

        Returns:
            Every field by name.
        """
        return asdict(self)


def histogram(values: np.ndarray, low: int, high: int) -> dict[int, int]:
    """Count of rounded values in each bin from low to high, NaN left out and empty bins dropped.

    Args:
        values: Values to count.
        low: First bin; lower values count in it.
        high: Bin after the last; higher values count in the last one.

    Returns:
        Number of values in each bin.
    """
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return {}
    counts = np.bincount(np.clip(np.round(values).astype(int), low, high - 1) - low, minlength=high - low)
    return {int(i + low): int(c) for i, c in enumerate(counts) if c}


def covered_distance(dist: np.ndarray) -> float:
    """Distance of this recording alone: a segment of a multisport file starts at the distance of the whole file."""
    valid = dist[~np.isnan(dist)]
    return float(valid[-1] - valid[0]) if len(valid) else 0.0


def credible_speed(track: Track, q: quality.Quality) -> np.ndarray:
    """Seconds whose speed can be trusted for fast running."""
    # Sprints trip the speed checks meant for GPS faults, so a clear rise in cadence also vouches for them.
    usual_cadence = np.nanmedian(track.cad[q.moving])
    with np.errstate(invalid="ignore"):
        return q.moving & (track.speed < SPRINT_LIMIT) & (q.speed_ok | (track.cad >= usual_cadence + 5))


def effort_speed(track: Track) -> np.ndarray:
    """Flat-equivalent speed per second, left unsmoothed so that short sprints keep their peak."""
    # On steeper slopes the result depends more on the gradient error than on the speed itself.
    grade = np.minimum(terrain.gradient(track.ele, track.dist), MAX_SPRINT_GRADE)
    return terrain.grade_adjusted_speed(track.speed, grade)


def held_speed(track: Track, q: quality.Quality) -> np.ndarray:
    """Flat-equivalent speed each second is part of holding for FAST_MIN_SECONDS, zero where it cannot be trusted."""
    effort = effort_speed(track)
    with np.errstate(invalid="ignore"):
        usable = credible_speed(track, q) & (effort > 0)
    return sustained(np.where(usable, effort, 0.0), FAST_MIN_SECONDS, FAST_MERGE_GAP)


def fast_range(critical_speed: float) -> tuple[float, float]:
    """Speeds that count as fast running: above the 30-minute speed, up to the cap beyond which GPS is at fault.

    Args:
        critical_speed: The 30-minute speed, m/s.

    Returns:
        The lowest and highest fast speed, m/s.
    """
    return critical_speed, FAST_SPEED_CAP * critical_speed


def fast_bouts(track: Track, hr_max: float, critical_speed: float) -> list[dict[str, Any]]:
    """Each stretch run faster than the 30-minute speed."""
    q = quality.assess(track, hr_max)
    if not q.moving.any():
        return []
    held = held_speed(track, q)
    low, high = fast_range(critical_speed)
    bouts: list[dict[str, Any]] = []
    for start, end in runs((held > low) & (held <= high)):
        speed = track.speed[start:end]
        bouts.append(
            {
                # counted on the timer, like the duration shown for the activity
                "start": int(track.recorded[:start].sum()),
                "seconds": int(end - start),
                "mean_speed": float(np.nanmean(speed)),
                "max_speed": float(np.nanmax(speed)),
                "metres": float(np.nansum(speed)),
                "cadence": float(np.nanmean(track.cad[start:end])),
                "max_hr": None if np.isnan(track.hr[start:end]).all() else float(np.nanmax(track.hr[start:end])),
            }
        )
    return bouts


class Lap(Protocol):
    """What the repetitions read of a lap the watch recorded."""

    @property
    def intensity(self) -> str | None:
        """Step the watch gave the lap, if any."""
        ...

    @property
    def total_timer_time(self) -> SupportsFloat | None:
        """Seconds on the timer."""
        ...

    @property
    def total_elapsed_time(self) -> SupportsFloat | None:
        """Seconds elapsed."""
        ...


def repetition_seconds(laps: Sequence[Lap]) -> float:
    """Seconds of the short repetitions of a programmed workout.

    A repetition is a run of consecutive work laps, as the watch also cuts a lap at each kilometre inside one. It
    counts when a recovery lap comes just before or just after it, and when it lasts at most REPETITION_MAX_S.

    Args:
        laps: The laps, in the order they were run.

    Returns:
        The seconds on the timer, or elapsed when the timer is missing; zero without labelled repetitions.
    """
    kinds = [lap.intensity for lap in laps]
    total = 0.0
    for work, group in groupby(range(len(laps)), key=lambda i: kinds[i] in WORK_LAPS):
        if not work:
            continue
        block = list(group)
        first, last = block[0], block[-1]
        beside_rest = (first > 0 and kinds[first - 1] in REST_LAPS) or (
            last + 1 < len(laps) and kinds[last + 1] in REST_LAPS
        )
        seconds = sum(float(laps[i].total_timer_time or laps[i].total_elapsed_time or 0) for i in block)
        if beside_rest and seconds <= REPETITION_MAX_S:
            total += seconds
    return total


def analyse(track: Track, hr_max: float) -> ActivityAnalysis:
    """Analyse one recording against the heart rate maximum used to judge its heart rate data.

    Args:
        track: The recording.
        hr_max: Maximum heart rate of the athlete.

    Returns:
        The analysis.
    """
    q = quality.assess(track, hr_max)
    recorded = track.recorded
    hr = fill_short_gaps(track.hr, q.hr_ok, recorded)
    has_distance = not np.isnan(track.dist).all()
    has_elevation = not np.isnan(track.ele).all()

    gap_factor = 1.0
    gap_seconds: dict[int, int] = {}
    blocks: list[list[float | None]] = []
    if track.is_run and has_distance:
        gap = hrspeed.gap_speed(track)
        usable = q.moving & q.speed_ok & q.grade_ok & ~np.isnan(gap)
        if usable.sum() > 300:
            gap_factor = float(np.nanmean(gap[usable]) / np.nanmean(track.speed[usable]))
        gap_seconds = histogram(gap[usable] / SPEED_BIN, 0, 120)
        if track.hr_source == "strap":
            blocks = [
                [round(b.elapsed_min, 1), round(b.speed, 3), round(b.hr, 1), b.temp]
                for b in hrspeed.steady_blocks(track, q)
            ]

    fast_seconds: dict[int, int] = {}
    if track.is_run and has_distance and q.moving.any():
        held = held_speed(track, q)
        fast_seconds = histogram(held[held >= FAST_FROM] / SPEED_BIN, 0, 110)

    best, best_hr = efforts.best_efforts(track, q, hr) if has_distance else ({}, {})
    moving = int(q.moving.sum())
    after_start = q.moving[60:]
    return ActivityAnalysis(
        sport=track.sport,
        sub_sport=track.sub_sport,
        hr_source=track.hr_source,
        minutes=float(recorded.sum() / 60.0),
        moving_seconds=moving,
        distance=covered_distance(track.dist),
        ascent=terrain.ascent(track.ele) if has_elevation else 0.0,
        hr_score=q.hr_score,
        speed_score=q.speed_score,
        gap_factor=gap_factor,
        stopped_share=float(1 - after_start.mean()) if len(after_start) else 0.0,
        hr_seconds=histogram(hr[recorded], *HR_BINS),
        gap_seconds=gap_seconds,
        fast_seconds=fast_seconds,
        efforts=best,
        effort_hr=best_hr,
        blocks=blocks,
        hr_flags=q.hr_flags,
        speed_flags=q.speed_flags,
        sharp_turns=q.sharp_turns,
        temperature=None if np.isnan(track.temp).all() else float(np.nanmedian(track.temp)),
    )
