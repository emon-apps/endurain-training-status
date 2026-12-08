"""Easy-running pace: one estimate followed from one measured day to the next, held through a break."""

import itertools
import math
from datetime import date, timedelta

import pytest

from modules.training_status import hrspeed, status

from .helpers import HR_MAX, activity

# First day of a 30-day slice of the slope. The slope blocks all fall in this slice, so the next one is the
# first that has a slope.
BASE = date.fromordinal((date(2025, 1, 1).toordinal() // 30 + 1) * 30)
FIRST_SLOPE = BASE + timedelta(days=30)
REST = status.DEFAULT_HR_REST

_ids = itertools.count(1)


def bpm(fraction: float, rest: float = REST) -> float:
    return rest + fraction * (HR_MAX - rest)


def run(day: date, speed: float = 3.0, n: int = 1, fraction: float = status.INDEX_FRACTION) -> status.Activity:
    """A run of n blocks at one speed and one share of heart rate reserve, read 30 minutes in."""
    return activity(day, next(_ids), blocks=[[30.0, speed, bpm(fraction), None]] * n)


def slope_runs(first: date = BASE, slope: float = 0.1, extra: list | None = None) -> list[status.Activity]:
    """250 blocks too fast to be measured, exactly on fraction = 0.59 + slope * (speed - 3), over 25 days."""
    out = []
    for i in range(25):
        blocks = [[10.0 + 4 * i, 3.8 + 0.1 * j, bpm(0.59 + slope * (0.8 + 0.1 * j)), None] for j in range(10)]
        out.append(activity(first + timedelta(days=i), next(_ids), blocks=blocks + (extra or [])))
    return out


def index(activities, today: date, health=()) -> list[dict]:
    return status.StatusComputation(list(activities), list(health), HR_MAX, "male", today).fitness_index()


def daily(first: date, days: int, speeds=(3.0,), n: int = 5) -> list[status.Activity]:
    return [run(first + timedelta(days=i), speeds[i % len(speeds)], n) for i in range(days)]


def test_identical_runs_give_their_pace_and_a_narrowing_range():
    points = index([*slope_runs(), *daily(FIRST_SLOPE, 20)], FIRST_SLOPE + timedelta(days=19))
    assert [p["day"] for p in points] == [FIRST_SLOPE + timedelta(days=d) for d in (0, 7, 14, 19)]
    assert all(p["speed"] == pytest.approx(3.0) for p in points)
    sds = [p["sd"] for p in points]
    assert all(a > b for a, b in itertools.pairwise(sds))
    variances = [p for _, p in hrspeed.easy_speed_filter([(d, 3.0, 5) for d in range(6)])]
    assert all(a > b for a, b in itertools.pairwise(variances))


def test_a_fortnight_without_a_run_keeps_the_pace_and_widens_the_range():
    runs = [*slope_runs(), *daily(FIRST_SLOPE, 10, speeds=(3.0, 3.2))]
    last = FIRST_SLOPE + timedelta(days=9)
    after_run = index(runs, last)[-1]
    held = index(runs, last + timedelta(days=14))[-1]
    assert held["day"] == last + timedelta(days=14)
    assert held["speed"] == after_run["speed"]
    assert held["sd"] > after_run["sd"]
    _, variance = hrspeed.easy_speed_filter([(d, (3.0, 3.2)[d % 2], 5) for d in range(10)])[-1]
    assert after_run["sd"] == pytest.approx(math.sqrt(variance))
    assert held["sd"] == pytest.approx(math.sqrt(variance + hrspeed.Q**2 * 14))


def test_the_pace_is_held_91_days_then_ends_and_comes_back_with_the_next_run():
    runs = [*slope_runs(), *daily(FIRST_SLOPE, 15, speeds=(3.0, 3.1))]
    last = FIRST_SLOPE + timedelta(days=14)

    held = index(runs, last + timedelta(days=91))
    assert held[-1]["day"] == last + timedelta(days=91)
    assert not status.index_ended(held, last + timedelta(days=91))

    ended = index(runs, last + timedelta(days=92))
    assert ended and ended[-1]["day"] <= last + timedelta(days=91)
    assert status.index_ended(ended, last + timedelta(days=92))

    back = last + timedelta(days=126)
    today = back + timedelta(days=10)
    points = index([*runs, run(back, 3.3, 5)], today)
    by_day = {p["day"]: p for p in points}
    assert not status.index_ended(points, today)
    assert not [d for d in by_day if last + timedelta(days=91) < d < back]
    before, kept, resumed = by_day[last], by_day[last + timedelta(days=91)], by_day[back]
    assert kept["speed"] < resumed["speed"] < 3.3
    assert resumed["sd"] > before["sd"]
    assert by_day[back + timedelta(days=7)]["speed"] == resumed["speed"]


def test_a_run_far_off_the_estimate_moves_it_no_further_than_the_bound():
    measures = [*[(d, 3.0, 15) for d in range(10)], (10, 6.0, 1)]
    states = hrspeed.easy_speed_filter(measures)
    (x, p), (moved, _) = states[-2], states[-1]
    p += hrspeed.Q**2
    s = p + hrspeed.S0**2 + hrspeed.S1**2
    assert moved - x == pytest.approx(p / s * hrspeed.CLAMP * math.sqrt(s))
    assert moved - x < 0.1

    runs = [*slope_runs(), *daily(FIRST_SLOPE, 10, n=15), run(FIRST_SLOPE + timedelta(days=10), 6.0)]
    served = index(runs, FIRST_SLOPE + timedelta(days=10))[-1]
    assert served["speed"] == pytest.approx(moved)


def test_one_measured_day_is_enough_for_a_point():
    day = FIRST_SLOPE + timedelta(days=3)
    points = index([*slope_runs(), run(day, 3.2)], day + timedelta(days=2))
    assert [p["day"] for p in points] == [day, day + timedelta(days=2)]
    assert [p["runs"] for p in points] == [1, 1]
    assert points[0]["speed"] == pytest.approx(3.2)


def test_a_day_weighs_with_its_blocks_up_to_fifteen():
    def moved(n: int) -> float:
        return hrspeed.easy_speed_filter([(0, 3.0, 15), (1, 3.3, n)])[-1][0] - 3.0

    assert moved(1) < moved(15)
    assert moved(15) == moved(30)

    day = FIRST_SLOPE + timedelta(days=10)
    history = [*slope_runs(), *daily(FIRST_SLOPE, 10, n=15)]
    one, fifteen = (index([*history, run(day, 3.3, n)], day)[-1]["speed"] for n in (1, 15))
    assert 3.0 < one < fifteen


def test_a_history_cut_on_a_day_serves_the_same_points_up_to_that_day():
    second_slope = slope_runs(BASE + timedelta(days=120), slope=0.2)
    pending = slope_runs(extra=[[30.0, 3.4, bpm(0.59), None]])
    measured = [
        activity(
            FIRST_SLOPE + timedelta(days=d),
            next(_ids),
            blocks=[[30.0, (3.0, 3.2)[d % 2], bpm(0.59), None]] * 2 + [[45.0, 3.4, bpm(0.63), None]] * 2,
        )
        for d in range(0, 170, 3)
    ]
    last = measured[-1].day
    back = [run(last + timedelta(days=110), 3.4, 3), run(last + timedelta(days=113), 3.3, 3)]
    history = [*pending, *second_slope, *measured, *back]
    # The resting heart rate moves: a run must be read with the anchors of its own day.
    nights = [
        status.HealthDay(day=BASE + timedelta(days=d), resting_hr=50.0 if d < 170 else 56.0) for d in range(-30, 400)
    ]
    end = last + timedelta(days=120)
    full = {p["day"]: p for p in index(history, end, nights)}

    def cut(day: date) -> list[dict]:
        return index([a for a in history if a.day <= day], day, [h for h in nights if h.day <= day])

    assert cut(BASE + timedelta(days=24)) == []
    for day in (
        FIRST_SLOPE + timedelta(days=35),
        BASE + timedelta(days=160),
        BASE + timedelta(days=174),
        last + timedelta(days=50),
        last + timedelta(days=95),
        end,
    ):
        points = cut(day)
        assert points
        shared = [p for p in points if p["day"] in full]
        assert [p["day"] for p in shared] == [d for d in full if d <= day]
        assert {p["day"] for p in points} - set(full) <= {day}
        assert shared == [full[p["day"]] for p in shared]
        if day == last + timedelta(days=95):
            assert status.index_ended(points, day)
        else:
            assert points[-1]["day"] == day


def test_the_slope_of_a_run_is_never_one_found_later():
    # Runs from before the first slope count once it exists; nothing is served before that run's day.
    pending = slope_runs(extra=[[30.0, 3.4, bpm(0.59), None]])
    first = FIRST_SLOPE + timedelta(days=2)
    points = index([*pending, run(first, 3.0)], first)
    assert [p["day"] for p in points] == [first]
    assert points[0]["speed"] > 3.0
    assert points[0]["runs"] == 26

    # A slice without a slope takes the last one before it: 0.03 of reserve above the target is 0.3 m/s.
    alone = FIRST_SLOPE + timedelta(days=420)
    too_fast = run(FIRST_SLOPE + timedelta(days=1), 4.0, fraction=0.69)
    history = [*slope_runs(), too_fast, run(alone, 3.6, fraction=0.62)]
    points = index(history, alone)
    assert [p["day"] for p in points] == [alone]
    assert points[0]["speed"] == pytest.approx(3.3, abs=1e-6)


def test_runs_counts_the_days_measured_in_the_last_six_weeks():
    day = FIRST_SLOPE + timedelta(days=50)
    earlier = [run(day - timedelta(days=d), 3.0, 2) for d in (42, 41, 10)]
    two = [*slope_runs(), *earlier, run(day, 3.0), run(day, 3.4)]
    both = [[30.0, 3.0, bpm(0.59), None], [30.0, 3.4, bpm(0.59), None]]
    one = [*slope_runs(), *earlier, activity(day, next(_ids), blocks=both)]
    points = index(two, day)
    assert points[-1]["day"] == day
    assert points[-1]["runs"] == 3
    assert points == index(one, day)

    later = index(two, day + timedelta(days=50))
    assert later[-1]["day"] == day + timedelta(days=50)
    assert later[-1]["runs"] == 0


@pytest.mark.parametrize("days_after", [0, 1, 5, 30, 91])
def test_the_last_point_is_today_while_a_run_is_at_most_91_days_old(days_after):
    last = FIRST_SLOPE + timedelta(days=9)
    today = last + timedelta(days=days_after)
    points = index([*slope_runs(), *daily(FIRST_SLOPE, 10)], today)
    days = [p["day"] for p in points]
    assert days[-1] == today
    assert all(a < b for a, b in itertools.pairwise(days))


def test_a_run_dated_after_today_changes_nothing():
    # The run after today falls in the first slice with a slope: read, it would start the series after today.
    pending = slope_runs(extra=[[30.0, 3.4, bpm(0.59), None]])
    today = FIRST_SLOPE - timedelta(days=1)
    assert index([*pending, run(FIRST_SLOPE, 3.0)], today) == index(pending, today) == []

    history = [*slope_runs(), *daily(FIRST_SLOPE, 10)]
    today = FIRST_SLOPE + timedelta(days=9)
    assert index([*history, run(today + timedelta(days=1), 3.6, 5)], today) == index(history, today)
