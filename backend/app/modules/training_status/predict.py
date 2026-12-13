"""Race time prediction.

Sustainable speed falls with the logarithm of duration, v(T) = v_m * (1 - gamma * ln(T / 360 s))
(Mulligan et al. 2018, Emig and Peltonen 2020). The athlete's level is the log of the speed they can hold for
one hour. It is tracked by a Kalman filter fed with races and with the best efforts found in training, which
only count as evidence that the athlete is at least that good. What is known about the level is kept apart
for each side: an effort that was not all-out says nothing about how much faster the athlete could be.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise

import numpy as np

REFERENCE_S = 3600.0  # the level is the speed held for one hour, definition
# Judgement: an effort under 12 min may not be all-out; only a confirmed, flat, unbroken test is read down to
# `MIN_TEST_S`.
MIN_EFFORT_S = 720
# Shortest race the athlete confirmed that is read as a test: the law holds from about six minutes on average
# (Emig and Peltonen 2020).
MIN_TEST_S = 360
GAMMA_PRIOR = (0.07, 0.025)  # mean: judgement; spread: replay of 2026-10
RACE_DISTANCES = {"5k": 5000.0, "10k": 10000.0, "half": 21097.5, "marathon": 42195.0}
# Speeds, in m/s, outside which a race time given by the athlete is refused as one no runner runs.
RACE_SPEED_RANGE = (1.5, 7.0)
STANDARD_TOLERANCE = 0.03  # Emig and Peltonen 2020
# Shortest road race an athlete may aim at: the first round distance no runner covers under `MIN_TEST_S`, the
# duration the law holds from, at the top of `RACE_SPEED_RANGE`.
ROAD_MIN_M = 3000.0

SIGMA_RACE = 0.02  # Hopkins 2001: 1.2 to 4.2 % from one race to the next
SIGMA_RACE_HILLY = 0.02  # judgement
SIGMA_RACE_BELOW = 0.05  # judgement
# Judgement at the top of solo time-trial retests: 1.5 % (Fisher 2017, 5 km), 2.0 and 3.3 % (Laursen 2007, 5 km and
# 1500 m), 1.8 % (McGawley 2017, 4 min).
SIGMA_EFFORT = 0.03
SIGMA_TEST = 0.02  # 1 to 2 % between two all-out tests of 4 and 5 minutes, Dabonneville et al. 2003, McGawley 2017
EFFORT_MARGIN = 0.005  # judgement
# Spread of a declared time or speed: judgement, from 3 to 4 % between amateur races (Hopkins and Hewson 2001).
SIGMA_DECLARED_RACE = 0.03
SIGMA_DECLARED_VMA = 0.05
DECLARED_MAX_AGE_DAYS = 730
# 0.1 to 0.3 %/sqrt(day), computed from Hopkins 2005 (0.1, elites) and Hopkins and Hewson 2001 (0.2 to 0.3, club
# runners); this value is in the upper half. A replay on seven flat races prefers 0.0010, at the edge of the grid tried
# and on the width of the ranges alone. Judgement.
DRIFT = 0.0035  # per sqrt(day)
MODEL_SD = 0.025  # race-day variability not captured by the level. Judgement
GAMMA_PAIR_DAYS = 400  # replay of 2026-10
GAMMA_PAIR_NOISE = 0.028  # two races at 2 % each, judgement
# The two ends of the 5 km to the marathon for a recreational runner, both above `MIN_EFFORT_S`. Judgement.
PROFILE_SHORT_S = 1200.0
PROFILE_LONG_S = 10800.0
# A gap between two race distances under this share is not told apart from the noise from one race to the next:
# top of 3 to 5 %, after Hopkins and Hewson 2001 (1.2 to 4.2 %).
PROFILE_MARGIN = 0.05
PROFILE_SD_Z = 1.0  # standard deviations the coefficient stays clear of the population value by, judgement
FLAT_CLIMB = 0.006  # metres climbed per metre run, replay of 2026-10
# Detraining and its return, group averages of the literature never checked on the athlete's history. A stop begins
# when the last seven days fall under the second share of the usual week, so that one jog in an empty fortnight
# counts for no more than it is, and costs from `STOP_GRACE_DAYS` on toward `STOP_MAX` with the time constant
# `STOP_TAU` in days (Coyle 1984, Zheng 2022: 8 to 16 %, 25 to 45 days). Shares and grace: judgement.
STOP_SHARE = (0.0, 0.2)
STOP_GRACE_DAYS = 4
STOP_MAX = 0.11
STOP_TAU = 36.0
# Reduced training: the last two weeks against the load the level rests on (Houmard 1990, McConell 1993), not the
# usual load, which sees a cut months later. A fast session in that time keeps the level (Hickson 1982 and 1985),
# for four weeks once the load is two thirds lighter (1.2 % lost without, McConell 1993). Losses: judgement.
REDUCED_SHARE = 0.7
REDUCED_RECENT_DAYS = 14
REDUCED_FAST_DAYS = 14
REDUCED_DEEP_SHARE = 0.35
REDUCED_DEEP_GRACE_DAYS = 28
REDUCED_WEEKLY = 0.001
REDUCED_DEEP_WEEKLY = 0.003
REDUCED_CAP = 0.04
# Back to `RESUME_SHARE` of the week before the loss, the loss returns with a time constant of half the days of the
# stop, or of `REGAIN_REDUCED_DAYS`. Judgement on Houston 1979, Joo 2018, Godfrey 2005, Lepers 2024, McConell 1993.
RESUME_SHARE = 0.5
REGAIN_STOP_DAYS = (7.0, 42.0)
REGAIN_REDUCED_DAYS = 10.0
REGAIN_CAP = 0.003
REGAIN_REST = 0.0005
# Training less than when the level was last shown, the athlete is taken to be no better than then. Judgement,
# checked on the replay of 2026-10 (same eight races out of nine inside the range).
# The hold comes in little by little between these two shares of that load: a taper or one light week must
# not close the fast side in a day.
FAST_HOLD_SHARE = (0.8, 1.0)
BAND_Z = 1.28  # 80 % interval of a normal law, definition
# The range shown is the likely one: half of the races fall inside it. Asked by the user on 2026-10-11, who found
# the 80 % one too wide to be of use.
SHOWN_Z = 0.674
# Narrowest range shown, faster and slower side. Judgement, report 02 section 1.2 E.
# Days after a race over which the spread of race days comes back around the time that was run. Judgement.
RACE_MEMORY_DAYS = 14
RANGE_FLOOR = {"5k": (0.03, 0.04), "10k": (0.035, 0.045), "half": (0.04, 0.06), "marathon": (0.045, 0.07)}
# Marathon. The athlete's own curve gives what they could run with the training for it. The weekly distance and
# the long runs each cost up to their share of the time while they fall short, on ramps so that one run growing a
# day older moves nothing at once; a first and a second marathon add theirs. Costs after Vickers and Vertosick 2016
# and Fokkema 2020, experience within the 0.5 to 3 % of the literature; ramps and spreads: judgement.
READY_WEEKLY_KM = (20.0, 70.0)
READY_LONG_KM = (20.0, 30.0)
READY_LONG_DAYS = (28.0, 84.0)
READY_LONG_RUNS = 2  # long runs it takes: one alone does not make a preparation
MARATHON_VOLUME_COST = 0.04
MARATHON_LONG_COST = 0.04
UNREADY_SD = 0.05
MARATHON_EXPERIENCE = (0.015, 0.0075)
# The half, for 80 to 90 minutes: the same reading, smaller costs. Fokkema 2020, Ogueta-Alday 2018; spread: judgement.
HALF_WEEKLY_KM = (15.0, 45.0)
HALF_LONG_KM = (12.0, 18.0)
HALF_VOLUME_COST = 0.015
HALF_LONG_COST = 0.01
HALF_UNREADY_SD = 0.015
# Fading out of the last weeks of the window the weekly distance is averaged over. Judgement.
VOLUME_DAYS = (42.0, 70.0)
PROJECTION_RUNS = 10
# Share of the one-hour speed per share of heart rate reserve: Nuuttila et al. 2025 (DOI 10.1007/s00421-025-05748-8)
PULSE_SLOPE = 1.365
PROJECTION_FLOOR = 0.55  # a wrist sensor that drops out must not lift one run by more than 1 / 0.55
PROJECTION_SPREAD = 0.35
EASY_SHARE = 0.83  # easy speed over the one-hour speed: Emig and Peltonen 2020 (DOI 10.1038/s41467-020-18737-6)
SIGMA_PROJECTED_BLIND = 0.15
SIGMA_HR_MAX_AGE = 0.08


def endurance_ratio(duration_s: float, gamma: float) -> float:
    """Sustainable speed at this duration relative to the one-hour speed."""
    return (1 - gamma * np.log(duration_s / 360.0)) / (1 - gamma * np.log(REFERENCE_S / 360.0))


def implied_level(speed: float, duration_s: float, gamma: float) -> float:
    """Level, the log of the one-hour speed, that a speed held for this duration shows.

    Args:
        speed: Flat-equivalent speed, m/s.
        duration_s: Seconds it was held.
        gamma: Endurance coefficient.

    Returns:
        The level.
    """
    return float(np.log(speed / endurance_ratio(duration_s, gamma)))


def race_time(level: float, distance_m: float, gamma: float) -> float:
    """Seconds the athlete at this level would take over a distance.

    Args:
        level: Log of the one-hour speed.
        distance_m: Metres.
        gamma: Endurance coefficient.

    Returns:
        The time, in seconds.
    """
    speed_1h = np.exp(level)
    duration = distance_m / speed_1h
    for _ in range(50):
        duration = distance_m / (speed_1h * endurance_ratio(duration, gamma))
    return float(duration)


def ramp(value: float, low: float, high: float) -> float:
    """Share of the way from low to high, held between 0 and 1; NaN stays NaN.

    Args:
        value: Value placed.
        low: Where the share is 0.
        high: Where the share is 1.

    Returns:
        The share.
    """
    x = float((value - low) / (high - low))
    if x != x:
        return x
    return min(1.0, max(0.0, x))


def long_run_support(runs: list[tuple[int, float]], long_km: tuple[float, float] = READY_LONG_KM) -> float:
    """How far the long runs still carry a race, from 0 to 1. runs: (days ago, km); long_km: what is long for it."""
    carried = sum(ramp(km, *long_km) * (1 - ramp(days, *READY_LONG_DAYS)) for days, km in runs)
    return min(1.0, carried / READY_LONG_RUNS)


def marathon_cost(weekly_km: float, long_run: float) -> float:
    """Share of the marathon time the weekly distance and the long runs lack.

    Args:
        weekly_km: What weekly_volume makes of the recent runs.
        long_run: What long_run_support makes of the recent runs.

    Returns:
        The share.
    """
    volume = MARATHON_VOLUME_COST * (1 - ramp(weekly_km, *READY_WEEKLY_KM))
    return volume + MARATHON_LONG_COST * (1 - long_run)


def marathon_experience(marathons_run: int) -> float:
    """Share of the time a first or a second marathon adds, nothing from the third."""
    return MARATHON_EXPERIENCE[marathons_run] if marathons_run < len(MARATHON_EXPERIENCE) else 0.0


def half_preparation(weekly_km: float, long_run: float) -> tuple[float, float]:
    """(share of the half marathon time the training lacks, how loosely it is known).

    Args:
        weekly_km: What weekly_volume makes of the recent runs.
        long_run: What long_run_support makes of the recent runs with `HALF_LONG_KM`.

    Returns:
        The cost and its standard deviation.
    """
    cost = HALF_VOLUME_COST * (1 - ramp(weekly_km, *HALF_WEEKLY_KM)) + HALF_LONG_COST * (1 - long_run)
    return cost, HALF_UNREADY_SD * cost / (HALF_VOLUME_COST + HALF_LONG_COST)


def weekly_volume(runs: list[tuple[int, float]]) -> float:
    """Weekly distance of the last weeks, the oldest ones fading out. runs: (days ago, km)."""
    weeks = (VOLUME_DAYS[0] + VOLUME_DAYS[1]) / 2 / 7
    return sum(km * (1 - ramp(days, *VOLUME_DAYS)) for days, km in runs) / weeks


def official_distance(distance_m: float) -> float:
    """Snap a measured distance to the standard race distance it most likely was."""
    for standard in RACE_DISTANCES.values():
        if abs(distance_m / standard - 1) < STANDARD_TOLERANCE:
            return standard
    return distance_m


def race_profile(distance_m: float) -> str:
    """The standard distance whose preparation a road race at another distance follows, the nearest in log distance.

    Read on the distance alone, never on the level of the day: the preparation of a race cannot switch from one
    morning to the next.
    """
    return min(RACE_DISTANCES, key=lambda name: abs(np.log(distance_m / RACE_DISTANCES[name])))


def log_interpolated(distance_m: float, nodes: dict[str, tuple[float, float]]) -> tuple[float, float]:
    """A pair given at standard distances, linear in log distance between the two around a distance.

    Args:
        distance_m: Metres.
        nodes: The pair at each standard distance.

    Returns:
        The pair; the one of the nearest end outside the standard distances.
    """
    points = sorted((RACE_DISTANCES[name], value) for name, value in nodes.items())
    if distance_m <= points[0][0]:
        return points[0][1]
    for (left, a), (right, b) in pairwise(points):
        if distance_m <= right:
            share = float(np.log(distance_m / left) / np.log(right / left))
            return a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share
    return points[-1][1]


def road_race_lack(distance_m: float, half: tuple[float, float], estimate: "MarathonEstimate") -> tuple[float, float]:
    """What the training lacks for a road race at another distance: (share of the time, how loosely it is known).

    Judgement: interpolated between the standard distances around it, nothing up to 10 km, the half's lack, and
    the marathon's preparation alone. Not `MarathonEstimate.experience`: that is the price of a first or second
    marathon, not of a 30 km.

    Args:
        distance_m: Metres.
        half: What `half_preparation` gives for the day.
        estimate: The marathon of the day.

    Returns:
        The cost and its spread.
    """
    nodes = {"5k": (0.0, 0.0), "10k": (0.0, 0.0), "half": half, "marathon": (estimate.cost, estimate.unsure)}
    return log_interpolated(distance_m, nodes)


@dataclass
class Effort:
    """Speeds held over some durations on one day, from a race or a training run."""

    day: int
    points: list[tuple[float, float]]  # (duration in s, flat-equivalent speed in m/s)
    race: bool = False
    confirmed: bool = False  # marked as a race by the athlete
    flat: bool = True
    activity_id: uuid.UUID | None = None
    maximal: set[float] = field(default_factory=set)  # durations whose heart rate shows an all-out effort
    interrupted: bool = False  # stopped long enough that a short race was not run at one go
    gap: dict[float, float] = field(default_factory=dict)
    run_speed: float | None = None
    hr_max_sd: float = 0.0
    # Share of the time missing preparation cost on the eve of a race; `estimate_gamma` never reads it.
    handicap: float = 0.0

    def best(self, gamma: float) -> tuple[float, float, float] | None:
        """(level, duration, speed) of the point that says most about the athlete."""
        levels = [(implied_level(v, d, gamma), d, v) for d, v in self.points if d >= MIN_EFFORT_S and v > 0]
        return max(levels) if levels else None

    def level(self, gamma: float) -> float | None:
        """Level shown by the point that says most about the athlete, None without a long enough one.

        Args:
            gamma: Endurance coefficient.

        Returns:
            The level, or None.
        """
        best = self.best(gamma)
        return best[0] if best else None

    def short_test(self, gamma: float) -> tuple[float, float, float] | None:
        """(level, duration, speed) of a confirmed flat race run at one go, too short for `best`.

        Args:
            gamma: Endurance coefficient.

        Returns:
            The point, or None when the effort is not such a test.
        """
        if not (self.race and self.confirmed and self.flat) or self.interrupted:
            return None
        points = [(d, v) for d, v in self.points if MIN_TEST_S <= d < MIN_EFFORT_S and v > 0]
        return max((implied_level(v, d, gamma), d, v) for d, v in points) if points else None

    @property
    def profiled(self) -> bool:
        """Whether the endurance coefficient reads this effort: a confirmed flat race the level reads too.

        A stop takes a short race out, never a long one: a feeding station does not spoil a marathon.
        """
        if not (self.race and self.confirmed and self.flat and self.points):
            return False
        duration = max(self.points)[0]
        return duration >= MIN_EFFORT_S or (duration >= MIN_TEST_S and not self.interrupted)


def project_level(
    runs: Sequence[Effort], gamma: float, lost_since: Sequence[float] | None = None
) -> tuple[float, float, float] | None:
    """Level the last training runs point to, each read at its heart rate, and its standard deviation.

    The window of each run that shows the highest level is carried up by what its heart rate lacked to be that of
    an all-out effort, and the runs are averaged by the inverse of their variance: one run near an all-out heart
    rate outweighs several easy ones. The spread is their weighted spread, never narrowed by their number: the
    error of the slope is the athlete's, and ten easy runs share it. Without a heart rate to read, the usual ratio
    of easy running to the one-hour speed. Each run counts for its level less what the losses took since it was
    run, with the same weights; without a heart rate, the median of the levels so aged.

    Args:
        runs: Training efforts up to the day, in day order.
        gamma: Endurance coefficient.
        lost_since: Level the losses took since each run, in the order of `runs`; None for none.

    Returns:
        (level, standard deviation, what the losses took off the level), or None without a run long enough to
        show a level.
    """
    since = [0.0] * len(runs) if lost_since is None else lost_since
    read = [(effort, lost) for effort, lost in zip(runs, since, strict=True) if effort.best(gamma) is not None]
    read = read[-PROJECTION_RUNS:]
    levels: list[float] = []
    sds: list[float] = []
    taken: list[float] = []
    hr_max_sd = 0.0
    for effort, lost in read:
        windows = [
            (implied_level(v, d, gamma), effort.gap[d])
            for d, v in effort.points
            if d >= MIN_EFFORT_S and v > 0 and d in effort.gap
        ]
        if not windows:
            continue
        value, gap = max(windows)
        levels.append(value - float(np.log(max(PROJECTION_FLOOR, 1 - PULSE_SLOPE * gap))))
        sds.append(float(np.hypot(SIGMA_EFFORT, PROJECTION_SPREAD * gap)))
        taken.append(lost)
        hr_max_sd = max(hr_max_sd, effort.hr_max_sd)
    if levels:
        weights = 1 / np.square(sds)
        sd = float(np.average(sds, weights=weights))
        worn = float(np.average(taken, weights=weights))
        return float(np.average(levels, weights=weights)) - worn, float(np.hypot(sd, hr_max_sd)), worn
    blind = [(effort.run_speed, lost) for effort, lost in read if effort.run_speed]
    if not blind:
        return None
    # Aged before the median: the slower runs after a stop already carry its loss, a raw median would count it twice.
    aged = float(np.median([speed * np.exp(-lost) for speed, lost in blind]))
    worn = float(np.log(float(np.median([speed for speed, _ in blind])) / aged))
    return float(np.log(aged / EASY_SHARE)), SIGMA_PROJECTED_BLIND, worn


@dataclass(frozen=True)
class Declaration:
    """A time or a speed the athlete gave: where the level starts from, never a reference effort."""

    day: int
    duration_s: float
    speed: float  # m/s
    sd: float
    marathon: bool = False


def declare(
    level: float, fast: float, slow: float, replaces: bool, declaration: Declaration, gamma: float, gamma_sd: float
) -> tuple[float, float, float, float]:
    """Level and its variances once a declaration is taken in, with the gain it had.

    A declaration that replaces the level is where it starts from. Otherwise the level moves only part of the way,
    and a slower declaration weighs no more than a disappointing race.

    Args:
        level: The level so far.
        fast: Variance of the faster side.
        slow: Variance of the slower side.
        replaces: Whether the declaration takes the place of the level, as `declaration_replaces` decides.
        declaration: What the athlete gave.
        gamma: Endurance coefficient.
        gamma_sd: Standard deviation of the endurance coefficient.

    Returns:
        (level, fast, slow, gain).
    """
    shown = implied_level(declaration.speed, declaration.duration_s, gamma)
    spread = profile_sd(declaration.duration_s, REFERENCE_S, gamma, gamma_sd)
    if replaces:
        variance = declaration.sd**2 + spread**2
        return shown, variance, variance, 1.0
    innovation = shown - level
    base = declaration.sd if innovation >= 0 else max(declaration.sd, SIGMA_RACE_BELOW)
    variance = base**2 + spread**2
    side = fast if innovation >= 0 else slow
    gain = side / (side + variance)
    return level + gain * innovation, fast * variance / (fast + variance), slow * variance / (slow + variance), gain


def declaration_replaces(
    declaration: Declaration, level: float, gamma: float, unplaced: bool, anchored: bool, replace_until: int
) -> bool:
    """Whether a declaration takes the place of the level instead of moving it part of the way.

    Until a race or an all-out effort anchors it, the level the runs hold is a floor, not an estimate: a declaration
    at or above it is where the level starts from, whatever its day. Below it, the runs showed more than the word.

    Args:
        declaration: What the athlete gave.
        level: The level the filter holds that day, never the projection.
        gamma: Endurance coefficient.
        unplaced: Whether nothing placed the level yet.
        anchored: Whether a race, even unconfirmed, an all-out effort, or a declaration of an earlier day or the same
            day placed the level.
        replace_until: Last day a declaration replaces what `early` read ahead, whatever it shows.

    Returns:
        True when the declaration replaces the level.
    """
    if unplaced and declaration.day <= replace_until:
        return True
    # A word never erases what was measured.
    if anchored:
        return False
    return implied_level(declaration.speed, declaration.duration_s, gamma) >= level


@dataclass
class DayLevel:
    """The level on one day, how far it is known on each side, and what it rests on."""

    day: int
    level: float
    sd: float  # how much better the athlete may be
    evidence_day: int | None = None
    evidence: Effort | None = None
    sd_slow: float | None = None  # how much worse
    declined: float = 0.0  # level detraining took away and neither a return nor a proof has given back
    aged: float = 0.0  # variance the slow side gained since the first day
    slow_duration: float | None = None  # duration of the effort the slow side rests on
    declared_shift: float = 0.0
    declared_durations: tuple[float, ...] = ()
    # Still the population constant: it is nobody's measure, so nothing drawn from it is shown or paces a session.
    generic: bool = False
    anchored: bool = False
    projected: bool = False
    held: float | None = None
    worn: float = 0.0  # what the losses since its runs took off the projection told, 0 when none is told

    def __post_init__(self) -> None:
        """Make the slow side as wide as the fast side when it is not given."""
        if self.sd_slow is None:
            self.sd_slow = self.sd

    @property
    def declared(self) -> bool:
        """Whether the level rests on what the athlete gave rather than on a reference effort."""
        return bool(self.declared_durations)


@dataclass
class LevelHistory:
    """The level of each day, with the endurance coefficient it was computed with."""

    gamma: float
    gamma_personal: bool
    days: list[DayLevel] = field(default_factory=list)
    gamma_sd: float = GAMMA_PRIOR[1]
    last_pair_day: int | None = None  # day of the latest race among the pairs `estimate_gamma` kept


def regain(lost_stopped: float, lost_reduced: float, stop_span: float) -> tuple[float, float]:
    """What comes back of each loss on one day of training resumed.

    The time constant of a stop is half its days, within `REGAIN_STOP_DAYS`. A day gives back `REGAIN_CAP` at most,
    shared so that both losses are back on the same day.

    Args:
        lost_stopped: Level lost to stops and not yet back.
        lost_reduced: Level lost to reduced training and not yet back.
        stop_span: Days of near rest the stop loss comes from.

    Returns:
        The part of each loss that comes back that day.
    """
    tau = min(REGAIN_STOP_DAYS[1], max(REGAIN_STOP_DAYS[0], stop_span / 2))
    back_stopped, back_reduced = lost_stopped / tau, lost_reduced / REGAIN_REDUCED_DAYS
    scale = min(1.0, REGAIN_CAP / (back_stopped + back_reduced))
    back_stopped, back_reduced = back_stopped * scale, back_reduced * scale
    if lost_stopped + lost_reduced - back_stopped - back_reduced < REGAIN_REST:
        return lost_stopped, lost_reduced
    return back_stopped, back_reduced


def run_filter(
    efforts: list[Effort],
    gamma: float,
    first_day: int,
    last_day: int,
    chronic_load: np.ndarray | None = None,
    daily_load: np.ndarray | None = None,
    gamma_sd: float = GAMMA_PRIOR[1],
    declared: Sequence[Declaration] = (),
    fast_days: np.ndarray | None = None,
) -> list[DayLevel]:
    """Level of each day from first_day to last_day, from the efforts, the declarations and the training load.

    The level holds as long as training goes on. It falls after some ten days of near rest, or slowly on a
    clearly reduced load without a fast session, and what was lost comes back once training is back to half of
    what it was. A lower load also widens the slow side of the range and holds the fast side at the level of the
    last showing.

    Args:
        efforts: Races and training efforts.
        gamma: Endurance coefficient.
        first_day: First day, as a date ordinal.
        last_day: Last day, as a date ordinal.
        chronic_load: Usual training load of each day, or None to leave detraining out.
        daily_load: Training load of each day.
        gamma_sd: Standard deviation of the endurance coefficient.
        declared: Times and speeds the athlete gave; one replaces the level as `declaration_replaces` decides, the
            others mix into it.
        fast_days: Whether each day held a fast session, read without the level; None reads none.

    Returns:
        The level of each day.
    """
    # The reference effort comes from the measurements alone: a declaration moves the level and would pick it.
    plain = (
        run_filter(efforts, gamma, first_day, last_day, chronic_load, daily_load, gamma_sd, fast_days=fast_days)
        if declared
        else None
    )
    by_day: dict[int, list[Effort]] = {}
    for effort in efforts:
        by_day.setdefault(effort.day, []).append(effort)
    early = [lv for e in sorted(efforts, key=lambda e: e.day)[:10] if (lv := e.level(gamma)) is not None]
    level = max(early) if early else float(np.log(3.0))
    fast = slow = 0.08**2
    # `early` reads efforts ahead: a declaration made by the first one's day replaces what they give, not mixes in.
    replace_until = min((e.day for e in efforts if e.level(gamma) is not None), default=last_day)
    unplaced = True
    anchored = False
    # Each run with what the losses had taken when it came in: it carries only what they took since.
    runs: list[tuple[Effort, float]] = []
    guess: tuple[float, float, float] | None = None
    said: tuple[float, ...] = ()
    shift = 0.0
    declared_by_day: dict[int, list[Declaration]] = {}
    for declaration in declared:
        declared_by_day.setdefault(declaration.day, []).append(declaration)
    earlier = sorted((d for d in declared if d.day < first_day), key=lambda d: d.day)
    for i, declaration in enumerate(earlier):
        if i:
            fast += DRIFT**2 * (declaration.day - earlier[i - 1].day)
            slow += DRIFT**2 * (declaration.day - earlier[i - 1].day)
        before = level
        replaces = declaration_replaces(declaration, level, gamma, unplaced, anchored, replace_until)
        level, fast, slow, _ = declare(level, fast, slow, replaces, declaration, gamma, gamma_sd)
        shift += level - before
        unplaced, anchored, said = False, True, (*said, declaration.duration_s)
    if earlier:
        fast += DRIFT**2 * (first_day - 1 - earlier[-1].day)
        slow += DRIFT**2 * (first_day - 1 - earlier[-1].day)
    reference_load = None  # load the level rests on
    shown_load = None  # usual load when the level was last shown
    load_now = load_before = 0.0
    stopped_days = 0.0
    stop_span = 0.0
    deep_days = 0
    usual_before: float | None = None
    lost_stopped = lost_reduced = 0.0
    declined = aged = 0.0
    # Everything the losses took, which neither a proof nor a return gives back: the projection alone reads it.
    taken = 0.0

    def projection() -> tuple[float, float, float] | None:
        return project_level([effort for effort, _ in runs], gamma, [taken - at for _, at in runs])

    evidence_day = None
    evidence = None
    slow_duration = None
    out = []
    for day in range(first_day, last_day + 1):
        fast += DRIFT**2
        slow += DRIFT**2
        aged += DRIFT**2
        if chronic_load is not None:
            i = day - first_day
            # The load of the day itself is left out of what an effort of that day is compared with: a race
            # is not the training that led to it.
            load_before, load_now = load_now if i else float(chronic_load[i]), float(chronic_load[i])
            if reference_load is None or load_now > reference_load:
                reference_load = load_now
            reduced = load_now < REDUCED_SHARE * reference_load
            idle = 0.0
            if daily_load is not None and i >= 7 and chronic_load[i - 7] > 0:
                week = float(daily_load[i - 6 : i + 1].sum()) / (7 * float(chronic_load[i - 7]))
                idle = 1 - ramp(week, *STOP_SHARE)
            stopped_days = stopped_days + idle if idle > 0 else 0.0
            if lost_stopped + lost_reduced == 0:
                usual_before = None
            if lost_stopped == 0 and idle == 0:
                stop_span = 0
            if idle > 0:
                stop_span = max(stop_span, stopped_days) if stopped_days > idle else stopped_days
                stop_span += 1
            recent = load_now
            if daily_load is not None:
                recent = float(daily_load[max(0, i - REDUCED_RECENT_DAYS + 1) : i + 1].mean())
            deep = recent < REDUCED_DEEP_SHARE * reference_load
            deep_days = deep_days + 1 if deep else 0
            step = weekly = 0.0
            if stopped_days > STOP_GRACE_DAYS:
                step = idle * (STOP_MAX - lost_stopped) / STOP_TAU
                lost_stopped += step
            elif idle == 0 and recent < REDUCED_SHARE * reference_load:
                kept = fast_days is not None and bool(fast_days[max(0, i - REDUCED_FAST_DAYS + 1) : i + 1].any())
                if kept:
                    weekly = REDUCED_WEEKLY if deep_days > REDUCED_DEEP_GRACE_DAYS else 0.0
                else:
                    weekly = REDUCED_DEEP_WEEKLY if deep else REDUCED_WEEKLY
                step = min(weekly / 7, REDUCED_CAP - lost_reduced)
                lost_reduced += step
            if step > 0:
                if usual_before is None:
                    usual_before = float(chronic_load[i - 7]) if i >= 7 else load_now
            elif (
                idle == 0
                and weekly == 0
                and usual_before is not None
                and daily_load is not None
                and i >= 6
                and float(daily_load[i - 6 : i + 1].sum()) >= RESUME_SHARE * 7 * usual_before
            ):
                back_stopped, back_reduced = regain(lost_stopped, lost_reduced, stop_span)
                lost_stopped -= back_stopped
                lost_reduced -= back_reduced
                step = -(back_stopped + back_reduced)
            level -= step
            declined += step
            taken += max(step, 0.0)
            if step > 0 and runs:
                guess = projection()
            if reduced or idle > 0:
                widening = DRIFT**2 * (1.0 if reduced else idle)
                slow += widening
                aged += widening
        for declaration in declared_by_day.get(day, []):
            # Never `evidence_day`: a progress is proved by a measurement, a declaration is no reference time.
            before = level
            replaces = declaration_replaces(declaration, level, gamma, unplaced, anchored, replace_until)
            level, fast, slow, gain = declare(level, fast, slow, replaces, declaration, gamma, gamma_sd)
            shift += level - before
            unplaced, anchored, said = False, True, (*said, declaration.duration_s)
            if reference_load is not None:
                reference_load = (1 - gain) * reference_load + gain * load_before
            shown_load = load_before if shown_load is None else (1 - gain) * shown_load + gain * load_before
            declined -= gain * (lost_stopped + lost_reduced)
            lost_stopped *= 1 - gain
            lost_reduced *= 1 - gain
        for effort in by_day.get(day, []):
            best = effort.best(gamma)
            short_test = best is None
            if short_test:
                best = effort.short_test(gamma)
            if best is None:
                continue
            value, duration, _ = best
            # Before the branches: a race or an all-out effort below the level anchors it too.
            anchored = anchored or effort.race or duration in effort.maximal
            if not effort.race:
                runs = [*runs, (effort, taken)][-PROJECTION_RUNS:]
                guess = projection()
            innovation = value - level
            race = effort.race and effort.confirmed
            if short_test:
                # Never a gain of 1: what was run over six minutes says less about the hour than an hour run, and
                # the endurance coefficient carries it to the hour with its own uncertainty.
                base = SIGMA_TEST if innovation >= 0 else SIGMA_RACE_BELOW
                sigma = float(np.hypot(base, profile_sd(duration, REFERENCE_S, gamma, gamma_sd)))
                side = fast if innovation >= 0 else slow
                gain = side / (side + sigma**2)
            elif race and innovation >= 0:
                # A time that was run is not out of reach: the level is at least what the race shows.
                sigma = SIGMA_RACE if effort.flat else SIGMA_RACE_HILLY
                gain = 1.0
            elif race and effort.flat:
                # What the preparation explains is no loss of level, and it never counts as a gain.
                innovation = min(0.0, innovation + effort.handicap)
                sigma = SIGMA_RACE_BELOW
                gain = slow / (slow + sigma**2)
            elif innovation <= EFFORT_MARGIN:
                # A training effort, a race the athlete has not confirmed, or a hilly one, never lowers the level:
                # hills and rough ground slow a race beyond what the gradient correction accounts for. It still
                # shows the athlete is at least that good, which limits how far below the level may be.
                shown = innovation**2 + SIGMA_EFFORT**2
                if shown < slow:
                    slow, slow_duration = shown, duration
                # Near the level, it also shows that today's training is enough to hold it.
                held = max(0.0, 1 + min(innovation, 0.0) / SIGMA_EFFORT)
                if reference_load is not None:
                    reference_load += held * (load_before - reference_load)
                continue
            elif duration in effort.maximal:
                sigma = SIGMA_EFFORT
                gain = fast / (fast + sigma**2)
            else:
                # Not all-out: the athlete is at least that good, and how much better is as unknown as before.
                sigma = None
                gain = 1.0
            level += gain * innovation
            shift *= 1 - gain
            unplaced = False
            if sigma is None:
                slow = min(slow, SIGMA_EFFORT**2)
            else:
                fast *= sigma**2 / (fast + sigma**2)
                slow *= sigma**2 / (slow + sigma**2)
            if reference_load is not None:
                reference_load = (1 - gain) * reference_load + gain * load_before
                shown_load = load_before if shown_load is None else (1 - gain) * shown_load + gain * load_before
            # What a proof showed is no loss under way: it never comes back as a regain, nor reads as a progress.
            declined -= gain * (lost_stopped + lost_reduced)
            lost_stopped *= 1 - gain
            lost_reduced *= 1 - gain
            if short_test:
                # Not what the level rests on: the ranges of the long races would be drawn from six minutes.
                continue
            evidence_day = day
            evidence = effort
            slow_duration = duration
        better = float(np.sqrt(fast))
        if shown_load:
            # Training less than when the level was last shown, the athlete is taken to be no better than then.
            held = 1 - ramp(load_now / shown_load, *FAST_HOLD_SHARE)
            better -= held * max(0.0, better - (lost_stopped + lost_reduced) / BAND_Z)
        slower = float(np.sqrt(slow))
        told = float(level)
        projected = False
        worn = 0.0
        if not anchored and guess is not None and guess[0] > level:
            # Never enters the state of the filter: the runs that come next can bring the projection down.
            told, better, worn = guess
            slower = min(better, max(SIGMA_EFFORT, (told - level) / BAND_Z))
            projected = True
        reference = evidence_day, evidence, slow_duration
        if plain is not None and plain[day - first_day].evidence_day is not None:
            measured = plain[day - first_day]
            reference = measured.evidence_day, measured.evidence, measured.slow_duration
        out.append(
            DayLevel(
                day,
                told,
                better,
                reference[0],
                reference[1],
                slower,
                declined,
                aged,
                reference[2],
                declared_durations=() if reference[0] is not None else said,
                declared_shift=shift,
                generic=not early and unplaced,
                anchored=anchored,
                projected=projected,
                held=float(level),
                worn=worn,
            )
        )
    return out


def estimate_gamma(efforts: list[Effort]) -> tuple[float, bool, float, int | None]:
    """Endurance coefficient from pairs of races of clearly different durations, pulled towards the population value.

    Only flat races the athlete confirmed are used: a detected race may not have been all-out, and a hilly one
    is slow for reasons that have nothing to do with endurance.

    Args:
        efforts: Races and training efforts.

    Returns:
        The coefficient, whether races moved it, its standard deviation, and the day of the latest race among the
        pairs kept, None without a pair.
    """
    races = sorted((e for e in efforts if e.profiled), key=lambda e: e.day)
    mean, sd = GAMMA_PRIOR
    weight_sum = 1 / sd**2
    value_sum = mean / sd**2
    pairs = 0
    last_day: int | None = None
    for i, first in enumerate(races):
        for second in races[i + 1 :]:
            if second.day - first.day > GAMMA_PAIR_DAYS:
                break
            (t1, v1), (t2, v2) = max(first.points), max(second.points)
            if t1 > t2:
                t1, v1, t2, v2 = t2, v2, t1, v1
            if t2 < 2 * t1:
                continue
            a, b = np.log(t1 / 360.0), np.log(t2 / 360.0)
            ratio = v2 / v1
            gamma = (1 - ratio) / (b - ratio * a)
            if not 0.0 < gamma < 0.2:
                continue
            # The level drifts between the two races, so a pair far apart says less.
            pair_sd = float(np.hypot(GAMMA_PAIR_NOISE, DRIFT * np.sqrt(second.day - first.day))) / (b - a)
            weight_sum += 1 / pair_sd**2
            value_sum += gamma / pair_sd**2
            pairs += 1
            last_day = second.day if last_day is None else max(last_day, second.day)
    return float(value_sum / weight_sum), pairs > 0, float(1 / np.sqrt(weight_sum)), last_day


def track_level(
    efforts: list[Effort],
    first_day: int,
    last_day: int,
    chronic_load: np.ndarray | None = None,
    daily_load: np.ndarray | None = None,
    declared: Sequence[Declaration] = (),
    fast_days: np.ndarray | None = None,
) -> LevelHistory:
    """Level of each day from first_day to last_day, with the endurance coefficient of all the races.

    Args:
        efforts: Races and training efforts.
        first_day: First day, as a date ordinal.
        last_day: Last day, as a date ordinal.
        chronic_load: Usual training load of each day, or None to leave detraining out.
        daily_load: Training load of each day.
        declared: Times and speeds the athlete gave; the endurance coefficient never reads them.
        fast_days: Whether each day held a fast session, read without the level.

    Returns:
        The levels and the coefficient.
    """
    gamma, personal, gamma_sd, pair_day = estimate_gamma(efforts)
    days = run_filter(
        efforts, gamma, first_day, last_day, chronic_load, daily_load, gamma_sd, declared, fast_days=fast_days
    )
    return LevelHistory(gamma, personal, days, gamma_sd, pair_day)


def track_level_as_known(
    efforts: list[Effort],
    first_day: int,
    last_day: int,
    chronic_load: np.ndarray | None = None,
    daily_load: np.ndarray | None = None,
    declared: Sequence[Declaration] = (),
    fast_days: np.ndarray | None = None,
) -> list[tuple[DayLevel, LevelHistory]]:
    """The level of each day as it stood that day, with the endurance coefficient the races run until then gave.

    track_level reads the whole history with today's coefficient, which redraws the past after each race.
    """
    turns = sorted({e.day for e in efforts if e.profiled and first_day < e.day <= last_day})
    out: list[tuple[DayLevel, LevelHistory]] = []
    for start, end in zip([first_day, *turns], [*(day - 1 for day in turns), last_day], strict=True):
        n = end - first_day + 1
        levels = track_level(
            [e for e in efforts if e.day <= end],
            first_day,
            end,
            None if chronic_load is None else chronic_load[:n],
            None if daily_load is None else daily_load[:n],
            [d for d in declared if d.day <= end],
            None if fast_days is None else fast_days[:n],
        )
        view = LevelHistory(levels.gamma, levels.gamma_personal, [], levels.gamma_sd, levels.last_pair_day)
        out += [(day_level, view) for day_level in levels.days[start - first_day :]]
    return out


def long_end_strong(history: LevelHistory, day: int) -> bool:
    """Whether the athlete's own races show them keeping their speed over long durations clearly better than usual.

    Freshness is counted to the Monday of the week of `day`, so that a session given on Monday does not change
    on Thursday.

    Args:
        history: Endurance coefficient, its spread, and the day of the latest race it was drawn from.
        day: Day the verdict is for, as a date ordinal.

    Returns:
        Whether the profile is personal, recent, clearly flatter than the population one, and clear of it by its
        own uncertainty.
    """
    if not history.gamma_personal or history.last_pair_day is None:
        return False
    week_monday = day - date.fromordinal(day).weekday()
    if week_monday - history.last_pair_day > GAMMA_PAIR_DAYS:
        return False

    def kept(gamma: float) -> float:
        return endurance_ratio(PROFILE_LONG_S, gamma) / endurance_ratio(PROFILE_SHORT_S, gamma)

    if kept(history.gamma) < (1 + PROFILE_MARGIN) * kept(GAMMA_PRIOR[0]):
        return False
    return bool(history.gamma + PROFILE_SD_Z * history.gamma_sd <= GAMMA_PRIOR[0])


def profile_sd(duration_s: float, reference_s: float, gamma: float, gamma_sd: float) -> float:
    """What the uncertainty on the endurance coefficient adds to a prediction, in log time.

    Nothing at the duration of the effort the level comes from, more and more away from it.
    """
    a, b = np.log(duration_s / 360.0), np.log(reference_s / 360.0)
    return float(abs(a / (1 - gamma * a) - b / (1 - gamma * b)) * gamma_sd)


def interval(
    seconds: float,
    sd: float,
    sd_slow: float | None = None,
    extra_sd: float = 0.0,
    floor: tuple[float, float] = (0.0, 0.0),
    extra_slow: float | None = None,
) -> tuple[float, float]:
    """80 % interval around a predicted time. extra_slow: what is added on the slow side when it is not extra_sd."""
    extra_slow = extra_sd if extra_slow is None else extra_slow
    fast = float(np.sqrt(sd**2 + extra_sd**2 + MODEL_SD**2))
    slow = float(np.sqrt((sd if sd_slow is None else sd_slow) ** 2 + extra_slow**2 + MODEL_SD**2))
    low = min(float(np.exp(-BAND_Z * fast)), 1 - floor[0])
    high = max(float(np.exp(BAND_Z * slow)), 1 + floor[1])
    return seconds * low, seconds * high


def shown_range(seconds: float, low: float, high: float) -> tuple[float, float]:
    """The likely range inside an 80 % one. A bound resting on the estimate stays on it."""
    share = SHOWN_Z / BAND_Z
    return seconds * (low / seconds) ** share, seconds * (high / seconds) ** share


def proven_time(
    seconds: float, then: DayLevel, now: DayLevel, slack: float = 0.0, spread: float = 0.0, z: float = BAND_Z
) -> float:
    """Slowest time the athlete may be worth over a distance raced in `seconds`.

    On the day of the race it is that very time: what was run cannot be out of reach. Over the next days the
    spread of race days comes back around it, then detraining and drift may have cost something.

    Args:
        seconds: Time of the race.
        then: Level on the day of the race.
        now: Level on the day the bound is for.
        slack: What else may have been lost since, as a share.
        spread: What else may have been lost since, as a standard deviation.
        z: Width of the range it bounds.

    Returns:
        The slowest time, in seconds.
    """
    again = MODEL_SD**2 * ramp(now.day - then.day, 0, RACE_MEMORY_DAYS)
    variance = again + now.aged - then.aged + spread**2
    # A race run in a hollow that was made up since still bounds the time: a return promises no better.
    lost = max(0.0, now.declined - then.declined)
    return seconds * float(np.exp(lost + slack + z * np.sqrt(variance)))


def reference_duration(day_level: DayLevel, gamma: float) -> float:
    """Duration of the effort the level rests on, one hour without one.

    Args:
        day_level: Level of the day.
        gamma: Endurance coefficient.

    Returns:
        The duration, in seconds.
    """
    best = day_level.evidence.best(gamma) if day_level.evidence else None
    return best[1] if best else REFERENCE_S


def declared_profile_sd(day_level: DayLevel, seconds: float, history: LevelHistory) -> float:
    """What the endurance coefficient adds to a range carried from a declared duration, the widest of them.

    The coefficient's error is one and the same from the declared duration to the one predicted: it does not add
    up in quadrature through the hour. The leg from the declared duration to the hour is already in the variance
    of the level (`declare`), so only the rest is added here. Zero once the athlete's races give the coefficient.

    Args:
        day_level: Level of the day.
        seconds: Duration predicted.
        history: Endurance coefficient and its spread.

    Returns:
        A standard deviation in log time, 0 without a declaration.
    """
    if history.gamma_personal:
        return 0.0
    widest = 0.0
    for duration in day_level.declared_durations:
        along = profile_sd(seconds, duration, history.gamma, history.gamma_sd)
        held = profile_sd(duration, REFERENCE_S, history.gamma, history.gamma_sd)
        widest = max(widest, float(np.sqrt(max(along**2 - held**2, 0.0))))
    return widest


def profile_extras(day_level: DayLevel, seconds: float, history: LevelHistory) -> tuple[float, float]:
    """What the endurance profile adds to each side of a range: (fast, slow)."""
    reference = reference_duration(day_level, history.gamma)
    fast = profile_sd(seconds, reference, history.gamma, history.gamma_sd)
    slow = profile_sd(seconds, day_level.slow_duration or reference, history.gamma, history.gamma_sd)
    declared = declared_profile_sd(day_level, seconds, history)
    fast = max(fast, declared)
    if day_level.slow_duration is None:
        slow = max(slow, declared)
    return fast, slow


def race_prediction(
    day_level: DayLevel, name: str, history: LevelHistory, cost: float = 0.0, unsure: float = 0.0
) -> tuple[float, float, float]:
    """(seconds, low, high) for a standard distance up to the half marathon. See marathon for the longest.

    Args:
        day_level: Level of the day.
        name: The distance.
        history: Endurance coefficient and its spread.
        cost: Share of the time the training lacks for the distance, as half_preparation gives it.
        unsure: How loosely that cost is known.

    Returns:
        The time and its range, in seconds.
    """
    return race_prediction_over(day_level, RACE_DISTANCES[name], RANGE_FLOOR[name], history, cost, unsure)


def race_prediction_over(
    day_level: DayLevel,
    distance_m: float,
    floor: tuple[float, float],
    history: LevelHistory,
    cost: float = 0.0,
    unsure: float = 0.0,
) -> tuple[float, float, float]:
    """(seconds, low, high) over a distance in metres, the body `race_prediction` gives a name's metres to.

    Args:
        day_level: Level of the day.
        distance_m: Metres.
        floor: Narrowest range, faster and slower side.
        history: Endurance coefficient and its spread.
        cost: Share of the time the training lacks for the distance.
        unsure: How loosely that cost is known.

    Returns:
        The time and its range, in seconds.
    """
    own = race_time(day_level.level, distance_m, history.gamma)
    seconds = own * float(np.exp(cost))
    fast, slow = profile_extras(day_level, own, history)
    low, high = interval(
        seconds,
        day_level.sd,
        day_level.sd_slow,
        float(np.hypot(fast, unsure)),
        floor,
        extra_slow=float(np.hypot(slow, unsure)),
    )
    return seconds, low, high


def road_race(
    day_level: DayLevel,
    distance_m: float,
    history: LevelHistory,
    half: tuple[float, float],
    estimate: "MarathonEstimate",
) -> tuple[float, float, float]:
    """(seconds, low, high) of a road race at another distance than the standard ones.

    Its cost and its floor are interpolated between the standard distances around it (`road_race_lack`), the
    5 km floor below 5 km. No bound from a race already run: that one exists by name only.

    Args:
        day_level: Level of the day.
        distance_m: Metres.
        history: Endurance coefficient and its spread.
        half: What `half_preparation` gives for the day.
        estimate: The marathon of the day.

    Returns:
        The time and its range, in seconds.
    """
    floor = log_interpolated(distance_m, RANGE_FLOOR)
    return race_prediction_over(day_level, distance_m, floor, history, *road_race_lack(distance_m, half, estimate))


@dataclass
class MarathonEstimate:
    """Predicted marathon time and range, with how far the training supports the distance."""

    seconds: float
    low: float
    high: float
    supported: bool
    parts: dict[str, float]
    readiness: float = 1.0  # how far the training supports the distance, from 0 to 1
    cost: float = 0.0  # share of the time the lack of preparation costs
    unsure: float = 0.0  # how loosely that cost is known
    experience: float = 0.0  # share of the time a first or a second marathon adds, apart from `cost`
    marathons_run: int = 0

    @property
    def lack(self) -> tuple[float, float]:
        """(share of the time the preparation and the experience cost, how loosely it is known)."""
        return self.cost + self.experience, float(np.hypot(self.unsure, self.experience))


def marathon(
    day_level: DayLevel, history: LevelHistory, weekly_km: float, long_run: float, marathons_run: int
) -> MarathonEstimate:
    """The athlete's own curve, slowed by what the training lacks for the distance and by a first or second one.

    Args:
        day_level: Level of the day.
        history: Endurance coefficient and its spread.
        weekly_km: What weekly_volume makes of the recent runs.
        long_run: What long_run_support makes of the recent runs.
        marathons_run: Marathons run up to the day.

    Returns:
        The estimate.
    """
    own = race_time(day_level.level, RACE_DISTANCES["marathon"], history.gamma)
    cost = marathon_cost(weekly_km, long_run)
    readiness = 1 - cost / (MARATHON_VOLUME_COST + MARATHON_LONG_COST)
    unsure = UNREADY_SD * (1 - readiness)
    experience = marathon_experience(marathons_run)
    seconds = own * float(np.exp(cost + experience))
    fast, slow = profile_extras(day_level, own, history)
    spread = float(np.hypot(unsure, experience))
    low, high = interval(
        seconds,
        day_level.sd,
        day_level.sd_slow,
        float(np.hypot(fast, spread)),
        RANGE_FLOOR["marathon"],
        extra_slow=float(np.hypot(slow, spread)),
    )
    return MarathonEstimate(
        seconds, low, high, readiness >= 0.5, {"own": own}, readiness, cost, unsure, experience, marathons_run
    )
