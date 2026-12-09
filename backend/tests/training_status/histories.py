"""
Synthetic training histories of an athlete whose level is known. They cover what one real history cannot:
a complete stop, and the first weeks of a new user.
"""

import dataclasses
import math
from datetime import date, timedelta

from modules.training_status import predict, status

from .helpers import activity, nights

END = date(2026, 6, 1)
GAMMA = predict.GAMMA_PRIOR[0]
HOUR_SPEED = 4.0  # m/s the athlete holds for one hour
LEVEL = math.log(HOUR_SPEED)
RACE_SECONDS = predict.race_time(LEVEL, 10000.0, GAMMA)


def easy_run(day: date, activity_id: int) -> status.Activity:
    return activity(day, activity_id, minutes=50, bpm=140, distance=50 * 60 * 3.2)


def tempo(day: date, activity_id: int, bpm: int = 165) -> status.Activity:
    """Twenty minutes a little under the level, among easy running: never an all-out effort."""
    speed = 0.97 * HOUR_SPEED * predict.endurance_ratio(1200.0, GAMMA)
    return activity(
        day,
        activity_id,
        minutes=50,
        distance=30 * 60 * 3.2 + 1200 * speed,
        hr_seconds={140: 1800, bpm: 1200},
        efforts={1200: speed},
        effort_hr={1200: float(bpm)},
    )


def race(day: date, activity_id: int) -> status.Activity:
    """A flat 10 km run exactly at the level, confirmed by the athlete."""
    return activity(
        day,
        activity_id,
        minutes=RACE_SECONDS / 60,
        moving_seconds=int(RACE_SECONDS),
        distance=10000.0,
        hr_seconds={176: int(RACE_SECONDS)},
        is_race=True,
    )


def training(first: date, last: date, start_id: int = 1, tempo_bpm: int = 165) -> list[status.Activity]:
    """A run every other day, one in four of them a tempo."""
    out = []
    day, n = first, 0
    while day <= last:
        out.append(tempo(day, start_id + n, tempo_bpm) if n % 4 == 3 else easy_run(day, start_id + n))
        day += timedelta(days=2)
        n += 1
    return out


def constant(days: int = 300, race_days_ago: int = 30) -> list[status.Activity]:
    runs = training(END - timedelta(days=days - 1), END)
    race_day = END - timedelta(days=race_days_ago)
    return [a for a in runs if a.day != race_day] + [race(race_day, 9000)]


def with_break(break_days: int = 21, back_days: int = 60) -> tuple[list[status.Activity], date, date]:
    """Constant training with a race, a complete stop, then the same training again. Also the two turning days."""
    stop = END - timedelta(days=back_days + break_days)
    back = stop + timedelta(days=break_days + 1)
    before = training(stop - timedelta(days=299), stop)
    race_day = stop - timedelta(days=30)
    before = [a for a in before if a.day != race_day] + [race(race_day, 9000)]
    return before + training(back, END, start_id=5000), stop, back


def newcomer(days: int = 60) -> list[status.Activity]:
    """A new user with no race: the level is projected from the tempos.

    Their heart rate is just under the all-out one of twenty minutes: at 165 beats, twelve under it, the tempos of
    an athlete at 97 % of the level would point to one some 10 % above it, and the history would contradict itself.
    """
    return training(END - timedelta(days=days - 1), END, tempo_bpm=171)


def jogs(days: int = 120) -> list[status.Activity]:
    """An easy run every other day and nothing else: no effort the level can be read from."""
    first = END - timedelta(days=days - 1)
    return [easy_run(first + timedelta(days=k), 1 + k) for k in range(0, days, 2)]


def jogs_read(days: int = 120, bpm: int = 140, hr_source: str = "strap") -> list[status.Activity]:
    """Fifty minutes of easy running every other day, recorded with their best stretches and the heart rate of each."""
    first = END - timedelta(days=days - 1)
    return [
        activity(
            first + timedelta(days=k),
            1 + k,
            minutes=50,
            bpm=bpm,
            hr_source=hr_source,
            distance=50 * 60 * 3.2,
            efforts=dict.fromkeys((720, 1200, 1800, 2700), 3.2),
            effort_hr=dict.fromkeys((720, 1200, 1800, 2700), float(bpm)),
        )
        for k in range(0, days, 2)
    ]


def treadmill(days: int = 60, last: date = END) -> list[status.Activity]:
    """Fifty minutes every other day with no distance, as a treadmill without a foot pod records it: no effort."""
    first = last - timedelta(days=days - 1)
    return [activity(first + timedelta(days=k), 1 + k, minutes=50, distance=0.0) for k in range(0, days, 2)]


def unsure_speed(days: int = 60, last: date = END) -> list[status.Activity]:
    """A tempo every other day, its speed too unsure for its efforts to be read; two minutes of it above 3.5 m/s."""
    first = last - timedelta(days=days - 1)
    return [
        dataclasses.replace(tempo(first + timedelta(days=k), 1 + k), speed_score=0.7, fast_seconds={36: 120})
        for k in range(0, days, 2)
    ]


def ride(day: date, activity_id: int) -> status.Activity:
    return activity(day, activity_id, minutes=90, bpm=135, sport="cycling", distance=90 * 60 * 7.0)


def cyclist(days: int = 300, efforts: dict[float, float] | None = None) -> list[status.Activity]:
    """A ride every other day and one easy run a week; the runs carry `efforts` when given, as recordings do."""
    first = END - timedelta(days=days - 1)
    out = []
    for k in range(days):
        day = first + timedelta(days=k)
        if k % 7 == 3:
            run = easy_run(day, 1 + k)
            out.append(run if efforts is None else dataclasses.replace(run, efforts=efforts))
        elif k % 2 == 0:
            out.append(ride(day, 1 + k))
    return out


def until(activities: list[status.Activity], day: date) -> list[status.Activity]:
    return [a for a in activities if a.day <= day]


def health(day: date = END, days: int = 120) -> list[status.HealthDay]:
    return nights(days, today=day)
