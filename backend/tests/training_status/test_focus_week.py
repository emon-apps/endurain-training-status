"""The week of a chosen quality: its sessions follow the choice, its rhythm stays on the calendar."""

from datetime import date, timedelta
from typing import Any

import pytest

from modules.training_status import service, suggest
from modules.training_status.suggest import View

from . import histories
from .helpers import activity
from .test_ahead import projected
from .test_goal import RACE_WEEK, goal, morning
from .test_suggest import BAND, MONDAY, STRONG, codes, long_day, routine, sessions, view

# The calendar around MONDAY: hills on its four weeks, then threshold from MONDAY + 4 weeks.


def chose(v: View, quality: str, first_day: date, weeks: int) -> View:
    v.focus = suggest.Focus(quality, first_day, weeks)
    return v


def test_the_chosen_quality_is_the_main_session_and_the_other_one_the_upkeep():
    plan, week = suggest.plan(chose(view(MONDAY), "threshold", MONDAY, 4))

    assert sessions(plan) == {1: "vo2max", 4: "threshold"}
    assert {"code": "block_main", "block": "threshold"} in plan[MONDAY + timedelta(days=4)].reasons
    assert {"code": "block_upkeep", "block": "threshold"} in plan[MONDAY + timedelta(days=1)].reasons
    assert (week["block"], week["block_week"]) == ("threshold", 1)


@pytest.mark.parametrize(
    ("weeks", "quality", "form"),
    [pytest.param(0, "threshold", "steady", id="first-week"), pytest.param(2, "vo2max", "surges", id="third-week")],
)
def test_the_long_run_of_the_calendar_s_first_and_third_week_takes_the_form_of_the_chosen_quality(weeks, quality, form):
    monday_ = MONDAY + timedelta(weeks=weeks)
    sunday, _ = long_day(chose(view(monday_, long_marathon_band=BAND), quality, MONDAY, 4))

    assert codes(sunday)[-2:] == [f"long_{form}", "long_basis"]
    assert sunday.session is not None and sunday.session["type"] == form


def test_the_long_run_of_the_calendar_s_second_week_stays_easy_with_a_choice():
    monday_ = MONDAY + timedelta(weeks=1)
    sunday, _ = long_day(chose(view(monday_, long_marathon_band=BAND), "threshold", MONDAY, 4))

    assert sunday.session is None


@pytest.mark.parametrize("weeks", [0, 1, 2, 3])
def test_the_week_s_target_the_long_run_and_the_light_fourth_week_ignore_the_choice(weeks):
    monday_ = MONDAY + timedelta(weeks=weeks)
    chosen = chose(view(monday_), "threshold", MONDAY, 4)
    usual = view(monday_)

    assert suggest.week_target(chosen, monday_) == suggest.week_target(usual, monday_)
    assert suggest.long_run(chosen, monday_) == suggest.long_run(usual, monday_)
    _, chosen_week = suggest.plan(chosen)
    _, usual_week = suggest.plan(usual)
    assert (chosen_week["block_week"], chosen_week["mode"]) == (usual_week["block_week"], usual_week["mode"])


@pytest.mark.parametrize(
    ("first_day", "weeks", "block"),
    [
        pytest.param(MONDAY + timedelta(weeks=1), 2, "hills", id="before-the-choice"),
        pytest.param(MONDAY - timedelta(weeks=2), 2, "hills", id="the-monday-after-the-last-week"),
        pytest.param(MONDAY - timedelta(weeks=2), 3, "vo2max", id="the-last-week"),
    ],
)
def test_a_monday_outside_the_weeks_of_the_choice_follows_the_calendar(first_day, weeks, block):
    _, week = suggest.plan(chose(view(MONDAY), "vo2max", first_day, weeks))

    assert week["block"] == block


def test_the_weeks_ahead_return_to_the_calendar_once_the_choice_is_over():
    chosen = chose(view(MONDAY), "vo2max", MONDAY, 2)
    usual = view(MONDAY)

    ahead_chosen = [info for _, info in projected(chosen)]
    ahead_usual = [info for _, info in projected(usual)]

    assert suggest.plan(chosen)[1]["block"] == "vo2max"
    assert [w["block"] for w in ahead_chosen] == ["vo2max", "hills", "hills", "threshold"]
    assert [w["block_week"] for w in ahead_chosen] == [w["block_week"] for w in ahead_usual] == [2, 3, 4, 1]


def test_a_specific_week_keeps_the_race_s_sessions_whatever_was_chosen():
    race = goal("10k")
    today = RACE_WEEK - timedelta(weeks=5)
    preferred = {"hills": 0, "threshold": 2, "vo2max": 3}
    assert suggest.block(today)[0] != "hills"

    chosen, _ = suggest.plan(chose(morning(today, race, preferred=preferred), "hills", suggest.monday(today), 4))
    usual, _ = suggest.plan(morning(today, race, preferred=preferred))

    assert chosen == usual


def test_a_long_end_profile_turns_the_upkeep_of_chosen_hills_into_work_near_the_six_minute_speed():
    monday_ = MONDAY + timedelta(weeks=4)
    assert suggest.block(monday_)[0] == "threshold"

    plan, _ = suggest.plan(chose(view(monday_, **STRONG), "hills", monday_, 4))

    assert sessions(plan) == {1: "vo2max", 4: "hills"}
    assert {"code": "profile_upkeep", "block": "hills"} in plan[monday_ + timedelta(days=1)].reasons


def test_a_choice_made_after_the_main_session_was_run_leaves_one_session_due():
    tuesday, thursday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=3)
    days = routine(MONDAY + timedelta(days=7))

    plan, _ = suggest.plan(chose(view(thursday, days, recorded_roles={tuesday: "main"}), "threshold", MONDAY, 4))

    assert sessions(plan) == {4: "vo2max"}


def jumps(out: dict[str, Any]) -> list[list[str]]:
    return [
        [e["code"] for b in s["blocks"] if b["kind"] == "plyometric" for e in b["exercises"]]
        for s in out["strength"]["sessions"]
    ]


def test_the_status_hands_the_choice_to_the_week_and_its_strength_jumps():
    monday_ = histories.END
    assert suggest.block(monday_)[0] == "vo2max"
    lifts = [activity(monday_ - timedelta(days=1 + 4 * k), 900 + k, 40.0, sport="strength") for k in range(10)]
    runs = histories.until(histories.constant(race_days_ago=100), monday_) + lifts
    health = histories.health(monday_)

    def suggestion(**more: Any) -> dict[str, Any]:
        return service.compute_status(runs, health, 190.0, "profile", "male", monday_, **more)[0]["suggestion"]

    chosen = suggestion(focus=suggest.Focus("hills", monday_, 1))
    usual = suggestion()

    assert chosen["week"]["block"] == "hills"
    assert jumps(chosen) == [["jump_lunge", "lateral_leap_and_hop"]] * 2
    assert jumps(usual) == [["jump_squat", "jump_lunge"]] * 2
