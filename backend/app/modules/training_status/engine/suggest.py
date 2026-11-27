"""What to run today and until Sunday, for a runner with no race in view.

Rules of a coach written down, not an optimum: no trial tells what the ideal week is. Each number below is
a convention unless a source is named. They were replayed day by day on fourteen months of one athlete's
history before being written here.

Nothing asks for an entry: a session not run is taken as a day without time and is neither chased nor
counted against the athlete.
"""

import math
import statistics
import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np

from .status import Activity, StatusComputation, day_order

# Coaching conventions unless a line names its source; the cut-offs were set on a replay of one athlete's
# history, not taken from a trial.
# A day counts as a session when sustained load and fast running add up to one. On the workouts the athlete
# programmed over eighteen months this finds 48 session days of 53 and takes 1 easy day of 34 for one.
SESSION_HIGH = 40.0
SESSION_FAST_S = 300.0
# Fast running read on a poor track is not trusted: nothing under the first score, all above the second.
FAST_SPEED_SCORE = (0.90, 0.97)
# Easy days owed after a day: its sustained load or its whole load, whichever asks for more.
RECOVER_HIGH = 65.0
RECOVER_LOAD = 150.0
# A later outing the same day is not part of the usual slot.
SECOND_OUTING_S = 4 * 3600
SLOT_SHARE = 0.35
SLOT_WEEKS = (8, 26)  # a weekday is a slot if it was run often lately or over six months
QUALITY_PER_WEEK = 2  # what the trials in trained runners use; three has not been shown to help
QUALITY_WEEKDAYS = (1, 4, 2, 3, 0, 5)  # Tuesday and Friday first
USUAL_WEEKS = 6
WEEK_RAISE = 0.05
LIGHT_SHARE = 0.8
WEEK_STEP = 1.3  # a week aims at most this far above the better of the last two
GAP_DAYS = 4  # days without a run from which the return starts gently
GAP_SHARE = 2.5  # one easy day for every 2.5 days without running
GAP_EASY_MINUTES = 40.0
RUN_MINUTES = 10.0  # a shorter outing is a warm-up or a few strides, not a run
LONG_STEP = 1.10  # Frandsen 2025: no run over 10 % longer than the longest of the last 30 days
LONG_RAISE = 1.08
LONG_DAYS = 30
LONG_WEEK_SHARE = 0.33  # of the usual weekly distance
LONG_MIN = 1.25  # a long run is at least this many ordinary outings
LONG_PACE = 5.1  # minutes per kilometre a long run is counted at
BIG_LONG_SHARE = 0.5  # long run after a big day, for twice the easy days it asked for
EASY_SCALE = (0.75, 1.3)
EASY_MAX_MINUTES = 75.0
OPTIONAL_MINUTES = 30.0
BLOCKS = ("threshold", "vo2max", "hills")
BLOCK_WEEKS = 4
CYCLE_START = date(2026, 10, 5)  # a Monday; the blocks follow the calendar, nothing is stored
# Markers over a week that have been on this many mornings in a row are the usual state by now.
STALE_DAYS = 5
SLOW_SIGNALS = ("hrv_below", "resting_hr_elevated", "sleep_below_usual")
HELD_SIGNALS = ("unusual_night", "possible_illness")
# One night with the resting pulse up and the HRV under its range: fires on 2.3 % of 644 nights.
NIGHT_BPM = 3.0
NIGHT_PULSE_NIGHTS = 28
NIGHT_HRV_NIGHTS = 60
NIGHT_MIN_NIGHTS = 14
# Metres the athlete can spend above the 30-minute speed. With it the six-minute speed came out at 17.6 and
# 18.1 km/h on the mornings of two track tests that gave 17.6 and 18.1 to 18.4.
RESERVE_M = 200.0
VO2MAX_SHARE = 0.97  # repetitions of two to three minutes are run a little under the six-minute speed

# Repetitions and seconds of each, by week of the block; then the upkeep session and the light one.
# Convention: formats the trials in trained runners use, 16 to 32 minutes of work in the main session.
# Seconds between repetitions: two minutes at threshold pace, as long as the repetition near the six-minute
# speed; on a hill the way back down decides.
RECOVERIES = {"threshold": 120, "vo2max": None, "hills": None}
SESSION_MINUTES = 45.0
# The athlete's own programmed sessions: warm-up and cool-down of ten minutes at the median, a cool-down never
# longer. The warm-up takes whatever the usual slot leaves.
COOL_DOWN_S = 600
WARM_UP_MIN_S = 600
SESSIONS = {
    "threshold": (((3, 480), (3, 600), (2, 900), (2, 480)), (2, 600), (2, 480)),
    "vo2max": (((6, 120), (6, 150), (5, 180), (6, 90)), (6, 120), (6, 90)),
    "hills": (((8, 40), (10, 40), (6, 160), (6, 40)), (6, 40), (6, 40)),
}

# The athlete's rating of a run (1 to 10) against what their own ratings of the half year before give for a
# run like the one done. A mean gap of a point over the last sessions or easy runs moves their dose a step,
# two at most each way; a step wears off after four weeks without the gap. Days kept easy for a reason and a
# lighter week are left as they are. Conventions, replayed on the athlete's ratings of December 2025 to
# November 2026 before being written here.
RATING_DAYS = 120
RATING_FIT_DAYS = 180
RATING_MIN = 20
RATING_LAST = {"hard": (4, 42, 3), "easy": (6, 28, 4)}  # runs looked at, within days, at least
RATING_GAP = 1.0
RATING_STEPS = 2
RATING_FRESH = 2  # new ratings needed after a step before the next one
RATING_DECAY_DAYS = 28
RATING_SHARE = 0.10  # of an easy run, or of each repetition, per step
RATING_REPS = 5  # from this many repetitions a step adds or takes one
HISTORY_DAYS = RATING_DAYS + RATING_FIT_DAYS


@dataclass(frozen=True)
class Rated:
    """The athlete's rating of the run that carries a day, and what was run."""

    rpe: float
    load: float
    minutes: float
    score: float
    race: bool = False


def ramp(value: float, low: float, high: float) -> float:
    """Share of the way from low to high, held between 0 and 1."""
    return min(1.0, max(0.0, (value - low) / (high - low)))


@dataclass
class Day:
    """What was recorded on one day."""

    day: date
    load: float = 0.0
    high: float = 0.0
    fast: float = 0.0  # seconds above the 30-minute pace, weighted by how far the speed can be trusted
    run_minutes: float = 0.0  # of the first outing
    slot_load: float = 0.0
    run_km: float = 0.0
    longest_km: float = 0.0
    all_minutes: float = 0.0  # of every running outing
    rated: Rated | None = None

    @property
    def ran(self) -> bool:
        """Whether a run was recorded that day."""
        return self.run_minutes >= RUN_MINUTES

    @property
    def score(self) -> float:
        """One or more for a session: sustained load and fast running together."""
        return self.high / SESSION_HIGH + self.fast / SESSION_FAST_S

    @property
    def hard(self) -> bool:
        """Whether the day counts as a session."""
        return self.score >= 1.0

    @property
    def rating(self) -> Rated | None:
        """The rating to read: none for a race, nor for a session left at one or two, a default never set."""
        r = self.rated
        if r is None or r.race or (self.hard and r.rpe <= 2):
            return None
        return r

    @property
    def recover(self) -> int:
        """Easy days the day asks for afterwards."""
        return max(1 if self.hard else 0, math.floor(max(self.high / RECOVER_HIGH, self.load / RECOVER_LOAD)))


@dataclass
class View:
    """Everything the rules read on the morning of a day: only what was recorded before it."""

    day: date
    days: dict[date, Day]
    signals: list[str]
    held: list[str] = field(default_factory=list)  # yesterday's night signals, when this morning is clear
    monday_signals: list[str] = field(default_factory=list)
    pace_60: float | None = None  # s/km
    pace_vo2max: tuple[float, float] | None = None  # slow and fast ends, s/km
    paused: frozenset[date] = frozenset()
    preferred: dict[str, int] = field(default_factory=dict)  # session type: weekday the athlete prefers
    moves: dict[str, date] = field(default_factory=dict)  # main, upkeep or long: day it was moved to this week

    def get(self, day: date) -> Day:
        """The day as recorded, empty when nothing was."""
        return self.days.get(day) or Day(day)


@dataclass
class Suggestion:
    """What one day is given to do, and why."""

    day: date
    kind: str  # rest, easy, quality, long, pause
    minutes: float = 0.0
    load: float = 0.0
    reasons: list[dict[str, Any]] = field(default_factory=list)
    optional: bool = False  # rest would do as well: not counted in the week
    session: dict[str, Any] | None = None
    distance_km: float | None = None
    km: float | None = None  # estimated


def monday(day: date) -> date:
    """Monday of the week of a day."""
    return day - timedelta(days=day.weekday())


def gather(
    activities: list[Activity], parts: dict[uuid.UUID, dict[str, Any]], before: date, days: int = HISTORY_DAYS
) -> dict[date, Day]:
    """Days of training from the analysed activities and their load split, up to the eve of a day."""
    out: dict[date, Day] = {}
    first: dict[date, datetime | None] = {}
    for a in sorted(activities, key=day_order):
        if a.day >= before or (before - a.day).days > days:
            continue
        part = parts[a.activity_id]
        d = out.setdefault(a.day, Day(a.day))
        d.load += part["load"]
        d.high += max(0.0, part["high"])
        if a.sport != "running":
            continue
        start = first.setdefault(a.day, a.start)
        if not (a.start and start and (a.start - start).total_seconds() > SECOND_OUTING_S):
            d.run_minutes += a.minutes
            d.slot_load += part["load"]
        d.all_minutes += a.minutes
        fast = part["fast_seconds"] * ramp(a.speed_score, *FAST_SPEED_SCORE)
        d.fast += fast
        d.run_km += a.distance / 1000
        d.longest_km = max(d.longest_km, a.distance / 1000)
        # The heaviest rated run of the day carries it; a few minutes of warm-up do not, unless they were hard.
        score = max(0.0, part["high"]) / SESSION_HIGH + fast / SESSION_FAST_S
        readable = a.minutes > 0 and (a.minutes >= RUN_MINUTES or score >= 1.0)
        if a.rpe is not None and readable and (d.rated is None or part["load"] > d.rated.load):
            d.rated = Rated(a.rpe, part["load"], a.minutes, score, bool(a.race))
    return out


def unusual_night(day: date, resting: dict[date, float], hrv: dict[date, float]) -> bool:
    """A night with the resting pulse up and the HRV under its usual range, both against the athlete's own past."""
    pulses = [resting[d] for i in range(1, NIGHT_PULSE_NIGHTS + 1) if (d := day - timedelta(days=i)) in resting]
    past = [math.log(hrv[d]) for i in range(1, NIGHT_HRV_NIGHTS + 1) if (d := day - timedelta(days=i)) in hrv]
    if day not in resting or day not in hrv or len(pulses) < NIGHT_MIN_NIGHTS or len(past) < NIGHT_MIN_NIGHTS:
        return False
    return resting[day] >= statistics.median(pulses) + NIGHT_BPM and math.log(hrv[day]) < statistics.fmean(
        past
    ) - statistics.pstdev(past)


def raw_signals(markers: dict[str, Any], night: bool) -> list[str]:
    """Recovery signs of one morning. The fatigue rating is left out: the suggestion asks for no entry."""
    out = []
    if markers["hrv"] and markers["hrv"]["below"]:
        out.append("hrv_below")
    if markers["resting_hr"] and (markers["resting_hr"]["elevated"] or markers["resting_hr"]["acute"]):
        out.append("resting_hr_elevated")
    if markers["sleep"] and markers["sleep"]["below_usual"]:
        out.append("sleep_below_usual")
    if markers["resting_hr"] and markers["resting_hr"]["acute"]:
        out.append("possible_illness")
    if night:
        out.append("unusual_night")
    return out


def fresh_signals(mornings: list[list[str]]) -> list[str]:
    """Signs of the last morning given, without the week-long markers that every earlier morning showed too."""
    now, earlier = mornings[-1], mornings[:-1]
    stale = {s for s in now if s in SLOW_SIGNALS and len(earlier) >= STALE_DAYS and all(s in m for m in earlier)}
    return [s for s in now if s not in stale]


def vo2max_paces(pace_30: float, gamma: float) -> tuple[float, float]:
    """Pace of two to three minute repetitions, between what the long model and the reserve above it give."""
    speed = 1000.0 / pace_30
    ends = (speed / (1 - gamma * math.log(5.0)), speed + RESERVE_M / 360.0)
    return 1000.0 / (VO2MAX_SHARE * min(ends)), 1000.0 / (VO2MAX_SHARE * max(ends))


def week_days(view: View, start: date) -> list[Day]:
    """The seven days of the week starting on a Monday."""
    return [view.get(start + timedelta(days=i)) for i in range(7)]


def paused_days(pauses: list[tuple[date, date | None]], run_days: set[date], today: date) -> frozenset[date]:
    """Days of the declared pauses, given as (first day, last day or None).

    One not ended by hand ends on the eve of the first run after the day it was declared, so that coming back
    needs nothing but running.
    """
    out: set[date] = set()
    for first, last in pauses:
        if last is None:
            last = min((d - timedelta(days=1) for d in run_days if d > first), default=today)
        out.update(first + timedelta(days=i) for i in range((last - first).days + 1))
    return frozenset(out)


def past_weeks(view: View, before: date, weeks: int) -> list[list[Day]]:
    """Complete calendar weeks before a Monday, oldest first, without those mostly spent in a declared pause."""
    out = []
    for k in range(weeks, 0, -1):
        start = before - timedelta(days=7 * k)
        if sum(1 for i in range(7) if start + timedelta(days=i) in view.paused) < 3:
            out.append(week_days(view, start))
    return out


def slots(view: View, before: date) -> tuple[dict[int, tuple[float, float]], float]:
    """Share of weeks with a run and usual length for each weekday; share of weekends with a run."""
    out = {}
    for weekday in range(7):
        shares, minutes = [], 0.0
        for weeks in SLOT_WEEKS:
            days = [w[weekday] for w in past_weeks(view, before, weeks)]
            ran = [d for d in days if d.ran]
            shares.append(len(ran) / len(days) if days else 0.0)
            if not minutes and len(ran) >= 3:
                minutes = statistics.median(d.run_minutes for d in ran)
        out[weekday] = (max(shares), minutes)
    weekends = []
    for weeks in SLOT_WEEKS:
        past = past_weeks(view, before, weeks)
        weekends.append(sum(1 for w in past if w[5].ran or w[6].ran) / len(past) if past else 0.0)
    return out, max(weekends)


def rates(view: View, before: date) -> tuple[float, float, float]:
    """Load per easy minute, load of a session day and usual length of a run, from the last eight weeks."""
    easy, quality, km = [], [], []
    for i in range(1, 57):
        d = view.get(before - timedelta(days=i))
        if not d.ran:
            continue
        km.append(d.longest_km)
        if d.hard:
            quality.append(d.load)
        elif d.run_minutes >= 20:
            easy.append((d.slot_load or d.load) / d.run_minutes)
    return (
        statistics.median(easy) if easy else 1.2,
        statistics.median(quality) if len(quality) >= 2 else 105.0,
        statistics.median(km) if km else 8.0,
    )


def easy_pace(view: View, before: date) -> float:
    """Seconds per kilometre of the easy runs of the last eight weeks; the long run pace without any."""
    paces = []
    for i in range(1, 57):
        d = view.get(before - timedelta(days=i))
        if d.ran and not d.hard and d.run_minutes >= 20 and d.run_km:
            paces.append(d.all_minutes * 60 / d.run_km)
    return statistics.median(paces) if paces else LONG_PACE * 60


def restart(view: View) -> tuple[int, int] | None:
    """Easy days left after a stretch without running, today included, and the length of that stretch."""
    day = view.day
    runs = sorted(d.day for d in view.days.values() if d.ran and d.day < day)
    if not runs:
        return None

    def owed(gap: int, declared: int) -> int:
        if declared >= 2:
            gap = max(gap, GAP_DAYS)
        return min(14, round(gap / GAP_SHARE)) if gap >= GAP_DAYS else 0

    gap = (day - runs[-1]).days - 1
    if owed(gap, 0):
        return owed(gap, 0), gap
    for k in range(len(runs) - 1, 0, -1):
        if (day - runs[k]).days > 14:
            break
        gap = (runs[k] - runs[k - 1]).days - 1
        declared = sum(1 for i in range(1, gap + 1) if runs[k - 1] + timedelta(days=i) in view.paused)
        left = owed(gap, declared) - (day - runs[k]).days
        if left > 0:
            return left, gap
    return None


def week_target(view: View, start: date) -> tuple[float, dict[str, Any]]:
    """Load aimed at for the week starting on a Monday, and why."""
    weeks = past_weeks(view, start, USUAL_WEEKS)
    loads = [sum(d.load for d in w) for w in weeks] or [0.0]
    usual = statistics.median(loads)
    recent = loads[-2:]
    ceiling = max(WEEK_STEP * max(recent), 0.4 * usual)
    why: dict[str, Any]
    if view.monday_signals:
        target, why = LIGHT_SHARE * usual, {"code": "light_signals", "signals": view.monday_signals}
    elif len(loads) >= 3 and all(w >= usual for w in loads[-3:]):
        target, why = LIGHT_SHARE * usual, {"code": "light_full_weeks"}
    else:
        held = ramp(min(recent) / usual, 0.8, 1.0) if usual else 0.0
        target, why = usual * (1 + WEEK_RAISE * held), {"code": "usual", "usual": usual, "raised": WEEK_RAISE * held}
    if target > ceiling:
        target, why = ceiling, {"code": "gradual_return", "best_recent": max(recent)}
    return target, why


def long_run(view: View, start: date) -> tuple[float, float, float]:
    """Distance of the week's long run, the recent long runs it starts from, and its ceiling."""
    weeks = [w for w in past_weeks(view, start, USUAL_WEEKS) if any(d.ran for d in w)]
    # A race or any other big day is not a long run to build on.
    longest = [km for w in weeks if (km := max((d.longest_km for d in w if d.recover <= 1), default=0.0)) > 0]
    volume = statistics.median(sum(d.run_km for d in w) for w in weeks) if weeks else 0.0
    month = max((view.get(view.day - timedelta(days=i)).longest_km for i in range(1, LONG_DAYS + 1)), default=0.0)
    recent = statistics.mean(longest[-3:]) if longest else month
    km = min(LONG_RAISE * recent, LONG_STEP * month, LONG_WEEK_SHARE * volume if volume else 99.0)
    return km, recent, LONG_STEP * month


def block(start: date) -> tuple[str, int]:
    """Quality the week of a Monday works on, and its place in the four weeks of the block."""
    weeks = (start - CYCLE_START).days // 7
    return BLOCKS[(weeks // BLOCK_WEEKS) % len(BLOCKS)], weeks % BLOCK_WEEKS


def rating_features(r: Rated) -> list[float]:
    """What a rating is read against: load per minute, duration and how hard the run was."""
    return [1.0, r.load / r.minutes, math.log(r.minutes), min(r.score, 4.0)]


def rating_steps(view: View) -> dict[str, int]:
    """Steps the ratings move the sessions and the easy runs by this morning, each from -2 to 2."""
    steps = {"hard": 0, "easy": 0}
    since = dict.fromkeys(steps, RATING_FRESH)
    last: dict[str, date] = {}
    gaps: dict[str, list[tuple[date, float]]] = {g: [] for g in steps}
    first = view.day - timedelta(days=RATING_DAYS)
    for i in range(RATING_DAYS + 1):
        d = first + timedelta(days=i)
        for g in steps:
            if steps[g] and (d - last[g]).days >= RATING_DECAY_DAYS:
                steps[g] -= 1 if steps[g] > 0 else -1
                last[g] = d
        day = view.get(d)
        r = day.rating
        if d == view.day or r is None:
            continue
        past = [x for k in range(1, RATING_FIT_DAYS + 1) if (x := view.get(d - timedelta(days=k)).rating)]
        if len(past) < RATING_MIN:
            continue
        coef = np.linalg.lstsq(np.array([rating_features(x) for x in past]), [x.rpe for x in past], rcond=None)[0]
        g = "hard" if day.hard else "easy"
        gaps[g].append((d, r.rpe - float(np.dot(coef, rating_features(r)))))
        since[g] += 1
        n, within, least = RATING_LAST[g]
        recent = [gap for k, gap in gaps[g][-n:] if (d - k).days <= within]
        if len(recent) < least or since[g] < RATING_FRESH:
            continue
        mean = statistics.fmean(recent)
        move = -1 if mean >= RATING_GAP else 1 if mean <= -RATING_GAP else 0
        if not move:
            continue
        last[g] = d  # still off: the step holds
        if abs(steps[g] + move) <= RATING_STEPS:
            steps[g] += move
            since[g] = 0
    return steps


def session(
    name: str, week: int, main: bool, light: bool, view: View, slot_minutes: float = 0.0, step: int = 0
) -> dict[str, Any]:
    """Repetitions, paces and phases of a session, filling the usual slot when the work fits in it.

    A step from the ratings adds or takes a repetition, or a tenth of each when there are few.
    """
    by_week, upkeep, lighter = SESSIONS[name]
    reps, seconds = lighter if light else by_week[week] if main else upkeep
    if reps >= RATING_REPS:
        reps += step
    else:
        seconds = round(seconds * (1 + RATING_SHARE * step) / 30) * 30
    # On a hill the jog back down takes about as long as the climb.
    recovery = RECOVERIES[name]
    if recovery is None:
        recovery = seconds
    work = reps * seconds + (reps - 1) * recovery
    total = max(round(max(slot_minutes, SESSION_MINUTES) * 60), work + WARM_UP_MIN_S + COOL_DOWN_S)
    out = {
        "type": name,
        "main": main,
        "reps": reps,
        "rep_seconds": seconds,
        "recovery_seconds": recovery,
        "pace_slow": None,
        "pace_fast": None,
        "warmup_seconds": total - work - COOL_DOWN_S,
        "cooldown_seconds": COOL_DOWN_S,
        "seconds": total,
    }
    if name == "threshold":
        out["pace_slow"] = out["pace_fast"] = view.pace_60
    elif name == "vo2max" and view.pace_vo2max:
        out["pace_slow"], out["pace_fast"] = view.pace_vo2max
    return out


def plan(view: View) -> tuple[dict[date, Suggestion], dict[str, Any]]:
    """Suggestions from this morning to Sunday, and the figures of the week."""
    today = view.day
    start = monday(today)
    days = [today + timedelta(days=i) for i in range((start + timedelta(days=6) - today).days + 1)]
    info: dict[str, Any] = {"start": start}

    if today in view.paused:
        return {d: Suggestion(d, "pause", reasons=[{"code": "paused"}]) for d in days}, info

    target, target_why = week_target(view, start)
    light = target_why["code"].startswith("light")
    rated = rating_steps(view)
    name, week = block(start)
    other = "vo2max" if name == "threshold" else "threshold"
    slot, weekend = slots(view, start)
    easy_rate, quality_load, usual_km = rates(view, start)
    done = [view.get(start + timedelta(days=i)) for i in range((today - start).days)]
    done_load = sum(d.load for d in done)
    info.update(target=target, target_why=target_why, block=name, block_week=week + 1, done=done_load)

    def has_slot(d: date) -> bool:
        return slot[d.weekday()][0] >= SLOT_SHARE

    # Days that must stay easy: the return from a stop, what recent big days still ask for, this morning's signs.
    forced: dict[date, tuple[str, dict[str, Any]]] = {}
    back = restart(view)
    if back:
        left, gap = back
        for d in days[:left]:
            forced[d] = ("restart", {"code": "restart", "days_off": gap})
    for i in range(1, 8):
        past = view.get(today - timedelta(days=i))
        for k in range(1, past.recover + 1):
            d = past.day + timedelta(days=k)
            if d in days and d not in forced:
                kind = "big" if past.recover > 1 else "recover"
                forced[d] = (kind, {"code": "after_" + kind, "day": past.day.isoformat(), "easy_days": past.recover})
    signs = view.signals or view.held
    if signs and today not in forced:
        forced[today] = ("signal", {"code": "signals" if view.signals else "day_after_signals", "signals": signs})

    long_km, recent_km, cap_km = long_run(view, start)
    if light:
        long_km *= LIGHT_SHARE
    # A long run is longer than an ordinary outing, and only Saturday's can stand in for Sunday's.
    long_km = min(max(long_km, LONG_MIN * usual_km), cap_km) if cap_km else long_km
    long_done = any(d.day.weekday() == 5 and d.longest_km >= 0.85 * long_km for d in done)
    long_day = start + timedelta(days=6)
    blocked: set[date] = set()
    moved_long = view.moves.get("long")
    if moved_long is not None and moved_long in days:
        if forced.get(moved_long, ("signal",))[0] == "signal":
            long_day = moved_long
        else:
            blocked.add(moved_long)
    # Signs shorten the long run; a return or a big day the day before replace it with an easy run.
    plan_long = (
        weekend >= SLOT_SHARE
        and not long_done
        and long_day in days
        and forced.get(long_day, ("signal",))[0] == "signal"
    )
    long_why = [{"code": "long_basis", "recent_km": recent_km, "cap_km": cap_km}]
    if signs and long_day == today:
        long_km *= LIGHT_SHARE
        long_why.insert(0, {"code": "long_shortened", "signals": signs})
    for i in range(1, 15):
        past = view.get(long_day - timedelta(days=i))
        if past.recover > 1 and i <= 2 * past.recover:
            long_km *= BIG_LONG_SHARE
            long_why.insert(0, {"code": "long_halved", "day": past.day.isoformat()})
            break
    if long_km < LONG_MIN * usual_km:
        plan_long = False  # too short to be called a long run: an ordinary easy run instead
    info.update(long_km=long_km)

    needed = max(0, QUALITY_PER_WEEK - sum(1 for d in done if d.hard))
    kinds = {"main": name, "upkeep": other}

    def pinned(role: str) -> date | None:
        weekday = view.preferred.get(kinds[role])
        return view.moves.get(role) or (start + timedelta(days=weekday) if weekday is not None else None)

    # A session run on the day it was moved to, or on its preferred day, is the one already done.
    ran = {
        role
        for role in ("main", "upkeep")
        if (pinned_day := pinned(role)) and pinned_day < today and view.get(pinned_day).hard
    }
    roles = [role for role in ("upkeep", "main") if role not in ran][-needed:] if needed else []
    placed: dict[str, date] = {}
    how: dict[date, str] = {}
    unavailable: dict[str, date] = {}

    def near_hard(d: date, taken: Collection[date]) -> bool:
        return any(n in taken or (plan_long and n == long_day) for n in (d - timedelta(days=1), d + timedelta(days=1)))

    # What the athlete moved this week comes first, then the days they prefer, then the usual slots.
    for role in roles:
        moved_day = view.moves.get(role)
        if moved_day is None or moved_day not in days or moved_day in placed.values():
            continue
        if moved_day in forced or (plan_long and moved_day == long_day):
            blocked.add(moved_day)
            continue
        placed[role], how[moved_day] = moved_day, "moved"
    for role in roles:
        weekday = view.preferred.get(kinds[role])
        if role in placed or weekday is None:
            continue
        d = start + timedelta(days=weekday)
        if d in days and d not in forced and d != long_day and not near_hard(d, placed.values()):
            placed[role], how[d] = d, "preferred_day"
        elif d in days:
            unavailable[role] = d
    free = [role for role in roles if role not in placed]
    chosen: list[date] = list(placed.values())
    found: list[date] = []
    for weekday in QUALITY_WEEKDAYS:
        d = start + timedelta(days=weekday)
        if len(found) >= len(free) or d not in days or d in forced or not has_slot(d) or d in chosen:
            continue
        if plan_long and d == long_day:
            continue
        if near_hard(d, chosen):
            continue
        chosen.append(d)
        found.append(d)
    # Without a move or a preference the later day holds the block's session, and so does a lone day.
    for role, d in zip(reversed(free), sorted(found, reverse=True), strict=False):
        placed[role] = d
    role_of = {d: role for role, d in placed.items()}
    chosen = sorted(role_of)

    out = {}
    for d in days:
        share, minutes = slot[d.weekday()]
        why = [forced[d][1]] if d in forced and not (plan_long and d == long_day) else []
        if d in blocked:
            why.append({"code": "move_blocked"})
        if d in chosen:
            main = role_of[d] == "main"
            load = quality_load * (0.75 if light else 1.0 if main else 0.85)
            why.append({"code": "block_main" if main else "block_upkeep", "block": name})
            if d in how:
                why.append({"code": how[d]})
            if role_of[d] in unavailable:
                why.append({"code": "preferred_unavailable", "day": unavailable[role_of[d]].isoformat()})
            if how.get(d) == "moved" and any(n < d for n in chosen if abs((n - d).days) == 1):
                why.append({"code": "back_to_back"})
            step = 0 if light else rated["hard"]
            if step:
                why.append({"code": "rating_more_work" if step > 0 else "rating_less_work"})
            workout = session(name if main else other, week, main, light, view, minutes, step)
            out[d] = Suggestion(d, "quality", workout["seconds"] / 60, load, why, session=workout)
        elif plan_long and d == long_day:
            minutes = long_km * LONG_PACE
            moved = [{"code": "moved"}] if d == moved_long else []
            out[d] = Suggestion(
                d, "long", minutes, minutes * easy_rate * 1.1, why + moved + long_why, distance_km=long_km
            )
        elif plan_long and moved_long == long_day and d == long_day + timedelta(days=1):
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [*why, {"code": "after_long"}], optional=True)
        elif d == long_day and long_done:
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [{"code": "long_done"}], optional=True)
        elif has_slot(d):
            if d - timedelta(days=1) in chosen:
                why.append({"code": "after_session"})
            out[d] = Suggestion(d, "easy", minutes or OPTIONAL_MINUTES, (minutes or OPTIONAL_MINUTES) * easy_rate, why)
        elif back and d == today:
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, OPTIONAL_MINUTES * easy_rate, why)
        elif d.weekday() == 5 and plan_long and long_day.weekday() == 6:
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [*why, {"code": "or_long_run"}], optional=True)
        else:
            out[d] = Suggestion(
                d, "easy", OPTIONAL_MINUTES, 0.0, [*why, {"code": "rare_day", "share": share}], optional=True
            )

    if "possible_illness" in view.signals and out[today].kind in ("easy", "long"):
        out[today] = Suggestion(today, "rest", reasons=[{"code": "possible_illness"}])

    # Easy runs stretch or shrink so that the week lands near its target; nothing is caught up beyond that.
    easy = [s for s in out.values() if s.kind == "easy" and not s.optional]
    fixed = done_load + sum(s.load for s in out.values() if s.kind != "easy")
    if easy:
        wanted = (target - fixed) / sum(s.load for s in easy)
        scale = min(max(wanted, EASY_SCALE[0]), EASY_SCALE[1])
        for s in easy:
            short = s.day in forced and forced[s.day][0] in ("restart", "big")
            cap = GAP_EASY_MINUTES if short else EASY_MAX_MINUTES
            planned = min(s.minutes * scale, cap)
            step = 0 if light or s.day in forced else rated["easy"]
            s.minutes = min(planned * (1 + RATING_SHARE * step), cap)
            if s.minutes != planned:
                s.reasons.append({"code": "rating_longer" if s.minutes > planned else "rating_shorter"})
            s.load = s.minutes * easy_rate
    pace = easy_pace(view, start)
    planned_km: list[float] = []
    for s in out.values():
        s.km = km = distance(s, pace)
        if not s.optional:
            planned_km.append(km)
    info["projected"] = done_load + sum(s.load for s in out.values())
    info["projected_km"] = sum(d.run_km for d in done) + sum(planned_km)
    info["mode"] = "restart" if back else "light" if light else "normal"
    return out, info


def distance(s: Suggestion, pace: float) -> float:
    """Kilometres a suggestion comes to, at the easy pace given in seconds per kilometre."""
    if s.distance_km is not None:
        return s.distance_km
    x = s.session
    if not x:
        return 0.0 if s.kind in ("rest", "pause") else s.minutes * 60 / pace
    reps = x["reps"] * x["rep_seconds"]
    fast = (x["pace_slow"] + x["pace_fast"]) / 2 if x["pace_slow"] and x["pace_fast"] else pace
    return (x["seconds"] - reps) / pace + reps / fast


def done_days(view: View) -> list[dict[str, Any]]:
    """What was recorded on each day of the week before today."""
    out = []
    for i in range(view.day.weekday()):
        d = view.get(monday(view.day) + timedelta(days=i))
        out.append(
            {
                "day": d.day.isoformat(),
                "load": round(d.load),
                "minutes": round(d.all_minutes),
                "km": round(d.run_km, 1),
                "hard": d.hard,
            }
        )
    return out


def describe(s: Suggestion, ran: Day | None = None) -> dict[str, Any]:
    """A suggestion as the page receives it; `ran` is what was recorded today, which marks today done."""
    return {
        "day": s.day.isoformat(),
        "is_done": ran is not None and ran.day == s.day and ran.ran,
        "kind": s.kind,
        "minutes": round(s.minutes),
        "load": round(s.load),
        "optional": s.optional,
        "session": s.session,
        "distance_km": s.distance_km,
        "km": None if s.km is None else round(s.km, 1),
        "reasons": s.reasons,
    }


def build(
    comp: StatusComputation,
    activities: list[Activity],
    parts: dict[uuid.UUID, dict[str, Any]],
    pace_30: float,
    pace_60: float,
    gamma: float,
    today: date,
    paused: frozenset[date] = frozenset(),
    preferred: dict[str, int] | None = None,
    moves: dict[str, date] | None = None,
) -> dict[str, Any]:
    """The suggestion of a day as the page shows it.

    It is drawn from what was recorded before that day, so that it does not change once the athlete has
    run; what was run today is given beside it. comp: the status computation, read for the recovery
    markers of the last mornings.
    """

    def signals(day: date) -> list[str]:
        mornings = []
        for k in range(STALE_DAYS, -1, -1):
            d = day - timedelta(days=k)
            mornings.append(raw_signals(comp.markers(d), unusual_night(d, comp.resting, comp.hrv_values)))
        return fresh_signals(mornings)

    now = signals(today)
    held = [] if now else [s for s in signals(today - timedelta(days=1)) if s in HELD_SIGNALS]
    paces = vo2max_paces(pace_30, gamma)
    days = gather(activities, parts, today)
    view = View(today, days, now, held, signals(monday(today)), pace_60, paces, paused, preferred or {}, moves or {})
    suggestions, week = plan(view)
    ran = gather(activities, parts, today + timedelta(days=1), days=1).get(today)
    week["start"] = week["start"].isoformat()
    week["done_days"] = done_days(view)
    return {
        "day": today.isoformat(),
        "signals": now,
        "held": held,
        "week": week,
        "days": [describe(s, ran) for s in suggestions.values()],
        "done_today": {"load": round(ran.load), "minutes": round(ran.run_minutes), "km": ran.run_km, "hard": ran.hard}
        if ran
        else None,
        "paces": {
            "threshold": pace_60,
            "vo2max_slow": paces[0],
            "vo2max_fast": paces[1],
            "easy": easy_pace(view, monday(today)),
        },
    }
