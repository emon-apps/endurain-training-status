"""Training status of an athlete, computed from analysed activities and daily health markers."""

import uuid
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

import numpy as np

from . import analysis, hrspeed, predict
from . import load as load_model
from .hrspeed import HrSpeedModel, SteadyBlock, fit
from .load import Athlete
from .signal import robust_line

# Usual convention; no primary source was found for 42 and 7 days.
LONG_TAU = 42
SHORT_TAU = 7
BAND_Z = predict.BAND_Z
# Judgement from here on, unless a line says otherwise.
MODEL_WINDOW_DAYS = 90
TYPICAL_WINDOW_DAYS = 180
# Share of the heart rate reserve assumed for a session without heart rate whose sport has none within
# TYPICAL_WINDOW_DAYS. Judgement, checked on 2026-12-07 against the 1,553 heart-rate sessions of one athlete
# (sessions, median assumed / measured load, share within 40 % of it): swimming 6, 1.05, 100 %; cycling 251,
# 1.00, 86 %; running 1,079, 0.88, 83 %; strength 62, 1.02, 77 %; hiking 9, 1.17, 56 %; walking 26, 1.19, 54 %;
# other 120, 1.11, 29 %. A single 0.50 for every sport came within 40 % for 34 %.
ASSUMED_RESERVE = {"running": 0.65, "cycling": 0.65, "swimming": 0.65, "rowing": 0.65, "cross_country_skiing": 0.65}
ASSUMED_RESERVE_OTHER = 0.40
INDEX_FRACTION = 0.59  # easy running; 130 bpm for the athlete the module was tuned on
INDEX_NEAR = 0.07  # only running done this close to it counts
INDEX_WINDOW_DAYS = 42  # only counts the days measured, shown beside the estimate
INDEX_HOLD_DAYS = 91  # days the easy pace is held without a measured run, the user's choice of 2026-12-07
# Easy runs read back to `INDEX_FRACTION` for the endurance pace, the last ones and at least this many: the replay
# of research/audit/niveau-depuis-footings, 2026-12-07.
ENDURANCE_RUNS = 10
ENDURANCE_MIN_RUNS = 3
# Training efforts listed under the predictions: how recent, how close to the level, how many.
KEY_SESSION_DAYS = 56
KEY_SESSION_MARGIN = 0.06
KEY_SESSION_MAX = 5
DEFAULT_HR_REST = 50.0
LT2_DEFAULT = 0.87
LT1_DEFAULT = 0.72  # share of the heart rate reserve, a usual default, not measured on the athlete
EASY_HR_MARGIN = 5  # beats either side of a default easy threshold, shown as a range
BALANCE_DAYS = 28
USUAL_BLOCKS = 3  # four-week blocks before the current one needed to say what is usual
USUAL_BLOCKS_MAX = 13  # and the most that are read: a year
# Share faster than the 30-minute speed from which a second of fast running counts in full. Below, it counts
# in proportion, so that a tempo a little too fast weighs little. Judgement.
FAST_FULL_GAIN = 0.10
# Shares of easy load that word the split once the athlete has given the easy threshold. Judgement.
MOSTLY_EASY = 0.80
MUCH_SUSTAINED = 0.60
FAST_SESSION_METRES = 60.0  # gained on the 30-minute speed for a run to count as a fast session, judgement
# Status rules. Judgement, none of these is published.
# Last seven days over the weekly mean of the four weeks before. Calibrated on a replay from 2025-09 to 2026-10
# to be passed about 10 % and 18 % of days, as the former rules were.
LOAD_HIGH = 1.55
LOAD_LOW = 0.65
LOAD_VERY_LOW = 0.3
VERY_LOW_DAYS = 14
TREND_UP = 0.05  # change of the usual load in four weeks
TREND_DOWN = -0.10
IDLE_DAYS = 14
BREAK_DAYS = 10
MIN_HISTORY_DAYS = 42
SUBMAXIMAL_MARGIN = 5  # beats under the expected heart rate below which an effort was not all-out
# Share of the time stopped from which a run was not run at one go: neither a hard session nor a short test.
# Judgement.
INTERRUPTED_SHARE = 0.03
REFERENCE_MAX_AGE = 42  # days after which a reference effort no longer proves progress
PROGRESS_DAYS = 42
LEVEL_STEP = 0.005  # change of the level that counts as a move, judgement
HOLD_DAYS = 3  # days a new status must last before it replaces the one shown
ALERT_CLEAR_DAYS = 2
REPLAY_DAYS = 30
ALERTS = ("possible_illness", "strain_signals")
STRAP_SHARE_HIGH = 0.5  # share of the load measured with a chest strap for the data to count as reliable
SLEEP_DEFICIT_S = 2700
SLEEP_SHORT_S = 7 * 3600
FATIGUE_HIGH = 4
FATIGUE_DAYS = 3
# Usual HRV range: mean and one standard deviation of the nights, in logarithm. A compromise measured on a
# replay of 2026-06 to 2026-10, not a validated threshold.
HRV_BASE_NIGHTS = 60
HRV_MIN_NIGHTS = 14
HRV_BAND_SD = 1.0
ILLNESS_LOOKBACK_DAYS = 90
ENDURANCE_SPORTS = {"running", "cycling", "walking", "hiking", "swimming", "rowing", "cross_country_skiing"}


@dataclass
class Activity:
    """One analysed activity as the status reads it, with what the computation fills in."""

    activity_id: uuid.UUID
    day: date
    name: str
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
    hr_seconds: dict[int, int]
    gap_seconds: dict[int, int]
    efforts: dict[int, float]
    blocks: list[list[float]]
    hr_flags: dict[str, int] = field(default_factory=dict)
    speed_flags: dict[str, int] = field(default_factory=dict)
    is_race: bool | None = None
    fast_seconds: dict[int, int] = field(default_factory=dict)
    repetition_seconds: float = 0.0  # of the repetitions the watch labelled
    effort_hr: dict[int, float] = field(default_factory=dict)
    # Filled in by the computation
    trimp: float = 0.0
    method: str = "typical"
    uncertainty: float = 0.4
    hard: bool = False
    race: bool = False
    ignored: bool = False  # set by the athlete: not to be used as a reference effort
    source: str | None = None  # recording the activity comes from, shared by the segments of a multisport file
    start: datetime | None = None
    rpe: float | None = None  # the athlete's rating, 1 to 10


def day_order(a: Activity) -> tuple[date, bool, datetime | None, str]:
    """Sort key that puts the activities of one day in the order they were run.

    Args:
        a: The activity.

    Returns:
        The key.
    """
    return (a.day, a.start is None, a.start, str(a.activity_id))


@dataclass
class HealthDay:
    """Health markers recorded for one day."""

    day: date
    resting_hr: float | None = None
    hrv: float | None = None
    sleep_seconds: float | None = None
    fatigue: int | None = None


def rolling_median(by_day: dict[date, float], day: date, window: int, minimum: int = 3) -> float | None:
    """Median of the values of the window days before a day, None with fewer than minimum of them.

    Args:
        by_day: Values by day.
        day: Day the window ends before.
        window: Days in the window.
        minimum: Fewest values needed.

    Returns:
        The median, or None.
    """
    values = [by_day[d] for i in range(1, window + 1) if (d := day - timedelta(days=i)) in by_day]
    return float(np.median(values)) if len(values) >= minimum else None


def trimp_from_histogram(hr_seconds: dict[int, int], athlete: Athlete) -> float:
    """Training load of the seconds spent at each heart rate.

    Args:
        hr_seconds: Seconds at each heart rate.
        athlete: Heart rate anchors.

    Returns:
        The load.
    """
    if not hr_seconds:
        return 0.0
    bpm = np.array(list(hr_seconds.keys()), dtype=float)
    seconds = np.array(list(hr_seconds.values()), dtype=float)
    rate = load_model.trimp_rate(load_model.reserve_fraction(bpm, athlete), athlete.sex)
    return float((rate * seconds).sum() / 60.0)


def share_above(hr_seconds: dict[int, int], bpm: float) -> float:
    """Share of the time spent above a heart rate.

    Args:
        hr_seconds: Seconds at each heart rate.
        bpm: The heart rate.

    Returns:
        The share, 0 without any time.
    """
    total = sum(hr_seconds.values())
    return sum(s for b, s in hr_seconds.items() if b > bpm) / total if total else 0.0


def mean_hr(hr_seconds: dict[int, int]) -> float | None:
    """Mean heart rate, None without any.

    Args:
        hr_seconds: Seconds at each heart rate.

    Returns:
        The mean, or None.
    """
    total = sum(hr_seconds.values())
    return sum(b * s for b, s in hr_seconds.items()) / total if total else None


def weighted_median(hr_seconds: dict[int, int]) -> float | None:
    """Median heart rate over the time, None without any.

    Args:
        hr_seconds: Seconds at each heart rate.

    Returns:
        The median, or None.
    """
    if not hr_seconds:
        return None
    items = sorted(hr_seconds.items())
    half = sum(s for _, s in items) / 2
    running = 0
    for bpm, seconds in items:
        running += seconds
        if running >= half:
            return float(bpm)
    return float(items[-1][0])


def sustained_max(hr_seconds: dict[int, int], seconds: int = 20) -> int | None:
    """Highest heart rate held for a meaningful time, ignoring isolated spikes."""
    running = 0
    for bpm in sorted(hr_seconds, reverse=True):
        running += hr_seconds[bpm]
        if running >= seconds:
            return bpm
    return None


def race_hr_offset(minutes: float) -> float:
    """Beats to add to the heart rate of an all-out effort of this length to get the one-hour heart rate."""
    return float(np.interp(minutes, [20, 45, 60, 100, 180], [-5, -2, 0, 3, 12]))


def hard_threshold(minutes: float) -> float:
    """Reserve fraction above which a whole run counts as near maximal; lower for very long efforts."""
    return float(np.interp(minutes, [90, 150], [0.84, 0.78]))


def strain_reasons(recovery: dict[str, Any]) -> list[str]:
    """Recovery markers that are off. The status and the recovery summary both read this list."""
    out = []
    if recovery["hrv"] and recovery["hrv"]["below"]:
        out.append("hrv_below_range")
    if recovery["resting_hr"] and recovery["resting_hr"]["elevated"]:
        out.append("resting_hr_elevated")
    if recovery["fatigue"] and recovery["fatigue"]["high"]:
        out.append("fatigue_reported")
    if recovery["sleep"] and recovery["sleep"]["below_usual"]:
        out.append("sleep_below_usual")
    # A high HRV alone is no sign of fatigue. It only counts next to another marker.
    if out and recovery["hrv"] and recovery["hrv"]["above"]:
        out.insert(0, "hrv_above_range")
    return out


def unusual_markers(recovery: dict[str, Any]) -> list[str]:
    """Recovery markers to point out: those off, and the resting heart rate under an illness alert.

    Args:
        recovery: Recovery markers of the day.

    Returns:
        The names of the markers.
    """
    names = {
        "hrv_below_range": "hrv",
        "hrv_above_range": "hrv",
        "resting_hr_elevated": "resting_hr",
        "fatigue_reported": "fatigue",
        "sleep_below_usual": "sleep",
    }
    out = [names[reason] for reason in strain_reasons(recovery)]
    if recovery["resting_hr"] and recovery["resting_hr"]["acute"] and "resting_hr" not in out:
        out.append("resting_hr")
    return out


def held_status(codes: list[str]) -> str:
    """Status to show after a run of daily raw statuses, oldest first.

    A new one must last HOLD_DAYS to replace the one shown. Alerts show at once and leave after ALERT_CLEAR_DAYS
    days without any. A declared pause comes and goes at once: the athlete said so.
    """
    shown = codes[0]
    previous = None
    streak = calm = 0
    for code in codes:
        streak = streak + 1 if code == previous else 1
        calm = 0 if code in ALERTS else calm + 1
        previous = code
        if code in ALERTS or shown in ("insufficient_data", "paused") or code in ("insufficient_data", "paused"):
            shown = code
        elif shown in ALERTS:
            if calm >= ALERT_CLEAR_DAYS:
                shown = code
        elif streak >= HOLD_DAYS:
            shown = code
    return shown


def reference_age(levels: list[predict.DayLevel]) -> int | None:
    """Days since the last effort that set the level."""
    now = levels[-1]
    return None if now.evidence_day is None else now.day - now.evidence_day


def measured_change(now: predict.DayLevel, before: predict.DayLevel) -> float:
    """Change of the level from one day to another, without what the declarations moved.

    A progress is proved by a measurement: what a declaration moved never reads as one, and neither does a
    measurement that only brings back what a declaration took down.

    Args:
        now: The later day.
        before: The earlier day.

    Returns:
        The change, in log speed.
    """
    # A projection is an estimate, not a measurement: from or to one, the change is read on what the filter holds on
    # both days, so a projection that starts or ends is no change.
    now_level, before_level = now.level, before.level
    if now.projected != before.projected:
        now_level = now.level if now.held is None else now.held
        before_level = before.level if before.held is None else before.held
    return min(
        now_level - before_level,
        (now_level - now.declared_shift) - (before_level - before.declared_shift),
    )


def measured_rise(now: predict.DayLevel, before: predict.DayLevel) -> bool:
    """Whether the level rose from one day to another by more than it is known to, without the declarations.

    What detraining took and the return of training gave back is no progress: the losses are added back, those the
    filter holds, or when both days show a projection, those its runs carry.

    Args:
        now: The later day.
        before: The earlier day.

    Returns:
        Whether the rise is larger than the slow side of the level.
    """
    rise = measured_change(now, before)
    if now.projected and before.projected:
        rise += now.worn - before.worn
    else:
        rise += now.declined - before.declined
    return rise > (now.sd if now.sd_slow is None else now.sd_slow)


def level_verdict(levels: list[predict.DayLevel]) -> dict[str, Any]:
    """The level in words: uncertain without a recent reference effort, else rising or stable."""
    age = reference_age(levels)
    if age is None or age > REFERENCE_MAX_AGE:
        return {"code": "uncertain", "weeks": None if age is None else age // 7}
    now = levels[-1]
    before = levels[max(0, len(levels) - 1 - PROGRESS_DAYS)]
    # A rise from the population constant would be read off nobody's level.
    if not before.generic and measured_rise(now, before):
        return {"code": "rising", "weeks": PROGRESS_DAYS // 7}
    held = 0
    for day_level in reversed(levels):
        if abs(day_level.level - now.level) > LEVEL_STEP:
            break
        held += 1
    return {"code": "stable", "weeks": held // 7}


def index_ended(points: list[dict[str, Any]], today: date) -> bool:
    """Whether the easy pace has points but none today, no run having been measured for `INDEX_HOLD_DAYS`.

    Args:
        points: Days served by `StatusComputation.fitness_index`.
        today: Day the status is for.

    Returns:
        True when the series stopped before today.
    """
    return bool(points) and points[-1]["day"] != today


def reserve_speed_share(fraction: float) -> float:
    """Share of the one-hour speed held at a share of the heart rate reserve, along `predict.PULSE_SLOPE`.

    Args:
        fraction: Share of the heart rate reserve.

    Returns:
        The share, kept between `predict.PROJECTION_FLOOR` and one so that a sensor dropping out cannot run away.
    """
    return min(max(1 - predict.PULSE_SLOPE * (LT2_DEFAULT - fraction), predict.PROJECTION_FLOOR), 1.0)


def endurance_range(
    level: float | None, measured: float | None, pulse: float | None, usual_pace: float | None
) -> tuple[float, float] | None:
    """Slow and fast ends of the endurance pace, from the first source there is.

    Args:
        level: Level of today, None while it is not known.
        measured: Easy speed `StatusComputation.fitness_index` serves for today.
        pulse: Easy speed `StatusComputation.pulse_endurance_speed` reads off the last runs.
        usual_pace: Seconds per kilometre of the usual easy runs.

    Returns:
        Seconds per kilometre, slow end first; None while the level is not known.
    """
    if level is None:
        return None
    speed = measured or pulse
    # Without a pulse to read, the usual pace as it is: the slope would tell someone to run a quarter slower
    # without anything measured.
    if speed is None and usual_pace is not None:
        return usual_pace, usual_pace
    if speed is None:
        speed = float(np.exp(level)) * reserve_speed_share(INDEX_FRACTION)
    near = reserve_speed_share(INDEX_FRACTION + INDEX_NEAR) / reserve_speed_share(INDEX_FRACTION)
    return 1000.0 / speed, 1000.0 / (speed * near)


def recorded_share(i: int, tau: float) -> float:
    """Weight of the days recorded so far in a moving average on day i of the history.

    Dividing by it gives the average of those days alone: nothing says the athlete did not train before the
    first one.
    """
    return float(1 - np.exp(-(i + 1) / tau))


def fast_work(fast_seconds: dict[int, int], critical_speed: float | None) -> tuple[int, float]:
    """Seconds run faster than the 30-minute speed, and the metres gained on it."""
    if not critical_speed:
        return 0, 0.0
    low, high = analysis.fast_range(critical_speed)
    fast = [(b * analysis.SPEED_BIN, sec) for b, sec in fast_seconds.items() if low < b * analysis.SPEED_BIN <= high]
    return sum(sec for _, sec in fast), sum((speed - low) * sec for speed, sec in fast)


def fast_weighted(fast_seconds: dict[int, int], critical_speed: float | None) -> float:
    """Seconds run faster than the 30-minute speed, each weighted by how much faster it was."""
    if not critical_speed:
        return 0.0
    low, high = analysis.fast_range(critical_speed)
    total = 0.0
    for b, sec in fast_seconds.items():
        speed = b * analysis.SPEED_BIN
        if low < speed <= high:
            total += sec * min(1.0, (speed / low - 1) / FAST_FULL_GAIN)
    return total


class StatusComputation:
    """Training status of one athlete on one day, from their activities and health markers."""

    def __init__(
        self,
        activities: list[Activity],
        health: list[HealthDay],
        hr_max: float,
        sex: str,
        today: date,
        hr_rest_fallback: float | None = None,
        easy_hr: float | None = None,
        paused: frozenset[date] = frozenset(),
        hr_max_source: str = "profile",
        declared_marathons: Collection[date] = (),
    ) -> None:
        """Prepare the computation.

        Args:
            activities: Analysed activities, in any order.
            health: Health markers, one entry per day.
            hr_max: Maximum heart rate.
            sex: Sex, which sets the load of a heart rate.
            today: Day the status is for.
            hr_rest_fallback: Resting heart rate used when none was measured.
            easy_hr: Heart rate up to which the athlete says they can talk, if given.
            paused: Days of the pauses the athlete declared.
            hr_max_source: Where the maximum heart rate comes from: ``profile``, ``age`` or ``default``.
            declared_marathons: Days of the marathons the athlete says they ran.
        """
        # Ids are random: the outings of one day go in the order they were run.
        self.activities = sorted(activities, key=day_order)
        raced = {
            a.day
            for a in self.activities
            if a.sport == "running"
            and a.is_race is True
            and not a.ignored
            and predict.official_distance(a.distance) == predict.RACE_DISTANCES["marathon"]
        }
        # Counted by day: two recordings of one race, or a declared marathon on the day of one in the history, are
        # that same race.
        self.marathon_days = sorted(raced | set(declared_marathons))
        self.health = {h.day: h for h in health}
        self.hr_max = hr_max
        self.hr_max_source = hr_max_source
        self.sex = sex
        self.today = today
        self.hr_rest_fallback = hr_rest_fallback or DEFAULT_HR_REST
        self.easy_hr = easy_hr
        self.paused = paused
        self.resting = {h.day: h.resting_hr for h in health if h.resting_hr}
        self.hrv_values = {h.day: h.hrv for h in health if h.hrv}
        self.sleep_values = {h.day: h.sleep_seconds for h in health if h.sleep_seconds}
        self.fatigue_values = {h.day: h.fatigue for h in health if h.fatigue}
        self._illness: tuple[set[date], set[date]] | None = None
        self.first_day = self.activities[0].day if self.activities else today
        self.n_days = (today - self.first_day).days + 1
        self.activity_days = [a.day for a in self.activities]
        self._models: dict[int, HrSpeedModel | None] = {}
        self._athletes: dict[date, Athlete] = {}

    def athlete(self, day: date) -> Athlete:
        """Heart rate anchors on a day, the resting heart rate from the four weeks up to it.

        Args:
            day: The day.

        Returns:
            The anchors.
        """
        if day not in self._athletes:
            hr_rest = rolling_median(self.resting, day + timedelta(days=1), 28) or self.hr_rest_fallback
            self._athletes[day] = Athlete(hr_max=self.hr_max, hr_rest=hr_rest, sex=self.sex)
        return self._athletes[day]

    def index(self, day: date) -> int:
        """Position of a day in the daily series.

        Args:
            day: The day.

        Returns:
            The index.
        """
        return (day - self.first_day).days

    def blocks_between(self, start: date, end: date) -> list[SteadyBlock]:
        """Steady blocks of the activities from start to end (excluded).

        Args:
            start: First day.
            end: Day after the last.

        Returns:
            The blocks.
        """
        out: list[SteadyBlock] = []
        for a in self.activities:
            if start <= a.day < end:
                out.extend(SteadyBlock(a.day.toordinal(), b[0], b[1], b[2], b[3]) for b in a.blocks)
        return out

    def model(self, day: date) -> HrSpeedModel | None:
        """Heart rate and speed model for the fortnight of a day, from the blocks of the months before it.

        Args:
            day: The day.

        Returns:
            The model, None when the blocks are too few to fit one.
        """
        key = day.toordinal() // 14
        if key not in self._models:
            anchor = date.fromordinal(key * 14)
            blocks = self.blocks_between(anchor - timedelta(days=MODEL_WINDOW_DAYS), anchor)
            self._models[key] = fit(blocks, self.athlete(anchor))
        return self._models[key]

    def paced(self, a: Activity) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """Grade-adjusted speeds of a run, seconds at each, and the heart rate reserve they would normally take."""
        model = self.model(a.day)
        if model is None or not a.gap_seconds:
            return None
        speeds = np.array(list(a.gap_seconds.keys()), dtype=float) * 0.1
        weights = np.array(list(a.gap_seconds.values()), dtype=float)
        return speeds, weights, model.fraction(speeds, np.full(len(speeds), min(a.minutes / 2, 120)))

    def reserve_at(self, a: Activity, hr: float) -> float:
        """Heart rate reserve fraction of a heart rate on the day of an activity.

        Args:
            a: The activity.
            hr: The heart rate.

        Returns:
            The fraction.
        """
        athlete = self.athlete(a.day)
        return (hr - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest)

    def compute_loads(self) -> None:
        """Set the load of each activity, how it was measured, and whether it was hard or a race."""
        rates: dict[str, list[tuple[date, float]]] = {}
        for a in self.activities:
            athlete = self.athlete(a.day)
            seconds = a.minutes * 60
            covered = sum(a.hr_seconds.values()) / seconds if seconds else 0.0
            measured = trimp_from_histogram(a.hr_seconds, athlete)
            if covered >= load_model.MIN_HR_SCORE:
                a.trimp = measured / covered if covered < 1 else measured
                a.method = a.hr_source if covered > 0.97 and a.hr_source in ("strap", "optical") else "repaired"
                rates.setdefault(a.sport, []).append((a.day, a.trimp / a.minutes if a.minutes else 0.0))
            else:
                paced = self.paced(a)
                if paced and sum(a.gap_seconds.values()) >= 0.7 * seconds:
                    _, weights, fraction = paced
                    rate = float((load_model.trimp_rate(fraction, self.sex) * weights).sum() / weights.sum())
                    a.trimp, a.method = rate * a.minutes, "pace"
                else:
                    recent = [r for d, r in rates.get(a.sport, []) if a.day - timedelta(days=TYPICAL_WINDOW_DAYS) <= d]
                    if recent:
                        a.trimp, a.method = float(np.median(recent)) * a.minutes, "typical"
                    else:
                        share = np.array(ASSUMED_RESERVE.get(a.sport, ASSUMED_RESERVE_OTHER))
                        a.trimp, a.method = float(load_model.trimp_rate(share, self.sex)) * a.minutes, "assumed"
            a.uncertainty = load_model.UNCERTAINTY[a.method]
            threshold = athlete.hr_rest + hard_threshold(a.minutes) * (athlete.hr_max - athlete.hr_rest)
            a.hard = (
                a.sport == "running"
                and a.minutes >= 15
                and a.stopped_share < INTERRUPTED_SHARE
                and share_above(a.hr_seconds, threshold) > 0.8
            )
            # A maximum guessed from age or by default is some ten beats off: too loose to tell a race from its pulse.
            detected = a.hard and a.sub_sport != "trail" and self.hr_max_source == "profile"
            a.race = a.is_race if a.is_race is not None else detected

    def daily_series(self) -> dict[str, np.ndarray]:
        """Load of each day, its parts and its usual and recent averages with their spread.

        Returns:
            Each series by name, one value per day.
        """
        daily = np.zeros(self.n_days)
        variance = np.zeros(self.n_days)
        estimated = np.zeros(self.n_days)
        strap = np.zeros(self.n_days)
        for a in self.activities:
            i = self.index(a.day)
            if 0 <= i < self.n_days:
                daily[i] += a.trimp
                variance[i] += (a.trimp * a.uncertainty) ** 2
                if a.method in ("pace", "typical", "assumed"):
                    estimated[i] += a.trimp
                elif a.method == "strap":
                    strap[i] += a.trimp
        sigma = np.sqrt(variance)
        return {
            "daily": daily,
            "estimated": estimated,
            "strap": strap,
            "long": load_model.ewma(daily, LONG_TAU),
            "short": load_model.ewma(daily, SHORT_TAU),
            "long_sd": load_model.ewma_sigma(sigma, LONG_TAU),
            "short_sd": load_model.ewma_sigma(sigma, SHORT_TAU),
        }

    def race_hr(self) -> list[tuple[date, float]]:
        """One-hour heart rate suggested by each race."""
        out = []
        for a in self.activities:
            median = weighted_median(a.hr_seconds) if a.race else None
            if median:
                # Shorter races are run above the threshold heart rate, longer ones below it.
                out.append((a.day, median + race_hr_offset(a.minutes)))
        return out

    def lt2_hr(self, day: date, races: list[tuple[date, float]] | None = None) -> tuple[float, bool]:
        """One-hour heart rate from the races of the two years before a day, and whether races gave it."""
        races = self.race_hr() if races is None else races
        estimates = [bpm for d, bpm in races if 0 <= (day - d).days <= 730]
        if len(estimates) >= 2:
            return float(np.median(estimates)), True
        athlete = self.athlete(day)
        return athlete.hr_rest + LT2_DEFAULT * (athlete.hr_max - athlete.hr_rest), False

    def efforts(self) -> list[predict.Effort]:
        """Races and best training efforts of the runs, as the level reads them.

        Returns:
            The efforts.
        """
        races = self.race_hr()
        lt2: dict[date, float] = {}

        def all_out_hr(day: date, seconds: float) -> float:
            """Heart rate of an all-out effort of that length on that day."""
            if day not in lt2:
                lt2[day] = self.lt2_hr(day, races)[0]
            return lt2[day] - race_hr_offset(seconds / 60)

        def all_out(a: Activity, seconds: float, bpm: float | None) -> bool:
            """Whether the heart rate held over an effort is what an all-out effort of that length gives."""
            # The wrist sensor is not trusted for this, so such an effort counts as a lower bound.
            if bpm is None or a.hr_source != "strap":
                return False
            return bpm >= all_out_hr(a.day, seconds) - SUBMAXIMAL_MARGIN

        def gaps(a: Activity) -> dict[float, float]:
            """What the heart rate of each best effort lacked to be an all-out one, as a share of the reserve.

            The wrist sensor is read here, its noise being in the spread of the projection. A maximum heart rate
            that is the same default for everyone places no heart rate in a reserve.
            """
            if self.hr_max_source == "default":
                return {}
            athlete = self.athlete(a.day)
            reserve = athlete.hr_max - athlete.hr_rest
            return {float(d): max(0.0, (all_out_hr(a.day, d) - bpm) / reserve) for d, bpm in a.effort_hr.items()}

        hr_max_sd = predict.SIGMA_HR_MAX_AGE if self.hr_max_source == "age" else 0.0
        out = []
        for a in self.activities:
            if a.sport != "running" or a.ignored:
                continue
            ordinal = a.day.toordinal()
            factor = min(max(a.gap_factor, 0.98), 1.12)
            if a.race and a.distance > 0 and a.moving_seconds > 0:
                seconds = a.minutes * 60
                speed = predict.official_distance(a.distance) / seconds * factor
                confirmed = a.is_race is True
                # A detected race counts as a training effort until the athlete confirms it.
                all_out_race = not confirmed and all_out(a, seconds, mean_hr(a.hr_seconds))
                out.append(
                    predict.Effort(
                        ordinal,
                        [(seconds, speed)],
                        race=True,
                        confirmed=confirmed,
                        flat=a.sub_sport != "trail" and a.ascent <= predict.FLAT_CLIMB * a.distance,
                        activity_id=a.activity_id,
                        maximal={seconds} if all_out_race else set(),
                        interrupted=a.stopped_share >= INTERRUPTED_SHARE,
                        handicap=self.handicap(a),
                    )
                )
            elif a.speed_score >= 0.8 and a.efforts:
                points = [(float(d), v) for d, v in a.efforts.items()]
                maximal = {float(d) for d, bpm in a.effort_hr.items() if all_out(a, d, bpm)}
                moving = a.distance > 0 and a.moving_seconds > 0
                out.append(
                    predict.Effort(
                        ordinal,
                        points,
                        activity_id=a.activity_id,
                        maximal=maximal,
                        gap=gaps(a),
                        run_speed=a.distance / a.moving_seconds * factor if moving else None,
                        hr_max_sd=hr_max_sd,
                    )
                )
        return out

    def training_summary(self, weeks: int = 8, day: date | None = None) -> tuple[float, float | None, float]:
        """Weekly distance, mean pace and longest run over the weeks before a day (today by default)."""
        end = day or self.today
        start = end - timedelta(days=7 * weeks)
        runs = [a for a in self.activities if a.sport == "running" and start < a.day <= end]
        km = sum(a.distance for a in runs) / 1000
        seconds = sum(a.moving_seconds for a in runs)
        longest = max((a.distance for a in runs), default=0.0) / 1000
        return km / weeks, (seconds / km if km > 0 else None), longest

    def marathon_training(self, day: date | None = None) -> tuple[float, float, int, float]:
        """The training up to a day (today by default), as the marathon and the half read it.

        Args:
            day: The last day read, its own runs and races included.

        Returns:
            Weekly distance, long-run support, marathons run, and long-run support for the half.
        """
        end = day or self.today
        # Older runs weigh nothing in any measure.
        start = end - timedelta(days=max(predict.READY_LONG_DAYS[1], predict.VOLUME_DAYS[1]))
        before = [a for a in self.activities if a.sport == "running" and start <= a.day <= end]
        runs = [((end - a.day).days, a.distance / 1000) for a in before]
        return (
            predict.weekly_volume(runs),
            predict.long_run_support(runs),
            bisect_right(self.marathon_days, end),
            predict.long_run_support(runs, predict.HALF_LONG_KM),
        )

    def handicap(self, a: Activity) -> float:
        """Share of the time of a confirmed half or marathon that the training of its eve lacked for it."""
        distance = predict.official_distance(a.distance)
        long_races = (predict.RACE_DISTANCES["half"], predict.RACE_DISTANCES["marathon"])
        if a.is_race is not True or distance not in long_races:
            return 0.0
        weekly_km, long_run, marathons_run, half_long = self.marathon_training(a.day - timedelta(days=1))
        if distance == predict.RACE_DISTANCES["half"]:
            return predict.half_preparation(weekly_km, half_long)[0]
        return predict.marathon_cost(weekly_km, long_run) + predict.marathon_experience(marathons_run)

    def index_slope(self, key: int) -> tuple[float, float] | None:
        """Reserve fraction per m/s and per minute run, from the year of blocks before the first day of a slice.

        Args:
            key: The 30-day slice, `toordinal() // 30` of its days.

        Returns:
            Slope and drift, None with too few blocks or a slope that is not positive.
        """
        first = date.fromordinal(key * 30)
        year = self.blocks_between(first - timedelta(days=365), first)
        if len(year) < 200:
            return None
        athlete = self.athlete(first)
        fractions = (np.array([b.hr for b in year]) - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest)
        x = np.column_stack([[b.speed for b in year], [min(b.elapsed_min, 120) for b in year]])
        coef, _ = robust_line(x, fractions)
        return (float(coef[1]), float(coef[2])) if coef[1] > 0 else None

    def fitness_index(self) -> list[dict[str, Any]]:
        """Pace at an easy share of heart rate reserve, from steady running done near it with a chest strap.

        Returns:
            Days served in order, each with the estimated speed, its standard deviation and the days measured in
            the `INDEX_WINDOW_DAYS` up to it.
        """
        # A run is read with the slope of its slice, else the last one found before it, never a later one, so
        # that a day served says what was known that day. Runs from before any slope wait for the first one.
        slopes: dict[int, tuple[float, float] | None] = {}
        per_day: dict[date, list[float]] = {}
        last: tuple[float, float] | None = None
        waiting: list[Activity] = []
        start: date | None = None
        for a in self.activities:
            if not a.blocks or a.day > self.today:
                continue
            key = a.day.toordinal() // 30
            if key not in slopes:
                slopes[key] = self.index_slope(key)
            last = slopes[key] or last
            if last is None:
                waiting.append(a)
                continue
            start = start or a.day
            slope, drift = last
            for run in [*waiting, a]:
                athlete = self.athlete(run.day)
                for elapsed, speed, hr, *_ in run.blocks:
                    fraction = (hr - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest)
                    if abs(fraction - INDEX_FRACTION) > INDEX_NEAR:
                        continue
                    corrected = speed + (INDEX_FRACTION - fraction + drift * (min(elapsed, 120) - 30)) / slope
                    per_day.setdefault(run.day, []).append(corrected)
            waiting = []
        if start is None or not per_day:
            return []
        measured = sorted(per_day)
        states = hrspeed.easy_speed_filter(
            [(d.toordinal(), float(np.median(per_day[d])), len(per_day[d])) for d in measured]
        )
        days = [start + timedelta(days=i) for i in range(0, (self.today - start).days + 1, 7)]
        if days[-1] != self.today:
            days.append(self.today)
        out = []
        for day in days:
            i = bisect_left(measured, day + timedelta(days=1)) - 1
            if i < 0 or (day - measured[i]).days > INDEX_HOLD_DAYS:
                continue
            speed, variance = states[i]
            runs = i + 1 - bisect_left(measured, day - timedelta(days=INDEX_WINDOW_DAYS - 1))
            sd = hrspeed.held_sd(variance, (day - measured[i]).days)
            out.append({"day": day, "speed": speed, "sd": sd, "runs": runs})
        return out

    def pulse_endurance_speed(self, day: date) -> float | None:
        """Speed at `INDEX_FRACTION` of the reserve, the last easy runs before a day each read back to it.

        Only runs of the `INDEX_HOLD_DAYS` before the day are read, the age at which the strap index stops too.

        Args:
            day: The day; its own runs are left out.

        Returns:
            The median, None with fewer than `ENDURANCE_MIN_RUNS` runs or a maximum heart rate that is a default.
        """
        if self.hr_max_source == "default":
            return None
        speeds: list[float] = []
        for a in reversed(self.activities):
            if len(speeds) == ENDURANCE_RUNS:
                break
            if (day - a.day).days > INDEX_HOLD_DAYS:
                break
            if a.day >= day or a.sport != "running" or a.race or a.ignored or a.hard:
                continue
            bpm = mean_hr(a.hr_seconds)
            if a.minutes < 20 or a.distance <= 0 or a.moving_seconds <= 0 or a.speed_score < 0.8 or bpm is None:
                continue
            athlete = self.athlete(a.day)
            fraction = (bpm - athlete.hr_rest) / (athlete.hr_max - athlete.hr_rest)
            speed = a.distance / a.moving_seconds * min(max(a.gap_factor, 0.98), 1.12)
            speeds.append(speed * reserve_speed_share(INDEX_FRACTION) / reserve_speed_share(fraction))
        return float(np.median(speeds)) if len(speeds) >= ENDURANCE_MIN_RUNS else None

    def endurance_paces(
        self, index: list[dict[str, Any]], level: float | None, usual_pace: float | None
    ) -> tuple[float, float] | None:
        """Slow and fast ends of today's endurance pace, as `endurance_range` picks its source.

        Args:
            index: Days served by `fitness_index`.
            level: Level of today, None while it is not known.
            usual_pace: Seconds per kilometre of the usual easy runs, None without any.

        Returns:
            Seconds per kilometre, slow end first, or None.
        """
        measured = index[-1]["speed"] if index and not index_ended(index, self.today) else None
        return endurance_range(level, measured, self.pulse_endurance_speed(self.today), usual_pace)

    def thresholds(self, level: float | None) -> dict[str, Any]:
        """Heart rate and speed thresholds of today, the one-hour speed from the level when there is one.

        Args:
            level: Level of today, None without one.

        Returns:
            The thresholds by name.
        """
        athlete = self.athlete(self.today)
        lt2, personal = self.lt2_hr(self.today)
        lt1, entered = self.lt1_hr(self.today, lt2)
        return {
            "lt1_hr": lt1,
            "lt1_entered": entered,
            "lt2_hr": lt2,
            "lt2_personal": personal,
            "lt2_speed": float(np.exp(level)) if level is not None else None,
            "hr_rest": athlete.hr_rest,
            "hr_rest_measured": rolling_median(self.resting, self.today + timedelta(days=1), 28) is not None,
            "hr_max": athlete.hr_max,
        }

    def lt1_hr(self, day: date, lt2: float) -> tuple[float, bool]:
        """First heart rate threshold of a day, and whether it is the one the athlete gave.

        Args:
            day: The day.
            lt2: One-hour heart rate of that day.

        Returns:
            The threshold, and whether it is the heart rate up to which the athlete said they can talk.
        """
        athlete = self.athlete(day)
        # The heart rate up to which the athlete can talk, when given and plausible.
        if self.easy_hr is not None and athlete.hr_rest < self.easy_hr < lt2:
            return float(self.easy_hr), True
        return athlete.hr_rest + LT1_DEFAULT * (athlete.hr_max - athlete.hr_rest), False

    def split(self, a: Activity, thresholds: dict[str, Any], critical_speed: float | None) -> dict[str, float]:
        """One activity's easy and sustained load, and what it ran faster than the 30-minute speed."""
        seconds_fast, metres = fast_work(a.fast_seconds, critical_speed)
        part = {"low": 0.0, "high": 0.0, "fast_seconds": seconds_fast, "fast_metres": metres}
        low = self.easy_load(a, thresholds["lt1_hr"])
        if not a.hr_seconds:
            part["low"], part["high"] = low, a.trimp - low
            return part
        measured = trimp_from_histogram(a.hr_seconds, self.athlete(a.day))
        part["low"], part["high"] = low, measured - low
        return part

    def easy_load(self, a: Activity, easy_hr: float) -> float:
        """Part of an activity's load taken at or under the easy heart rate.

        Args:
            a: The activity.
            easy_hr: The easy heart rate.

        Returns:
            The easy load.
        """
        if not a.hr_seconds:
            # Without heart rate, the pace says how much of the load was easy.
            paced = self.paced(a) if a.method == "pace" else None
            if paced is None:
                return a.trimp
            _, weights, fraction = paced
            rate = load_model.trimp_rate(fraction, self.sex) * weights
            easy = rate[fraction <= self.reserve_at(a, easy_hr)].sum()
            return a.trimp * float(easy / rate.sum()) if rate.sum() else a.trimp
        return trimp_from_histogram({b: sec for b, sec in a.hr_seconds.items() if b <= easy_hr}, self.athlete(a.day))

    def balance(
        self, thresholds: dict[str, Any], level: float | None, gamma: float, days: int = BALANCE_DAYS
    ) -> dict[str, Any]:
        """Last four weeks of endurance sports, described.

        Share of the load below and above the easy threshold, and time run faster than the 30-minute speed,
        weighted by pace, against the year before. While the threshold is a default, the shares come with the
        range a few beats either way give, and nothing is judged.
        """
        start = self.today - timedelta(days=days)
        critical_speed = None
        if level is not None:
            critical_speed = float(np.exp(level)) * predict.endurance_ratio(1800.0, gamma)
        entered = thresholds["lt1_entered"]
        easy_hr = thresholds["lt1_hr"]
        loads = {"low": 0.0, "high": 0.0}
        easy_range = [0.0, 0.0]
        other = 0.0
        runs: dict[str | uuid.UUID, dict[str, float]] = {}
        fast = plain = 0.0
        for a in self.activities:
            if not (start < a.day <= self.today):
                continue
            if a.sport not in ENDURANCE_SPORTS:
                other += a.trimp
                continue
            part = self.split(a, thresholds, critical_speed)
            fast += fast_weighted(a.fast_seconds, critical_speed)
            plain += part["fast_seconds"]
            loads["low"] += part["low"]
            loads["high"] += part["high"]
            for k, shift in enumerate((-EASY_HR_MARGIN, EASY_HR_MARGIN)):
                easy_range[k] += self.easy_load(a, easy_hr + shift)
            # Sessions are runs. The segments of one multisport file make one session.
            if a.sport == "running":
                session = runs.setdefault(a.source or a.activity_id, dict.fromkeys(("low", "high", "fast_metres"), 0.0))
                for key in session:
                    session[key] += part[key]

        sessions = {"low": 0, "high": 0, "anaerobic": 0}
        for session in runs.values():
            if session["fast_metres"] >= FAST_SESSION_METRES:
                sessions["anaerobic"] += 1
            elif session["high"] >= 0.3 * (session["low"] + session["high"]):
                sessions["high"] += 1
            else:
                sessions["low"] += 1
        total = loads["low"] + loads["high"]

        def share(value: float) -> float | None:
            return value / total if total else None

        def part_of(key: str) -> dict[str, float | None]:
            out = {"value": loads[key], "share": share(loads[key]), "share_low": None, "share_high": None}
            if not entered and total:
                low, high = (v / total for v in easy_range)
                out["share_low"], out["share_high"] = (low, high) if key == "low" else (1 - high, 1 - low)
            return out

        usual = None
        blocks = min(USUAL_BLOCKS_MAX, (start - self.first_day).days // days)
        if critical_speed and blocks >= USUAL_BLOCKS:
            before = sum(
                fast_weighted(a.fast_seconds, critical_speed)
                for a in self.activities
                if a.sport in ENDURANCE_SPORTS and 0 < (start - a.day).days + 1 <= blocks * days
            )
            usual = before / blocks / 60.0
        verdict = None
        if entered and total:
            easy = loads["low"] / total
            verdict = "mostly_easy" if easy >= MOSTLY_EASY else "much_sustained" if easy < MUCH_SUSTAINED else "mixed"
        return {
            "days": days,
            "total": total,
            "other_share": other / (total + other) if total + other else 0.0,
            "sessions": sessions,
            "parts": {
                "low": part_of("low"),
                "high": part_of("high"),
                "fast": {
                    "minutes": fast / 60.0 if critical_speed else None,
                    "usual_minutes": usual,
                    "plain_minutes": plain / 60.0 if critical_speed else None,
                    "usual_weeks": blocks * days // 7 if usual is not None else None,
                },
            },
            "easy_hr": easy_hr,
            "easy_hr_entered": entered,
            # A value given but out of the plausible range is not used: the screen says so.
            "easy_hr_given": self.easy_hr,
            "easy_hr_margin": EASY_HR_MARGIN,
            "fast_min_seconds": analysis.FAST_MIN_SECONDS,
            "critical_pace": 1000.0 / critical_speed if critical_speed else None,
            "fast_full_pace": 1000.0 / (critical_speed * (1 + FAST_FULL_GAIN)) if critical_speed else None,
            "verdict": verdict,
        }

    def zone_seconds(self, a: Activity, thresholds: dict[str, Any]) -> tuple[int, int, int, int] | None:
        """Seconds of an endurance activity in each of three heart rate zones.

        A run faster than the second threshold speed counts in the hard zone, whatever its heart rate did.

        Args:
            a: The activity.
            thresholds: Heart rate and speed thresholds.

        Returns:
            The easy, threshold and hard seconds and the time they were read over, which the pace can leave
            under their sum; None when neither the heart rate nor the pace can split it.
        """
        paced = self.paced(a) if not a.hr_seconds and a.method == "pace" else None
        if paced is not None:
            _, weights, fraction = paced
            total = int(weights.sum())
            above = fraction > self.reserve_at(a, thresholds["lt2_hr"])
            z3 = int(weights[above].sum())
            z2 = int(weights[~above & (fraction > self.reserve_at(a, thresholds["lt1_hr"]))].sum())
        elif a.hr_seconds:
            total = sum(a.hr_seconds.values())
            z3 = sum(s for b, s in a.hr_seconds.items() if b > thresholds["lt2_hr"])
            z2 = sum(s for b, s in a.hr_seconds.items() if thresholds["lt1_hr"] < b <= thresholds["lt2_hr"])
        else:
            return None
        if a.sport == "running" and thresholds["lt2_speed"] and a.gap_seconds:
            fast = sum(s for b, s in a.gap_seconds.items() if b * 0.1 > thresholds["lt2_speed"])
            if fast > z3:
                z2 = max(0, z2 - (fast - z3))
                z3 = fast
        return max(0, total - z2 - z3), z2, z3, total

    def intensity(self, thresholds: dict[str, Any], weeks: int) -> dict[str, Any]:
        """Time in each of three heart rate zones over the last weeks, and the sessions of each kind.

        Args:
            thresholds: Heart rate and speed thresholds.
            weeks: Weeks looked at.

        Returns:
            The time in each zone, its share and the count of sessions.
        """
        start = self.today - timedelta(days=7 * weeks)
        zones = np.zeros(3)
        sessions = {"easy": 0, "threshold": 0, "hard": 0}
        for a in self.activities:
            if not (start < a.day <= self.today) or a.sport not in ENDURANCE_SPORTS:
                continue
            split = self.zone_seconds(a, thresholds)
            if split is None:
                continue
            z1, z2, z3, total = split
            zones += (z1, z2, z3)
            if z3 >= 300:
                sessions["hard"] += 1
            elif z2 >= 0.4 * total and z2 >= 900:
                sessions["threshold"] += 1
            else:
                sessions["easy"] += 1
        all_seconds = zones.sum()
        return {
            "weeks": weeks,
            "seconds": [float(z) for z in zones],
            "share": [float(z / all_seconds) for z in zones] if all_seconds else [0.0, 0.0, 0.0],
            "sessions": sessions,
        }

    def usual_intensity(self, thresholds: dict[str, Any], days: int = BALANCE_DAYS) -> dict[str, Any] | None:
        """Time in each zone of an ordinary period, over the periods before the last one, as `balance` reads them.

        A period without sport counts as zero. Unlike the usual fast minutes, it needs no level: without one, the
        zones follow the heart rate alone.

        Args:
            thresholds: Heart rate and speed thresholds of today, applied to every period.
            days: Days of a period.

        Returns:
            The mean seconds in each zone per period and the weeks read, None on too short a history.
        """
        start = self.today - timedelta(days=days)
        blocks = min(USUAL_BLOCKS_MAX, (start - self.first_day).days // days)
        if blocks < USUAL_BLOCKS:
            return None
        zones = np.zeros(3)
        for a in self.activities:
            if a.sport not in ENDURANCE_SPORTS or not 0 < (start - a.day).days + 1 <= blocks * days:
                continue
            split = self.zone_seconds(a, thresholds)
            if split is not None:
                zones += split[:3]
        return {"seconds": [float(z / blocks) for z in zones], "weeks": blocks * days // 7}

    def hrv_band(self, day: date) -> tuple[float, float] | None:
        """Usual range of the logarithm of HRV on a day, from the nights that end a week before it."""
        base = [
            np.log(self.hrv_values[d])
            for i in range(7, 7 + HRV_BASE_NIGHTS)
            if (d := day - timedelta(days=i)) in self.hrv_values
        ]
        if len(base) < HRV_MIN_NIGHTS:
            return None
        mean, sd = float(np.mean(base)), float(np.std(base))
        return mean - HRV_BAND_SD * sd, mean + HRV_BAND_SD * sd

    def resting_limit(self, day: date, excluded: set[date]) -> tuple[float, float, float] | None:
        """Usual resting heart rate, its spread and the limit of an acute rise. Nights under alert are left out."""
        base = [
            self.resting[d]
            for i in range(7, 35)
            if (d := day - timedelta(days=i)) in self.resting and d not in excluded
        ]
        if len(base) < 10:
            return None
        mean, sd = float(np.mean(base)), float(np.std(base))
        return mean, sd, mean + 2 * max(sd, 1.5)

    def illness(self) -> tuple[set[date], set[date]]:
        """Days under a possible illness alert and the nights it leaves out of the usual resting heart rate.

        The alert starts after two nights above the limit and holds until two nights in a row are back under it.
        """
        if self._illness is None:
            alert: set[date] = set()
            excluded: set[date] = set()
            ill = False
            for k in range(ILLNESS_LOOKBACK_DAYS, -1, -1):
                day = self.today - timedelta(days=k)
                base = self.resting_limit(day, excluded)
                if base is None:
                    ill = False
                    continue
                limit = base[2]
                last_two = [self.resting.get(day - timedelta(days=i)) for i in range(2)]
                if all(v is not None and v > limit for v in last_two):
                    ill = True
                    excluded.update(day - timedelta(days=i) for i in range(2))
                elif ill:
                    week = [v for i in range(7) if (v := self.resting.get(day - timedelta(days=i))) is not None]
                    if len(week) < 2 or all(v is not None and v <= limit for v in last_two):
                        ill = False
                    elif last_two[0] is not None and last_two[0] > limit:
                        excluded.add(day)
                if ill:
                    alert.add(day)
            self._illness = (alert, excluded)
        return self._illness

    def markers(self, day: date) -> dict[str, Any]:
        """Recovery markers as they stood on the morning of a day."""

        def recent_nights(values: dict[date, float], transform: Callable[[float], float] = lambda v: v) -> list[float]:
            return [transform(values[d]) for i in range(7) if (d := day - timedelta(days=i)) in values]

        hrv = None
        nights = recent_nights(self.hrv_values, np.log)
        if len(nights) >= 3:
            band = self.hrv_band(day)
            low, high = band or (None, None)
            recent = float(np.mean(nights))
            hrv = {
                "recent": recent,
                "low": low,
                "high": high,
                "below": low is not None and recent < low,
                "above": high is not None and recent > high,
                "nights": len(nights),
            }

        resting = None
        alert, excluded = self.illness()
        nights = recent_nights(self.resting)
        base = self.resting_limit(day, excluded)
        if len(nights) >= 3 and base:
            mean, sd, _ = base
            recent = float(np.mean(nights))
            resting = {
                "recent": recent,
                "baseline": mean,
                "sd": sd,
                "nights": len(nights),
                "acute": day in alert,
                "elevated": recent > mean + max(sd, 2.0),
            }

        sleep = None
        nights = recent_nights(self.sleep_values)
        usual_nights = [
            self.sleep_values[d] for i in range(7, 35) if (d := day - timedelta(days=i)) in self.sleep_values
        ]
        if len(nights) >= 3 and len(usual_nights) >= 10:
            # Median, so that a month of long holiday nights does not raise what counts as usual.
            usual = float(np.median(usual_nights))
            recent = float(np.mean(nights))
            sleep = {
                "recent": recent,
                "baseline": usual,
                "nights": len(nights),
                "short": recent < SLEEP_SHORT_S,
                "below_usual": recent < usual - SLEEP_DEFICIT_S,
                "short_hours": SLEEP_SHORT_S / 3600,
            }

        fatigue = None
        ratings = [
            self.fatigue_values[d] for i in range(FATIGUE_DAYS) if (d := day - timedelta(days=i)) in self.fatigue_values
        ]
        if ratings:
            today = self.fatigue_values.get(day)
            recent = float(np.mean(ratings))
            fatigue = {
                "recent": recent,
                "today": today,
                "days": len(ratings),
                "high": recent >= FATIGUE_HIGH or (today is not None and today >= FATIGUE_HIGH),
            }
        return {"hrv": hrv, "resting_hr": resting, "sleep": sleep, "fatigue": fatigue}

    def recovery(self) -> dict[str, Any]:
        """Recovery markers of today, which are off, and their history for the charts.

        Returns:
            The markers and their series.
        """

        def series(values: Mapping[date, float], days: int = 120) -> list[dict[str, Any]]:
            return [
                {"day": d.isoformat(), "value": float(values[d])}
                for i in range(days, -1, -1)
                if (d := self.today - timedelta(days=i)) in values
            ]

        # The range as it was on each night, so that the chart shows it moving.
        hrv_series = series(self.hrv_values)
        for point in hrv_series:
            band = self.hrv_band(date.fromisoformat(point["day"]))
            point["low"], point["high"] = (float(np.exp(band[0])), float(np.exp(band[1]))) if band else (None, None)

        out = self.markers(self.today)
        return {
            **out,
            "unusual": unusual_markers(out),
            "tracked": sum(1 for marker in out.values() if marker),
            "series": {
                "hrv": hrv_series,
                "resting_hr": series(self.resting),
                "sleep": series(self.sleep_values),
                "fatigue": series(self.fatigue_values),
            },
        }

    def week_load(self, daily: np.ndarray, i: int | None = None) -> tuple[float, float | None]:
        """Load of the seven days before day i (today by default) and weekly mean of the four weeks before them.

        Finished days only: the current day judges nothing before midnight.
        """
        i = self.n_days - 1 if i is None else i
        week = float(daily[max(0, i - 7) : i].sum())
        before = daily[max(0, i - 35) : max(0, i - 7)]
        return week, float(before.sum()) * 7 / len(before) if len(before) >= 7 else None

    def week_ratio(self, daily: np.ndarray, i: int) -> float:
        """Load of the seven days before day i over the weekly mean of the four weeks before them, 0 without it.

        Args:
            daily: Load of each day.
            i: Index of the day.

        Returns:
            The ratio.
        """
        week, usual = self.week_load(daily, i)
        return week / usual if usual else 0.0

    def raw_status(self, series: dict[str, np.ndarray], levels: list[predict.DayLevel], day: date) -> dict[str, Any]:
        """Status from the history up to a day, without memory. Activities count up to the day before."""
        i = self.index(day)
        first = bisect_left(self.activity_days, day - timedelta(days=MIN_HISTORY_DAYS))
        last = bisect_left(self.activity_days, day)
        if i < MIN_HISTORY_DAYS or last - first < 6:
            return {"code": "insufficient_data", "reasons": ["short_history"], "strain": []}

        long, daily = series["long"], series["daily"]
        long_change = 0.0
        if long[i - 29] > 0:
            before = long[i - 29] / recorded_share(i - 29, LONG_TAU)
            long_change = long[i - 1] / recorded_share(i - 1, LONG_TAU) / before - 1
        short_ratio = self.week_ratio(daily, i)
        idle_days = (day - self.activity_days[last - 1]).days - 1
        # With the last activity before these eight weeks, so that a longer break is seen too.
        window = bisect_left(self.activity_days, day - timedelta(days=56))
        recent = sorted(set(self.activity_days[max(0, window - 1) : last]))
        breaks = [(a, b) for a, b in pairwise(recent) if (b - a).days >= BREAK_DAYS]
        # Back at it: the week is above the four before it, which hold the break.
        week, usual = self.week_load(daily, i)
        resumed = week > (usual or 0.0)
        very_low = all(self.week_ratio(daily, j) < LOAD_VERY_LOW for j in range(i - VERY_LOW_DAYS + 1, i + 1))
        # Days off the athlete declared are the reason of a low load, not a loss of form.
        after_pause = any(day - timedelta(days=k) in self.paused for k in range(1, VERY_LOW_DAYS + 1))

        level_change = None
        progress = False
        # A change from the population constant would be read off nobody's level.
        if i > 43 and len(levels) >= i and not levels[i - 43].generic:
            now = levels[i - 1]
            level_change = measured_change(now, levels[i - 43])
            # Progress needs a recent reference effort and a gain larger than what the level is known to.
            fresh = now.evidence_day is not None and day.toordinal() - now.evidence_day <= REFERENCE_MAX_AGE
            progress = fresh and measured_rise(now, levels[i - 43])

        recovery = self.markers(day)
        strain = strain_reasons(recovery)

        # Figures the status decided on, served with it.
        figures: dict[str, Any] = {}
        if recovery["resting_hr"] and recovery["resting_hr"]["acute"]:
            code, reasons = "possible_illness", ["resting_hr_acute"]
            limit = self.resting_limit(day, self.illness()[1])
            figures = {
                "resting_hr_nights": [self.resting.get(day - timedelta(days=k)) for k in (1, 0)],
                "resting_hr_limit": None if limit is None else limit[2],
                "resting_hr": recovery["resting_hr"],
            }
        elif day in self.paused:
            code, reasons = "paused", ["pause_declared"]
        elif (idle_days >= IDLE_DAYS or very_low) and not after_pause:
            code, reasons = "detraining", ["load_very_low"]
            if idle_days >= IDLE_DAYS:
                figures["idle_days"] = idle_days
            if very_low:
                figures["very_low"] = True
        elif breaks and (resumed or long_change > 0):
            code, reasons = "returning", ["after_break"]
            start, end = breaks[-1]
            figures = {
                "break_days": (end - start).days - 1,
                "break_last_day": (end - timedelta(days=1)).isoformat(),
            }
        elif short_ratio > LOAD_HIGH and (len(strain) >= 2 or "fatigue_reported" in strain):
            code, reasons = "strain_signals", ["load_above_usual", *strain]
            figures = {key: recovery[key] for key in ("hrv", "resting_hr", "sleep", "fatigue")}
        elif short_ratio < LOAD_LOW:
            code, reasons = "recovery", ["load_below_usual"]
        elif long_change > TREND_UP:
            if progress:
                code, reasons = "productive", ["load_rising", "performance_rising"]
            else:
                code, reasons = "building", ["load_rising"]
        elif long_change < TREND_DOWN:
            code, reasons = "easing", ["load_falling"]
        else:
            code, reasons = "maintaining", ["load_stable"]
        return {
            "code": code,
            "reasons": reasons,
            "strain": strain,
            "day": day,
            "long_change": float(long_change),
            "short_ratio": float(short_ratio),
            "level_change": None if level_change is None else float(level_change),
            "figures": figures,
        }

    def label(self, series: dict[str, np.ndarray], levels: list[predict.DayLevel]) -> dict[str, Any]:
        """Status shown today.

        The raw status of each of the last days is replayed so that a new one has to last before it replaces the
        one shown, without storing anything.
        """
        days = [self.today - timedelta(days=k) for k in range(REPLAY_DAYS - 1, -1, -1)]
        raws = [self.raw_status(series, levels, day) for day in days]
        today = raws[-1]
        code = held_status([raw["code"] for raw in raws])
        if code == "insufficient_data":
            return {
                "code": code,
                "reasons": ["short_history"],
                "confidence": "low",
                "caution": False,
                "tone": "ok",
            }
        # The last day that gave this status explains it.
        basis = next(raw for raw in reversed(raws) if raw["code"] == code)
        reasons = list(basis["reasons"])
        if today["code"] != code:
            reasons.append("status_held")
        # One marker off is enough to replace the advice of any other status by a call for easy days.
        caution = bool(today["strain"]) and code not in ALERTS
        if caution:
            reasons.extend(today["strain"])
        if code == "possible_illness":
            tone = "alert"
        elif caution or code in ("strain_signals", "detraining"):
            tone = "watch"
        else:
            tone = "ok"

        last = self.n_days - 1
        window = slice(max(0, last - 28), last)
        total = series["daily"][window].sum()
        estimated_share = series["estimated"][window].sum() / total if total else 0.0
        strap_share = series["strap"][window].sum() / total if total else 0.0
        recovery = self.markers(self.today)
        markers = sum(1 for k in ("hrv", "resting_hr", "sleep") if recovery[k])
        if estimated_share > 0.3 or markers == 0:
            confidence = "low"
        elif markers >= 2 and estimated_share < 0.1 and strap_share >= STRAP_SHARE_HIGH:
            confidence = "high"
        else:
            confidence = "medium"
        return {
            "code": code,
            "reasons": reasons,
            "confidence": confidence,
            "confidence_measures": {
                "strap_share": float(strap_share) if total else None,
                "estimated_share": float(estimated_share) if total else None,
                "night_markers": markers,
            },
            "caution": caution,
            "tone": tone,
            "rules": {
                "load_high": LOAD_HIGH - 1,
                "load_low": 1 - LOAD_LOW,
                "load_very_low": LOAD_VERY_LOW,
                "very_low_days": VERY_LOW_DAYS,
                "trend_up": TREND_UP,
                "trend_down": -TREND_DOWN,
                "idle_days": IDLE_DAYS,
                "break_days": BREAK_DAYS,
                "hold_days": HOLD_DAYS,
                "sleep_deficit_minutes": SLEEP_DEFICIT_S // 60,
                "fatigue_high": FATIGUE_HIGH,
            },
            "long_change": today["long_change"],
            "short_ratio": today["short_ratio"],
            "level_change": today["level_change"],
            # Figures of the day that gave the status, quoted by its reasons.
            "basis": {
                "day": basis["day"].isoformat(),
                "long_change": basis["long_change"],
                "short_ratio": basis["short_ratio"],
                **basis["figures"],
            },
        }
