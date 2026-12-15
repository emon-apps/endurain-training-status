"""The weeks from this one to the race, each with its phase and whether it is the light one of the cycle."""

from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from modules.training_status import ahead, schema, suggest
from modules.training_status.suggest import View

from .test_goal import LEVEL, RACES, goal, morning, steady
from .test_intent import last_weeks
from .test_suggest import LOW_HRV, QUIET, outings

READ_ON = date(2026, 12, 14)  # a Monday


NOTHING_RUN = {"run_km": 0.0, "longest_run_km": 0.0, "is_main_session_run": False}


def mondays(first: date, last: date) -> list[str]:
    return [(first + timedelta(weeks=k)).isoformat() for k in range((last - first).days // 7 + 1)]


def shown(kind: str, race: date, today: date = READ_ON, mode: str = "normal") -> dict[str, Any]:
    g = suggest.goal_of(View(today, {}, [], goal=goal(kind, race), races=RACES, level=LEVEL), mode)
    assert g is not None
    return g


def phases(g: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for w in g["weeks"]:
        out.setdefault(w["phase"], []).append(w["start_date"])
    return out


def light(g: dict[str, Any]) -> list[str]:
    return [w["start_date"] for w in g["weeks"] if w["is_light"]]


def test_a_marathon_s_weeks_from_this_one_to_the_race():
    g = shown("marathon", date(2027, 4, 25))
    assert g["taper_start_date"] == "2027-04-06"
    assert [w["start_date"] for w in g["weeks"]] == mondays(READ_ON, date(2027, 4, 19))
    assert len(g["weeks"]) == 19
    assert phases(g) == {
        "general": mondays(date(2026, 12, 14), date(2027, 1, 4)),
        "lead": mondays(date(2027, 1, 11), date(2027, 2, 1)),
        "specific": mondays(date(2027, 2, 8), date(2027, 3, 29)),
        "taper": ["2027-04-05", "2027-04-12"],
        "race": ["2027-04-19"],
    }
    assert light(g) == ["2026-12-21", "2027-01-18", "2027-02-15", "2027-03-15"]
    assert all(set(w) == {"start_date", "phase", "is_light", "done"} and w["done"] is None for w in g["weeks"])


def test_a_half_s_weeks_from_this_one_to_the_race():
    g = shown("half", date(2027, 3, 7))
    assert g["taper_start_date"] == "2027-02-23"
    assert len(g["weeks"]) == 12
    assert phases(g) == {
        "general": ["2026-12-14", "2026-12-21"],
        "specific": mondays(date(2026, 12, 28), date(2027, 2, 15)),
        "taper": ["2027-02-22"],
        "race": ["2027-03-01"],
    }
    assert light(g) == ["2026-12-21", "2027-01-18"]


def test_a_10k_three_weeks_ahead():
    g = shown("10k", date(2027, 1, 3))
    assert g["taper_start_date"] == "2026-12-26"
    assert [w for w in g["weeks"] if w["start_date"] >= READ_ON.isoformat()] == [
        {"start_date": "2026-12-14", "phase": "specific", "is_light": False, "done": NOTHING_RUN},
        {"start_date": "2026-12-21", "phase": "taper", "is_light": False, "done": None},
        {"start_date": "2026-12-28", "phase": "race", "is_light": False, "done": None},
    ]


@pytest.mark.parametrize("kind", ["5k", "10k", "half", "marathon"])
@pytest.mark.parametrize("today", [date(2027, 1, 4), date(2027, 2, 1), date(2027, 2, 3)])
def test_the_weeks_ahead_say_what_plan_gives_each_monday_projected(kind, today):
    race = goal(kind)
    v = morning(today, race, steady(today))
    g = suggest.goal_of(v, suggest.plan(v)[1]["mode"])
    assert g is not None
    by_start = {w["start_date"]: w for w in g["weeks"]}
    projected = ahead.project(v, suggest.plan(v)[0], None, ahead.AHEAD_WEEKS)
    assert len(projected) == ahead.AHEAD_WEEKS
    for _, info in projected:
        start = info["start"]
        c = suggest.countdown(replace(v, day=start), start)
        assert c is not None
        entry = by_start[start.isoformat()]
        assert entry["phase"] == c.phase, start
        assert entry["is_light"] == (info["mode"] == "light"), start


def test_some_weeks_projected_are_light_ones():
    today = date(2027, 1, 4)
    v = morning(today, goal("half"), steady(today))
    modes = [info["mode"] for _, info in ahead.project(v, suggest.plan(v)[0], None, ahead.AHEAD_WEEKS)]
    assert "light" in modes and "normal" in modes


@pytest.mark.parametrize(
    "trail",
    [
        pytest.param(suggest.Goal(date(2027, 4, 25), 12000.0, "trail", 200.0), id="short"),
        pytest.param(suggest.Goal(date(2027, 4, 25), 42000.0, "trail", 2000.0), id="long"),
    ],
)
def test_a_trail_follows_its_road_distance_and_never_lengthens_its_long_run_first(trail):
    v = View(READ_ON, {}, [], goal=trail, races=RACES, level=LEVEL)
    c = suggest.countdown(v, READ_ON)
    assert c is not None
    g = suggest.goal_of(v, "normal")
    assert g is not None
    weeks = phases(g)
    assert "lead" not in weeks
    assert len(weeks["specific"]) == c.specific_weeks
    assert g["taper_start_date"] == (trail.day - timedelta(days=suggest.TAPER_DAYS[c.road])).isoformat()
    assert weeks["race"] == ["2027-04-19"]


def test_the_two_trails_follow_two_roads():
    short = suggest.countdown(
        View(READ_ON, {}, [], goal=suggest.Goal(date(2027, 4, 25), 12000.0, "trail", 200.0), races=RACES, level=LEVEL),
        READ_ON,
    )
    long = suggest.countdown(
        View(READ_ON, {}, [], goal=suggest.Goal(date(2027, 4, 25), 42000.0, "trail", 2000.0), races=RACES, level=LEVEL),
        READ_ON,
    )
    assert short is not None and long is not None
    assert (short.specific_weeks, long.road) == (6, "marathon")


def built(today: date, activities: list, parts: dict, signs: dict[date, dict], race: suggest.Goal) -> dict[str, Any]:
    comp = SimpleNamespace(markers=lambda d: signs.get(d, QUIET), resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, today, goal=race, races=RACES, level=LEVEL)[0]


def regular(today: date, recent_minutes: float = 45.0) -> tuple[list, dict]:
    runs = [(i, today - timedelta(days=i), "running", recent_minutes if i <= 14 else 45.0) for i in range(1, 120, 2)]
    return outings(*runs)


def test_a_week_a_sign_on_monday_lightens_is_light_on_the_goal_too():
    today = READ_ON
    assert not suggest.fourth_week(today)
    activities, parts = regular(today)
    out = built(today, activities, parts, {today: LOW_HRV}, goal("half", date(2027, 3, 7)))
    assert out["week"]["mode"] == "light"
    assert out["goal"]["weeks"][0] == {"start_date": "2026-12-14", "phase": "general", "is_light": True, "done": None}
    quiet = built(today, activities, parts, {}, goal("half", date(2027, 3, 7)))
    assert quiet["week"]["mode"] == "normal"
    assert quiet["goal"]["weeks"][0]["is_light"] is False


def test_a_fourth_week_a_return_holds_back_is_what_its_mode_says():
    today = date(2026, 12, 21)
    assert suggest.fourth_week(today)
    activities, parts = regular(today, recent_minutes=20.0)
    out = built(today, activities, parts, {}, goal("half", date(2027, 3, 7)))
    assert out["week"]["target_why"]["code"] == "gradual_return"
    assert out["week"]["mode"] != "light"
    assert out["goal"]["weeks"][0]["is_light"] is False
    full = built(today, *regular(today), {}, goal("half", date(2027, 3, 7)))
    assert full["week"]["mode"] == "light"
    assert full["goal"]["weeks"][0]["is_light"] is True


def test_a_fourth_week_a_return_holds_back_on_a_plan_without_build():
    v = morning(date(2026, 12, 21), goal("half", date(2027, 3, 7)), last_weeks(date(2026, 12, 21), 2, 0.5))
    _, week = suggest.plan(v)
    assert week["target_why"]["code"] == "gradual_return"
    g = suggest.goal_of(v, week["mode"])
    assert g is not None and g["weeks"][0]["is_light"] is (week["mode"] == "light")


@pytest.mark.parametrize("today", [date(2026, 12, 28), date(2027, 1, 2), date(2027, 1, 3)])
def test_a_race_this_week_is_one_race_week(today):
    g = shown("10k", date(2027, 1, 3), today)
    assert phases(g) == {
        "specific": mondays(date(2026, 11, 9), READ_ON),
        "taper": ["2026-12-21"],
        "race": ["2026-12-28"],
    }
    assert g["weeks"][-1] == {"start_date": "2026-12-28", "phase": "race", "is_light": False, "done": NOTHING_RUN}


def test_after_the_race_its_preparation_is_left_and_the_rest_is_as_before():
    race = date(2027, 1, 3)
    after = shown("10k", race, race + timedelta(days=1))
    assert [w["start_date"] for w in after["weeks"]] == mondays(date(2026, 11, 9), date(2026, 12, 28))
    assert all(w["done"] == NOTHING_RUN and w["is_light"] is False for w in after["weeks"])
    assert after["taper_start_date"] == "2026-12-26"
    assert (after["phase"], after["days_left"], after["expected_seconds"]) == ("recovery", -1, None)
    assert shown("10k", race, race + timedelta(days=8))["weeks"] == after["weeks"]


def test_a_goal_kept_before_its_weeks_existed_reads_back_without_them():
    kept = {
        "kind": "half",
        "day": "2027-03-07",
        "days_left": 83,
        "phase": "general",
        "expected_seconds": 5300.0,
        "low_seconds": 5170.0,
        "high_seconds": 5450.0,
        "target_seconds": None,
        "specific_weeks": 8,
        "specific_weeks_left": 8,
    }
    read = schema.SuggestionGoal.model_validate(kept)
    assert (read.taper_start_date, read.weeks) == (None, [])


def test_a_goal_week_names_only_the_phases_before_the_race_day():
    g = shown("half", date(2027, 3, 7))
    read = schema.SuggestionGoal.model_validate(g)
    assert read.model_dump(mode="json")["weeks"] == g["weeks"]
    with pytest.raises(ValueError):
        schema.GoalWeek.model_validate({"start_date": "2027-03-08", "phase": "recovery", "is_light": False})


@pytest.mark.parametrize(("metres", "kind"), [(15000.0, "half"), (32000.0, "marathon")])
def test_a_road_race_at_another_distance_has_the_weeks_of_its_profile(metres, kind):
    race = suggest.Goal(date(2027, 4, 25), metres, "road")
    races = {**RACES, "road": {"seconds": 3450.0, "low": 3380.0, "high": 3540.0}}
    g = suggest.goal_of(View(READ_ON, {}, [], goal=race, races=races, level=LEVEL), "normal")
    assert g is not None
    same = shown(kind, date(2027, 4, 25))
    assert (g["taper_start_date"], g["weeks"]) == (same["taper_start_date"], same["weeks"])
    assert ("lead" in phases(g)) is (kind == "marathon")
    assert schema.SuggestionGoal.model_validate(g).model_dump(mode="json")["weeks"] == g["weeks"]
