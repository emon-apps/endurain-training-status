"""The plan as a whole beside the suggestion: each week from the block before this one to the race or two blocks on."""

from datetime import date, timedelta
from itertools import pairwise
from types import SimpleNamespace
from typing import Any

import pytest

import modules.training_status.schema as ts_schema
from modules.training_status import past_week, service, suggest

from . import histories
from .test_contract import HEAD, sent
from .test_goal import LEVEL, RACES, goal
from .test_suggest import MONDAY, QUIET, outings

LAST_WEEK = MONDAY - timedelta(weeks=1)


def built(
    ran_minutes: float | None = None,
    paused: frozenset[date] = frozenset(),
    first_run: int = 119,
    **more: Any,
) -> tuple[dict, dict]:
    """The suggestion and the planning `build` gives on MONDAY after a run every other day since `first_run` days."""
    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, first_run + 1, 2)]
    if ran_minutes is not None:
        runs.append((0, MONDAY, "running", ran_minutes))
    activities, parts = outings(*runs)
    comp = SimpleNamespace(markers=lambda d: QUIET, resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY, paused, **more)


def starts(planning: dict) -> list[date]:
    return [date.fromisoformat(w["start_date"]) for w in planning["weeks"]]


def week_of(planning: dict, start: date) -> dict:
    return next(w for w in planning["weeks"] if w["start_date"] == start.isoformat())


def kept(
    kind: str = "easy",
    block: str | None = "threshold",
    block_week: int | None = 4,
    projected: float | None = 400.0,
    projected_km: float | None = 60.0,
    phase: str | None = None,
    race_day: date | None = None,
) -> dict[str, Any]:
    """A suggestion kept for a day, as the status reads it back: its first day's kind, its week, its race."""
    return {
        "kind": kind,
        "block": block,
        "block_week": block_week,
        "projected": projected,
        "projected_km": projected_km,
        "phase": phase,
        "race_day": race_day,
    }


PAUSE = kept(kind="pause", block=None, block_week=None, projected=None, projected_km=None)


def test_the_planning_sits_beside_the_suggestion_and_never_inside_it():
    day = histories.END
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day)
    assert "planning" not in body["suggestion"]
    assert "planning" not in ts_schema.Suggestion.model_fields
    out = sent(ts_schema.TrainingStatus, {**HEAD, **body})
    weeks = starts(out["planning"])
    assert suggest.monday(day) in weeks
    assert all(b - a == timedelta(weeks=1) for a, b in pairwise(weeks)), weeks


def test_without_a_race_the_weeks_run_from_the_block_before_this_one_to_the_end_of_the_second_after_it():
    _, planning = built()
    weeks = starts(planning)
    # 2026-11-30 opens a hills block: the vo2max one began on 2026-11-02, the next vo2max one ends with 2027-02-15.
    assert (weeks[0], weeks[-1]) == (date(2026, 11, 2), date(2027, 2, 15))
    assert all(b - a == timedelta(weeks=1) for a, b in pairwise(weeks))
    this = week_of(planning, MONDAY)
    assert (this["block"], this["block_week"], this["phase"], this["race"]) == ("hills", 1, None, None)


def test_the_weeks_never_start_before_the_week_of_the_first_activity():
    _, planning = built(first_run=20)
    assert starts(planning)[0] == suggest.monday(MONDAY - timedelta(days=19))


def test_a_week_ahead_carries_the_figures_the_projection_gives_it_and_the_outline_keeps_three_weeks():
    out, planning = built()
    following = out["ahead"]["next"]["week"]
    nxt = week_of(planning, MONDAY + timedelta(weeks=1))
    assert nxt["planned_km"] == following["projected_km"]
    assert nxt["planned_load"] == following["projected"]
    assert nxt["long_km"] == following["long_km"]
    assert (nxt["done_km"], nxt["done_load"]) == (None, None)
    ahead = [w for w in starts(planning) if w > MONDAY]
    assert len(ahead) > 4
    assert len(out["ahead"]["outline"]) == 3
    assert all(w["planned_km"] and w["planned_load"] for w in planning["weeks"] if w["start_date"] > MONDAY.isoformat())


def test_a_race_two_weeks_ahead_ends_the_weeks_and_still_leaves_the_outline_three_weeks():
    race = goal("10k", MONDAY + timedelta(weeks=2, days=6))
    out, planning = built(goal=race, races=RACES, level=LEVEL)
    assert len(out["ahead"]["outline"]) == 3
    assert starts(planning)[-1] == suggest.monday(race.day)
    last = planning["weeks"][-1]
    assert last["phase"] == "race"
    assert last["race"] is not None and last["race"]["km"] == 10.0 and last["race"]["load"] > 0
    assert [w["race"] for w in planning["weeks"][:-1]] == [None] * (len(planning["weeks"]) - 1)


def test_a_race_more_than_a_year_ahead_is_planned_for_fifty_two_weeks_only():
    race = goal("half", MONDAY + timedelta(weeks=60, days=6))
    out, planning = built(goal=race, races=RACES, level=LEVEL)
    assert out["goal"]["day"] == race.day.isoformat()
    assert starts(planning)[-1] == MONDAY + timedelta(weeks=52)
    assert all(w["race"] is None for w in planning["weeks"])


def test_a_race_this_week_starts_the_weeks_at_its_preparation_and_shows_its_figures_ahead():
    race = goal("marathon", MONDAY + timedelta(days=6))
    out, planning = built(goal=race, races=RACES, level=LEVEL)
    # A 19-day taper from Monday 2026-11-16, eight specific weeks before it, four lead weeks before those.
    assert starts(planning)[0] == date(2026, 8, 24)
    assert starts(planning)[-1] == MONDAY
    this = week_of(planning, MONDAY)
    assert this["phase"] == "race"
    suggested = next(d for d in out["days"] if d["kind"] == "race")
    assert suggested["day"] == race.day.isoformat()
    assert this["race"] == {"km": 42.2, "load": suggested["load"]} and suggested["load"] > 0


@pytest.mark.parametrize(
    ("kind", "ascent_m"), [("5k", 0.0), ("10k", 0.0), ("half", 0.0), ("marathon", 0.0), ("trail", 2500.0)]
)
def test_the_days_read_back_reach_as_far_as_the_preparation_of_any_race(kind, ascent_m):
    race = goal(kind, MONDAY + timedelta(days=6), ascent_m)
    _, planning = built(goal=race, races=RACES, level=LEVEL)
    assert suggest.planning_floor(MONDAY, race) <= starts(planning)[0]


def test_a_past_week_is_planned_as_on_its_monday_and_named_after_its_last_suggestion_kept():
    rows = {
        LAST_WEEK: kept(projected=400.0, projected_km=60.0),
        LAST_WEEK + timedelta(days=3): kept(block="hills", block_week=1, projected=250.0, projected_km=40.0),
        LAST_WEEK + timedelta(days=5): PAUSE,
    }
    _, planning = built(kept_weeks=rows)
    week = week_of(planning, LAST_WEEK)
    assert (week["planned_km"], week["planned_load"]) == (60.0, 400.0)
    assert (week["block"], week["block_week"], week["phase"]) == ("hills", 1, None)
    assert week["long_km"] is None and week["done_km"] > 0 and week["done_load"] > 0
    nothing = [suggest.Day(LAST_WEEK + timedelta(days=i)) for i in range(7)]
    review = past_week.review({"week": rows[LAST_WEEK], "days": []}, nothing, frozenset())
    assert review is not None and review["km"]["planned"] == week["planned_km"]


@pytest.mark.parametrize(
    ("rows", "paused"),
    [
        ({LAST_WEEK + timedelta(days=1): kept()}, frozenset()),
        ({LAST_WEEK: PAUSE, LAST_WEEK + timedelta(days=2): kept()}, frozenset({LAST_WEEK})),
        ({LAST_WEEK: kept()}, frozenset(LAST_WEEK + timedelta(days=k) for k in range(2, 5))),
    ],
    ids=["no monday row", "a paused monday", "mostly paused"],
)
def test_a_past_week_has_no_plan_when_its_review_has_none(rows, paused):
    _, planning = built(kept_weeks=rows, paused=paused)
    week = week_of(planning, LAST_WEEK)
    assert (week["planned_km"], week["planned_load"]) == (None, None)
    assert week["is_paused"] == suggest.mostly_paused(LAST_WEEK, paused)


def test_a_past_week_without_a_suggestion_kept_follows_the_calendar_without_a_phase():
    _, planning = built()
    week = week_of(planning, LAST_WEEK)
    assert (week["block"], week["block_week"], week["phase"]) == ("vo2max", 4, None)
    assert (week["planned_km"], week["planned_load"], week["race"]) == (None, None, None)


@pytest.mark.parametrize(
    ("row", "phase"),
    [
        (kept(phase="specific"), "specific"),
        (kept(phase="recovery", race_day=LAST_WEEK + timedelta(days=2)), "race"),
        (kept(phase="taper", race_day=MONDAY + timedelta(days=6)), "taper"),
    ],
)
def test_a_past_week_takes_its_phase_from_its_last_suggestion_and_is_the_race_week_when_the_race_fell_in_it(row, phase):
    _, planning = built(kept_weeks={LAST_WEEK + timedelta(days=4): row})
    assert week_of(planning, LAST_WEEK)["phase"] == phase


def test_a_past_race_week_shows_the_race_its_kept_suggestion_named_as_run_whatever_the_race_is_now():
    # The run of 2026-11-25, 45 minutes at 3 m/s: 8.1 km, a load of 1.5 a minute.
    raced = LAST_WEEK + timedelta(days=2)
    rows = {LAST_WEEK + timedelta(days=1): kept(phase="race", race_day=raced)}
    for later in (None, goal("10k", MONDAY + timedelta(weeks=8, days=6))):
        options = {} if later is None else {"goal": later, "races": RACES, "level": LEVEL}
        _, planning = built(kept_weeks=rows, **options)
        week = week_of(planning, LAST_WEEK)
        assert (week["phase"], week["race"]) == ("race", {"km": 8.1, "load": 68})


def test_a_past_week_whose_kept_suggestion_named_no_race_shows_none_whatever_the_race_is_now():
    rows = {LAST_WEEK + timedelta(days=1): kept(phase="general")}
    _, planning = built(kept_weeks=rows, goal=goal("10k", LAST_WEEK + timedelta(days=2)), races=RACES, level=LEVEL)
    week = week_of(planning, LAST_WEEK)
    assert (week["phase"], week["race"]) == ("general", None)


@pytest.mark.parametrize(
    ("today", "ran", "planned"),
    [
        ({"km": 8.0, "load": 60, "optional": False}, {"km": 12.0, "load": 90}, (54.0, 330.0)),
        ({"km": 8.0, "load": 60, "optional": True}, {"km": 12.0, "load": 90}, (62.0, 330.0)),
        ({"km": 8.0, "load": 60, "optional": False}, None, (50.0, 300.0)),
    ],
    ids=["a run in place of the proposal", "an optional day was never counted in kilometres", "nothing run yet"],
)
def test_this_week_comes_to_its_projection_with_today_s_run_in_place_of_today_s_proposal(today, ran, planned):
    assert suggest.this_week_planned({"projected_km": 50.0, "projected": 300.0}, today, ran) == planned


def test_a_paused_week_comes_to_nothing():
    paused = {"start": "2026-11-30"}
    assert suggest.this_week_planned(paused, {"km": 0.0, "load": 0, "optional": False}, None) == (None, None)


def test_a_run_recorded_today_stands_for_today_s_proposal_in_this_week():
    out, planning = built(ran_minutes=150.0)
    this = week_of(planning, MONDAY)
    ran, later = out["done_today"], out["days"][1:]
    assert this["planned_km"] == pytest.approx(ran["km"] + sum(d["km"] for d in later if not d["optional"]), abs=0.4)
    assert this["planned_load"] == pytest.approx(ran["load"] + sum(d["load"] for d in later), abs=4)
    assert abs(this["planned_km"] - out["week"]["projected_km"]) > 5
    assert (this["done_km"], this["done_load"]) == (round(ran["km"], 1), ran["load"])


def test_a_race_run_today_shows_in_its_week_as_run():
    out, planning = built(ran_minutes=150.0, goal=goal("10k", MONDAY), races=RACES, level=LEVEL)
    assert out["days"][0]["kind"] == "race" and out["days"][0]["is_done"]
    assert starts(planning)[-1] == MONDAY, "the race day itself still ends the weeks at the race week"
    this = week_of(planning, MONDAY)
    assert this["phase"] == "race"
    assert this["race"] == {"km": round(out["done_today"]["km"], 1), "load": out["done_today"]["load"]}
    assert this["race"]["km"] != out["days"][0]["km"]


def test_a_pause_today_ends_the_weeks_with_this_one():
    out, planning = built(paused=frozenset({MONDAY}))
    assert out["ahead"] == {"next": None, "outline": []}
    assert starts(planning)[-1] == MONDAY
    this = week_of(planning, MONDAY)
    assert (this["planned_km"], this["planned_load"], this["is_paused"]) == (None, None, False)
    assert (this["block"], this["block_week"]) == ("hills", 1)
