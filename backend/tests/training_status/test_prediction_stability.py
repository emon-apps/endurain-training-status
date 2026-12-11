"""
What the predictions show from one day to the next: nothing may move much on a day without a run, and what is
shown has to hold together. Checked on synthetic athletes and, when the frozen inputs are there, on a real history.
"""

from datetime import date, timedelta
from itertools import pairwise

import pytest

from modules.training_status import predict, service

from . import frozen, histories
from .helpers import activity
from .histories import END, GAMMA, LEVEL

RACES = ("5k", "10k", "half", "marathon")
# Largest move of an estimate and of an end of the range on a day without a run. A stop takes up to 0.31 % a
# day off the level and a return gives back up to `predict.REGAIN_CAP`, so the estimate cannot be held tighter.
REST_ESTIMATE = 0.005
REST_BOUND = 0.01


def daily(activities, today: date = END, health=None, **inputs) -> dict:
    """The status of a day with one point a day in its histories."""
    body, _, _ = service.compute_status(
        [a for a in activities if a.day <= today],
        histories.health(today) if health is None else [h for h in health if h.day <= today],
        inputs.get("hr_max", 190.0),
        "profile",
        inputs.get("sex", "male"),
        today,
        inputs.get("easy_hr"),
        history_step=1,
    )
    return body


def rest_day_moves(body: dict, activities, since: date | None = None) -> list[str]:
    """Every move above the limits on a day without a run, largest first."""
    run_days = {a.day.isoformat() for a in activities if a.sport == "running"}
    found = []
    for before, after in pairwise(body["predictions"]["history"]):
        day = date.fromisoformat(after["day"])
        if after["day"] in run_days or (since and day < since) or (day - date.fromisoformat(before["day"])).days != 1:
            continue
        for name in RACES:
            for label, limit, old, new in (
                ("estimate", REST_ESTIMATE, before[name], after[name]),
                ("fast end", REST_BOUND, before["low"][name], after["low"][name]),
                ("slow end", REST_BOUND, before["high"][name], after["high"][name]),
            ):
                move = new / old - 1
                if abs(move) > limit:
                    found.append(
                        (abs(move), f"{after['day']} {name} {label}: {old:.0f} s to {new:.0f} s ({move:+.1%})")
                    )
    for before, after in pairwise(body["fitness"]["threshold_history"]):
        if after["day"] in run_days or (since and date.fromisoformat(after["day"]) < since):
            continue
        for key, limit in (("60", REST_ESTIMATE), ("60_low", REST_BOUND), ("60_high", REST_BOUND)):
            move = after[key] / before[key] - 1
            if abs(move) > limit:
                found.append((abs(move), f"{after['day']} one-hour pace {key}: {move:+.1%}"))
    return [text for _, text in sorted(found, reverse=True)]


def incoherences(body: dict) -> list[str]:
    """Days on which the four predictions do not hold together."""
    found = []
    for point in body["predictions"]["history"]:
        for name in RACES:
            if not point["low"][name] <= point[name] <= point["high"][name]:
                found.append(f"{point['day']} {name}: estimate outside its range")
        for key in (None, "low", "high"):
            values = point if key is None else point[key]
            paces = [values[name] / predict.RACE_DISTANCES[name] for name in RACES]
            if any(longer < shorter * (1 - 1e-9) for shorter, longer in pairwise(paces)):
                found.append(f"{point['day']} {key or 'estimate'}: a longer race at a faster pace")
    last = body["predictions"]["history"][-1]
    for name, card in body["predictions"]["races"].items():
        if (card["seconds"], card["low"], card["high"]) != (last[name], last["low"][name], last["high"][name]):
            found.append(f"{name}: the card is not the last point of the history")
    return found


def long_run(day: date, activity_id: int, km: float = 30.0):
    return activity(day, activity_id, minutes=km * 1000 / 3.2 / 60, bpm=140, distance=km * 1000)


def marathon_race(day: date, activity_id: int, slower: float = 0.0, seconds: float | None = None):
    seconds = predict.race_time(LEVEL, 42195.0, GAMMA) * (1 + slower) if seconds is None else seconds
    return activity(
        day,
        activity_id,
        minutes=seconds / 60,
        moving_seconds=int(seconds),
        distance=42195.0,
        hr_seconds={165: int(seconds)},
        is_race=True,
    )


def marathon_build(race_day: date, slower: float = 0.0, seconds: float | None = None, seasoned: bool = False):
    """Steady training with a 10 km race, a long run every week for ten weeks, a taper, then a marathon.

    seasoned: two marathons run at the level the year before, so that the race is no first nor second one.
    """
    runs = histories.constant(days=400, race_days_ago=(END - race_day).days + 120)
    taper = race_day - timedelta(days=12)
    runs = [a for a in runs if not taper < a.day <= race_day or (race_day - a.day).days % 4 == 0]
    for week in range(2, 12):
        day = race_day - timedelta(days=7 * week)
        runs = [a for a in runs if a.day != day] + [long_run(day, 7000 + week)]
    earlier = [race_day - timedelta(days=d) for d in (150, 250)] if seasoned else []
    runs = [a for a in runs if a.day not in earlier] + [marathon_race(d, 9400 + n) for n, d in enumerate(earlier)]
    return [a for a in runs if a.day != race_day] + [marathon_race(race_day, 9500, slower, seconds)]


def half_build():
    """Steady training with a half run on the curve instead of the 10 km: short of the long runs for it."""
    seconds = predict.race_time(LEVEL, 21097.5, GAMMA)
    half = activity(
        END - timedelta(days=30),
        9000,
        minutes=seconds / 60,
        moving_seconds=int(seconds),
        distance=21097.5,
        hr_seconds={170: int(seconds)},
        is_race=True,
    )
    return [a for a in histories.constant(race_days_ago=30) if a.activity_id != 9000] + [half]


SCENARIOS = {
    "half": half_build,
    "steady": lambda: histories.constant(race_days_ago=30),
    "break": lambda: histories.with_break()[0],
    "newcomer": lambda: histories.newcomer(),
    "easy runs": lambda: histories.jogs_read(),
    "easy runs then a stop": lambda: [a for a in histories.jogs_read(days=160) if a.day <= END - timedelta(days=42)],
    "marathon": lambda: marathon_build(END - timedelta(days=100)),
    "marathon missed": lambda: marathon_build(END - timedelta(days=100), slower=0.05),
    "marathon yesterday": lambda: marathon_build(END - timedelta(days=1)),
}


@pytest.fixture(scope="module", params=list(SCENARIOS))
def scenario(request):
    activities = SCENARIOS[request.param]()
    return activities, daily(activities)


def test_nothing_moves_much_on_a_day_without_a_run(scenario):
    activities, body = scenario
    found = rest_day_moves(body, activities)
    assert not found, f"{len(found)} moves:\n" + "\n".join(found[:30])


def test_the_predictions_hold_together_every_day(scenario):
    _, body = scenario
    found = incoherences(body)
    assert not found, f"{len(found)} incoherences:\n" + "\n".join(found[:30])


@pytest.mark.parametrize("seasoned", [True, False], ids=["seasoned", "first marathon"])
def test_a_race_run_at_the_level_stays_the_estimate_the_next_days(seasoned):
    """Run in the time its eve served. A first marathon counts from its own day: the days after hold the time served
    that day, which no longer carries a first marathon."""
    race_day = END - timedelta(days=100)
    eve = daily(marathon_build(race_day, seasoned=seasoned), race_day - timedelta(days=1))
    ran = eve["predictions"]["races"]["marathon"]["seconds"]
    activities = marathon_build(race_day, seconds=ran, seasoned=seasoned)
    ran = next(a for a in activities if a.activity_id == 9500).minutes * 60
    points = {point["day"]: point for point in daily(activities)["predictions"]["history"]}
    on_the_day = points[race_day.isoformat()]
    if seasoned:
        assert on_the_day["marathon"] == pytest.approx(ran, rel=0.005)
    held = ran if seasoned else on_the_day["marathon"]
    # A first marathon run slower than the curve raises the endurance coefficient that very day, which can put the
    # estimate a little above the time run: the slow end then stops on the estimate, never under it.
    assert on_the_day["high"]["marathon"] == pytest.approx(max(ran, on_the_day["marathon"]), rel=1e-6)
    for days in (1, 2, 7):
        later = points[(race_day + timedelta(days=days)).isoformat()]
        assert later["marathon"] == pytest.approx(held, rel=0.01)
        assert later["high"]["marathon"] >= ran


def test_a_taper_does_not_close_the_fast_side():
    race_day = END - timedelta(days=1)
    points = daily(marathon_build(race_day), race_day - timedelta(days=1))["predictions"]["history"]
    before, eve = points[-14], points[-1]
    for name in RACES:
        assert eve["low"][name] == pytest.approx(before["low"][name], rel=0.01)
        assert eve["low"][name] < eve[name] * 0.97


def test_a_past_day_is_shown_as_it_stood_then():
    """A later race teaches the endurance profile, which must not redraw what was shown before it."""
    race_day = END - timedelta(days=100)
    activities = marathon_build(race_day, slower=0.05)
    points = {point["day"]: point for point in daily(activities)["predictions"]["history"]}
    for day in (race_day - timedelta(days=40), race_day - timedelta(days=1), race_day + timedelta(days=20)):
        card = daily(activities, day)["predictions"]["races"]
        for name in RACES:
            shown = points[day.isoformat()]
            assert (shown[name], shown["low"][name], shown["high"][name]) == pytest.approx(
                (card[name]["seconds"], card[name]["low"], card[name]["high"]), rel=1e-9
            )
    assert points[race_day.isoformat()]["ran"].keys() == {"marathon"}


@frozen.needs_fixtures
def test_nothing_moves_much_on_a_rest_day_of_the_real_history():
    inputs = frozen.load_status_inputs()
    body = daily(
        inputs["activities"],
        inputs["today"],
        inputs["health"],
        hr_max=inputs["hr_max"],
        sex=inputs["sex"],
        easy_hr=inputs["easy_hr"],
    )
    found = rest_day_moves(body, inputs["activities"], since=inputs["today"] - timedelta(days=3 * 365))
    assert not found, f"{len(found)} moves:\n" + "\n".join(found[:40])
    found = incoherences(body)
    assert not found, f"{len(found)} incoherences:\n" + "\n".join(found[:40])
