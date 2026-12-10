"""An invented runner, analysed and judged by the real training status engine.

Every recording below is drawn from a seeded random generator and a small model of an imaginary athlete: nothing
is read from a file or a database. Each recording goes through `analysis.analyse`, as an uploaded activity does,
then `service.compute_status` builds the status, and the route's response model serialises it.

Run by `scripts/fixture.sh` in the application image, with the tree mounted read-only and no network:
    python gen_status.py [out.json]
The same seed gives the same file, byte for byte. Beside it, `<out>-unknown.json` holds the status of the same athlete
whose runs are all recorded without a distance, as on a treadmill without a foot pod: no effort places the level.

`tests/run.mjs` and `tests/mock-server.mjs` lean on this week without saying so; a change here must keep:
1. `suggestion.days` holds today and at least one day after it.
2. From the Monday, the first row of the week with a move menu (`roleOf` in the frontend's `WeekBody.vue`: a long
   run, or a quality day carrying its `session`, not yet done) is the long run, and the row just before it is a
   day of `suggestion.days`: no quality day from today to the long run.
3. Today's card title is neither "Sortie longue" nor "Footing facile": the checks swap today for one then the
   other and wait for the title to change back.
4. `suggestion.week.start` is a Monday and `done_days` has at least two days: the mock's `simulatedStrength` puts
   strength A, done, on the second one and strength B on the second day of `days`.
5. The first day run of the week is neither that second done day nor the day of a strength session done: the
   check "a day run opens its run" wants a single link in its row, and a strength row is one.
6. `balance.easy_hr_given` is set: the athlete gave their easy heart rate (`EASY_HR`).
7. At least four runs, neither races nor kept out, whose name no other activity's name contains (`plainRuns`),
   and a run name absent from the predictions page.
8. The kilometres of `done_days` times three show three digits and their load times four reaches 1 000: the mock's
   `/__mock/heavy` multiplies them so, and a check wants the widest head figures of the week.
9. No marathon in the history: `predictions.marathon.experience` is 0.015 and `marathons_run` 0, the line of a first
   marathon the predictions page check reads.
"""

import dataclasses
import json
import math
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from datetime import UTC, date, datetime, timedelta

import numpy as np

import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from modules.training_status import analysis, status, suggest
from modules.training_status.track import Track

SEED = 20261205
rng = np.random.default_rng(SEED)

# A Friday: both sessions of the week are run, today is an easy run rest would do as well, Sunday the long run.
TODAY = date(2026, 12, 4)
FIRST_MONDAY = date(2026, 4, 6)
NIGHTS_FROM = date(2026, 8, 1)

# The athlete, as their profile would give them, with the easy heart rate they set.
HR_MAX = 190.0
SEX = "male"
EASY_HR = 139.0
# What the engine cannot see: the speed they hold for an hour (m/s), rising over the months with a dip after the
# summer holiday, how fast that speed falls with duration, and how their heart answers to speed.
HR_REST = 51.0
GAMMA = 0.074
HOUR_SPEED = [
    (date(2026, 4, 6), 3.46),
    (date(2026, 6, 1), 3.55),
    (date(2026, 7, 20), 3.61),
    (date(2026, 8, 24), 3.57),
    (date(2026, 9, 20), 3.65),
    (date(2026, 11, 8), 3.71),
    (TODAY, 3.72),
]
HR_AT_HOUR_SPEED = 0.875  # share of the heart rate reserve
HR_PER_SPEED = 0.27  # share of the reserve per m/s
HR_DRIFT = 0.0006  # share of the reserve per minute of running


def hour_speed(day: date) -> float:
    days = [d.toordinal() for d, _ in HOUR_SPEED]
    return float(np.interp(day.toordinal(), days, [v for _, v in HOUR_SPEED]))


def all_out(day: date, seconds: float) -> float:
    """Speed the athlete could hold for a duration on a day, by the log law of Emig and Peltonen."""
    ratio = (1 - GAMMA * math.log(seconds / 360.0)) / (1 - GAMMA * math.log(10.0))
    return hour_speed(day) * ratio


def minetti(grade: float) -> float:
    """Energy cost of running on a gradient, J/kg/m (Minetti et al. 2002)."""
    i = min(max(grade, -0.45), 0.45)
    return 155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + 3.6


def temperature(day: date) -> float:
    """Air temperature of a day: a seasonal curve and the weather of the day."""
    season = 13.0 + 9.5 * math.cos(2 * math.pi * (day.timetuple().tm_yday - 205) / 365.0)
    return season + float(rng.normal(0, 2.5))


# The athlete's usual routes: sums of waves, metres of amplitude and of wavelength, drawn once.
def _route(waves: list[tuple[float, float]]) -> list[tuple[float, float, float]]:
    return [(a, length, float(rng.uniform(0, 2 * math.pi))) for a, length in waves]


ROUTES = {
    "flat": _route([(3.0, 2300.0), (1.5, 900.0)]),
    "rolling": _route([(9.0, 3100.0), (4.0, 1200.0), (2.0, 640.0)]),
    "hilly": _route([(26.0, 6500.0), (9.0, 2100.0), (3.0, 800.0)]),
    "race": _route([(4.0, 5200.0), (1.5, 1400.0)]),
    "road": _route([(40.0, 9000.0), (12.0, 2600.0)]),
    "mountain": _route([(160.0, 14000.0), (30.0, 2500.0)]),
}


def route_grade(route: str, metres: float) -> float:
    return sum(a * 2 * math.pi / length * math.cos(2 * math.pi * metres / length + phase) for a, length, phase in ROUTES[route])


@dataclass
class Seg:
    """A stretch of a recording at one effort."""

    seconds: int
    speed: float  # flat-equivalent, m/s; 0 for standing
    grade: float | None = None  # a fixed gradient, for hill repeats; None follows the route
    wander: float = 0.022  # how unevenly it is run
    lap: str | None = None  # the step a programmed workout gives the lap


@dataclass
class Lap:
    intensity: str | None
    total_timer_time: float | None
    total_elapsed_time: float | None


def simulate(
    start: datetime,
    segs: list[Seg],
    route: str,
    sensor: str,
    sport: str = "running",
    sub_sport: str = "generic",
    hr_offset: float = 0.0,
    air: float = 15.0,
) -> Track:
    """One recording, second by second: speed on the route's gradient, heart rate that lags behind the effort."""
    day = start.date()
    n = sum(s.seconds for s in segs)
    target = np.concatenate([np.full(s.seconds, s.speed) for s in segs])
    fixed = np.concatenate([np.full(s.seconds, np.nan if s.grade is None else s.grade) for s in segs])
    spread = np.concatenate([np.full(s.seconds, s.wander) for s in segs])
    standing = target < 0.3
    # a change of pace takes a few seconds
    target = np.convolve(np.pad(target, 4, mode="edge"), np.ones(9) / 9, mode="valid")
    target[standing] = 0.0
    phi = 0.985
    shocks = rng.normal(0, math.sqrt(1 - phi * phi), n)
    wander = np.zeros(n)
    x = float(rng.normal())
    for i in range(n):
        x = phi * x + shocks[i]
        wander[i] = x
    effort = target * (1 + spread * wander)

    foot = sport in ("running", "hiking", "walking")
    speed = np.zeros(n)
    ele = np.zeros(n)
    grade = np.zeros(n)
    metres = float(rng.uniform(0, 500))
    height = {"mountain": 900.0, "road": 180.0}.get(route, 95.0) + float(rng.normal(0, 4))
    for i in range(n):
        g = fixed[i] if not math.isnan(fixed[i]) else route_grade(route, metres)
        g = max(-0.3, min(0.3, g))
        if foot:
            v = effort[i] * 3.6 / minetti(g)
        else:
            # on a bike a hill costs far more speed than on foot
            v = effort[i] * max(0.35, 1 - 9.0 * g) if g > 0 else effort[i] * min(1.6, 1 - 6.0 * g)
        speed[i] = v
        metres += v
        height += g * v
        ele[i] = height
        grade[i] = g

    # the heart follows the effort with a lag, faster up than down, and drifts up as the run goes on
    span = HR_MAX - HR_REST
    reference = hour_speed(day)
    hr = np.zeros(n)
    beat = HR_REST + 0.28 * span + float(rng.normal(0, 4))
    slow = 0.0
    for i in range(n):
        if sport == "running":
            wanted = HR_AT_HOUR_SPEED + HR_PER_SPEED * (effort[i] - reference) + HR_DRIFT * (min(i / 60, 120) - 30)
        elif sport == "cycling":
            wanted = 0.30 + 0.036 * effort[i] + (2.2 * grade[i] if grade[i] > 0 else 0.6 * grade[i])
        elif sport == "strength":
            wanted = 0.33 + 0.12 * effort[i]
        else:
            wanted = 0.36 + 0.14 * effort[i] + 1.6 * max(grade[i], 0.0)
        wanted += hr_offset
        if wanted > 0.93:  # the last beats come slowly
            wanted = 0.93 + 0.45 * (wanted - 0.93)
        if effort[i] < 0.3 and sport != "strength":
            wanted = 0.30 + hr_offset
        goal = HR_REST + max(0.2, min(wanted, 0.985)) * span
        tau = 28.0 if goal > beat else 42.0
        slow = 0.97 * slow + float(rng.normal(0, 0.18))
        beat += (goal - beat) / tau
        hr[i] = beat + slow

    if sensor == "strap":
        heart = np.round(hr + rng.normal(0, 0.6, n))
    elif sensor == "optical":
        error = np.zeros(n)
        e = 0.0
        for i in range(n):
            e = 0.985 * e + float(rng.normal(0, 0.45))
            error[i] = e
        late = np.concatenate([np.full(6, hr[0]), hr[:-6]])
        heart = np.round(late + error + rng.normal(0, 0.9, n))
        heart[: int(rng.integers(3, 14))] = np.nan  # the wrist sensor takes a moment to find the pulse
        if rng.random() < 0.22:  # and loses it now and then
            at = int(rng.integers(60, max(61, n - 60)))
            heart[at : at + int(rng.integers(8, 40))] = np.nan
    else:
        heart = np.full(n, np.nan)

    measured = np.clip(speed + rng.normal(0, 0.035, n), 0.0, None)
    measured[standing] = 0.0
    if sport == "strength":
        measured = np.full(n, np.nan)
        cadence = np.full(n, np.nan)
        dist = np.full(n, np.nan)
        ele = np.full(n, np.nan)
    else:
        dist = np.cumsum(measured)
        if sport == "running":
            blend = 0.5 * speed + 0.5 * effort
            cadence = np.round(163 + 7.5 * (blend - 2.7) + rng.normal(0, 1.1, n))
            cadence[standing] = 0
        elif sport == "cycling":
            cadence = np.round(np.clip(82 + rng.normal(0, 5, n) - 60 * np.clip(-grade, 0, 1), 0, 110))
        else:
            cadence = np.round(108 + 9 * (effort - 1.2) + rng.normal(0, 2.5, n))
            cadence[standing] = 0
        ele = np.round((ele + rng.normal(0, 0.08, n)) * 5) / 5
    warm = air + 5.0 + 2.0 * (1 - np.exp(-np.arange(n) / 600.0))
    return Track(
        start=start,
        sport=sport,
        sub_sport=sub_sport,
        hr_source=sensor,
        hr=heart,
        speed=measured,
        dist=dist,
        ele=ele,
        cad=cadence,
        lat=np.full(n, np.nan),
        lon=np.full(n, np.nan),
        temp=np.round(warm + rng.normal(0, 0.15, n)),
        recorded=np.ones(n, dtype=bool),
    )


def laps_of(segs: list[Seg]) -> list[Lap]:
    """Laps of a programmed workout; none when the run was not programmed on the watch."""
    if not any(s.lap for s in segs):
        return []
    out: list[Lap] = []
    for s in segs:
        if out and out[-1].intensity == s.lap and s.lap in ("warmup", "cooldown"):
            out[-1].total_timer_time += s.seconds
            out[-1].total_elapsed_time += s.seconds
        else:
            out.append(Lap(s.lap, float(s.seconds), float(s.seconds)))
    return out


def new_id() -> uuid.UUID:
    return uuid.UUID(bytes=rng.bytes(16), version=4)


def analysed(track: Track, name: str, segs: list[Seg], is_race: bool | None = None, rpe: int | None = None) -> status.Activity:
    """The activity as `service.load_inputs` reads it from an analysis row."""
    result = analysis.analyse(track, HR_MAX)
    return status.Activity(
        activity_id=new_id(),
        day=track.start.date(),
        name=name,
        sport=result.sport,
        sub_sport=result.sub_sport or "generic",
        hr_source=result.hr_source,
        minutes=result.minutes,
        moving_seconds=result.moving_seconds,
        distance=result.distance,
        ascent=result.ascent,
        hr_score=result.hr_score,
        speed_score=result.speed_score,
        gap_factor=result.gap_factor,
        stopped_share=result.stopped_share,
        hr_seconds=result.hr_seconds,
        gap_seconds=result.gap_seconds,
        fast_seconds=result.fast_seconds,
        repetition_seconds=analysis.repetition_seconds(laps_of(segs)),
        efforts=result.efforts,
        effort_hr=result.effort_hr,
        blocks=result.blocks,
        hr_flags=result.hr_flags,
        speed_flags=result.speed_flags,
        is_race=is_race,
        ignored=False,
        source=None,
        start=track.start,
        rpe=float(rpe) if rpe is not None else None,
    )


# ---- what the athlete runs ------------------------------------------------------------------------------------


def at(day: date, hour: float) -> datetime:
    minutes = int(hour * 60 + rng.integers(-20, 21))
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(minutes=minutes)


def easy_parts(day: date, minutes: float, pace: float, lap: str | None = None) -> list[Seg]:
    """Easy running in stretches of a few minutes, none quite at the same pace, the first one slower."""
    v = hour_speed(day) * pace
    left = int(minutes * 60)
    out = [Seg(min(left, int(rng.integers(150, 300))), v * 0.93, lap=lap)]
    left -= out[0].seconds
    while left > 0:
        seconds = min(left, int(rng.integers(240, 660)))
        out.append(Seg(seconds, v * float(1 + rng.normal(0, 0.014)), lap=lap))
        left -= seconds
    return out


def with_stops(segs: list[Seg], chance: float) -> list[Seg]:
    """A crossing or a shoelace now and then."""
    out: list[Seg] = []
    for s in segs:
        out.append(s)
        if rng.random() < chance:
            out.append(Seg(int(rng.integers(12, 45)), 0.0))
    return out


def strides(day: date, count: int) -> list[Seg]:
    out: list[Seg] = []
    for _ in range(count):
        out.append(Seg(int(rng.integers(18, 24)), hour_speed(day) * 1.30, wander=0.01))
        out.append(Seg(int(rng.integers(60, 85)), hour_speed(day) * 0.62))
    return out


def easy_run(day: date, minutes: float, with_strides: bool = False) -> tuple[list[Seg], str]:
    pace = float(rng.uniform(0.735, 0.775))
    if with_strides:
        segs = with_stops(easy_parts(day, minutes - 12, pace), 0.06) + strides(day, 6) + easy_parts(day, 4, pace * 0.97)
    else:
        segs = with_stops(easy_parts(day, minutes, pace), 0.07)
    return segs, "rolling" if rng.random() < 0.65 else "flat"


def long_run(day: date, minutes: float, finish: str | None = None) -> tuple[list[Seg], str]:
    pace = float(rng.uniform(0.725, 0.755))
    if finish == "fast":
        tail = float(rng.integers(12, 19))
        segs = with_stops(easy_parts(day, minutes - tail, pace), 0.04) + [Seg(int(tail * 60), hour_speed(day) * 0.90, wander=0.015)]
    elif finish == "steady":
        middle = [
            Seg(600, hour_speed(day) * 0.905, wander=0.012, lap="active"),
            Seg(180, hour_speed(day) * 0.70, lap="recovery"),
            Seg(600, hour_speed(day) * 0.91, wander=0.012, lap="active"),
        ]
        half = (minutes - 23) / 2
        segs = easy_parts(day, half, pace, "warmup") + middle + easy_parts(day, half, pace, "cooldown")
    else:
        segs = with_stops(easy_parts(day, minutes, pace), 0.04)
    return segs, "hilly" if rng.random() < 0.6 else "rolling"


def session(day: date, kind: str, reps: int, seconds: int, programmed: bool = True) -> tuple[list[Seg], str, str]:
    """A session with its warm-up and cool-down: segments, route and name."""
    v = hour_speed(day)
    lap = (lambda name: name) if programmed else (lambda name: None)
    warm = easy_parts(day, float(rng.integers(13, 18)), 0.74, lap("warmup"))
    cool = easy_parts(day, float(rng.integers(8, 12)), 0.72, lap("cooldown"))
    work: list[Seg] = []
    route = "flat"
    if kind == "tempo":
        # half an hour is run at the pace of an hour's race, a shorter tempo a little under it
        share = float(rng.uniform(0.985, 1.0)) if seconds >= 1800 else float(rng.uniform(0.965, 0.985))
        work = [Seg(seconds, v * share, wander=0.012, lap=lap("active"))]
        name = f"Tempo {seconds // 60} min"
    elif kind == "threshold":
        for k in range(reps):
            work.append(Seg(seconds, v * float(rng.uniform(0.995, 1.02)), wander=0.011, lap=lap("active")))
            if k < reps - 1:
                work.append(Seg(120, v * 0.66, lap=lap("recovery")))
        name = f"Threshold {reps} × {seconds // 60} min"
    elif kind == "vo2max":
        fast = all_out(day, 6.5 * seconds) if seconds <= 210 else all_out(day, 5.0 * seconds)
        for k in range(reps):
            fade = 1 - 0.006 * max(0, k - reps + 2)
            work.append(Seg(seconds, fast * fade * float(1 + rng.normal(0, 0.008)), wander=0.01, lap=lap("active")))
            if k < reps - 1:
                work.append(Seg(seconds, v * 0.60, lap=lap("recovery")))
        length = f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds // 60} min {seconds % 60}"
        name = f"Intervals {reps} × {length}"
    else:  # hills
        slope = 0.07
        up = v * float(rng.uniform(1.10, 1.15))
        # walked and jogged back down to the foot of the hill, a little longer than the climb
        down_seconds = int(seconds * 1.25)
        down = up * minetti(-slope) / minetti(slope) * seconds / down_seconds
        for k in range(reps):
            work.append(Seg(seconds, up * float(1 + rng.normal(0, 0.01)), grade=slope, wander=0.012, lap=lap("active")))
            work.append(Seg(down_seconds, down, grade=-slope, lap=lap("recovery")))
        name = f"Hill repeats {reps} × {seconds} s"
        route = "rolling"
    return warm + work + cool, route, name


def race(day: date, metres: float, form: float) -> list[Seg]:
    """A race run close to what the athlete is worth that day: a quick start, a steady middle, a last push."""
    seconds = metres / hour_speed(day)
    for _ in range(30):
        seconds = metres / (all_out(day, seconds) * form)
    v = metres / seconds
    first = int(0.08 * seconds)
    last = int(0.05 * seconds)
    middle = int(seconds) - first - last
    parts = [Seg(first, v * 1.025, wander=0.012)]
    chunk = middle // 6
    for k in range(6):
        parts.append(Seg(chunk if k < 5 else middle - 5 * chunk, v * (0.998 - 0.0035 * k + 0.008), wander=0.012))
    parts.append(Seg(last, v * 1.03, wander=0.01))
    return parts


def easy_name(start: datetime) -> str:
    if start.hour < 11:
        return str(rng.choice(["Morning run", "Easy run", "Morning run"]))
    if start.hour < 15:
        return str(rng.choice(["Lunch run", "Easy run"]))
    return str(rng.choice(["Evening run", "Easy run", "After-work run"]))


# One line a week, from the Monday of 6 April: Tuesday, Thursday, Saturday (minutes), Sunday. A session is
# (kind, repetitions, seconds); a number is an easy run of that many minutes; None is a day off.
E, S = "easy", "strides"
WEEKS: list[dict] = [
    {"tue": 45, "thu": 40, "sat": 35, "sun": 70},
    {"tue": ("tempo", 1, 1200), "thu": 40, "sat": 35, "sun": 75},
    {"tue": ("threshold", 3, 360), "thu": 45, "sat": 40, "sun": 80},
    {"tue": (S, 40), "thu": 35, "sat": None, "sun": 65},
    {"tue": ("vo2max", 5, 150), "thu": 45, "sat": 40, "sun": 82},
    {"tue": ("tempo", 1, 1800), "thu": 45, "sat": 40, "sun": 88},
    {"tue": ("vo2max", 5, 180), "thu": 50, "sat": 40, "sun": 92},
    {"tue": (S, 40), "thu": 40, "sat": 30, "sun": 70},
    {"tue": ("threshold", 3, 480), "thu": 45, "sat": 40, "sun": 92},
    {"tue": ("vo2max", 6, 180), "thu": 50, "sat": 45, "sun": 96},
    {"tue": ("tempo", 1, 1800), "thu": 50, "sat": 40, "sun": (100, "fast")},
    {"tue": (S, 45), "thu": 40, "sat": "ride", "sun": 75},
    {"tue": ("hills", 8, 60), "thu": 50, "sat": 40, "sun": 98},
    {"tue": ("vo2max", 5, 210), "thu": 50, "wed": "ride", "sat": 40, "sun": 102},
    {"tue": ("threshold", 4, 360), "thu": 50, "sat": "ride", "sun": (105, "fast")},
    {"tue": (S, 45), "thu": 40, "sat": "ride", "sun": 80},
    {"tue": ("vo2max", 6, 180), "thu": 50, "sat": 40, "sun": 104},
    {"tue": ("tempo", 1, 1800), "thu": 50, "sat": "ride", "sun": 106},
    {"wed": 30, "fri": "hike", "sun": 50},  # holidays
    {"tue": 35, "thu": "ride", "sat": 40, "sun": 60},
    {"tue": ("tempo", 1, 1200), "thu": 45, "sat": 40, "sun": 85},
    {"tue": ("vo2max", 5, 180), "thu": 50, "sat": 40, "sun": 95},
    {"tue": ("tempo", 1, 1800), "thu": 50, "sat": 45, "sun": 102},
    {"tue": ("vo2max", 4, 120), "thu": 35, "sat": (S, 22), "sun": ("race", 10000.0, 0.994, "10K race")},
    {"tue": 35, "thu": 45, "sat": 40, "sun": 80},
    {"sat": 30, "sun": 60},  # a cold from Monday to Friday
    {"tue": ("threshold", 3, 480), "thu": 50, "sat": 45, "sun": 100},
    {"tue": ("vo2max", 5, 180), "thu": ("threshold", 2, 720), "sat": 40, "sun": 112},
    {"tue": ("threshold", 4, 480), "thu": 50, "sat": 45, "sun": (118, "fast")},
    {"tue": ("vo2max", 6, 180), "thu": ("tempo", 1, 1800), "sat": 40, "sun": 105},
    {"tue": ("threshold", 2, 480), "thu": 35, "sat": (S, 22), "sun": ("race", 21097.5, 1.003, "Half marathon")},
    {"wed": 30, "fri": 35, "sun": 65},
    {"tue": ("vo2max", 5, 180), "thu": ("tempo", 1, 1800), "sat": 40, "sun": 90},
    {"tue": ("threshold", 3, 480), "thu": ("vo2max", 6, 150), "sat": 40, "sun": (100, "steady")},
    {"mon": 55, "tue": ("threshold", 4, 480), "wed": 45, "thu": ("hills", 8, 40)},  # this week, up to yesterday
]
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
HOURS = {"mon": 18.3, "tue": 18.4, "wed": 12.4, "thu": 18.5, "fri": 18.0, "sat": 9.6, "sun": 9.0}
# Strength at home, once or twice a week since mid-October: Monday of the week and weekdays.
STRENGTH = {
    date(2026, 10, 12): (2,),
    date(2026, 10, 19): (0, 4),
    date(2026, 10, 26): (2,),
    date(2026, 11, 9): (1, 5),
    date(2026, 11, 16): (2, 4),
    date(2026, 11, 23): (0, 4),
    date(2026, 11, 30): (2,),
}
RATED_FROM = date(2026, 6, 15)
EFFORT_FELT = {"easy": 3, "long": 5, "tempo": 7, "threshold": 7, "vo2max": 8, "hills": 7, "race": 10}


def felt(day: date, kind: str) -> int | None:
    """The 1 to 10 the athlete gives a run, most of the time, since they started rating in June."""
    if day < RATED_FROM or rng.random() < 0.12:
        return None
    return int(np.clip(EFFORT_FELT[kind] + rng.choice([-1, 0, 0, 0, 1]), 1, 10))


def without_distance(track: Track) -> Track:
    """The recording a treadmill gives without a foot pod: no speed, no distance."""
    if track.sport != "running":
        return track
    blank = np.full(len(track.speed), np.nan)
    return dataclasses.replace(track, speed=blank, dist=blank.copy())


def build_history(record=lambda track: track) -> list[status.Activity]:
    """The athlete's activities, each recording passed through `record` before it is analysed."""
    out: list[status.Activity] = []
    without_sensor = {date(2026, 5, 16), date(2026, 7, 9)}  # the watch alone, worn over a sleeve
    for index, week in enumerate(WEEKS):
        monday = FIRST_MONDAY + timedelta(weeks=index)
        plan = dict(week)
        last_weeks = monday >= TODAY - timedelta(days=33)
        # life gets in the way: a run a day late, a fifth outing, a Saturday skipped
        if not last_weeks and isinstance(plan.get("thu"), int) and rng.random() < 0.16:
            plan["fri" if rng.random() < 0.6 else "wed"] = plan.pop("thu")
        if not last_weeks and isinstance(plan.get("sat"), int) and "thu" in plan and rng.random() < 0.08:
            plan.pop("sat")
        if not last_weeks and len(plan) >= 4 and "mon" not in plan and rng.random() < 0.09:
            plan["mon"] = int(rng.integers(26, 34))
        for key in sorted(plan, key=WEEKDAYS.get):
            what = plan[key]
            day = monday + timedelta(days=WEEKDAYS[key])
            if what is None or day >= TODAY:
                continue
            start = at(day, HOURS[key] if rng.random() < 0.8 or key in ("sat", "sun") else 12.3)
            offset = float(rng.normal(0, 0.011)) + 0.0016 * max(0.0, temperature(day) - 16.0)
            air = temperature(day)
            jitter = float(rng.normal(1.0, 0.05))
            is_race, kind, name, route, sub = None, "easy", "", "rolling", "generic"
            sport = "running"
            if what == "ride":
                minutes = float(rng.integers(65, 115))
                segs = [Seg(int(rng.integers(300, 900)), float(rng.uniform(6.6, 8.2)), wander=0.05) for _ in range(int(minutes // 10))]
                track = simulate(start, with_stops(segs, 0.1), "road", "optical", "cycling", "road", offset, air)
                out.append(analysed(track, "Bike ride", segs))
                continue
            if what == "hike":
                segs = [Seg(int(rng.integers(600, 1500)), float(rng.uniform(1.05, 1.35)), wander=0.05) for _ in range(8)]
                track = simulate(at(day, 10.0), with_stops(segs, 0.5), "mountain", "optical", "hiking", "generic", 0.0, air)
                out.append(analysed(track, "Hike", segs))
                continue
            if isinstance(what, int):
                segs, route = easy_run(day, what * jitter)
                name = easy_name(start)
            elif what[0] == S:
                segs, route = easy_run(day, what[1] * jitter, with_strides=True)
                name = "Easy run + strides"
            elif key == "sun" and what[0] == "race":
                segs, route, kind, is_race, name = race(day, what[1], what[2]), "race", "race", True, what[3]
                start = at(day, 10.0)
                offset = 0.012
            elif key == "sun":
                segs, route = long_run(day, what[0] * jitter, what[1])
                kind, name = "long", "Long run, fast finish" if what[1] == "fast" else "Long run with marathon pace"
            else:
                segs, route, name = session(day, what[0], what[1], what[2], programmed=rng.random() < 0.85 or last_weeks)
                kind = what[0]
            if key == "sun" and isinstance(what, int):
                segs, route = long_run(day, what * jitter)
                kind, name = "long", "Long run"
            if day in without_sensor:
                sensor = "none"
            elif kind == "easy":
                sensor = "strap" if rng.random() < 0.62 else "optical"
            else:
                sensor = "strap" if rng.random() < 0.95 or kind == "race" else "optical"
            track = record(simulate(start, segs, route, sensor, sport, sub, offset, air))
            out.append(analysed(track, name, segs, is_race, felt(day, kind)))
    for monday, weekdays in STRENGTH.items():
        for weekday in weekdays:
            day = monday + timedelta(days=weekday)
            if day >= TODAY:
                continue
            segs = [Seg(int(rng.integers(210, 330)), float(rng.uniform(0.6, 1.6)), wander=0.1) for _ in range(int(rng.integers(7, 10)))]
            track = simulate(at(day, 19.5), segs, "flat", "optical", "strength", "generic", 0.0, 20.0)
            out.append(analysed(track, "Strength", segs))
    return out


def build_nights(activities: list[status.Activity]) -> list[status.HealthDay]:
    """Nights of the watch since August, with what the day before did to them, and the tiredness the athlete noted."""
    load = {}
    for a in activities:
        if a.sport == "running":
            load[a.day] = load.get(a.day, 0.0) + a.minutes * (2.2 if a.is_race else 1.0)
    cold = {date(2026, 9, 28) + timedelta(days=k): bump for k, bump in enumerate((3.0, 6.5, 7.0, 5.0, 2.0))}
    out = []
    mood = 0.0
    day = NIGHTS_FROM
    while day <= TODAY:
        eve = load.get(day - timedelta(days=1), 0.0)
        tired = min(1.0, eve / 110.0)
        mood = 0.9 * mood + float(rng.normal(0, 0.035))
        ill = cold.get(day, 0.0)
        hrv = 61.0 * math.exp(mood + float(rng.normal(0, 0.075)) - 0.07 * tired - 0.035 * ill)
        resting = HR_REST + float(rng.normal(0, 1.1)) + 1.4 * tired + ill - 6 * mood
        weekend = 0.55 if day.weekday() in (5, 6) else 0.0
        sleep = 7.3 + weekend + float(rng.normal(0, 0.62)) - (0.5 if day.weekday() == 0 else 0.0) * rng.random()
        rating = None
        if day >= date(2026, 10, 19) and day < TODAY and rng.random() < 0.6:
            rating = int(np.clip(round(1.7 + 1.5 * tired + rng.normal(0, 0.6)), 1, 5))
            if day >= TODAY - timedelta(days=4):
                rating = min(rating, 3)
        worn = rng.random() > 0.045 or day >= TODAY - timedelta(days=6)
        out.append(
            status.HealthDay(
                day=day,
                resting_hr=float(round(resting)) if worn else None,
                hrv=float(round(hrv)) if worn else None,
                sleep_seconds=float(round(min(max(sleep, 4.8), 9.6) * 60) * 60) if worn else None,
                fatigue=rating,
            )
        )
        day += timedelta(days=1)
    return [h for h in out if h.resting_hr or h.fatigue]


# ---- the engine ------------------------------------------------------------------------------------------------

EQUIPMENT = ("dumbbells", "bands")  # what the athlete declared for strength work


def compute(today, activities, health, recorded_roles=None):
    return ts_service.compute_status(
        [a for a in activities if a.day <= today],
        [h for h in health if h.day <= today],
        HR_MAX,
        "profile",
        SEX,
        today,
        easy_hr=EASY_HR,
        strength_equipment=EQUIPMENT,
        recorded_roles=recorded_roles,
    )


def main() -> None:
    global rng
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "/out/status.json")
    write(target, build_history())
    # The same draws again: only the recordings of the runs change.
    rng = np.random.default_rng(SEED)
    write(target.with_name(f"{target.stem}-unknown{target.suffix}"), build_history(without_distance))


def write(target: Path, activities: list[status.Activity]) -> None:
    health = build_nights(activities)

    # What the daily job would have recorded each morning of this week: the role of the day's suggestion.
    roles: dict[date, str] = {}
    day = suggest.monday(TODAY)
    while day < TODAY:
        before = [a for a in activities if a.day < day]
        shown = compute(day, before, health, recorded_roles=dict(roles))[0]["suggestion"]["days"][0]
        role = suggest.recorded_role(shown)
        if role is not None:
            roles[day] = role
        print("morning of", day, shown["kind"], (shown.get("session") or {}).get("type"), role)
        day += timedelta(days=1)

    body, summaries, _ = compute(TODAY, activities, health, recorded_roles=roles)
    out = {
        "generated_at": datetime(TODAY.year, TODAY.month, TODAY.day, 7, 42, 18, tzinfo=UTC).isoformat(),
        "activities_total": len(activities),
        "activities_pending": 0,
        "analysing": False,
        "engine_version": analysis.ENGINE_VERSION,
    }
    ts_service.stamp_versions(body, summaries, {a.activity_id: 1 for a in activities})
    body["suggestion"]["moves"] = []
    out.update(body)
    shown = ts_schema.TrainingStatus.model_validate(out).model_dump(mode="json", by_alias=True, exclude_unset=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(shown, handle, ensure_ascii=False, allow_nan=False, indent=1)

    report(activities, health, shown)


def report(activities, health, shown) -> None:
    runs = [a for a in activities if a.sport == "running"]
    print(f"{len(activities)} activities, {len(runs)} runs, {len(health)} health days")
    flagged = [(a.day, a.name, a.hr_flags, a.speed_flags) for a in activities if ts_service.notable_flags(a)]
    print("flagged:", len(flagged))
    for line in flagged[:12]:
        print("  ", line)
    print("status:", shown["status"]["code"], shown["status"]["reasons"], shown["status"]["confidence"], shown["status"]["tone"])
    print("athlete:", shown["athlete"])
    print("methods:", shown["quality"]["load_methods"], "sources:", shown["quality"]["hr_sources"])
    p = shown["predictions"]
    print("gamma", round(p["gamma"], 4), p["gamma_personal"], "fresh", p["reference_fresh"], "age", p["reference_age_days"], "accuracy", p["accuracy"])
    print("level known:", p["level_known"])
    for name, r in p["races"].items():
        if r["seconds"] is None:
            continue
        print(f"  {name}: {timedelta(seconds=round(r['seconds']))} ({timedelta(seconds=round(r['low']))} - {timedelta(seconds=round(r['high']))})")
    print("marathon:", {k: v for k, v in p["marathon"].items() if k != "parts"})
    print("reference:", (p.get("reference") or {}).get("name"), "key sessions:", [(k["day"], k["name"]) for k in p["key_sessions"]])
    print("races:", [(r["day"], r["name"], r["minutes"], r["distance"], r["is_race"]) for r in shown["races"]])
    f = shown["fitness"]
    print("fitness verdict:", f["verdict"], "index points:", len(f["index"]), "thresholds:", {k: v["pace"] and round(v["pace"]) for k, v in f["thresholds"].items()})
    b = shown["balance"]
    print("balance:", {k: b[k] for k in b if k not in ("days", "usual")})
    print("intensity thresholds:", shown["intensity"]["thresholds"])
    r = shown["recovery"]
    print("recovery:", {k: r[k] for k in ("hrv", "resting_hr", "sleep", "fatigue", "unusual", "tracked")})
    print("load week:", shown["load"]["week"], "previous:", [round(x) for x in shown["load"]["previous_weeks"]], "km/wk", round(shown["load"]["weekly_km"], 1), "spikes", shown["load"]["long_run_spikes"])
    s = shown["suggestion"]
    print("signals:", s["signals"], "held:", s["held"], "done_today:", s["done_today"], "paces:", {k: v and round(v) for k, v in s["paces"].items()})
    print("week:", {k: v for k, v in s["week"].items() if k != "done_days"})
    for d in s["week"]["done_days"]:
        print("  done", d)
    for d in s["days"]:
        print("  day", d["day"], d["kind"], round(d["minutes"]), "min", d.get("km"), d.get("session"), d["reasons"])
    for x in s["strength"]["sessions"]:
        print("  strength", x["slot"], x["day"], x["is_done"], x["stage"], x["minutes"], x["reasons"])
    print("moves:", s["moves"], "goal:", s.get("goal"))
    print("ahead next:", (s["ahead"].get("next") or {}).get("week"))
    print("top keys:", sorted(shown))


if __name__ == "__main__":
    main()
