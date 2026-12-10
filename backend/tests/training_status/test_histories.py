"""Whole histories with a known level: steady training, a complete stop, a new user."""

import json
from datetime import date, timedelta

import pytest

from modules.training_status import service, status

from . import histories
from .histories import END, HOUR_SPEED, RACE_SECONDS
from .test_robustness import all_finite

CALM = ("maintaining", "building", "easing", "recovery", "returning", "productive")


def shown(activities, day: date = END) -> dict:
    body, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), 190.0, "profile", "male", day
    )
    assert all_finite(body)
    json.dumps(body, allow_nan=False)
    return body


def hour_pace(body: dict) -> float:
    return body["fitness"]["thresholds"]["60"]["pace"]


@pytest.fixture(scope="module")
def steady():
    return shown(histories.constant(race_days_ago=100))


def test_steady_training_is_read_as_steady(steady):
    label = steady["status"]
    assert label["code"] == "maintaining" and label["reasons"] == ["load_stable"]
    assert label["tone"] == "ok" and not label["caution"]
    assert abs(label["long_change"]) < 0.03
    assert steady["load"]["week"] == pytest.approx(steady["load"]["previous_mean"], rel=0.2)


def test_steady_training_keeps_its_status_day_after_day():
    activities = histories.constant(race_days_ago=100)
    codes = {shown(activities, END - timedelta(days=k))["status"]["code"] for k in range(0, 24, 3)}
    assert codes == {"maintaining"}


def test_level_of_steady_training_is_the_one_the_race_showed(steady):
    assert hour_pace(steady) == pytest.approx(1000 / HOUR_SPEED, rel=0.005)
    ten = steady["predictions"]["races"]["10k"]
    assert ten["seconds"] == pytest.approx(RACE_SECONDS, rel=0.005)
    assert ten["low"] < RACE_SECONDS < ten["high"]
    assert steady["predictions"]["accuracy"]["races"] == 1


def test_predictions_are_ordered_and_inside_their_range(steady):
    races = steady["predictions"]["races"]
    order = ["5k", "10k", "half", "marathon"]
    for name in order:
        assert races[name]["low"] <= races[name]["seconds"] <= races[name]["high"]
    seconds = [races[name]["seconds"] for name in order]
    paces = [races[name]["pace"] for name in order]
    assert seconds == sorted(seconds) and paces == sorted(paces)
    # the reference is a 10 km: the range widens with the distance from it
    widths = [races[name]["high"] / races[name]["low"] for name in order]
    assert widths[1] < widths[2] < widths[3] and widths[0] > widths[1]
    low, high = steady["fitness"]["thresholds"]["60"]["pace_low"], steady["fitness"]["thresholds"]["60"]["pace_high"]
    assert low <= hour_pace(steady) <= high
    assert steady["fitness"]["thresholds"]["30"]["pace"] < hour_pace(steady)


def test_tempo_under_the_level_does_not_lower_it():
    with_tempos = shown(histories.constant(race_days_ago=100))
    assert hour_pace(with_tempos) <= 1000 / HOUR_SPEED * 1.005


@pytest.fixture(scope="module")
def stopped():
    activities, stop, back = histories.with_break()
    return activities, stop, back


def test_a_stop_reads_as_rest_then_as_a_loss_of_form(stopped):
    activities, stop, _ = stopped
    assert shown(activities, stop + timedelta(days=10))["status"]["code"] == "recovery"
    late = shown(activities, stop + timedelta(days=18))["status"]
    assert late["code"] == "detraining" and late["tone"] == "watch"


def test_the_level_holds_ten_days_then_falls(stopped):
    activities, stop, _ = stopped
    before = hour_pace(shown(activities, stop))
    assert hour_pace(shown(activities, stop + timedelta(days=9))) == before
    after = hour_pace(shown(activities, stop + timedelta(days=21)))
    assert before * 1.02 < after < before * 1.035


def test_the_range_widens_on_the_slow_side_during_a_stop(stopped):
    activities, stop, _ = stopped
    before = shown(activities, stop)["predictions"]["races"]["10k"]
    after = shown(activities, stop + timedelta(days=21))["predictions"]["races"]["10k"]
    assert after["high"] / after["seconds"] > before["high"] / before["seconds"]
    assert RACE_SECONDS < after["seconds"] < after["high"]


def test_the_level_comes_back_once_training_resumes_and_no_further(stopped):
    activities, stop, back = stopped
    before = hour_pace(shown(activities, stop))
    paces = [hour_pace(shown(activities, back + timedelta(days=days))) for days in (0, 14, 30)]
    assert paces == sorted(paces, reverse=True)
    assert paces[0] > before * 1.02
    assert hour_pace(shown(activities, END)) == pytest.approx(before, rel=0.001)
    assert min([*paces, hour_pace(shown(activities, END))]) >= before * (1 - 1e-9)


def test_coming_back_raises_no_alert(stopped):
    activities, _, back = stopped
    # the first days still show the loss of form, a new status having to last before it is shown
    for days in (6, 10, 20, 40):
        label = shown(activities, back + timedelta(days=days))["status"]
        assert label["code"] in CALM and label["tone"] == "ok", (days, label["code"])


def test_coming_back_is_called_a_return(stopped):
    activities, _, back = stopped
    for days in (6, 10, 16, 24):
        assert shown(activities, back + timedelta(days=days))["status"]["code"] == "returning", days


def test_coming_back_is_never_called_a_falling_load(stopped):
    activities, _, back = stopped
    codes = {shown(activities, back + timedelta(days=days))["status"]["code"] for days in range(40)}
    assert "easing" not in codes and "recovery" not in codes


def test_one_run_after_a_break_is_not_a_return(stopped):
    activities, stop, back = stopped
    alone = [a for a in activities if a.day <= stop or a.day == back]
    for days in (3, 6):
        assert shown(alone, back + timedelta(days=days))["status"]["code"] != "returning", days


def test_return_after_a_break_longer_than_the_comparison_weeks():
    activities, _, back = histories.with_break(break_days=45, back_days=40)
    # too few recent runs to say anything during the first days
    assert shown(activities, back + timedelta(days=8))["status"]["code"] == "insufficient_data"
    for days in (14, 24):
        assert shown(activities, back + timedelta(days=days))["status"]["code"] == "returning", days


def test_coming_back_ends_as_a_return_or_a_build(stopped):
    activities, _, back = stopped
    assert shown(activities, back + timedelta(days=24))["status"]["code"] == "returning"
    assert shown(activities, END)["status"]["code"] in ("building", "maintaining")


def test_a_new_user_gets_no_status_for_six_weeks():
    activities = histories.newcomer(60)
    first = activities[0].day
    for days in (0, 10, 41):
        body = shown(activities, first + timedelta(days=days))
        assert body["status"]["code"] == "insufficient_data"
        assert body["status"]["confidence"] == "low"
    assert (
        shown(activities, first + timedelta(days=status.MIN_HISTORY_DAYS + 1))["status"]["code"] != "insufficient_data"
    )


def test_a_new_user_gets_a_wide_but_right_prediction():
    body = shown(histories.newcomer(60))
    ten = body["predictions"]["races"]["10k"]
    assert ten["low"] < RACE_SECONDS < ten["high"]
    assert abs(ten["seconds"] / RACE_SECONDS - 1) < 0.04, "tempos near an all-out pulse project the level"
    assert body["fitness"]["verdict"]["code"] == "uncertain"


def test_a_new_user_gets_no_alert():
    activities = histories.newcomer(90)
    first = activities[0].day
    for days in (43, 50, 60, 89):
        label = shown(activities, first + timedelta(days=days))["status"]
        assert label["code"] in CALM and not label["caution"]


def test_steady_training_of_a_new_user_is_not_called_a_rise():
    activities = histories.newcomer(90)
    for days in (46, 59, 75, 89):
        label = shown(activities, activities[0].day + timedelta(days=days))["status"]
        assert label["code"] == "maintaining", days
        assert abs(label["long_change"]) < 0.03


def test_load_curves_of_a_new_user_do_not_start_from_zero():
    activities = histories.newcomer(60)
    days = shown(activities)["load"]["days"]
    mean = sum(d["load"] for d in days) / len(days)
    for d in days[14:]:
        assert d["long"] == pytest.approx(mean, rel=0.25)
    assert days[0]["long"] == pytest.approx(days[0]["load"], abs=0.1)


def test_week_load_of_a_new_user_is_compared_with_real_weeks():
    activities = histories.newcomer(90)
    label = shown(activities, activities[0].day + timedelta(days=43))["status"]
    assert status.LOAD_LOW < label["short_ratio"] < status.LOAD_HIGH


def test_the_range_stops_at_the_time_run_on_race_day():
    """A time that was run cannot be out of reach that day; a later race has its own good or bad day again."""
    activities = histories.constant(race_days_ago=30)
    race_day = END - timedelta(days=30)
    points = {point["day"]: point for point in shown(activities)["predictions"]["history"]}
    on_the_day = points[race_day.isoformat()]
    assert on_the_day["low"]["10k"] < on_the_day["10k"] <= on_the_day["high"]["10k"] == RACE_SECONDS
    later = next(point for day, point in sorted(points.items()) if day > race_day.isoformat())
    assert later["high"]["10k"] > RACE_SECONDS
    assert shown(activities, race_day)["predictions"]["races"]["10k"]["high"] == RACE_SECONDS
    # the pace of the 10 km was held for twice as long as a 5 km takes
    assert on_the_day["low"]["5k"] < on_the_day["5k"] <= on_the_day["high"]["5k"] <= RACE_SECONDS / 2
