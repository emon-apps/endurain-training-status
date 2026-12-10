"""What the training lacks for the half and the marathon, and what a race run with that lack says of the level."""

import json
import math
from datetime import date, timedelta

import numpy as np
import pytest

from modules.training_status import predict, schema, service, suggest

from . import histories
from .helpers import activity, computation
from .histories import END, GAMMA, LEVEL

TWO_LONG = [(3, 30.0), (10, 30.0)]


def long_runs(km: float) -> list[tuple[int, float]]:
    return [(3, km), (10, km)]


@pytest.mark.parametrize(
    ("weekly_km", "runs", "marathon", "half"),
    [
        (50.0, long_runs(19.0), 0.056, 0.0),
        (45.0, TWO_LONG, 0.020, 0.0),
        (80.0, long_runs(18.0), 0.040, 0.0),
        (35.0, long_runs(14.0), 0.068, 0.01167),
        (100.0, TWO_LONG, 0.0, 0.0),
    ],
)
def test_each_distance_costs_what_its_volume_and_long_runs_lack(weekly_km, runs, marathon, half):
    marathon_cost = predict.marathon_cost(weekly_km, predict.long_run_support(runs))
    half_cost, _ = predict.half_preparation(weekly_km, predict.long_run_support(runs, predict.HALF_LONG_KM))
    assert marathon_cost == pytest.approx(marathon, abs=1e-4)
    assert half_cost == pytest.approx(half, abs=1e-4)


def test_the_half_without_any_preparation_is_known_more_loosely():
    assert predict.half_preparation(0.0, 0.0) == pytest.approx((0.025, 0.015))
    assert predict.half_preparation(100.0, 1.0) == (0.0, 0.0)


def test_what_the_half_lacks_widens_its_range_by_its_share_of_the_spread():
    day_level = predict.DayLevel(0, LEVEL, 0.05, sd_slow=0.06)
    history = predict.LevelHistory(GAMMA, True, gamma_sd=0.0)
    cost, unsure = predict.half_preparation(30.0, 0.5)
    assert (cost, unsure) == pytest.approx((0.0125, 0.0075))
    seconds, low, high = predict.race_prediction(day_level, "half", history, cost, unsure)
    z, model = predict.BAND_Z, predict.MODEL_SD
    assert high / seconds == pytest.approx(math.exp(z * math.sqrt(0.06**2 + 0.0075**2 + model**2)))
    assert low / seconds == pytest.approx(math.exp(-z * math.sqrt(0.05**2 + 0.0075**2 + model**2)))


def estimate(weekly_km: float, long_run: float, marathons_run: int) -> predict.MarathonEstimate:
    # Wide enough that `RANGE_FLOOR` does not hide what the experience adds to the range.
    day_level = predict.DayLevel(0, LEVEL, 0.05, sd_slow=0.06)
    history = predict.LevelHistory(GAMMA, True, gamma_sd=0.01)
    return predict.marathon(day_level, history, weekly_km, long_run, marathons_run)


@pytest.mark.parametrize(("run", "experience"), [(0, 0.015), (1, 0.0075), (2, 0.0), (5, 0.0)])
def test_a_first_and_a_second_marathon_cost_their_share_of_the_time(run, experience):
    ready = estimate(100.0, 1.0, run)
    assert ready.cost == 0.0
    assert ready.experience == experience
    assert ready.seconds == pytest.approx(ready.parts["own"] * math.exp(experience))
    assert ready.parts["own"] == estimate(100.0, 1.0, 2).seconds


def test_experience_widens_the_range_as_the_preparation_does():
    first, seasoned = estimate(100.0, 1.0, 0), estimate(100.0, 1.0, 2)
    assert first.high / first.seconds > seasoned.high / seasoned.seconds
    assert first.seconds / first.low > seasoned.seconds / seasoned.low


def marathon_run(day: date, activity_id: int, **fields):
    seconds = predict.race_time(LEVEL, 42195.0, GAMMA)
    values = {
        "minutes": seconds / 60,
        "moving_seconds": int(seconds),
        "distance": 42195.0,
        "hr_seconds": {165: int(seconds)},
        "is_race": True,
    }
    return activity(day, activity_id, **{**values, **fields})


def test_the_marathons_run_count_from_their_own_day_never_on_their_eve():
    paris, older = END - timedelta(days=10), END - timedelta(days=300)
    runs = [
        marathon_run(older, 1),
        marathon_run(paris, 2),
        marathon_run(END - timedelta(days=50), 3, distance=50000.0),
        marathon_run(END - timedelta(days=40), 4, is_race=None),
        marathon_run(END - timedelta(days=30), 5, ignored=True),
    ]
    comp = computation(runs, today=END)
    assert comp.marathon_training(older - timedelta(days=1))[2] == 0
    assert comp.marathon_training(older)[2] == 1
    assert comp.marathon_training(paris - timedelta(days=1))[2] == 1
    assert comp.marathon_training(paris)[2] == 2
    assert comp.marathon_training(END)[2] == 2


def test_two_marathons_recorded_on_one_day_are_one_marathon():
    day = END - timedelta(days=10)
    comp = computation([marathon_run(day, 1), marathon_run(day, 2)], today=END)
    assert comp.marathon_training(END)[2] == 1


def test_the_half_reads_the_same_runs_with_its_own_long_runs():
    runs = [activity(END - timedelta(days=d), d, minutes=100, distance=15000.0) for d in (3, 10)]
    weekly_km, long_run, _, half_long = computation(runs, today=END).marathon_training(END)
    assert weekly_km == pytest.approx(30.0 / 8)
    assert long_run == 0.0
    assert half_long == pytest.approx(0.5)


def marathon_body(declared: list[predict.Declaration]) -> dict:
    runs = histories.constant(days=400, race_days_ago=200)
    race_day = END - timedelta(days=100)
    activities = [a for a in runs if a.day != race_day] + [marathon_run(race_day, 9500)]
    body, _, _ = service.compute_status(
        activities, histories.health(END), 190.0, "profile", "male", END, declared=declared
    )
    return json.loads(json.dumps(body, allow_nan=False))


def experience_of(body: dict) -> float:
    predictions = body["predictions"]
    served = predictions["races"]["marathon"]["seconds"]
    return math.log(served / predictions["marathon"]["parts"]["own"]) - predictions["marathon"]["cost"]


def declared_marathon(day: date) -> list[predict.Declaration]:
    empty = {"race_kind": None, "race_seconds": None, "race_day": None, "vma_kmh": None, "vma_day": None}
    stored = schema.DeclaredLevelRead(
        **{**empty, "race_kind": "marathon", "race_seconds": 10800, "race_day": day}, version=1
    )
    return service.declarations_of(stored)


def test_a_declared_marathon_counts_once_however_old_it_is():
    assert experience_of(marathon_body([])) == pytest.approx(0.0075, abs=1e-9)
    # Older than the level reads a declaration: it still says a marathon was run.
    assert experience_of(marathon_body(declared_marathon(END - timedelta(days=1000)))) == pytest.approx(0.0, abs=1e-9)
    # The day of a marathon of the history: the same race told twice.
    same_day = declared_marathon(END - timedelta(days=100))
    assert experience_of(marathon_body(same_day)) == pytest.approx(0.0075, abs=1e-9)


def efforts_of(activities) -> dict[int, predict.Effort]:
    return {e.activity_id: e for e in computation(activities, today=END).efforts()}


def test_a_long_race_carries_what_its_eve_lacked_for_it():
    first, second = END - timedelta(days=60), END - timedelta(days=5)
    half_seconds = predict.race_time(LEVEL, 21097.5, GAMMA)
    half = dict(minutes=half_seconds / 60, moving_seconds=int(half_seconds), distance=21097.5, is_race=True)
    ten = dict(minutes=40, moving_seconds=2400, distance=10000.0, is_race=True)
    found = efforts_of(
        [
            marathon_run(first, 1),
            activity(END - timedelta(days=30), 2, hr_seconds={170: int(half_seconds)}, **half),
            activity(END - timedelta(days=20), 3, hr_seconds={170: 2400}, **ten),
            marathon_run(second, 5),
            marathon_run(END - timedelta(days=2), 4, is_race=None),
        ]
    )
    # Nothing run before the first: all the preparation and a first marathon.
    assert found[1].handicap == pytest.approx(0.08 + 0.015)
    # Its eve: the marathon alone, 29 days old, some 5 km a week and half of the half's two long runs.
    assert found[2].handicap == pytest.approx(0.015 + 0.01 * (1 - (1 - 1 / 56) / 2))
    assert found[3].handicap == 0.0
    assert 4 not in found or found[4].handicap == 0.0
    # Its eve: some 7 km a week; the marathon 54 days old and the half carry part of two long runs; one marathon run.
    support = (30 / 56 + 0.10975) / 2
    lack = 0.04 + 0.04 * (1 - support)
    assert found[5].handicap == pytest.approx(lack + 0.0075, abs=1e-6)


DAYS = 200
RACE_DAY = 150


def filtered(below: float, handicap: float) -> list[predict.DayLevel]:
    """The level around a long race run `below` the level, with a lack of `handicap` on its eve."""
    level = float(np.log(4.0))
    seconds = 10800.0
    placing = predict.Effort(1, [(3600.0, 4.0)], race=True, confirmed=True)
    speed = float(np.exp(level - below)) * predict.endurance_ratio(seconds, GAMMA)
    race = predict.Effort(RACE_DAY, [(seconds, speed)], race=True, confirmed=True, handicap=handicap)
    return predict.run_filter([placing, race], GAMMA, 0, DAYS)


def levels_of(days: list[predict.DayLevel]) -> list[float]:
    return [d.level for d in days]


def test_a_marathon_run_as_its_preparation_allowed_leaves_the_level_where_it_was():
    before = filtered(0.015, 0.015)
    assert before[RACE_DAY].level == pytest.approx(before[RACE_DAY - 1].level, abs=1e-12)
    assert before[-1].level == pytest.approx(before[RACE_DAY - 1].level, abs=1e-12)


def test_what_the_preparation_explains_is_taken_off_a_race_below_the_level():
    assert levels_of(filtered(0.04, 0.015)) == pytest.approx(levels_of(filtered(0.025, 0.0)), abs=1e-12)
    assert filtered(0.04, 0.015)[-1].level < filtered(0.015, 0.015)[-1].level


def test_a_lack_of_preparation_never_lifts_the_level():
    assert levels_of(filtered(-0.01, 0.015)) == pytest.approx(levels_of(filtered(-0.01, 0.0)), abs=1e-12)
    under = filtered(0.01, 0.015)
    assert under[-1].level == pytest.approx(under[RACE_DAY - 1].level, abs=1e-12)


def with_extra(km: float) -> list:
    """Constant training with two more runs of `km` a week for the last ten weeks."""
    runs = histories.constant(race_days_ago=60)
    extra = [
        activity(END - timedelta(days=7 * w + k), 8000 + 10 * w + k, minutes=km * 1000 / 3.2 / 60, distance=km * 1000)
        for w in range(10)
        for k in (1, 4)
    ]
    return runs + extra


def day_body(activities, day: date) -> dict:
    body, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), 190.0, "profile", "male", day, history_step=1
    )
    return json.loads(json.dumps(body, allow_nan=False))


def test_the_half_served_carries_what_its_long_runs_lack_everywhere_it_is_shown():
    lacking, ready = day_body(with_extra(10.0), END), day_body(with_extra(20.0), END)
    races_lacking, races_ready = lacking["predictions"]["races"], ready["predictions"]["races"]
    assert races_lacking["10k"]["seconds"] == pytest.approx(races_ready["10k"]["seconds"], rel=1e-9)
    assert races_lacking["half"]["seconds"] / races_ready["half"]["seconds"] == pytest.approx(math.exp(0.01))
    for body in (lacking, ready):
        last = body["predictions"]["history"][-1]
        assert last["half"] == body["predictions"]["races"]["half"]["seconds"]


@pytest.mark.parametrize("name", ["half", "marathon"])
def test_the_eve_of_a_long_race_is_judged_on_the_time_served_that_eve(name):
    activities = with_extra(10.0)
    eve = day_body(activities, END - timedelta(days=1))
    served = eve["predictions"]["races"][name]["seconds"]
    race = activity(
        END,
        9900,
        minutes=served / 60,
        moving_seconds=int(served),
        distance=predict.RACE_DISTANCES[name],
        hr_seconds={170: int(served)},
        is_race=True,
    )
    without, with_race = day_body(activities, END), day_body([*activities, race], END)
    before, after = without["predictions"]["accuracy"], with_race["predictions"]["accuracy"]
    assert after["races"] == before["races"] + 1
    # The race was run in the time served on its eve: it adds no error.
    assert after["mean_error"] * after["races"] == pytest.approx(before["mean_error"] * before["races"], abs=1e-4)


TRAIL = suggest.Goal(END + timedelta(days=60), 30000.0, "trail", 1500.0)


def test_a_trail_reads_the_level_and_not_the_half_served():
    level = float(np.log(4.0))
    races = {
        name: {"seconds": predict.race_time(level, metres, GAMMA), "low": 0.0, "high": 0.0}
        for name, metres in predict.RACE_DISTANCES.items()
    }
    lacking = {**races, "half": {**races["half"], "seconds": races["half"]["seconds"] * math.exp(0.02)}}
    assert suggest.road_of(TRAIL, lacking, GAMMA, level) == suggest.road_of(TRAIL, races, GAMMA, level)
    effort = 30000.0 + 1500.0 / suggest.TRAIL_CLIMB_M_PER_KM * 1000.0
    assert suggest.road_of(TRAIL, races, GAMMA, level)[1] == pytest.approx(predict.race_time(level, effort, GAMMA))


def trail_at(level: float, seconds: float) -> suggest.Goal:
    """A flat trail the curve at `level` runs in `seconds`."""
    short, long = 21097.5, 42195.0
    for _ in range(60):
        middle = (short + long) / 2
        short, long = (middle, long) if predict.race_time(level, middle, GAMMA) < seconds else (short, middle)
    return suggest.Goal(END + timedelta(days=60), short, "trail", 0.0)


def test_a_trail_follows_the_road_distance_its_time_is_closest_to_on_the_curve():
    level = float(np.log(4.0))
    curve = {name: predict.race_time(level, metres, GAMMA) for name, metres in predict.RACE_DISTANCES.items()}
    races = {name: {"seconds": seconds, "low": 0.0, "high": 0.0} for name, seconds in curve.items()}
    races["half"]["seconds"] *= math.exp(0.02)
    middle = math.sqrt(curve["half"] * curve["marathon"])
    assert suggest.road_of(trail_at(level, middle * math.exp(0.005)), races, GAMMA, level)[0] == "marathon"
    assert suggest.road_of(trail_at(level, middle * math.exp(-0.005)), races, GAMMA, level)[0] == "half"
