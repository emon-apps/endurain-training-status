"""What to run today and until Sunday.

Rules of a coach written down, not an optimum: no trial tells what the ideal week is. Each number below is
a convention unless a source is named. They were replayed day by day on fourteen months of one athlete's
history before being written here.

A race goal, when there is one, only moves the calendar toward its date: the phase of the week, its
sessions, its load, its long run, the race day and the easy days after it. A day kept easy for any other
reason stays easy.

Nothing asks for an entry: a session not run is taken as a day without time and is neither chased nor
counted against the athlete.
"""

import itertools
import math
import statistics
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal, NamedTuple

import numpy as np

from . import predict, strength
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
# The usual raise by state of mind: `WEEK_RAISE` is the normal one.
# `trainingStatus.intent.options.normal.text` and `.performance.text` write 5 % and 10 %: they change with these.
MAINTAIN_RAISE = 0.0  # judgement: the usual week, held
PERFORMANCE_RAISE = 0.10  # judgement: twice the normal raise
LIGHT_SHARE = 0.8
WEEK_STEP = 1.3  # a week aims at most this far above the better of the last two
GAP_DAYS = 4  # days without a run from which the return starts gently
GAP_SHARE = 2.5  # one easy day for every 2.5 days without running
GAP_EASY_MINUTES = 40.0
# Judgement, under this many runs a week: one session from two runs, none from one, and none before `RUN_WEEKS` of the
# last `USUAL_WEEKS` held a run. A runner who runs every other day counts four.
FEW_RUNS = 4
RUN_WEEKS = 4
RUN_MINUTES = 10.0  # a shorter outing is a warm-up or a few strides, not a run
LONG_STEP = 1.10  # Frandsen 2025: no run over 10 % longer than the longest of the last 30 days
LONG_RAISE = 1.08
LONG_DAYS = 30
LONG_WEEK_SHARE = 0.33  # of the usual weekly distance
LONG_MIN = 1.25  # a long run is at least this many ordinary outings
LONG_PACE = 5.1  # minutes per kilometre: the easy pace of a runner with neither a run nor an endurance pace
BIG_LONG_SHARE = 0.5  # long run after a big day, for twice the easy days it asked for
EASY_SCALE = (0.75, 1.3)
EASY_MAX_MINUTES = 75.0
OPTIONAL_MINUTES = 30.0
BLOCKS = ("threshold", "vo2max", "hills")
BLOCK_WEEKS = 4
CYCLE_START = date(2026, 10, 5)  # a Monday; the blocks follow the calendar, nothing is stored
# judgement: one whole turn of the cycle; no study follows a runner on one quality past sixteen weeks
FOCUS_MAX_WEEKS = 12
# The long run of the first and third week of a block takes the block's form: never two weeks in a row.
# convention (research/06b), not a trial: blocks at marathon pace or short surges in the middle of the run, at the
# low end of the doses coaches give, with a quarter of an hour easy at least on each side. A band of ten seconds
# at least, so that the card and the watch show the same one.
LONG_FORM_WEEKS = (0, 2)
LONG_FORMS = {"threshold": "steady", "vo2max": "surges", "hills": "hills"}
LONG_BLOCKS = {"steady": ((2, 600), (2, 720)), "surges": ((6, 30), (8, 30))}  # repetitions, seconds; by week
LONG_RECOVERIES = {"steady": 180, "surges": 270}
LONG_EASY_EDGE_S = 900
LONG_BAND_S = 10.0
LONG_BLOCK_RATE = 2.0  # replay: load of a minute of blocks, in easy minutes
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

# A race goal. The phases follow the coaching conventions; no trial compares one length of specific phase
# with another, and the doses were cut down from what very good runners do.
SPECIFIC_WEEKS = {"5k": 6, "10k": 6, "half": 8, "marathon": 8}  # convention, before the first taper week
TRAIL_LONG_S = 90 * 60  # judgement: a trail expected to take longer gets the eight weeks of a long race
# Wang 2023: pooled optimum 8 to 14 days for 5 and 10 km; Thomas and Busso 2005: 19 days; a half in the middle
# of 10 to 14 days (judgement).
TAPER_DAYS = {"5k": 8, "10k": 8, "half": 12, "marathon": 19}
TAPER_MEAN = 0.50  # share of the usual volume over the taper; Bosquet 2007: cut by 41 to 60 %
TAPER_TAU_DAYS = 4.0  # Banister 1999: a fast decay, four days, did better than a slow one
# Easy days after the race. Convention: a marathon 7 to 14, a half 2 to 4; Daniels, one easy day per 3 km of
# a 5 or 10 km race.
RACE_RECOVERY = {"5k": 2, "10k": 3, "half": 3, "marathon": 10}
TRAIL_RECOVERY = 3  # convention, as for a half
# Judgement: the most a time the athlete aims at speeds up race pace over the prediction of the day. Between the
# gap of their races to the eve's prediction, about 2.4 % on average, and the gap in pace between two neighbouring
# distances, 4 to 5 %. A slower time slows it without a bound.
GOAL_PACE_CAP = 0.03
# A trail is run as the road distance of similar duration, its climb counted as ITRA's kilometre-effort: one
# kilometre per hundred metres (definition).
TRAIL_CLIMB_M_PER_KM = 100.0
TRAIL_GRADE = (10.0, 30.0)  # judgement: metres of climb per kilometre from which it is rolling, then steep
RACE_LOAD_PER_MIN = {"marathon": 2.6, "other": 3.0}  # replay: load per predicted minute of the athlete's races
# The longest a long run of the specific phase aims at, and its share of the usual weekly distance. The guard
# `LONG_STEP` over the longest of the month is applied after them.
HALF_LONG_KM = 22.0  # convention: 21 km once or twice; one more so that a short GPS track still passes 21
MARATHON_LONG_KM = 32.0  # convention: toward 30 to 32 km
HALF_LONG_SHARE = 0.45  # judgement: a third of a 48 km week stops at 16 km and never reaches 21
MARATHON_LONG_SHARE = 0.50  # Knopp 2024: longest run 30.9 km of a 58.6 km peak week in low-volume plans
# Long runs at the goal length after which the long run stops growing: a half "once or twice", a marathon
# "two or three times" (convention); without it the replay planned the full length every week once reached.
LONG_REACHED = {"half": (21.0, 2), "marathon": (30.0, 3)}
MARATHON_LONG_LEAD_WEEKS = 4  # judgement: five steps of a tenth from 20 km start in the last general weeks
# The engine's floors (`EASY_SCALE`, `SESSION_MINUTES`, `LONG_MIN`) would hold a taper week near a quarter
# under the usual. Judgement: easy runs may shrink to this share, and each run stays a run.
TAPER_EASY_SCALE_LOW = 0.30
TAPER_EASY_MIN_MINUTES = 20.0
# When those minimums hold a taper week above its share, an easy run is dropped rather than kept at its minimum;
# convention: at least this share of the usual outings is kept through a taper. A session is never dropped, and
# a taper week never goes above the usual week, in load or in kilometres (judgement).
TAPER_KEEP_RUNS = 0.80
RACE_EVE_MINUTES = 30.0  # judgement: the two days before the race
RACE_WEEK_SESSION_DAYS = (4, 3, 5)  # convention: the last hard session 3 to 5 days before, in this order
RACE_DONE_SHARE = 0.8  # judgement: a warm-up does not mark the race day done, most of the distance does
LONG_DONE_SHARE = 0.85  # judgement: a long run cut a little short is still the week's long run
MAIN_DONE_SHARE = 0.8  # judgement: a main goal session run for most of its proposed time moves its table on
# Reaches a marathon's first specific day from its race day: eight weeks before the Monday of a 19-day taper.
RECORDED_GOAL_DAYS = 84
# Definition: the phases of a race goal whose weeks take `goal_sessions` instead of the block's sessions.
GOAL_PHASES = ("specific", "taper", "race")
# Nothing bounds the day of a race; 52 weeks ahead were planned in 0.5 s, measured on 2026-12-15.
PLANNING_MAX_WEEKS = 52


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


def heavier(load: float, held: float | None) -> bool:
    """Whether a run outweighs the one a day holds so far; at equal load the first one stays."""
    return held is None or load > held


def session_score(high: float, fast: float, repetitions: float) -> float:
    """One or more for a session: sustained load, and fast running or labelled repetitions, whichever is more.

    Not their sum: a repetition run fast on the flat is already in the fast running.
    """
    return high / SESSION_HIGH + max(fast, repetitions) / SESSION_FAST_S


def fast_days(comp: StatusComputation) -> np.ndarray:
    """Whether each day of the daily series held a session, from its runs' sustained load and labelled repetitions.

    Never from the level, which reads these days: fast running is left out. The first threshold is that of the
    day of the run, so that a resting heart rate that moves later leaves a past day as it was.

    Args:
        comp: The computation, its loads computed.

    Returns:
        One flag a day.
    """
    races = comp.race_hr()
    high = np.zeros(comp.n_days)
    repetitions = np.zeros(comp.n_days)
    for a in comp.activities:
        i = comp.index(a.day)
        if a.sport != "running" or not 0 <= i < comp.n_days:
            continue
        lt1, _ = comp.lt1_hr(a.day, comp.lt2_hr(a.day, races)[0])
        high[i] += max(0.0, comp.split(a, {"lt1_hr": lt1}, None)["high"])
        repetitions[i] += a.repetition_seconds
    return np.array([session_score(h, 0.0, r) >= 1 for h, r in zip(high, repetitions, strict=True)], dtype=bool)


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
    repetitions: float = 0.0  # seconds of the repetitions the watch labelled
    activity_id: uuid.UUID | None = None  # of the heaviest run, the one the day opens on
    activity_load: float = 0.0
    other_load: float = 0.0  # of the outings neither running nor strength, already counted in `load`
    other_high: float = 0.0

    @property
    def run_load(self) -> float:
        """Load of the day's running alone, what the week's running plan is read on."""
        return self.load - self.other_load

    @property
    def ran(self) -> bool:
        """Whether a run was recorded that day."""
        return self.run_minutes >= RUN_MINUTES

    @property
    def score(self) -> float:
        """One or more for a session."""
        return session_score(self.high, self.fast, self.repetitions)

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


@dataclass(frozen=True)
class Goal:
    """A race aimed at.

    Its day, distance in metres, kind (5k, 10k, half, marathon, road for a road race at another distance, or trail),
    a trail's climb, and the time the athlete aims at in seconds, None to follow the prediction.
    """

    day: date
    distance_m: float
    kind: str
    ascent_m: float = 0.0
    target_seconds: int | None = None


@dataclass(frozen=True)
class Focus:
    """A quality the athlete chose to work on, for a number of weeks from the Monday ``first_day``."""

    quality: str
    first_day: date
    weeks: int


StateOfMind = Literal["maintain", "normal", "performance"]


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
    moves: dict[str, date] = field(default_factory=dict)  # session role: day it was moved to this week
    goal: Goal | None = None
    races: dict[str, dict[str, float]] = field(default_factory=dict)  # predicted seconds, low and high, by name
    gamma: float = predict.GAMMA_PRIOR[0]
    level: float | None = None  # log of the one-hour speed, None while unknown
    # Today's marathon pace, without a goal, s/km: slow end as on the Predictions page, fast end the athlete's own
    # curve before what the missing preparation costs. Not the race pace projected to a goal's day.
    long_marathon_band: tuple[float, float] | None = None
    intent: StateOfMind = "normal"  # moves only the raise of a usual week
    long_end_strong: bool = False  # what `predict.long_end_strong` says this week
    # past day of this week: the role its recorded suggestion gave it, `main`, `upkeep` or `long`
    recorded_roles: dict[date, str] = field(default_factory=dict)
    runs_per_week: int | None = None  # set by the athlete; None follows their habits
    ran_today: Day | None = None  # what was recorded today, outside `days`; counted by the running days set
    # past day: type and seconds of its recorded suggestion, when that was a goal's main session in a specific week
    recorded_goal_mains: dict[date, tuple[str, float]] = field(default_factory=dict)
    level_known: bool = True  # False while the level is the population constant: no pace to set a session at
    endurance: tuple[float, float] | None = None  # slow and fast ends of the endurance pace shown, s/km
    # Set by `counted` on the morning built; `ahead` keeps them as they are for the weeks it projects.
    runs: int | None = None  # runs of a usual week; None leaves the rules for fewer than `FEW_RUNS` off
    longest_minutes: float | None = None  # longest run of the last `LONG_DAYS` days
    gap_days: int = GAP_DAYS
    focus: Focus | None = None  # the athlete's chosen quality, None to follow the calendar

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


def today_to_sunday(day: date, today: date) -> bool:
    """Whether a day falls from today to the Sunday of this week, both included."""
    return today <= day <= monday(today) + timedelta(days=6)


class Reps(NamedTuple):
    """Repetitions of a session: its type, how many, seconds of each and seconds between two."""

    type: str
    reps: int
    seconds: int
    recovery: int


class Kept(NamedTuple):
    """One of the engine's sessions kept in a goal week, in its upkeep or light form."""

    type: str
    form: str


# Sessions of the specific phase, by week; the last one is kept through the taper. Doses of the coaching
# conventions; the length of a repetition, the recoveries and the progression are judgement inside them.
SPECIFIC_SESSIONS = {
    # 12 to 18 minutes at 5 km pace in repetitions of 2 to 4 minutes, half of one to recover
    "5k": [
        Reps("pace_5k", 5, 150, 90),
        Reps("pace_5k", 4, 180, 90),
        Reps("pace_5k", 5, 180, 90),
        Reps("pace_5k", 4, 240, 120),
        Reps("pace_5k", 6, 180, 90),
        Reps("pace_5k", 4, 240, 120),
        Reps("pace_5k", 5, 180, 90),
        Reps("pace_5k", 6, 180, 90),
    ],
    # 20 to 30 minutes at 10 km pace in repetitions of 1 to 3 km
    "10k": [
        Reps("pace_10k", 5, 240, 90),
        Reps("pace_10k", 4, 360, 90),
        Reps("pace_10k", 3, 480, 120),
        Reps("pace_10k", 5, 300, 90),
        Reps("pace_10k", 4, 420, 90),
        Reps("pace_10k", 3, 600, 120),
        Reps("pace_10k", 5, 300, 90),
        Reps("pace_10k", 4, 420, 90),
    ],
    # 20 to 40 minutes at half pace, in one go or 3 to 4 times 8 to 15 minutes
    "half": [
        Reps("pace_half", 3, 480, 90),
        Reps("pace_half", 3, 600, 90),
        Reps("pace_half", 2, 900, 120),
        Reps("pace_half", 4, 480, 90),
        Reps("pace_half", 3, 720, 90),
        Reps("pace_half", 1, 1800, 0),
        Reps("pace_half", 3, 720, 90),
        Reps("pace_half", 4, 600, 90),
    ],
    # marathon pace, made longer before it is made faster
    "marathon": [
        Reps("pace_marathon", 2, 900, 120),
        Reps("pace_marathon", 3, 900, 120),
        Reps("pace_marathon", 2, 1200, 120),
        Reps("pace_marathon", 3, 1200, 120),
        Reps("pace_marathon", 2, 1500, 120),
        Reps("pace_marathon", 1, 2400, 0),
        Reps("pace_marathon", 2, 1500, 120),
        Reps("pace_marathon", 1, 3000, 0),
    ],
}
# Long climbs for a trail, run by effort, the way back down as long as the climb. Convention; doses judgement.
UPHILL = [
    Reps("uphill_long", 6, 180, 180),
    Reps("uphill_long", 5, 240, 240),
    Reps("uphill_long", 6, 240, 240),
    Reps("uphill_long", 4, 300, 300),
    Reps("uphill_long", 5, 300, 300),
    Reps("uphill_long", 6, 240, 240),
    Reps("uphill_long", 5, 300, 300),
    Reps("uphill_long", 6, 300, 300),
]
# The second session of a specific week, taken in turn (convention): faster than race pace or at threshold.
SPECIFIC_UPKEEP = {
    "5k": (Kept("threshold", "upkeep"), Kept("vo2max", "light")),
    "10k": (Kept("vo2max", "upkeep"), Kept("threshold", "upkeep")),
    "half": (Kept("vo2max", "light"),),
    "marathon": (Kept("vo2max", "light"),),
}
# Judgement: a goal session keeps the preferred day of the engine session it stands for.
PREFERRED_AS = {
    "pace_5k": "vo2max",
    "pace_10k": "vo2max",
    "pace_half": "threshold",
    "pace_marathon": "threshold",
    "uphill_long": "hills",
    "threshold": "threshold",
    "vo2max": "vo2max",
    "hills": "hills",
}


@dataclass(frozen=True)
class Countdown:
    """Where the week of a Monday stands on the way to the goal, as read on one morning."""

    goal: Goal
    road: str  # the road distance the sessions follow
    expected_s: float
    phase: str  # general, lead, specific, taper, race, recovery or after
    first_taper_day: date
    first_specific: date
    specific_weeks: int
    excluded: frozenset[date]  # Mondays of the weeks holding a taper day or the race
    recovery_days: frozenset[date]
    pace: tuple[float, float]  # race pace, slow and fast ends, s/km
    grade: float  # metres of climb per kilometre of a trail
    index: int = 0  # week of the phase, from 0
    share: float = 1.0  # mean share of the usual volume over the taper days of the week
    step: int = 0  # weeks before this one whose main specific session was run, the rank the table is at
    # Set only when `GOAL_PACE_CAP` stopped the time aimed at: its pace and the race pace kept, s/km.
    capped: tuple[float, float] | None = None

    def taper_day(self, d: date) -> bool:
        """A day of the taper, or of the race week after the race; the race day itself is apart."""
        return d != self.goal.day and self.first_taper_day <= d < monday(self.goal.day) + timedelta(weeks=1)

    def share_of(self, d: date) -> float:
        """Share of the usual volume a day aims at: 1 before the taper, the race eve's after the race."""
        if not self.taper_day(d):
            return 1.0
        return taper_share((self.goal.day - self.first_taper_day).days, max(1, (self.goal.day - d).days))


def taper_share(n: int, days_before: int) -> float:
    """Share of the usual volume `days_before` the race, from n to 1, in an n-day taper.

    A decay fast then slow over a floor, the floor set so that the n days average `TAPER_MEAN`. A taper
    entered late starts on the curve where its date puts it.
    """
    decay = [math.exp(-t / TAPER_TAU_DAYS) for t in range(1, n + 1)]
    mean = sum(decay) / n
    floor = (TAPER_MEAN - mean) / (1 - mean)
    return floor + (1 - floor) * decay[n - days_before]


def road_of(goal: Goal, races: dict[str, dict[str, float]], gamma: float, level: float | None) -> tuple[str, float]:
    """The road distance a goal follows and the seconds it is expected to take, a trail's from its climb.

    A road race at another distance follows its profile, `predict.race_profile`, and takes its own time.

    Args:
        goal: The race aimed at.
        races: The predicted times, by name, and under `road` the one of a road race at another distance.
        gamma: Endurance coefficient.
        level: Log of the one-hour speed; a trail reads it, never a time served, which carries a preparation.

    Returns:
        The road distance and the seconds.

    Raises:
        ValueError: A trail without a level.
    """
    if goal.kind == "road":
        return predict.race_profile(goal.distance_m), races["road"]["seconds"]
    if goal.kind != "trail":
        return goal.kind, races[goal.kind]["seconds"]
    if level is None:
        raise ValueError("a trail goal is expected from the level")
    effort = goal.distance_m + goal.ascent_m / TRAIL_CLIMB_M_PER_KM * 1000.0
    seconds = predict.race_time(level, effort, gamma)
    # Compared on the curve: the times served carry what the training lacks for the half and the marathon.
    curve = {name: predict.race_time(level, metres, gamma) for name, metres in predict.RACE_DISTANCES.items()}
    return min(curve, key=lambda k: abs(math.log(curve[k] / seconds))), seconds


def countdown(view: View, start: date) -> Countdown | None:
    """The goal's phase for the week of a Monday; None without a goal, or once it changes nothing any more."""
    goal = view.goal
    # Every phase reads the time expected on the day, which nothing gives without a level: the goal waits for one.
    if goal is None or not view.level_known:
        return None
    today = view.day
    road, expected = road_of(goal, view.races, view.gamma, view.level)
    race_week = monday(goal.day)
    first_taper_day = goal.day - timedelta(days=TAPER_DAYS[road])
    first_taper = monday(first_taper_day)
    excluded = frozenset(first_taper + timedelta(weeks=k) for k in range((race_week - first_taper).days // 7 + 1))
    if goal.kind == "trail":
        # convention (Koop): the 6 or 8 weeks of a 10 km or of a long race, by `TRAIL_LONG_S`
        weeks, easy_days = 6 if expected < TRAIL_LONG_S else 8, TRAIL_RECOVERY
    else:
        weeks, easy_days = SPECIFIC_WEEKS[road], RACE_RECOVERY[road]
    # The taper weeks are kept out of `usual` for as long as they sit in its window.
    if today > goal.day + timedelta(days=easy_days) and start >= race_week + timedelta(weeks=USUAL_WEEKS + 1):
        return None
    recovery = frozenset(goal.day + timedelta(days=k) for k in range(1, easy_days + 1))
    first_specific = first_taper - timedelta(weeks=weeks)
    # A road race at another distance runs its race pace at its own time over its own distance; the side of the band
    # is still the profile's, as the shape of the session is.
    if goal.kind == "road":
        race, metres = view.races["road"], goal.distance_m
    else:
        race, metres = view.races[road], predict.RACE_DISTANCES[road]
    if road in ("5k", "10k"):
        pace = (race["seconds"] / metres * 1000, race["low"] / metres * 1000)
    else:
        pace = (race["high"] / metres * 1000, race["seconds"] / metres * 1000)
    capped = None
    if goal.target_seconds is not None and goal.kind != "trail":
        aimed = goal.target_seconds / race["seconds"]
        ratio = max(1 - GOAL_PACE_CAP, aimed)
        pace = (pace[0] * ratio, pace[1] * ratio)
        if ratio > aimed:
            capped = (goal.target_seconds / metres * 1000, race["seconds"] * ratio / metres * 1000)
    phase, index = "general", 0
    if today > goal.day:
        phase = "recovery" if today in recovery else "after"
    elif start >= first_taper:
        phase, index = "race" if start == race_week else "taper", (start - first_taper).days // 7
    elif start >= first_specific:
        phase, index = "specific", (start - first_specific).days // 7
    elif (
        road == "marathon"
        and goal.kind != "trail"
        and start >= first_specific - timedelta(weeks=MARATHON_LONG_LEAD_WEEKS)
    ):
        phase = "lead"
    grade = goal.ascent_m / (goal.distance_m / 1000) if goal.kind == "trail" else 0.0
    c = Countdown(
        goal,
        road,
        expected,
        phase,
        first_taper_day,
        first_specific,
        weeks,
        excluded,
        recovery,
        pace,
        grade,
        index,
        capped=capped,
    )
    c = replace(c, step=steps_done(view, c, start))
    if phase in ("taper", "race"):
        taper = [d for k in range(7) if c.taper_day(d := start + timedelta(days=k))]
        if taper:
            c = replace(c, share=sum(c.share_of(d) for d in taper) / len(taper))
    return c


def main_table(c: Countdown) -> list[Reps]:
    """The main sessions a goal follows through its specific weeks.

    A road race at another distance takes its profile's table under `pace_race`: `steps_done` reads the type here,
    so a type set only on the session sent would keep the table at its first rank.
    """
    if c.goal.kind == "trail" and c.grade > TRAIL_GRADE[1]:
        return UPHILL
    if c.goal.kind == "road":
        return [spec._replace(type="pace_race") for spec in SPECIFIC_SESSIONS[c.road]]
    return SPECIFIC_SESSIONS[c.road]


def preferred_as(c: Countdown, spec: Reps | Kept) -> str:
    """The engine session whose preferred day a goal session takes; a `pace_race` takes its profile's."""
    return PREFERRED_AS[SPECIFIC_SESSIONS[c.road][0].type if spec.type == "pace_race" else spec.type]


def main_weeks_run(view: View, c: Countdown, before: date) -> set[date]:
    """Mondays of the weeks holding a main specific session of today's table, run for most of its proposed time.

    Not `Day.hard`: a session at marathon pace run in full is not always read as one.

    Args:
        view: The days run and the goal main sessions proposed on them.
        c: The countdown whose table and first specific day the sessions are read against.
        before: First day no longer read.

    Returns:
        The Monday of each week holding such a session from the first specific day to the day before `before`.
    """
    kind = main_table(c)[0].type
    return {
        monday(d)
        for d, (type_, seconds) in view.recorded_goal_mains.items()
        if type_ == kind
        and c.first_specific <= d < before
        and view.get(d).all_minutes * 60 >= MAIN_DONE_SHARE * seconds
    }


def steps_done(view: View, c: Countdown, start: date) -> int:
    """Weeks before `start` holding a main specific session of today's table, run for most of its proposed time."""
    return len(main_weeks_run(view, c, start))


def race_load(c: Countdown) -> float:
    """Load the race itself is counted at in its week."""
    rate = RACE_LOAD_PER_MIN["marathon" if c.road == "marathon" and c.goal.kind != "trail" else "other"]
    return rate * c.expected_s / 60


def gather(
    activities: list[Activity], parts: dict[uuid.UUID, dict[str, Any]], before: date, days: int = HISTORY_DAYS
) -> dict[date, Day]:
    """Days of training from the analysed activities and their load split, up to the eve of a day."""
    out: dict[date, Day] = {}
    first: dict[date, datetime | None] = {}
    for a in sorted(activities, key=day_order):
        if a.day >= before or (before - a.day).days > days:
            continue
        # Strength is not running load: it would raise the week aimed at and mark a hard day no run made.
        if a.sport == "strength":
            continue
        part = parts[a.activity_id]
        d = out.setdefault(a.day, Day(a.day))
        d.load += part["load"]
        d.high += max(0.0, part["high"])
        if a.sport != "running":
            d.other_load += part["load"]
            d.other_high += max(0.0, part["high"])
            continue
        start = first.setdefault(a.day, a.start)
        if not (a.start and start and (a.start - start).total_seconds() > SECOND_OUTING_S):
            d.run_minutes += a.minutes
            d.slot_load += part["load"]
        d.all_minutes += a.minutes
        fast = part["fast_seconds"] * ramp(a.speed_score, *FAST_SPEED_SCORE)
        d.fast += fast
        # Not ramped by the speed score: the laps come from the watch, not from the GPS.
        repetitions = a.repetition_seconds
        d.repetitions += repetitions
        d.run_km += a.distance / 1000
        d.longest_km = max(d.longest_km, a.distance / 1000)
        if heavier(part["load"], None if d.activity_id is None else d.activity_load):
            d.activity_id, d.activity_load = a.activity_id, part["load"]
        # The heaviest rated run of the day carries it; a few minutes of warm-up do not, unless they were hard.
        score = session_score(max(0.0, part["high"]), fast, repetitions)
        readable = a.minutes > 0 and (a.minutes >= RUN_MINUTES or score >= 1.0)
        if a.rpe is not None and readable and heavier(part["load"], None if d.rated is None else d.rated.load):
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


def mostly_paused(start: date, paused: Collection[date]) -> bool:
    """Whether the calendar week starting on a Monday was mostly spent in a declared pause."""
    return sum(1 for i in range(7) if start + timedelta(days=i) in paused) >= 3


def past_weeks(view: View, before: date, weeks: int, excluded: Collection[date] = ()) -> list[list[Day]]:
    """Complete calendar weeks before a Monday, oldest first, without those mostly spent in a declared pause.

    excluded: Mondays of weeks left out as well, the taper and race weeks of a goal.
    """
    out = []
    for k in range(weeks, 0, -1):
        start = before - timedelta(days=7 * k)
        if start in excluded:
            continue
        if not mostly_paused(start, view.paused):
            out.append(week_days(view, start))
    return out


def open_weeks(view: View, before: date, n: int) -> list[list[Day]]:
    """The last `n` complete calendar weeks before a Monday not mostly spent in a declared pause, oldest first.

    Unlike `past_weeks`, a pause does not shorten the list: the weeks before it are looked for.
    """
    out: list[list[Day]] = []
    for k in range(1, HISTORY_DAYS // 7 + 1):
        start = before - timedelta(weeks=k)
        if not mostly_paused(start, view.paused):
            out.insert(0, week_days(view, start))
            if len(out) == n:
                break
    return out


def usual_runs(view: View, before: date) -> int:
    """Runs of a usual week: half the median of the runs of two weeks in a row of the last eight, a half up.

    By pairs so that a runner who alternates three and four counts four; a pair touching a week without a run is
    left out, so that a stop does not lower the count. Eight weeks without a pair move back a week at a time until
    they hold one: a long stop is not a runner who runs little. 0 when no pair was ever run.
    """
    weeks = [sum(1 for d in w if d.ran) for w in open_weeks(view, before, HISTORY_DAYS // 7)]
    for end in range(len(weeks), min(len(weeks), SLOT_WEEKS[0]) - 1, -1):
        pairs = [a + b for a, b in itertools.pairwise(weeks[max(0, end - SLOT_WEEKS[0]) : end]) if a and b]
        if pairs:
            return math.floor(statistics.median(pairs) / 2 + 0.5)
    return 0


def return_gap(view: View, before: date) -> int:
    """Days without a run from which the return starts gently, past the longest gap between two usual weekdays."""
    usual = [weekday for weekday, (share, _) in slots(view, before)[0].items() if share >= SLOT_SHARE]
    if usual:
        apart = max((b - a - 1) % 7 for a, b in zip(usual, usual[1:] + usual[:1], strict=True)) + 1
    elif view.runs_per_week:
        apart = math.ceil(7 / view.runs_per_week) + 1
    else:
        apart = 0
    return max(GAP_DAYS, apart)


def counted(view: View, longest_minutes: float) -> View:
    """The view with its runs of a usual week, the longest run of the month in minutes and its return threshold."""
    start = monday(view.day)
    runs = view.runs_per_week if view.runs_per_week is not None else usual_runs(view, start)
    gap = return_gap(view, start) if runs < FEW_RUNS else GAP_DAYS
    return replace(view, runs=runs, longest_minutes=longest_minutes, gap_days=gap)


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
        # A session another sport made is fatigue, not a running session.
        if session_score(d.high - d.other_high, d.fast, d.repetitions) >= 1.0:
            quality.append(d.run_load)
        elif d.run_minutes >= 20:
            easy.append((d.slot_load or d.run_load) / d.run_minutes)
    return (
        statistics.median(easy) if easy else 1.2,
        statistics.median(quality) if len(quality) >= 2 else 105.0,
        statistics.median(km) if km else 8.0,
    )


def run_paces(days: dict[date, Day], before: date, hard_too: bool) -> list[float]:
    """Seconds per kilometre of the runs of 20 minutes or more of the eight weeks before a day, sessions if asked."""
    paces = []
    for i in range(1, 57):
        d = days.get(before - timedelta(days=i))
        if d is not None and d.ran and (hard_too or not d.hard) and d.run_minutes >= 20 and d.run_km:
            paces.append(d.all_minutes * 60 / d.run_km)
    return paces


def usual_easy_pace(days: dict[date, Day], before: date) -> float | None:
    """Seconds per kilometre of the easy runs of the eight weeks before a day, None without any.

    Args:
        days: Days of training, as `gather` gives them.
        before: The day.

    Returns:
        The median, or None.
    """
    paces = run_paces(days, before, hard_too=False)
    return statistics.median(paces) if paces else None


def easy_pace(view: View, before: date) -> float:
    """Seconds per kilometre the athlete runs easy at, what a long run and an easy run are counted at.

    The median of the easy runs of the last eight weeks; without one, of all the runs of those weeks; without
    any run, the fast end of the endurance pace shown; without that either, `LONG_PACE`.
    """
    for hard_too in (False, True):
        if paces := run_paces(view.days, before, hard_too):
            return statistics.median(paces)
    if view.endurance is not None:
        return view.endurance[1]
    return LONG_PACE * 60


def restart(view: View) -> tuple[int, int] | None:
    """Easy days left after a stretch without running, today included, and the length of that stretch."""
    day = view.day
    runs = sorted(d.day for d in view.days.values() if d.ran and d.day < day)
    if not runs:
        return None

    def owed(gap: int, declared: int) -> int:
        if declared >= 2:
            gap = max(gap, view.gap_days)
        return min(14, round(gap / GAP_SHARE)) if gap >= view.gap_days else 0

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


def back_lately(view: View, sunday: date) -> bool:
    """Whether a stop `restart` reads is still on, or ended in the two weeks before a Sunday.

    Counted up to the Sunday rather than this morning, so that a form withdrawn on Monday does not come back once
    the easy days of the return are over.
    """
    runs = sorted(d.day for d in view.days.values() if d.ran and d.day < view.day)
    if not runs:
        return False
    gap = (view.day - runs[-1]).days - 1
    declared = sum(1 for i in range(1, gap + 1) if runs[-1] + timedelta(days=i) in view.paused)
    if gap >= view.gap_days or declared >= 2:
        return True
    for k in range(len(runs) - 1, 0, -1):
        if (sunday - runs[k]).days > 14:
            break
        gap = (runs[k] - runs[k - 1]).days - 1
        declared = sum(1 for i in range(1, gap + 1) if runs[k - 1] + timedelta(days=i) in view.paused)
        if gap >= view.gap_days or declared >= 2:
            return True
    return False


def week_target(view: View, start: date, c: Countdown | None = None) -> tuple[float, dict[str, Any]]:
    """Load aimed at for the week starting on a Monday, and why; c: where the week stands toward a goal.

    The taper and race weeks are left out of the usual load, so that the return after the race does not start
    from a load cut on purpose.
    """
    weeks = past_weeks(view, start, USUAL_WEEKS, c.excluded if c else ())
    # Running load only: a ride counted here would lengthen the runs ahead of it and shorten them once done.
    loads = [sum(d.run_load for d in w) for w in weeks] or [0.0]
    usual = statistics.median(loads)
    recent = loads[-2:]
    # A paused week is left out of `weeks`: each week's place in its block comes from its own Monday.
    aimed = [usual * (LIGHT_SHARE if fourth_week(w[0].day) else 1.0) for w in weeks[-2:]]
    ceiling = max(WEEK_STEP * max(recent), 0.4 * usual)
    tapering = c is not None and c.phase in ("taper", "race")
    why: dict[str, Any]
    if view.monday_signals:
        target, why = LIGHT_SHARE * usual, {"code": "light_signals", "signals": view.monday_signals}
    elif light_block_week(start, c):
        target, why = LIGHT_SHARE * usual, {"code": "light_block"}
    else:
        # Each week is read against what it aimed at, a fourth week against its light share. A week a sign on
        # Monday lightened is not known afterwards: it reads against the usual load.
        held = ramp(min(load / aim for load, aim in zip(recent, aimed, strict=True)), 0.8, 1.0) if usual else 0.0
        rate = {"maintain": MAINTAIN_RAISE, "normal": WEEK_RAISE, "performance": PERFORMANCE_RAISE}[view.intent]
        target, why = usual * (1 + rate * held), {"code": "usual", "usual": usual, "raised": rate * held}
    if c is not None and tapering:
        # The sum of the week's days: a seventh of the week's own target before the taper, a seventh of the usual
        # load times the day's share inside it. The race is added apart, as fixed load.
        days = [start + timedelta(days=k) for k in range(7)]
        tapered = sum(usual * c.share_of(d) if c.taper_day(d) else target for d in days if d != c.goal.day) / 7
        if tapered < target:
            target, why = tapered, {"code": "taper", "share": c.share, "usual": usual, "was": why["code"]}
    if target > ceiling:
        target, why = ceiling, {"code": "gradual_return", "best_recent": max(recent)}
    return target, why


def long_run(view: View, start: date) -> tuple[float, float, float]:
    """Distance of the week's long run, the recent long runs it starts from, and its ceiling."""
    weeks = [w for w in past_weeks(view, start, USUAL_WEEKS) if any(d.ran for d in w)]
    floor = LONG_MIN * rates(view, start)[2]
    kept: list[float] = []
    for w in weeks:
        top = max(w, key=lambda d: d.longest_km)
        if top.recover > 1:
            # The long runs before a big day much longer than them prepared it; they are not the habit.
            if kept and top.longest_km > LONG_STEP * max(kept):
                kept = []
        elif top.longest_km >= floor:
            # A long run the plan shortened says nothing of what the athlete can run; a real one that week counts.
            if fourth_week(w[0].day) and kept and top.longest_km < statistics.mean(kept[-3:]):
                continue
            kept.append(top.longest_km)
    # A race or any other big day is not a long run to build on.
    longest = [km for w in weeks if (km := max((d.longest_km for d in w if d.recover <= 1), default=0.0)) > 0]
    volume = statistics.median(sum(d.run_km for d in w) for w in weeks) if weeks else 0.0
    month = max((view.get(view.day - timedelta(days=i)).longest_km for i in range(1, LONG_DAYS + 1)), default=0.0)
    recent = statistics.mean(kept[-3:]) if kept else statistics.mean(longest[-3:]) if longest else month
    # `LONG_RAISE` is reached in the third week of the block; the fourth starts from the base, shortened if light.
    rank = block(start)[1]
    rise = 1.0 if fourth_week(start) else 1 + (LONG_RAISE - 1) * rank / (BLOCK_WEEKS - 2)
    km = min(rise * recent, LONG_STEP * month, LONG_WEEK_SHARE * volume if volume else 99.0)
    return km, recent, LONG_STEP * month


def upkeep_type(name: str, goal_week: bool, long_end_strong: bool) -> tuple[str, bool]:
    """The upkeep session of a block's week, and whether the athlete's endurance profile chose it.

    A runner whose own races show them holding their speed over long durations gets the upkeep near the
    six-minute speed in a block that has none. A goal week leaves its sessions to `goal_sessions`.
    """
    other = "vo2max" if name == "threshold" else "threshold"
    if long_end_strong and not goal_week and "vo2max" not in (name, other):
        return "vo2max", True
    return other, False


def block(start: date) -> tuple[str, int]:
    """Quality the week of a Monday works on, and its place in the four weeks of the block."""
    weeks = (start - CYCLE_START).days // 7
    return BLOCKS[(weeks // BLOCK_WEEKS) % len(BLOCKS)], weeks % BLOCK_WEEKS


def week_quality(view: View, start: date) -> str:
    """Quality the week of a Monday works on: the athlete's choice within its weeks, the calendar's outside."""
    focus = view.focus
    if focus is None or start < focus.first_day:
        return block(start)[0]
    if start < focus.first_day + timedelta(weeks=focus.weeks):
        return focus.quality
    return block(start)[0]


def fourth_week(start: date) -> bool:
    """Whether the week of a Monday is the last of its block, the light one of the calendar."""
    return block(start)[1] == BLOCK_WEEKS - 1


def light_block_week(start: date, c: Countdown | None) -> bool:
    """Whether the week of a Monday is the light one of the cycle, on the way to the goal `c` if any."""
    tapering = c is not None and c.phase in ("taper", "race")
    # The week before the taper stays full, whatever its place in the block: it is the last full one before the race.
    before_taper = c is not None and c.phase == "specific" and start + timedelta(weeks=1) == min(c.excluded)
    return fourth_week(start) and not before_taper and not tapering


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
    total = max(slot_seconds(slot_minutes), work + WARM_UP_MIN_S + COOL_DOWN_S)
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


def slot_seconds(slot_minutes: float) -> int:
    """The shortest a session of the engine lasts: the usual slot, `SESSION_MINUTES` at least."""
    return round(max(slot_minutes, SESSION_MINUTES) * 60)


def fits(workout: dict[str, Any], cap_minutes: float) -> bool:
    """Whether two repetitions of a session, with their warm-up and cool-down, last `cap_minutes` or less."""
    two = 2 * workout["rep_seconds"] + workout["recovery_seconds"]
    return two + WARM_UP_MIN_S + COOL_DOWN_S <= round(cap_minutes * 60)


def held_to(workout: dict[str, Any], cap_minutes: float, slot_minutes: float) -> dict[str, Any]:
    """A session that `fits` held to `cap_minutes`: repetitions dropped one at a time, the slot given up past it."""
    cap = round(cap_minutes * 60)
    if workout["seconds"] <= cap:
        return workout
    reps, seconds, recovery = workout["reps"], workout["rep_seconds"], workout["recovery_seconds"]

    def work(n: int) -> int:
        return n * seconds + (n - 1) * recovery

    while reps > 2 and work(reps) + WARM_UP_MIN_S + COOL_DOWN_S > cap:
        reps -= 1
    total = min(cap, max(slot_seconds(slot_minutes), work(reps) + WARM_UP_MIN_S + COOL_DOWN_S))
    return {**workout, "reps": reps, "warmup_seconds": total - work(reps) - COOL_DOWN_S, "seconds": total}


def long_session(form: str, week: int, long_km: float, view: View, easy: float) -> dict[str, Any] | None:
    """The blocks of a long run, with the keys of `session`; None without a pace or room for them.

    They sit in the middle of the run. The easy running is the distance left once the blocks, at the middle of
    their band, and the jogs between them are taken out, counted at `easy`, the athlete's easy pace in seconds
    per kilometre; the part before the blocks is rounded to five minutes.
    """
    reps, seconds = LONG_BLOCKS[form][LONG_FORM_WEEKS.index(week)]
    paces = view.long_marathon_band if form == "steady" else view.pace_vo2max
    if paces is None:
        return None
    slow, fast = paces
    if form == "steady" and slow - fast < LONG_BAND_S:
        middle = (slow + fast) / 2
        slow, fast = middle + LONG_BAND_S / 2, middle - LONG_BAND_S / 2
    recovery = LONG_RECOVERIES[form]
    easy_s = (long_km - reps * seconds / ((slow + fast) / 2) - (reps - 1) * recovery / easy) * easy
    lead = round(easy_s / 2 / 300) * 300
    tail = round(easy_s - lead)
    if min(lead, tail) < LONG_EASY_EDGE_S:
        return None
    return {
        "type": form,
        "main": False,
        "reps": reps,
        "rep_seconds": seconds,
        "recovery_seconds": recovery,
        "pace_slow": slow,
        "pace_fast": fast,
        "warmup_seconds": lead,
        "cooldown_seconds": tail,
        "seconds": lead + reps * seconds + (reps - 1) * recovery + tail,
    }


def shrink(spec: Reps, share: float) -> Reps:
    """The same session with `share` of its work, at the same pace.

    Fewer repetitions, two at least, each one shortened when two would still hold more than that share; a
    single one is shortened.
    """
    # judgement: a single repetition keeps 5 minutes, a repetition 1 minute, rounded to the minute and to 30 s
    if spec.reps == 1:
        return Reps(spec.type, 1, max(300, round(spec.seconds * share / 60) * 60), 0)
    kept = max(2, round(spec.reps * share))
    each = min(spec.seconds, max(60, round(spec.seconds * spec.reps * share / kept / 30) * 30))
    return Reps(spec.type, kept, each, spec.recovery)


def goal_session(
    spec: Reps, main: bool, light: bool, slot_minutes: float, step: int, pace: tuple[float, float], taper: bool
) -> dict[str, Any]:
    """A session of the goal, built as `session` builds the engine's; a taper day's is not filled to the slot."""
    reps, seconds = spec.reps, spec.seconds
    if light:
        reps = max(1, reps - 1)
    if reps >= RATING_REPS:
        reps += step
    else:
        seconds = round(seconds * (1 + RATING_SHARE * step) / 30) * 30
    work = reps * seconds + (reps - 1) * spec.recovery
    floor = 0 if taper else round(max(slot_minutes, SESSION_MINUTES) * 60)
    total = max(floor, work + WARM_UP_MIN_S + COOL_DOWN_S)
    out = {
        "type": spec.type,
        "main": main,
        "reps": reps,
        "rep_seconds": seconds,
        "recovery_seconds": spec.recovery,
        "pace_slow": None,
        "pace_fast": None,
        "warmup_seconds": total - work - COOL_DOWN_S,
        "cooldown_seconds": COOL_DOWN_S,
        "seconds": total,
    }
    if spec.type.startswith("pace_"):
        out["pace_slow"], out["pace_fast"] = pace
    return out


def upkeep_session(spec: Kept, view: View, slot_minutes: float, step: int, share: float | None) -> dict[str, Any]:
    """An engine session in its upkeep or light form; on a taper day, the day's share of its work."""
    out = session(spec.type, 0, False, spec.form == "light", view, slot_minutes, step)
    if share is not None:
        kept = shrink(Reps(spec.type, out["reps"], out["rep_seconds"], out["recovery_seconds"]), share)
        work = kept.reps * kept.seconds + (kept.reps - 1) * kept.recovery
        out.update(
            reps=kept.reps,
            rep_seconds=kept.seconds,
            recovery_seconds=kept.recovery,
            warmup_seconds=WARM_UP_MIN_S,
            seconds=work + WARM_UP_MIN_S + COOL_DOWN_S,
        )
    return out


def goal_sessions(c: Countdown) -> tuple[Reps | None, Reps | Kept | None]:
    """The main and upkeep sessions of a specific, taper or race week; the race week holds the main one only.

    A table follows the steps run, not the calendar. The taper keeps the last session run, the table's last once
    every specific week was run, so that a goal set in time and followed gets the table week by week.
    """
    main = main_table(c)
    steep = main is UPHILL
    upkeep: Reps | Kept
    if c.phase == "specific":
        if c.goal.kind == "trail" and TRAIL_GRADE[0] <= c.grade <= TRAIL_GRADE[1]:
            upkeep = UPHILL[min(c.step, len(UPHILL) - 1)]
        elif steep:
            upkeep = Kept(("threshold", "vo2max")[c.index % 2], "upkeep")
        else:
            turns = SPECIFIC_UPKEEP[c.road]
            upkeep = turns[c.index % len(turns)]
        return main[min(c.step, len(main) - 1)], upkeep
    kept = -1 if c.step >= c.specific_weeks else max(0, c.step - 1)
    if c.phase == "race":
        return main[kept], None
    if c.phase == "taper":
        upkeep = UPHILL[kept] if c.goal.kind == "trail" and c.grade >= TRAIL_GRADE[0] else Kept("vo2max", "light")
        return main[kept], upkeep
    return None, None


def lengthened(view: View, start: date, c: Countdown, long_km: float, cap_km: float) -> float:
    """The long run of a half or a marathon in its specific weeks, and of a marathon's last general ones.

    It grows toward the goal's length and its share of the usual weekly distance, never past `cap_km`, until
    enough long runs at that length were recorded. A trail grows like its road distance.
    """
    weeks = [w for w in past_weeks(view, start, USUAL_WEEKS) if any(d.ran for d in w)]
    volume = statistics.median(sum(d.run_km for d in w) for w in weeks) if weeks else 0.0
    share, top = (MARATHON_LONG_SHARE, MARATHON_LONG_KM) if c.road == "marathon" else (HALF_LONG_SHARE, HALF_LONG_KM)
    wanted = min(cap_km, share * volume, top) if c.phase == "specific" or c.road == "marathon" else long_km
    at, enough = LONG_REACHED[c.road]
    reached = sum(1 for d in view.days.values() if c.first_specific <= d.day < view.day and d.longest_km >= at)
    if reached >= enough:
        wanted = long_km
    return max(long_km, wanted)


def running_days(n: int, ran: list[date], first: list[date], share: dict[date, float]) -> set[date]:
    """The `n` days of a week that hold a run, when the athlete set how many.

    The days already run come first, then `first` (the race, the long run's day, then the sessions' days), then the
    other days of the week by how often they were run; between two run as often, the one next to no day already
    ranked, then the earlier one. The ranking leaves out the days run, so that a day run as planned does not move
    the days left. A past day kept and not run keeps its place: a missed run is not made up later in the week.

    Args:
        n: The running days set.
        ran: The days of the week already run.
        first: The days to keep before the habit, in order.
        share: Each day of the week and the share of weeks it was run.

    Returns:
        The days kept.
    """
    ranked = list(dict.fromkeys(first))
    rest = [d for d in share if d not in ranked]
    while rest:
        best = max(
            rest,
            key=lambda d: (share[d], not any(abs((d - k).days) == 1 for k in ranked), -d.toordinal()),
        )
        ranked.append(best)
        rest.remove(best)
    kept = list(dict.fromkeys([*ran, *ranked]))
    return set(kept[:n])


def plan(view: View) -> tuple[dict[date, Suggestion], dict[str, Any]]:
    """Suggestions from this morning to Sunday, and the figures of the week."""
    today = view.day
    start = monday(today)
    days = [today + timedelta(days=i) for i in range((start + timedelta(days=6) - today).days + 1)]
    info: dict[str, Any] = {"start": start, "intent": view.intent}

    if today in view.paused:
        return {d: Suggestion(d, "pause", reasons=[{"code": "paused"}]) for d in days}, info

    c = countdown(view, start)
    goal_week = c is not None and c.phase in GOAL_PHASES
    taper = c is not None and c.phase in ("taper", "race")
    race_day = c.goal.day if c is not None and c.goal.day in days else None
    target, target_why = week_target(view, start, c)
    if c is not None and race_day is not None:
        target += race_load(c)
    light = target_why["code"].startswith("light") or target_why.get("was") == "light_signals"
    rated = {"hard": 0, "easy": 0} if taper else rating_steps(view)
    name = week_quality(view, start)
    week = block(start)[1]
    # A form only without a goal, or in a goal's general weeks.
    form = (
        LONG_FORMS[name]
        if week in LONG_FORM_WEEKS and (c is None or c.phase == "general") and view.level_known
        else None
    )
    other, profiled = upkeep_type(name, goal_week, view.long_end_strong)
    slot, weekend = slots(view, start)

    def habit(d: date) -> bool:
        return slot[d.weekday()][0] >= SLOT_SHARE

    few = view.runs is not None and view.runs < FEW_RUNS
    unseasoned = few and sum(1 for w in open_weeks(view, start, USUAL_WEEKS) if any(d.ran for d in w)) < RUN_WEEKS
    cap_minutes = LONG_STEP * view.longest_minutes if few and view.longest_minutes is not None else None
    easy_rate, quality_load, usual_km = rates(view, start)
    pace = easy_pace(view, start)
    done = [view.get(start + timedelta(days=i)) for i in range((today - start).days)]
    done_load = sum(d.run_load for d in done)
    info.update(target=target, target_why=target_why, block=name, block_week=week + 1, done=done_load)

    # Days that must stay easy: the return from a stop, what recent big days still ask for, this morning's signs.
    forced: dict[date, tuple[str, dict[str, Any]]] = {}
    back = restart(view)
    if c is not None and c.phase == "recovery":
        # The rest after a race that was run is not a stop to come back from: its own easy days come first.
        if back and max(d.day for d in view.days.values() if d.ran and d.day < today) >= c.goal.day:
            back = None
        for d in days:
            if d in c.recovery_days:
                forced[d] = (
                    "big",
                    {"code": "after_race", "day": c.goal.day.isoformat(), "easy_days": len(c.recovery_days)},
                )
    if back:
        left, gap = back
        for d in days[:left]:
            if d not in forced:
                forced[d] = ("restart", {"code": "restart", "days_off": gap})
    for i in range(1, 8):
        past = view.get(today - timedelta(days=i))
        for k in range(1, past.recover + 1):
            d = past.day + timedelta(days=k)
            if d in days and d not in forced:
                kind = "big" if past.recover > 1 else "recover"
                forced[d] = (kind, {"code": "after_" + kind, "day": past.day.isoformat(), "easy_days": past.recover})
    if c is not None and race_day is not None:
        # The days after the race this week, before the race has a record to ask for them.
        after_race = {"code": "after_race", "day": race_day.isoformat(), "easy_days": len(c.recovery_days)}
        for d in sorted(c.recovery_days):
            if d in days and d not in forced:
                forced[d] = ("big", after_race)
    signs = view.signals or view.held
    if signs and today not in forced:
        forced[today] = ("signal", {"code": "signals" if view.signals else "day_after_signals", "signals": signs})
    # Neither the race day nor what follows it holds a session, a long run or a move.
    no_quality = {d for d in days if d >= race_day} if race_day else set()
    if c is not None:  # whatever week they fall in: a Monday race's eve is a Sunday of the taper
        no_quality |= {d for d in days if 1 <= (c.goal.day - d).days <= 2}

    long_km, recent_km, cap_km = long_run(view, start)
    if c is not None and c.phase in ("specific", "lead") and c.road in ("half", "marathon"):
        long_km = lengthened(view, start, c, long_km, cap_km)
    if c is not None and taper:
        long_km = min(long_km, c.share_of(start + timedelta(days=6)) * recent_km)
    if light:
        long_km *= LIGHT_SHARE
    long_day = start + timedelta(days=6)
    no_long = False
    if few:
        weekend_days = [d for d in (long_day, long_day - timedelta(days=1)) if habit(d)]
        long_day, no_long = (weekend_days[0], False) if weekend_days else (long_day, True)
    blocked: set[date] = set()
    moved_long = view.moves.get("long")
    if moved_long is not None and moved_long in days:
        if forced.get(moved_long, ("signal",))[0] == "signal" and moved_long not in no_quality:
            long_day, no_long = moved_long, False
        else:
            blocked.add(moved_long)
    long_why = [{"code": "long_basis", "recent_km": recent_km, "cap_km": cap_km}]
    cuts: list[float] = []
    if signs and long_day == today:
        cuts.append(LIGHT_SHARE)
        long_why.insert(0, {"code": "long_shortened", "signals": signs})
    for i in range(1, 15):
        past = view.get(long_day - timedelta(days=i))
        if past.recover > 1 and i <= 2 * past.recover:
            cuts.append(BIG_LONG_SHARE)
            long_why.insert(0, {"code": "long_halved", "day": past.day.isoformat()})
            break
    form_why: list[dict[str, Any]] = []
    if form is not None and light:
        form, form_why = None, [{"code": "long_easy_light"}]
    elif form is not None and back_lately(view, start + timedelta(days=6)):
        form, form_why = None, [{"code": "long_easy_return"}]
    elif form is not None and cuts:
        form = None
        long_why.insert(-1, {"code": "long_kept_easy"})

    def bounded(km: float) -> float:
        """Longer than an ordinary outing and under the ceiling; a taper long run only goes down."""
        if taper:
            return min(km, cap_km) if cap_km else km
        return min(max(km, LONG_MIN * usual_km), cap_km) if cap_km else km

    # Not longer and harder the same week, and only when the blocks fit on the shorter run. Capped before the
    # floor: after it, the long run would fall under `LONG_MIN` and be dropped on the very Sunday it holds blocks.
    held = bounded(min(long_km, recent_km)) if form == "steady" and view.long_marathon_band is not None else None
    if held is not None and long_session("steady", week, held, view, pace) is None:
        form, held = None, None
    long_km = bounded(long_km) if held is None else held
    # Only Saturday's run can stand in for Sunday's, and a race run on a Saturday is not the week's long run.
    long_done = any(
        d.day.weekday() == 5 and d.longest_km >= LONG_DONE_SHARE * long_km and (c is None or d.day != c.goal.day)
        for d in done
    )
    # Judgement: a week of three running days holds one session, the long run and an easy run.
    needed = max(0, (1 if view.runs_per_week == 3 else QUALITY_PER_WEEK) - sum(1 for d in done if d.hard))
    kinds = {"main": name, "upkeep": other}
    main_spec: Reps | None = None
    upkeep_spec: Reps | Kept | None = None
    if c is not None and goal_week:
        main_spec, upkeep_spec = goal_sessions(c)
        if main_spec is not None:
            kinds["main"] = preferred_as(c, main_spec)
        if upkeep_spec is not None:
            kinds["upkeep"] = preferred_as(c, upkeep_spec)
        if kinds["upkeep"] == kinds["main"]:  # two roles on one preferred day would land on the same day
            kinds["upkeep"] = ""
        needed = max(0, (1 if upkeep_spec is None else 2) - sum(1 for d in done if d.hard))
    elif few and view.runs is not None:
        needed = min(needed, max(0, (1 if view.runs > 1 else 0) - sum(1 for d in done if d.hard)))
    if not view.level_known:
        needed = 0

    weekday_of: dict[str, int | None] = {role: view.preferred.get(kinds[role]) for role in ("main", "upkeep")}
    # Judgement: an upkeep the profile changed stays on the calendar type's preferred day, unless its own type has one.
    if profiled and weekday_of["upkeep"] is None:
        weekday_of["upkeep"] = view.preferred.get(upkeep_type(name, goal_week, False)[0])

    def pinned(role: str) -> date | None:
        weekday = weekday_of[role]
        return view.moves.get(role) or (start + timedelta(days=weekday) if weekday is not None else None)

    pins = {role: pinned(role) for role in ("main", "upkeep")}

    # The number set says the week wanted, recovery the week possible: the guards on forced days, races, signs and
    # the taper still decide, and the number is then a ceiling, never a count to fill.
    retained: set[date] | None = None
    if view.runs_per_week is not None:
        week_dates = [start + timedelta(days=i) for i in range(7)]
        race = [c.goal.day] if c is not None and c.goal.day in week_dates else []
        first: list[date] = []
        if not long_done and not no_long and not (c is not None and c.phase == "race"):
            first.append(long_day)
        first += [d for d in (pins["main"], pins["upkeep"]) if d is not None and d in week_dates]
        usual = {d: slot[d.weekday()][0] for d in week_dates}
        if few and view.runs_per_week <= 2:
            first = [*sorted((d for d in week_dates if habit(d)), key=lambda d: (-usual[d], d not in first)), *first]
        first = [*race, *first]
        run = [d.day for d in done if d.ran]
        before_run = running_days(view.runs_per_week, run, first, usual)
        # Checked against the day: the weeks `ahead` projects copy the view with a later one.
        if view.ran_today is not None and view.ran_today.day == today and view.ran_today.ran:
            run.append(today)
        retained = running_days(view.runs_per_week, run, first, usual)
        # A day kept only because it was run today counts against the number but plans nothing: today's
        # suggestion stays the one given before the run, never a session the athlete did not run.
        if today not in before_run:
            retained.discard(today)

    def has_slot(d: date) -> bool:
        return habit(d) if retained is None else d in retained

    def beyond(d: date) -> bool:
        """Whether a day falls outside the running days set."""
        return retained is not None and d not in retained

    # Signs shorten the long run; a return or a big day the day before replace it with an easy run.
    plan_long = (
        (weekend >= SLOT_SHARE if retained is None else long_day in retained)
        and not no_long
        and not long_done
        and long_day in days
        and forced.get(long_day, ("signal",))[0] == "signal"
        and long_day not in no_quality
        and not (c is not None and c.phase == "race")
    )
    for cut in cuts:
        long_km *= cut
    if long_km < LONG_MIN * usual_km and not taper:
        plan_long = False  # too short to be called a long run: an ordinary easy run instead
    info.update(long_km=long_km)

    # A session run on the day it was moved to, or on its preferred day, is the one already done.
    ran = {role for role, d in pins.items() if d and d < today and view.get(d).hard}
    for d in [x.day for x in done if x.hard and x.day not in pins.values()]:
        # No role recorded for that day: `main`, the session the plan keeps first, so the likeliest one it offered.
        role = view.recorded_roles.get(d) or next((r for r in ("main", "upkeep") if r not in ran), None)
        if role in ("main", "upkeep"):
            ran.add(role)
    roles = [role for role in ("upkeep", "main") if role not in ran][-needed:] if needed else []
    if goal_week and upkeep_spec is None:
        roles = [role for role in roles if role == "main"]
    step = 0 if light else rated["hard"]

    def cycle_session(role: str, slot_minutes: float) -> dict[str, Any] | None:
        """A role's session when it is one of the engine's, an upkeep of a goal week outside the taper included."""
        spec = main_spec if role == "main" else upkeep_spec
        if c is None or spec is None:
            return session(name if role == "main" else other, week, role == "main", light, view, slot_minutes, step)
        if isinstance(spec, Kept) and not taper:
            return upkeep_session(spec, view, slot_minutes, step, None)
        return None

    def stays(role: str) -> bool:
        """Whether a role's session stays in a week of fewer than `FEW_RUNS` runs.

        An engine session waits for weeks of running, and is dropped when two repetitions run longer than the cap;
        a session at race pace and the taper keep the goal's preparation.
        """
        workout = cycle_session(role, 0.0)
        return workout is None or (not unseasoned and (cap_minutes is None or fits(workout, cap_minutes)))

    if few:
        roles = [role for role in roles if stays(role)]
    placed: dict[str, date] = {}
    how: dict[date, str] = {}
    unavailable: dict[str, date] = {}
    order = [start + timedelta(days=weekday) for weekday in QUALITY_WEEKDAYS]
    if c is not None and c.phase == "race":
        order = [c.goal.day - timedelta(days=k) for k in RACE_WEEK_SESSION_DAYS]

    def near_hard(d: date, taken: Collection[date]) -> bool:
        return any(
            n in taken or (plan_long and n == long_day) or (c is not None and n == c.goal.day)
            for n in (d - timedelta(days=1), d + timedelta(days=1))
        )

    # What the athlete moved this week comes first, then the days they prefer, then the usual slots.
    for role in roles:
        moved_day = view.moves.get(role)
        if moved_day is None or moved_day not in days or moved_day in placed.values():
            continue
        outside = c is not None and c.phase == "race" and moved_day not in order
        if (
            moved_day in forced
            or (plan_long and moved_day == long_day)
            or moved_day in no_quality
            or outside
            or beyond(moved_day)
        ):
            blocked.add(moved_day)
            continue
        placed[role], how[moved_day] = moved_day, "moved"
    for role in roles:
        weekday = weekday_of[role]
        if role in placed or weekday is None:
            continue
        d = start + timedelta(days=weekday)
        in_window = not (c is not None and c.phase == "race") or d in order
        if (
            d in days
            and d not in forced
            and d != long_day
            and not near_hard(d, placed.values())
            and d not in no_quality
            and in_window
            and not beyond(d)
        ):
            placed[role], how[d] = d, "preferred_day"
        elif d in days:
            unavailable[role] = d
    free = [role for role in roles if role not in placed]
    chosen: list[date] = list(placed.values())
    found: list[date] = []
    for d in order:
        if len(found) >= len(free) or d not in days or d in forced or not has_slot(d) or d in chosen:
            continue
        if plan_long and d == long_day:
            continue
        if d in no_quality:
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
        # A day left out by the running days set only drops the move: "must stay easy" would be false there.
        if d in blocked and not beyond(d):
            why.append({"code": "move_blocked"})
        if c is not None and d == race_day:
            # No session: a road race's time and range are in `goal_of`, a trail has none; `minutes` is the
            # plan's duration, which the week's load counts.
            km = c.goal.distance_m / 1000
            out[d] = Suggestion(
                d,
                "race",
                c.expected_s / 60,
                race_load(c),
                [*why, {"code": "race", "kind": c.goal.kind}],
                distance_km=km,
            )
        elif d in chosen:
            main = role_of[d] == "main"
            load = quality_load * (0.75 if light else 1.0 if main else 0.85)
            spec = main_spec if main else upkeep_spec
            if c is not None and spec is not None:
                why.append({"code": "goal_main" if main else "goal_upkeep", "phase": c.phase})
                if c.capped is not None and isinstance(spec, Reps) and spec.type.startswith("pace_"):
                    why.append(
                        {
                            "code": "goal_pace_capped",
                            "goal_pace_s_km": c.capped[0],
                            "kept_pace_s_km": c.capped[1],
                            "bound_share": GOAL_PACE_CAP,
                        }
                    )
            else:
                upkeep_code = "profile_upkeep" if profiled else "block_upkeep"
                why.append({"code": "block_main" if main else upkeep_code, "block": name})
            if d in how:
                why.append({"code": how[d]})
            if role_of[d] in unavailable:
                why.append({"code": "preferred_unavailable", "day": unavailable[role_of[d]].isoformat()})
            if how.get(d) == "moved" and any(n < d for n in chosen if abs((n - d).days) == 1):
                why.append({"code": "back_to_back"})
            if step:
                why.append({"code": "rating_more_work" if step > 0 else "rating_less_work"})
            if c is not None and spec is not None:
                day_share = c.share_of(d) if c.taper_day(d) else None
                if isinstance(spec, Kept):
                    workout = upkeep_session(spec, view, minutes, step, day_share)
                else:
                    work = spec if day_share is None else shrink(spec, day_share)
                    workout = goal_session(work, main, light, minutes, step, c.pace, day_share is not None)
                if day_share is not None:  # the load follows the shorter session
                    load *= workout["seconds"] / (max(minutes, SESSION_MINUTES) * 60)
            else:
                workout = session(name if main else other, week, main, light, view, minutes, step)
            if cap_minutes is not None and cycle_session(role_of[d], minutes) is not None:
                shorter = held_to(workout, cap_minutes, minutes)
                load *= shorter["seconds"] / workout["seconds"]
                workout = shorter
            out[d] = Suggestion(d, "quality", workout["seconds"] / 60, load, why, session=workout)
        elif plan_long and d == long_day:
            minutes = long_km * pace / 60
            long_load = minutes * easy_rate * 1.1
            long_blocks = (
                long_session(form, week, long_km, view, pace) if form is not None and form in LONG_BLOCKS else None
            )
            if long_blocks is not None:
                minutes = long_blocks["seconds"] / 60
                work = long_blocks["reps"] * long_blocks["rep_seconds"] / 60
                long_load = ((minutes - work) * 1.1 + work * LONG_BLOCK_RATE) * easy_rate
            shape = [{"code": f"long_{form}"}] if long_blocks is not None or form == "hills" else []
            moved = [{"code": "moved"}] if d == moved_long else []
            out[d] = Suggestion(
                d,
                "long",
                minutes,
                long_load,
                why + moved + form_why + shape + long_why,
                session=long_blocks,
                distance_km=long_km,
            )
        elif plan_long and moved_long == long_day and d == long_day + timedelta(days=1):
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [*why, {"code": "after_long"}], optional=True)
        elif d == long_day and long_done and not (retained is not None and d in retained):
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [{"code": "long_done"}], optional=True)
        elif has_slot(d):
            if d - timedelta(days=1) in chosen:
                why.append({"code": "after_session"})
            out[d] = Suggestion(d, "easy", minutes or OPTIONAL_MINUTES, (minutes or OPTIONAL_MINUTES) * easy_rate, why)
        elif back and d == today and retained is None:
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, OPTIONAL_MINUTES * easy_rate, why)
        elif d.weekday() == 5 and plan_long and long_day.weekday() == 6:
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [*why, {"code": "or_long_run"}], optional=True)
        else:
            # A usual day left out by the running days set is not a day rarely run.
            rare = [{"code": "rare_day", "share": share}] if retained is None else []
            out[d] = Suggestion(d, "easy", OPTIONAL_MINUTES, 0.0, [*why, *rare], optional=True)

    if "possible_illness" in view.signals and out[today].kind in ("easy", "long"):
        out[today] = Suggestion(today, "rest", reasons=[{"code": "possible_illness"}])

    # Easy runs stretch or shrink so that the week lands near its target; nothing is caught up beyond that.
    easy = [s for s in out.values() if s.kind == "easy" and not s.optional]
    fixed = done_load + sum(s.load for s in out.values() if s.kind != "easy")
    base = {s.day: (s.minutes, s.load) for s in easy}
    weight = {s.day: c.share_of(s.day) if c is not None else 1.0 for s in easy}
    caps: dict[date, float] = {}
    for s in easy:
        short = s.day in forced and forced[s.day][0] in ("restart", "big")
        caps[s.day] = GAP_EASY_MINUTES if short else EASY_MAX_MINUTES
        if c is not None and 1 <= (c.goal.day - s.day).days <= 2:
            caps[s.day] = min(caps[s.day], RACE_EVE_MINUTES)
    budget = target - fixed  # load left for the easy runs

    def size(runs: list[Suggestion]) -> dict[date, tuple[float, float, str | None]]:
        """Minutes, minutes before the taper minimum, and rating code of easy runs sized together on `budget`.

        A taper day's run is weighted by the day's share and never longer than that share of itself, so that a
        run missed earlier is not caught up later; it keeps `TAPER_EASY_SCALE_LOW` of itself and
        `TAPER_EASY_MIN_MINUTES`, so that each run stays a run.
        """
        sized: dict[date, tuple[float, float, str | None]] = {}
        if not runs:
            return sized
        wanted = budget / sum(base[s.day][1] * weight[s.day] for s in runs)
        for s in runs:
            minutes, cap = base[s.day][0], caps[s.day]
            tapered = c is not None and c.taper_day(s.day)
            if tapered:
                scale = min(max(wanted * weight[s.day], TAPER_EASY_SCALE_LOW), weight[s.day])
            else:
                scale = min(max(wanted, EASY_SCALE[0]), EASY_SCALE[1])
            planned = raw = min(minutes * scale, cap)
            if tapered:
                planned = max(planned, min(TAPER_EASY_MIN_MINUTES, minutes))
            step = 0 if light or s.day in forced else rated["easy"]
            rated_minutes = min(planned * (1 + RATING_SHARE * step), cap)
            code = None
            if rated_minutes != planned:
                code = "rating_longer" if rated_minutes > planned else "rating_shorter"
            sized[s.day] = (rated_minutes, raw, code)
        return sized

    sized = size(easy)
    if c is not None and taper:
        # The race day and the easy days after it are not counted in the taper week.
        counted = [
            d
            for k in range(7)
            if (d := start + timedelta(days=k)) < c.goal.day or (d > c.goal.day and d not in c.recovery_days)
        ]
        keep = math.ceil(TAPER_KEEP_RUNS * sum(1 for d in counted if has_slot(d)) - 1e-9)
        runs = sum(1 for d in done if d.ran and d.day in counted) + sum(
            1 for s in out.values() if s.day in counted and not s.optional and s.kind in ("easy", "quality", "long")
        )
        weeks = past_weeks(view, start, USUAL_WEEKS, c.excluded)
        usual_week_km = statistics.median([sum(d.run_km for d in w) for w in weeks] or [0.0])
        usual_load = statistics.median([sum(d.run_load for d in w) for w in weeks] or [0.0])
        dropped: list[date] = []
        fixed_in = [s for s in out.values() if s.day in counted and s.kind != "easy" and not s.optional]
        done_in = [d for d in done if d.day in counted]
        room_load = usual_load - sum(d.run_load for d in done_in) - sum(s.load for s in fixed_in)
        room_km = usual_week_km - sum(d.run_km for d in done_in) - sum(distance(s, pace) for s in fixed_in)
        budget = min(budget, room_load, room_km * pace / 60 * easy_rate)
        sized = size(easy)

        taper_day = c.taper_day

        def droppable(below: bool) -> list[Suggestion]:
            """Easy runs of taper days not kept easy for another reason, shortest first; below: a minimum lifts them."""
            return sorted(
                (
                    s
                    for s in easy
                    if s.day in counted
                    and taper_day(s.day)
                    and s.day not in forced
                    and (not below or sized[s.day][1] < min(TAPER_EASY_MIN_MINUTES, base[s.day][0]))
                ),
                key=lambda s: (sized[s.day][1], s.day),
            )

        def over(sz: dict[date, tuple[float, float, str | None]]) -> bool:
            """Whether the week would go above the usual week, in load or in kilometres."""
            mine = [m for d, (m, _, _) in sz.items() if d in counted]
            load_w = sum(d.run_load for d in done_in) + sum(s.load for s in fixed_in)
            load_w += sum(m * easy_rate for m in mine)
            km_w = sum(d.run_km for d in done_in) + sum(distance(s, pace) for s in fixed_in)
            km_w += sum(m * 60 / pace for m in mine)
            return load_w > usual_load + 1e-6 or km_w > usual_week_km + 1e-6

        for below in (True, False):  # first the runs a minimum would lift, then any while the week is over usual
            while runs > keep and (cands := droppable(below)) and (below or over(sized)):
                easy.remove(cands[0])
                dropped.append(cands[0].day)
                runs -= 1
                sized = size(easy)
        # Still over the usual week with the share of outings kept: the long run comes down to an ordinary outing
        # first. Then easy runs go below that share only if dropping them brings the week under usual; when it
        # would not, the outings are kept and the week stays over. Sessions are never touched.
        long_s = next((s for s in fixed_in if s.kind == "long"), None)
        if long_s is not None and long_s.distance_km is not None and over(sized):
            for km in [long_s.distance_km * f / 20 for f in range(19, 0, -1)]:  # steps of 5 % (judgement)
                if km < usual_km:
                    break
                long_s.distance_km, long_s.minutes = km, km * pace / 60
                long_s.load = long_s.minutes * easy_rate * 1.1
                if not over(sized):
                    break
            info.update(long_km=long_s.distance_km)
        rest_alone = size([s for s in easy if s not in droppable(False)])
        while over(sized) and not over(rest_alone) and (cands := droppable(False)):
            easy.remove(cands[0])
            dropped.append(cands[0].day)
            runs -= 1
            sized = size(easy)
        for d in dropped:
            out[d] = Suggestion(d, "rest", reasons=[{"code": "taper_rest"}])
    for s in easy:
        s.minutes, _, code = sized[s.day]
        if code:
            s.reasons.append({"code": code})
        s.load = s.minutes * easy_rate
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


def done_day(d: Day) -> dict[str, Any]:
    """What was recorded on a day, as the page receives it for a day behind."""
    return {
        "day": d.day.isoformat(),
        "load": round(d.run_load),
        "minutes": round(d.all_minutes),
        "km": round(d.run_km, 1),
        "hard": d.hard,
        "activity_id": d.activity_id,
    }


def done_days(view: View) -> list[dict[str, Any]]:
    """What was recorded on each day of the week before today."""
    return [done_day(view.get(monday(view.day) + timedelta(days=i))) for i in range(view.day.weekday())]


def describe(s: Suggestion, ran: Day | None = None, goal: Goal | None = None) -> dict[str, Any]:
    """A suggestion as the page receives it; `ran` is what was recorded today, which marks today done.

    A race day is done once most of the goal's distance is recorded, not by a warm-up.
    """
    is_done = ran is not None and ran.day == s.day and ran.ran
    if s.kind == "race" and goal is not None:
        is_done = ran is not None and ran.day == s.day and ran.longest_km >= RACE_DONE_SHARE * goal.distance_m / 1000
    return {
        "day": s.day.isoformat(),
        "is_done": is_done,
        "kind": s.kind,
        "minutes": round(s.minutes),
        "load": round(s.load),
        "optional": s.optional,
        "session": s.session,
        "distance_km": s.distance_km,
        "km": None if s.km is None else round(s.km, 1),
        "reasons": s.reasons,
    }


def weeks_ahead(weeks: list[tuple[dict[date, Suggestion], dict[str, Any]]]) -> dict[str, Any]:
    """The weeks after this one as the page receives them: the first in full, the others by their shape and target.

    Replayed on real data, the weeks after the first kept their kinds of day but not their detailed figures: of
    their figures only the target load leaves, as what the plan aims at, not as what will be run.
    """
    if not weeks:
        return {"next": None, "outline": []}
    (first, figures), *later = weeks
    shown = ("target", "target_why", "block", "block_week", "mode", "projected", "projected_km", "long_km")
    return {
        "next": {
            "week": {"start": figures["start"].isoformat(), **{k: figures.get(k) for k in shown}},
            "days": [describe(s) for s in first.values()],
        },
        "outline": [
            {
                "start": info["start"].isoformat(),
                "block": info.get("block"),
                "block_week": info.get("block_week"),
                "target": info.get("target"),
                "days": [{"day": s.day.isoformat(), "kind": s.kind, "optional": s.optional} for s in days.values()],
            }
            for days, info in later
        ],
    }


def recorded_role(day: dict[str, Any]) -> str | None:
    """The role a recorded suggestion gave its day: `main`, `upkeep`, `long` for the long run, None otherwise.

    Args:
        day: The day as the page received it.

    Returns:
        The role, read from the reasons of a session since both sessions may share a type.
    """
    if day.get("kind") == "long":
        return "long"
    codes = {reason.get("code") for reason in day.get("reasons") or []}
    if codes & {"block_main", "goal_main"}:
        return "main"
    if codes & {"block_upkeep", "goal_upkeep", "profile_upkeep"}:
        return "upkeep"
    return None


def recorded_goal_main(day: dict[str, Any]) -> tuple[str, float] | None:
    """The session a recorded suggestion proposed on its day, when that was a goal's main one in a specific week.

    A taper week keeps a session already run: proposing it again is no step of the table.

    Args:
        day: The day as the page received it.

    Returns:
        The session's type and its proposed seconds, or None.
    """
    session = day.get("session")
    reasons = day.get("reasons") or []
    if session is None or not any(r.get("code") == "goal_main" and r.get("phase") == "specific" for r in reasons):
        return None
    return session["type"], float(session["seconds"])


def first_recorded_goal_day(race: date, today: date) -> date:
    """First day whose recorded suggestions a race goal reads.

    Counted from the race once it is past, so the specific weeks stay readable for as long as the plan keeps the race.

    Args:
        race: The day of the race.
        today: The day the suggestions are read on.

    Returns:
        `RECORDED_GOAL_DAYS` before the earlier of today and the race.
    """
    return min(today, race) - timedelta(days=RECORDED_GOAL_DAYS)


def build(
    comp: StatusComputation,
    activities: list[Activity],
    parts: dict[uuid.UUID, dict[str, Any]],
    pace_30: float | None,
    pace_60: float | None,
    gamma: float,
    today: date,
    paused: frozenset[date] = frozenset(),
    preferred: dict[str, int] | None = None,
    moves: dict[str, date] | None = None,
    goal: Goal | None = None,
    races: dict[str, dict[str, float]] | None = None,
    *,
    level: float | None = None,
    strength_enabled: bool = True,
    strength_equipment: Collection[str] = (),
    strength_days: dict[str, int] | None = None,
    long_marathon_band: tuple[float, float] | None = None,
    intent: StateOfMind = "normal",
    long_end_strong: bool = False,
    recorded_roles: dict[date, str] | None = None,
    runs_per_week: int | None = None,
    recorded_goal_mains: dict[date, tuple[str, float]] | None = None,
    level_known: bool = True,
    endurance: tuple[float, float] | None = None,
    focus: Focus | None = None,
    kept_weeks: Mapping[date, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The suggestion of a day as the page shows it, and the planning beside it.

    It is drawn from what was recorded before that day, so that it does not change once the athlete has
    run; what was run today is given beside it. comp: the status computation, read for the recovery
    markers of the last mornings. goal: the race aimed at, if any; races: the predicted times it reads;
    level: the log of the one-hour speed, None while unknown.
    strength_enabled: whether strength sessions are suggested at all. strength_equipment and strength_days:
    what the athlete has for strength work, and the weekday picked for session a or b. The strength sessions
    are given beside the days, which hold runs only.
    long_marathon_band: today's marathon pace, slow and fast ends, for the blocks of a long run.
    intent: the state of mind, which sets how far a usual week is raised.
    long_end_strong: what `predict.long_end_strong` says this week.
    recorded_roles: the role the recorded suggestion gave each past day of the week.
    runs_per_week: the running days a week the athlete set; None follows their habits.
    recorded_goal_mains: what `recorded_goal_main` read on each past day.
    pace_30 and pace_60: None while the level is not known, as level_known says.
    endurance: slow and fast ends of the endurance pace, `StatusComputation.endurance_paces`.
    focus: the quality the athlete chose, None to follow the calendar.
    kept_weeks: what `planning_weeks` reads of each suggestion kept from `planning_floor` to yesterday.
    """

    def signals(day: date) -> list[str]:
        mornings = []
        for k in range(STALE_DAYS, -1, -1):
            d = day - timedelta(days=k)
            mornings.append(raw_signals(comp.markers(d), unusual_night(d, comp.resting, comp.hrv_values)))
        return fresh_signals(mornings)

    now = signals(today)
    held = [] if now else [s for s in signals(today - timedelta(days=1)) if s in HELD_SIGNALS]
    paces = None if pace_30 is None else vo2max_paces(pace_30, gamma)
    days = gather(activities, parts, today)
    ran = gather(activities, parts, today + timedelta(days=1), days=1).get(today)
    view = View(
        today,
        days,
        now,
        held,
        signals(monday(today)),
        pace_60,
        paces,
        paused,
        preferred or {},
        moves or {},
        goal,
        races or {},
        gamma,
        level,
        long_marathon_band,
        intent=intent,
        long_end_strong=long_end_strong,
        recorded_roles=recorded_roles or {},
        runs_per_week=runs_per_week,
        ran_today=ran,
        recorded_goal_mains=recorded_goal_mains or {},
        level_known=level_known,
        endurance=endurance,
        focus=focus,
    )
    longest = max(
        (a.minutes for a in activities if a.sport == "running" and 1 <= (today - a.day).days <= LONG_DAYS),
        default=0.0,
    )
    view = counted(view, longest)
    suggestions, week = plan(view)
    start = monday(today)
    lifting = strength.week(
        activities,
        today,
        week_quality(view, start),
        (start - CYCLE_START).days // 7,
        week.get("mode", "normal"),
        today in view.paused,
        strength_enabled,
        bool(view.signals or view.held),
        {d: s.kind for d, s in suggestions.items()},
        strength_equipment,
        strength_days or {},
        view.moves,
        HISTORY_DAYS,
    )
    from . import ahead  # `ahead` imports this module, so it can only be imported once this one is loaded

    first, last = planning_horizon(view, min((a.day for a in activities), default=today))
    projected = ahead.project(view, suggestions, ran, max(ahead.AHEAD_WEEKS, (last - start).days // 7))
    # The week's page lists every week `outline` holds, and each kept suggestion holds it: no longer than before.
    shown_ahead = weeks_ahead(projected[: ahead.AHEAD_WEEKS])
    week["start"] = week["start"].isoformat()
    week["done_days"] = done_days(view)
    out = {
        "day": today.isoformat(),
        "signals": now,
        "held": held,
        "week": week,
        "days": [describe(s, ran, goal) for s in suggestions.values()],
        "strength": lifting,
        "ahead": shown_ahead,
        "done_today": {
            "load": round(ran.run_load),
            "minutes": round(ran.run_minutes),
            "km": ran.run_km,
            "hard": ran.hard,
            "activity_id": ran.activity_id,
        }
        if ran
        else None,
        "paces": {
            "threshold": pace_60,
            "vo2max_slow": None if paces is None else paces[0],
            "vo2max_fast": None if paces is None else paces[1],
            "easy": easy_pace(view, monday(today)),
            "endurance_slow": None if endurance is None else endurance[0],
            "endurance_fast": None if endurance is None else endurance[1],
        },
    }
    if (shown_goal := goal_of(view, week.get("mode", "normal"))) is not None:
        out["goal"] = shown_goal
    return out, {"weeks": planning_weeks(view, out, projected, kept_weeks or {}, first, last)}


# Where the page gives a split on each course: a convention of presentation, not a measured value.
RACE_MARKS_KM: dict[str, tuple[float, ...]] = {
    "5k": (1.0, 2.0, 3.0, 4.0),
    "10k": (2.0, 4.0, 5.0, 6.0, 8.0),
    "half": (5.0, 10.0, 15.0, 20.0),
    "marathon": (5.0, 10.0, 15.0, 20.0, predict.RACE_DISTANCES["half"] / 1000, 25.0, 30.0, 35.0, 40.0),
}
# A road race at another distance: a split every step of its profile, the last at least half a step before the
# finish, none at half way. A convention of presentation.
ROAD_MARK_STEP_M = {"5k": 1000.0, "10k": 2000.0, "half": 5000.0, "marathon": 5000.0}


def road_marks_km(distance_m: float) -> tuple[float, ...]:
    """The marks of a road race at another distance, in kilometres."""
    step = ROAD_MARK_STEP_M[predict.race_profile(distance_m)]
    return tuple(step * k / 1000 for k in range(1, math.floor((distance_m - step / 2) / step) + 1))


def race_splits(
    kind: str, expected_seconds: float | None, target_seconds: int | None, distance_m: float | None = None
) -> tuple[int | None, list[dict[str, Any]]]:
    """The even pace of the race time shown and the elapsed time at each mark of the course at that pace.

    Args:
        kind: A road race kind.
        expected_seconds: Time predicted today, None while the level is unknown.
        target_seconds: Time the athlete aims at, None when the plan follows the prediction.
        distance_m: Metres of a `road` race; a standard kind runs its official distance.

    Returns:
        The pace in whole seconds per kilometre over the distance of the race, and each mark's `km` and `seconds`;
        None and no mark without a time to show.

    Raises:
        ValueError: A `road` race without its distance.
    """
    if kind == "road":
        if distance_m is None:
            raise ValueError("a road race at another distance is split over its own distance")
        metres, marks = distance_m, road_marks_km(distance_m)
    else:
        metres, marks = predict.RACE_DISTANCES[kind], RACE_MARKS_KM[kind]
    shown = target_seconds if target_seconds is not None else expected_seconds
    if shown is None:
        return None, []
    pace = round(shown / (metres / 1000))
    return pace, [{"km": km, "seconds": round(pace * km)} for km in marks]


def goal_of(view: View, mode: str) -> dict[str, Any] | None:
    """The goal as the page shows it this morning; None without one, or once it changes nothing any more.

    Every goal carries its distance in metres. A road race carries the time predicted today for its distance, its
    range, the time the athlete aims at, and the even pace and splits of the time shown over that distance, the one
    aimed at when given, until the race day itself: once it is past, a time predicted would move as the race is
    uploaded. A trail carries none: read off the road distance its sessions follow, its time was 7 to 10.5 % off.
    The weeks run from the preparation's first or this one to the race week, as `goal_weeks` gives them, and are
    kept once the race day is past; `preparation`, from `preparation_of`, says what the preparation has been.

    Args:
        view: This morning.
        mode: The mode of the week `plan` gave this morning.

    Returns:
        The goal as shown, or None.

    Raises:
        ValueError: A Monday before the race without a countdown, which this morning's goal and level rule out.
    """
    start = monday(view.day)
    c = countdown(view, start)
    if c is None:
        return None
    times: dict[str, float | None] = {
        "expected_seconds": None,
        "low_seconds": None,
        "high_seconds": None,
        "target_seconds": None,
    }
    pace: int | None = None
    passages: list[dict[str, Any]] = []
    if c.goal.kind != "trail" and view.day <= c.goal.day:
        race = view.races["road" if c.goal.kind == "road" else c.road]
        times = {
            "expected_seconds": race["seconds"],
            "low_seconds": race["low"],
            "high_seconds": race["high"],
            "target_seconds": c.goal.target_seconds,
        }
        pace, passages = race_splits(c.goal.kind, race["seconds"], c.goal.target_seconds, c.goal.distance_m)
    left = {"general": c.specific_weeks, "lead": c.specific_weeks, "specific": c.specific_weeks - c.index}
    first = preparation_start(view, c)
    weeks = goal_weeks(view, c, first, mode)
    return {
        "kind": c.goal.kind,
        "distance_m": c.goal.distance_m,
        "day": c.goal.day.isoformat(),
        "days_left": (c.goal.day - view.day).days,
        "phase": c.phase,
        "specific_weeks": c.specific_weeks,
        "specific_weeks_left": left.get(c.phase, 0),
        **times,
        "pace": pace,
        "passages": passages,
        "taper_start_date": c.first_taper_day.isoformat(),
        "weeks": weeks,
        "preparation": preparation_of(view, c, first, weeks),
    }


def preparation_start(view: View, c: Countdown) -> date:
    """First Monday of the preparation, the first whose phase is no longer general: a road marathon's first lead one.

    Raises:
        ValueError: A Monday before the race without a countdown, which a goal read this morning rules out.
    """
    lead = c.first_specific - timedelta(weeks=MARATHON_LONG_LEAD_WEEKS)
    read = countdown(replace(view, day=lead), lead)
    if read is None:
        raise ValueError("a goal read this morning is read on every Monday up to its race")
    return lead if read.phase == "lead" else c.first_specific


def ran_between(view: View, c: Countdown, first: date, last: date) -> list[Day]:
    """The days from `first` to `last` already run: today's from `ran_today`, and never the race day or after it."""
    end = min(last, view.day, c.goal.day - timedelta(days=1))
    out: list[Day] = []
    d = first
    while d <= end:
        if d < view.day:
            out.append(view.get(d))
        elif view.ran_today is not None and view.ran_today.day == d:
            out.append(view.ran_today)
        d += timedelta(days=1)
    return out


def week_done(view: View, c: Countdown, start: date, main_run: set[date]) -> dict[str, Any]:
    """What was run in the week of a Monday, up to today and before the race.

    The kilometres add up each day's as `done_day` rounds it, the sum the week's page shows.

    Args:
        view: This morning.
        c: The countdown of this morning.
        start: Monday of the week.
        main_run: Mondays of the weeks whose main specific session was run.

    Returns:
        Its `run_km`, `longest_run_km` and `is_main_session_run`.
    """
    days = ran_between(view, c, start, start + timedelta(days=6))
    return {
        "run_km": round(sum(done_day(d)["km"] for d in days), 1),
        "longest_run_km": round(max((d.longest_km for d in days), default=0.0), 1),
        "is_main_session_run": start in main_run,
    }


def goal_weeks(view: View, c: Countdown, first: date, mode: str) -> list[dict[str, Any]]:
    """The weeks from the preparation's first or this one, the earlier, to the race week, as the page shows them.

    Each carries the phase `plan` reads on its Monday, read as on that Monday even once it is past, whether it is
    the light one of the cycle, and `done`, what was run in it, from the preparation's first week to this one;
    None before and ahead. A week behind is never light: its kilometres say what it was; nor is any once the race
    day is past, the race week included. Today's main session counts from tomorrow, as for the plan: the sessions
    proposed are read up to yesterday.

    Args:
        view: This morning.
        c: The countdown of this morning.
        first: Monday the preparation starts on.
        mode: The mode of the week `plan` gave this morning.

    Returns:
        Each week's `start_date`, `phase`, `is_light` and `done`.

    Raises:
        ValueError: A Monday before the race without a countdown, which a goal read this morning rules out.
    """
    this = monday(view.day)
    main_run = main_weeks_run(view, c, min(view.day, c.goal.day))
    weeks: list[dict[str, Any]] = []
    w = min(first, this)
    while w <= monday(c.goal.day):
        read = countdown(replace(view, day=w), w)
        if read is None:
            raise ValueError("a goal read this morning is read on every Monday up to its race")
        if w < this or view.day > c.goal.day:
            is_light = False
        elif w == this:
            is_light = mode == "light"
        else:
            is_light = light_block_week(w, read)
        done = week_done(view, c, w, main_run) if first <= w <= this else None
        weeks.append({"start_date": w.isoformat(), "phase": read.phase, "is_light": is_light, "done": done})
        w += timedelta(weeks=1)
    return weeks


def preparation_of(view: View, c: Countdown, first: date, weeks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """What the preparation has been so far; None before its first day.

    The longest run is the first that long; none while nothing was run. The weekly kilometres average the weeks
    ended before this one and before the race week, out of the weeks mostly spent in a pause; None without one.

    Args:
        view: This morning.
        c: The countdown of this morning.
        first: Monday the preparation starts on.
        weeks: What `goal_weeks` gave.

    Returns:
        Its `start_date`, `longest_run_km` and `longest_run_date`, `weekly_run_km` and `main_sessions_run`.
    """
    if view.day < first:
        return None
    longest = max(ran_between(view, c, first, c.goal.day), key=lambda d: d.longest_km, default=None)
    if longest is not None and longest.longest_km == 0:
        longest = None
    done = {date.fromisoformat(w["start_date"]): w["done"] for w in weeks if w["done"] is not None}
    ended = [
        x["run_km"]
        for w, x in done.items()
        if w < monday(view.day) and w != monday(c.goal.day) and not mostly_paused(w, view.paused)
    ]
    return {
        "start_date": first.isoformat(),
        "longest_run_km": None if longest is None else round(longest.longest_km, 1),
        "longest_run_date": None if longest is None else longest.day.isoformat(),
        "weekly_run_km": round(statistics.mean(ended), 1) if ended else None,
        "main_sessions_run": sum(1 for x in done.values() if x["is_main_session_run"]),
    }


def previous_block(day: date) -> date:
    """First Monday of the block before the one the week of a day is in."""
    this = monday(day)
    return this - timedelta(weeks=block(this)[1] + BLOCK_WEEKS)


def planning_floor(today: date, goal: Goal | None) -> date:
    """The earliest Monday `planning_horizon` can start on, read without the level that places a goal's weeks.

    A preparation starts at most the most specific weeks and a marathon's lead weeks before the Monday of the
    longest taper; a trail's six or eight weeks are within the most of `SPECIFIC_WEEKS`.

    Args:
        today: The day the planning is read on.
        goal: The race declared, if any.

    Returns:
        The Monday from which the suggestions kept are read.
    """
    first = previous_block(today)
    if goal is None:
        return first
    taper = monday(goal.day - timedelta(days=max(TAPER_DAYS.values())))
    return min(first, taper - timedelta(weeks=max(SPECIFIC_WEEKS.values()) + MARATHON_LONG_LEAD_WEEKS))


def planning_horizon(view: View, first_activity: date) -> tuple[date, date]:
    """First and last Monday of the weeks the planning holds.

    From the block before this one, or the preparation's first Monday when earlier and the plan keeps the race,
    never before the week of the first activity. To the race week until the race day is past, else to the end of
    the second block after this one; never more than `PLANNING_MAX_WEEKS` after this week.

    Args:
        view: This morning.
        first_activity: Day of the athlete's first activity.

    Returns:
        The first and the last Monday.
    """
    this = monday(view.day)
    c = countdown(view, this)
    first = previous_block(view.day)
    if c is not None:
        first = min(first, preparation_start(view, c))
    if c is not None and view.day <= c.goal.day:
        last = monday(c.goal.day)
    else:
        last = this + timedelta(weeks=3 * BLOCK_WEEKS - 1 - block(this)[1])
    return max(first, monday(first_activity)), min(last, this + timedelta(weeks=PLANNING_MAX_WEEKS))


def monday_plan(week: Mapping[str, Any] | None, start: date, paused: Collection[date]) -> Mapping[str, Any] | None:
    """The figures the suggestion kept on a past week's Monday gave the week, which is what that week planned.

    Args:
        week: The `week` of the suggestion kept on the Monday; None when none was kept.
        start: Monday of the week.
        paused: Days of the declared pauses, including those declared after the Monday.

    Returns:
        The figures; None when the Monday kept no suggestion, kept a pause, or the week was mostly paused.
    """
    if week is None or week.get("projected_km") is None or mostly_paused(start, paused):
        return None
    return week


def this_week_planned(
    week: Mapping[str, Any], today: Mapping[str, Any], ran: Mapping[str, Any] | None
) -> tuple[float | None, float | None]:
    """Kilometres and load this week comes to, a run recorded today standing for today's suggestion.

    Read on the figures the page receives, so that the week comes to the same on every page; an optional day is
    out of the projected kilometres, so none come off for it.

    Args:
        week: This week's figures; without `projected_km` and `projected` during a pause.
        today: Today's suggestion, as `describe` gives it.
        ran: What was recorded today, as the suggestion gives it; None when nothing was.

    Returns:
        The kilometres and the load; None for both during a pause.
    """
    km, load = week.get("projected_km"), week.get("projected")
    if km is None or load is None or ran is None:
        return km, load
    return km - (0.0 if today["optional"] else today["km"] or 0.0) + ran["km"], load - today["load"] + ran["load"]


def phase_on(view: View, c: Countdown | None, start: date) -> str | None:
    """The goal's phase for the week of a Monday, read as on that Monday; None without a goal this morning."""
    if c is None:
        return None
    read = countdown(replace(view, day=start), start)
    return None if read is None else read.phase


def figure(day: Mapping[str, Any]) -> dict[str, Any]:
    """Kilometres and load of a day, as the page receives it run or suggested."""
    return {"km": round(day["km"], 1), "load": day["load"]}


def planning_week(
    start: date,
    quality: tuple[str, int],
    phase: str | None,
    done: Sequence[Mapping[str, Any]] | None,
    planned: tuple[float | None, float | None],
    long_km: float | None,
    race: dict[str, Any] | None,
    paused: Collection[date],
) -> dict[str, Any]:
    """A week of the planning as the page receives it; `done` is None for a week ahead."""
    return {
        "start_date": start.isoformat(),
        "block": quality[0],
        "block_week": quality[1],
        "phase": phase,
        "done_km": None if done is None else round(sum(d["km"] for d in done), 1),
        "done_load": None if done is None else sum(d["load"] for d in done),
        "planned_km": planned[0],
        "planned_load": planned[1],
        "long_km": long_km,
        "race": race,
        "is_paused": mostly_paused(start, paused),
    }


def past_planning_week(view: View, start: date, kept: Mapping[date, Mapping[str, Any]]) -> dict[str, Any]:
    """A week before this one: run as `done_day` reads its days, planned as its Monday kept it.

    It is named after the last suggestion kept in it out of a pause, the race week, its race shown as run, when that
    suggestion's race fell in it; after the calendar, without a phase nor a race, when none was kept. The race of
    this morning is not read: it may have changed since.
    """
    days = [start + timedelta(days=k) for k in range(7)]
    done = [done_day(view.get(d)) for d in days]
    rows = [kept[d] for d in days if d in kept and kept[d]["kind"] != "pause"]
    raced: dict[str, Any] | None = None
    if rows:
        last = rows[-1]
        quality, phase = (last["block"], last["block_week"]), last["phase"]
        if last["race_day"] in days:
            phase, raced = "race", figure(done[days.index(last["race_day"])])
    else:
        name, rank = block(start)
        quality, phase = (name, rank + 1), None
    planned = monday_plan(kept.get(start), start, view.paused)
    shown = (None, None) if planned is None else (planned["projected_km"], planned["projected"])
    return planning_week(start, quality, phase, done, shown, None, raced, view.paused)


def planning_weeks(
    view: View,
    shown: Mapping[str, Any],
    projected: Sequence[tuple[dict[date, Suggestion], dict[str, Any]]],
    kept: Mapping[date, Mapping[str, Any]],
    first: date,
    last: date,
) -> list[dict[str, Any]]:
    """Each week from `first` to `last`, in order: the plan as a whole beside the suggestion, never inside it.

    A week behind is read as `past_planning_week` says; this one is this morning's, with today's run in place of
    today's suggestion; a week ahead is the projection's. The race's figures are those suggested until it is run.

    Args:
        view: This morning.
        shown: This morning's suggestion, as the page receives it.
        projected: What `ahead.project` gave, as far as `last` at least; none during a pause.
        kept: Of each suggestion kept from `planning_floor` to yesterday, the kind of its first day, the
            `block`, `block_week`, `projected` and `projected_km` of its week, and the `phase` and `race_day` of
            its goal, each None when it held none.
        first: First Monday, from `planning_horizon`.
        last: Last Monday, from `planning_horizon`.

    Returns:
        Each week's `start_date`, `block`, `block_week`, `phase`, `done_km`, `done_load`, `planned_km`,
        `planned_load`, `long_km`, `race` and `is_paused`.
    """
    this = monday(view.day)
    c = countdown(view, this)
    race = None if c is None else c.goal.day
    weeks: list[dict[str, Any]] = []
    start = first
    while start < this:
        weeks.append(past_planning_week(view, start, kept))
        start += timedelta(weeks=1)

    week, today, ran_today = shown["week"], shown["days"][0], shown["done_today"]
    raced: dict[str, Any] | None = None
    if race is not None and race < view.day and monday(race) == this:
        raced = figure(next(d for d in week["done_days"] if d["day"] == race.isoformat()))
    elif ran_today is not None and today["kind"] == "race" and today["is_done"]:
        raced = figure(ran_today)
    elif (suggested := next((d for d in shown["days"] if d["kind"] == "race"), None)) is not None:
        raced = figure(suggested)
    weeks.append(
        planning_week(
            this,
            (week.get("block") or week_quality(view, this), week.get("block_week") or block(this)[1] + 1),
            phase_on(view, c, this),
            [*week["done_days"], *([] if ran_today is None else [ran_today])],
            this_week_planned(week, today, ran_today),
            week.get("long_km"),
            raced,
            view.paused,
        )
    )

    for days, info in projected:
        start = info["start"]
        if start > last:
            break
        suggested = next((describe(s) for s in days.values() if s.kind == "race"), None)
        weeks.append(
            planning_week(
                start,
                (info.get("block") or week_quality(view, start), info.get("block_week") or block(start)[1] + 1),
                phase_on(view, c, start),
                None,
                (info.get("projected_km"), info.get("projected")),
                info.get("long_km"),
                None if suggested is None else figure(suggested),
                view.paused,
            )
        )
    return weeks
