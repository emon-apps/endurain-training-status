"""Race time prediction.

Sustainable speed falls with the logarithm of duration, v(T) = v_m * (1 - gamma * ln(T / 360 s))
(Mulligan et al. 2018, Emig and Peltonen 2020). The athlete's level is the log of the speed they can hold for
one hour. It is tracked by a Kalman filter fed with races and with the best efforts found in training, which
only count as evidence that the athlete is at least that good. What is known about the level is kept apart
for each side: an effort that was not all-out says nothing about how much faster the athlete could be.
"""

from dataclasses import dataclass, field

import numpy as np

REFERENCE_S = 3600.0  # the level is the speed held for one hour, definition
MIN_EFFORT_S = 720  # judgement
GAMMA_PRIOR = (0.07, 0.025)  # mean: judgement; spread: replay of 2026-10
RACE_DISTANCES = {"5k": 5000.0, "10k": 10000.0, "half": 21097.5, "marathon": 42195.0}
STANDARD_TOLERANCE = 0.03  # Emig and Peltonen 2020

SIGMA_RACE = 0.02  # Hopkins 2001: 1.2 to 4.2 % from one race to the next
SIGMA_RACE_HILLY = 0.02  # judgement
SIGMA_RACE_BELOW = 0.05  # judgement
SIGMA_EFFORT = 0.03  # judgement, report 02 section 1.2 D
EFFORT_MARGIN = 0.005  # judgement
DRIFT = 0.0035  # per sqrt(day), about 2 % per month. Judgement
MODEL_SD = 0.025  # race-day variability not captured by the level. Judgement
GAMMA_PAIR_DAYS = 400  # replay of 2026-10
GAMMA_PAIR_NOISE = 0.028  # two races at 2 % each, judgement
FLAT_CLIMB = 0.006  # metres climbed per metre run, replay of 2026-10
# Detraining. Judgement, none of these figures can be checked on the athlete's own history. Loosely after
# Coyle 1984 (about 7 % lost after 21 days off). Hickson 1982 saw performance kept for 15 weeks of reduced
# volume, but only with intensity maintained (Hickson 1985), which a much lower load rarely does.
STOP_SHARE = 0.2  # last seven days against the usual week
# Counted once the last seven days are near empty, so the level starts falling some ten days after the last
# session: a taper of one to two weeks costs nothing (Mujika and Padilla 2003).
STOP_GRACE_DAYS = 4
STOP_DECLINE = 0.0025  # per day
STOP_CAP = 0.10
REDUCED_SHARE = 0.7  # usual load against what it was when the level was last shown
REDUCED_GRACE_DAYS = 42
REDUCED_DECLINE = 0.002 / 7  # per day
REDUCED_CAP = 0.04
# Training less than when the level was last shown, the athlete is taken to be no better than then. Judgement,
# checked on the replay of 2026-10 (same eight races out of nine inside the range).
FAST_HOLD_SHARE = 0.9
MILES = 1609.344  # definition
BAND_Z = 1.28  # 80 % interval of a normal law, definition
# Narrowest range shown, faster and slower side. Judgement, report 02 section 1.2 E.
RANGE_FLOOR = {"5k": (0.03, 0.04), "10k": (0.035, 0.045), "half": (0.04, 0.06)}
# How far the training supports a marathon, from not at all to fully. Judgement: each ramp is centred on the
# threshold it replaced (30 km a week, a run of 25 km within eight weeks), so that one run growing a day older
# no longer moves the range all at once.
READY_WEEKLY_KM = (20.0, 40.0)
READY_LONG_KM = (20.0, 30.0)
READY_LONG_DAYS = (28.0, 84.0)
SLOW_SKEW = (2.5, 1.5)  # slow side of the marathon range, training not supporting it and supporting it


def endurance_ratio(duration_s: float, gamma: float) -> float:
    """Sustainable speed at this duration relative to the one-hour speed."""
    return (1 - gamma * np.log(duration_s / 360.0)) / (1 - gamma * np.log(REFERENCE_S / 360.0))


def implied_level(speed: float, duration_s: float, gamma: float) -> float:
    return float(np.log(speed / endurance_ratio(duration_s, gamma)))


def race_time(level: float, distance_m: float, gamma: float) -> float:
    speed_1h = np.exp(level)
    duration = distance_m / speed_1h
    for _ in range(50):
        duration = distance_m / (speed_1h * endurance_ratio(duration, gamma))
    return float(duration)


def ramp(value: float, low: float, high: float) -> float:
    return float(np.clip((value - low) / (high - low), 0.0, 1.0))


def long_run_support(runs: list[tuple[int, float]]) -> float:
    """How far the long runs still carry a marathon, from 0 to 1. runs: (days ago, km)."""
    return max((ramp(km, *READY_LONG_KM) * (1 - ramp(days, *READY_LONG_DAYS)) for days, km in runs), default=0.0)


def official_distance(distance_m: float) -> float:
    """Snap a measured distance to the standard race distance it most likely was."""
    for standard in RACE_DISTANCES.values():
        if abs(distance_m / standard - 1) < STANDARD_TOLERANCE:
            return standard
    return distance_m


@dataclass
class Effort:
    day: int
    points: list[tuple[float, float]]  # (duration in s, flat-equivalent speed in m/s)
    race: bool = False
    confirmed: bool = False  # marked as a race by the athlete
    flat: bool = True
    activity_id: int | None = None
    maximal: set[float] = field(default_factory=set)  # durations whose heart rate shows an all-out effort

    def best(self, gamma: float) -> tuple[float, float, float] | None:
        """(level, duration, speed) of the point that says most about the athlete."""
        levels = [(implied_level(v, d, gamma), d, v) for d, v in self.points if d >= MIN_EFFORT_S and v > 0]
        return max(levels) if levels else None

    def level(self, gamma: float) -> float | None:
        best = self.best(gamma)
        return best[0] if best else None


@dataclass
class DayLevel:
    day: int
    level: float
    sd: float  # how much better the athlete may be
    evidence_day: int | None = None
    evidence: Effort | None = None
    sd_slow: float | None = None  # how much worse
    declined: float = 0.0  # level taken away by detraining since the first day
    aged: float = 0.0  # variance the slow side gained since the first day

    def __post_init__(self):
        if self.sd_slow is None:
            self.sd_slow = self.sd


@dataclass
class LevelHistory:
    gamma: float
    gamma_personal: bool
    days: list[DayLevel] = field(default_factory=list)
    gamma_sd: float = GAMMA_PRIOR[1]


def run_filter(
    efforts: list[Effort],
    gamma: float,
    first_day: int,
    last_day: int,
    chronic_load: np.ndarray | None = None,
    daily_load: np.ndarray | None = None,
) -> list[DayLevel]:
    """
    chronic_load, daily_load: usual and daily training load for each day from first_day to last_day. The level
    holds as long as training goes on. It only falls after some ten days of near rest, or slowly after six weeks
    well below the load at which it was last shown; in between, a lower load widens the slow side of the range
    and stops the fast side at the level of that last showing.
    """
    by_day: dict[int, list[Effort]] = {}
    for effort in efforts:
        by_day.setdefault(effort.day, []).append(effort)
    early = [lv for e in sorted(efforts, key=lambda e: e.day)[:10] if (lv := e.level(gamma)) is not None]
    level = max(early) if early else float(np.log(3.0))
    fast = slow = 0.08**2
    reference_load = None
    shown_load = None  # usual load when the level was last shown
    load_now = 0.0
    stopped_days = 0
    reduced_days = 0.0
    lost_stopped = lost_reduced = 0.0
    declined = aged = 0.0
    evidence_day = None
    evidence = None
    out = []
    for day in range(first_day, last_day + 1):
        fast += DRIFT**2
        slow += DRIFT**2
        aged += DRIFT**2
        if chronic_load is not None:
            i = day - first_day
            load_now = float(chronic_load[i])
            if reference_load is None or load_now > reference_load:
                reference_load = load_now
            reduced = load_now < REDUCED_SHARE * reference_load
            stopped = False
            if daily_load is not None and i >= 7:
                stopped = float(daily_load[i - 6 : i + 1].sum()) < STOP_SHARE * 7 * float(chronic_load[i - 7])
            stopped_days = stopped_days + 1 if stopped else 0
            reduced_days += reduced
            if stopped_days > STOP_GRACE_DAYS:
                step = min(STOP_DECLINE, STOP_CAP - lost_stopped)
                lost_stopped += step
                level -= step
                declined += step
            elif reduced and reduced_days > REDUCED_GRACE_DAYS:
                step = min(REDUCED_DECLINE, REDUCED_CAP - lost_reduced)
                lost_reduced += step
                level -= step
                declined += step
            if reduced or stopped:
                slow += DRIFT**2
                aged += DRIFT**2
        for effort in by_day.get(day, []):
            best = effort.best(gamma)
            if best is None:
                continue
            value, duration, _ = best
            innovation = value - level
            race = effort.race and effort.confirmed
            if race and effort.flat:
                sigma = SIGMA_RACE if innovation >= 0 else SIGMA_RACE_BELOW
            elif race:
                # Hills and rough ground slow a race beyond what the gradient correction accounts for, so it
                # only shows that the athlete is at least that good.
                if innovation < 0:
                    continue
                sigma = SIGMA_RACE_HILLY
            elif innovation <= EFFORT_MARGIN:
                # A training effort, or a race the athlete has not confirmed, never lowers the level. It still
                # shows the athlete is at least that good, which limits how far below the level may be.
                slow = min(slow, innovation**2 + SIGMA_EFFORT**2)
                continue
            elif duration in effort.maximal:
                sigma = SIGMA_EFFORT
            else:
                sigma = None
            if sigma is None:
                # Not all-out: the athlete is at least that good, and how much better is as unknown as before.
                gain = 1.0
                level = value
                slow = min(slow, SIGMA_EFFORT**2)
            else:
                side = fast if innovation >= 0 else slow
                gain = side / (side + sigma**2)
                level += gain * innovation
                fast *= sigma**2 / (fast + sigma**2)
                slow *= sigma**2 / (slow + sigma**2)
            if reference_load is not None:
                reference_load = (1 - gain) * reference_load + gain * load_now
                shown_load = load_now if shown_load is None else (1 - gain) * shown_load + gain * load_now
            reduced_days *= 1 - gain
            lost_stopped *= 1 - gain
            lost_reduced *= 1 - gain
            evidence_day = day
            evidence = effort
        better = float(np.sqrt(fast))
        if shown_load is not None and load_now < FAST_HOLD_SHARE * shown_load:
            better = min(better, (lost_stopped + lost_reduced) / BAND_Z)
        slower = float(np.sqrt(slow))
        out.append(DayLevel(day, float(level), better, evidence_day, evidence, slower, declined, aged))
    return out


def estimate_gamma(efforts: list[Effort]) -> tuple[float, bool, float]:
    """
    Endurance coefficient from pairs of races of clearly different durations, pulled towards the population
    value, with its standard deviation. Only flat races the athlete confirmed are used: a detected race may not
    have been all-out, and a hilly one is slow for reasons that have nothing to do with endurance.
    """
    races = sorted((e for e in efforts if e.race and e.confirmed and e.flat and e.points), key=lambda e: e.day)
    mean, sd = GAMMA_PRIOR
    weight_sum = 1 / sd**2
    value_sum = mean / sd**2
    pairs = 0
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
    return float(value_sum / weight_sum), pairs > 0, float(1 / np.sqrt(weight_sum))


def track_level(
    efforts: list[Effort],
    first_day: int,
    last_day: int,
    chronic_load: np.ndarray | None = None,
    daily_load: np.ndarray | None = None,
) -> LevelHistory:
    gamma, personal, gamma_sd = estimate_gamma(efforts)
    days = run_filter(efforts, gamma, first_day, last_day, chronic_load, daily_load)
    return LevelHistory(gamma, personal, days, gamma_sd)


def profile_sd(duration_s: float, reference_s: float, gamma: float, gamma_sd: float) -> float:
    """
    What the uncertainty on the endurance coefficient adds to a prediction, in log time: nothing at the
    duration of the effort the level comes from, more and more away from it.
    """
    a, b = np.log(duration_s / 360.0), np.log(reference_s / 360.0)
    return float(abs(a / (1 - gamma * a) - b / (1 - gamma * b)) * gamma_sd)


def interval(
    seconds: float,
    sd: float,
    sd_slow: float | None = None,
    extra_sd: float = 0.0,
    floor: tuple[float, float] = (0.0, 0.0),
    slow_skew: float = 1.0,
) -> tuple[float, float]:
    """80 % interval around a predicted time."""
    fast = float(np.sqrt(sd**2 + extra_sd**2 + MODEL_SD**2))
    slow = float(np.sqrt((sd if sd_slow is None else sd_slow) ** 2 + extra_sd**2 + MODEL_SD**2))
    low = min(float(np.exp(-BAND_Z * fast)), 1 - floor[0])
    high = max(float(np.exp(BAND_Z * slow * slow_skew)), 1 + floor[1])
    return seconds * low, seconds * high


def proven_time(seconds: float, then: DayLevel, now: DayLevel) -> float:
    """
    Slowest time the athlete may be worth over a distance raced in `seconds`. On the day of the race it is that
    very time: what was run cannot be out of reach. Later, another race has its own good or bad day, and
    detraining and drift may have cost something since.
    """
    if now.day == then.day:
        return seconds
    spread = float(np.sqrt(MODEL_SD**2 + now.aged - then.aged))
    return seconds * float(np.exp(now.declined - then.declined + BAND_Z * spread))


def reference_duration(day_level: DayLevel, gamma: float) -> float:
    best = day_level.evidence.best(gamma) if day_level.evidence else None
    return best[1] if best else REFERENCE_S


def race_prediction(day_level: DayLevel, name: str, history: LevelHistory) -> tuple[float, float, float]:
    """(seconds, low, high) for a standard distance up to the half marathon."""
    seconds = race_time(day_level.level, RACE_DISTANCES[name], history.gamma)
    extra = profile_sd(seconds, reference_duration(day_level, history.gamma), history.gamma, history.gamma_sd)
    return (seconds, *interval(seconds, day_level.sd, day_level.sd_slow, extra, RANGE_FLOOR[name]))


def vickers_marathon(shorter_m: float, shorter_s: float, weekly_km: float) -> float:
    """Vickers and Vertosick 2016, model 1: one shorter race plus typical weekly mileage."""
    riegel_speed = 42195.0 / (shorter_s * (42195.0 / shorter_m) ** 1.07)
    speed = 0.16018617 + 0.83076202 * riegel_speed + 0.06423826 * (weekly_km * 1000 / MILES / 10)
    return 42195.0 / speed


def tanda_marathon(weekly_km: float, training_pace_s_per_km: float) -> float:
    """Tanda 2011: marathon pace from eight weeks of mean weekly distance and mean training pace."""
    pace = 17.1 + 140.0 * np.exp(-0.0053 * weekly_km) + 0.55 * training_pace_s_per_km
    return float(pace * 42.195)


@dataclass
class MarathonEstimate:
    seconds: float
    low: float
    high: float
    supported: bool
    parts: dict[str, float]
    readiness: float = 1.0  # how far the training supports the distance, from 0 to 1


def marathon(
    level: float,
    sd: float,
    gamma: float,
    gamma_personal: bool,
    weekly_km: float,
    training_pace: float | None,
    long_run: float,
    sd_slow: float | None = None,
) -> MarathonEstimate:
    """
    Blend the athlete's own curve with volume-aware population models, in log time. long_run: what
    long_run_support makes of the recent long runs.
    """
    own = race_time(level, 42195.0, gamma)
    half = race_time(level, 21097.5, gamma)
    parts = {"own": own, "vickers": vickers_marathon(21097.5, half, weekly_km)}
    weights = {"own": 1 / (0.035 if gamma_personal else 0.08) ** 2, "vickers": 1 / 0.065**2}
    if training_pace:
        parts["tanda"] = tanda_marathon(weekly_km, training_pace)
        weights["tanda"] = 1 / 0.07**2
    total = sum(weights.values())
    log_time = sum(weights[k] * np.log(parts[k]) for k in parts) / total
    seconds = float(np.exp(log_time))
    readiness = min(ramp(weekly_km, *READY_WEEKLY_KM), long_run)
    fast = float(np.sqrt(sd**2 + 1 / total))
    slow = float(np.sqrt((sd if sd_slow is None else sd_slow) ** 2 + 1 / total))
    low, high = interval(seconds, fast, slow, slow_skew=float(np.interp(readiness, (0.0, 1.0), SLOW_SKEW)))
    return MarathonEstimate(seconds, low, high, readiness >= 0.5, parts, readiness)
