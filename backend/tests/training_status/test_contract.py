"""The response schema describes what the engine sends: nothing dropped, nothing added, nothing altered."""

import re
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from typing import get_args

import numpy as np
import pytest

from modules.training_status import analysis, held, load, schema, service, status, strength, suggest
from modules.training_status.block import Line

from . import frozen, histories
from .helpers import activity, track
from .test_distance_preparation import marathon_run
from .test_easy_pace import FIRST_SLOPE, daily, slope_runs
from .test_suggest import MONDAY, view

HEAD = {
    "generated_at": "2026-06-01T08:00:00+00:00",
    "activities_total": 150,
    "activities_pending": 0,
    "analysing": False,
    "engine_version": analysis.ENGINE_VERSION,
}


def sent(model, payload):
    """What the route sends for a payload, checked to be the payload itself."""
    out = model.model_validate(payload).model_dump(mode="json", by_alias=True, exclude_unset=True)
    found = frozen.differences(frozen.as_json(payload), out)
    assert not found, "\n".join(found[:40])
    return out


def synthetic(activities, day: date = histories.END) -> dict:
    body, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), 190.0, "profile", "male", day
    )
    return {**HEAD, **body}


def saved(name: str, payload: dict) -> None:
    """Kept beside the frozen fixtures, where contract.sh checks them against the types of the screens."""
    if frozen.FOLDER.is_dir():
        frozen.check(name, payload)


def test_steady_training():
    saved("contract_steady.json", sent(schema.TrainingStatus, synthetic(histories.constant(race_days_ago=100))))


def test_after_a_stop():
    activities, stop, back = histories.with_break()
    saved("contract_stop.json", sent(schema.TrainingStatus, synthetic(activities, stop + timedelta(days=18))))
    sent(schema.TrainingStatus, synthetic(activities, back + timedelta(days=24)))


@pytest.mark.parametrize(("marathon_days_ago", "marathons_run", "experience"), [(None, 0, 0.015), (100, 1, 0.0075)])
def test_the_marathon_and_the_half_say_what_their_preparation_and_experience_add(
    marathon_days_ago, marathons_run, experience
):
    activities = histories.constant(days=400, race_days_ago=200)
    if marathon_days_ago is not None:
        race_day = histories.END - timedelta(days=marathon_days_ago)
        activities = [a for a in activities if a.day != race_day] + [marathon_run(race_day, 9500)]
    predictions = sent(schema.TrainingStatus, synthetic(activities))["predictions"]
    marathon, half, races = predictions["marathon"], predictions["half"], predictions["races"]

    assert marathon["marathons_run"] == marathons_run
    assert marathon["experience"] == pytest.approx(experience)
    assert races["marathon"]["seconds"] == pytest.approx(
        marathon["parts"]["own"] * np.exp(marathon["cost"] + marathon["experience"])
    )
    assert half["cost"] > 0.005
    assert set(half) == {"cost", "parts"}
    assert races["half"]["seconds"] == pytest.approx(half["parts"]["own"] * np.exp(half["cost"]))


def test_new_user():
    activities = histories.newcomer(60)
    first = activities[0].day
    out = sent(schema.TrainingStatus, synthetic(activities, first + timedelta(days=10)))
    assert "rules" not in out["status"] and "basis" not in out["status"]
    saved("contract_new_user.json", out)
    sent(schema.TrainingStatus, synthetic(activities))


def test_without_health_data():
    body, _, _ = service.compute_status(histories.constant(), [], 190.0, "age", "female", histories.END)
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    assert out["recovery"]["hrv"] is None and out["recovery"]["tracked"] == 0


def test_easy_threshold_entered():
    activities = histories.constant(race_days_ago=100)
    body, _, _ = service.compute_status(activities, histories.health(), 190.0, "profile", "male", histories.END, 150)
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    assert out["balance"]["easy_hr_entered"] and out["balance"]["verdict"] is not None
    saved("contract_easy_threshold.json", out)


@pytest.mark.parametrize("reason", ["no_activity", "analysis_running"])
def test_nothing_to_show_yet(reason):
    label = {"code": "insufficient_data", "reasons": [reason], "confidence": "low", "caution": False, "tone": "ok"}
    out = sent(schema.TrainingStatus, {**HEAD, "status": label})
    assert set(out) == {*HEAD, "status"}


def _detail() -> tuple[dict, dict]:
    """An activity detail without its session, and the summaries of the status it comes from."""
    activities = histories.constant(race_days_ago=100)
    _, summaries, context = service.compute_status(
        activities, histories.health(), 190.0, "profile", "male", histories.END
    )
    recording = track(1800, speed=3.0)
    recording.speed[600:720] = 5.0
    recording.dist = np.cumsum(recording.speed)
    recording.cad[:] = np.nan
    bouts = service.finite(analysis.fast_bouts(recording, context["hr_max"], context["critical_speed"]))
    assert len(bouts) == 1 and bouts[0]["cadence"] is None
    detail = {
        **summaries[activities[0].activity_id],
        "critical_pace": 1000.0 / context["critical_speed"],
        "fast_min_seconds": analysis.FAST_MIN_SECONDS,
        "bouts": bouts,
    }
    return detail, summaries


def test_activity_detail():
    detail, summaries = _detail()
    saved("contract_activity_detail.json", sent(schema.ActivityDetail, detail))
    for summary in summaries.values():
        sent(schema.ActivitySummary, summary)


def test_activity_detail_with_the_session_held():
    plan, _ = suggest.plan(view(MONDAY))
    days = [schema.SuggestedDay.model_validate(suggest.describe(s)) for s in plan.values()]
    planned = next(d for d in days if d.kind == "quality" and d.session is not None and d.session.reps > 1)
    assert planned.session is not None
    rep = planned.session.rep_seconds
    laps = [held.Lap("warmup", 600.0, 1800.0, 140), held.Lap("active", rep, rep * 4.5, 172)]
    for i in range(planned.session.reps - 1):
        laps += [held.Lap("recovery", 90.0, 200.0, None), held.Lap("active", rep, rep * 4.5, 173 + i)]
    laps.append(held.Lap("cooldown", 600.0, 1800.0, 150))
    reading = held.read(laps)
    assert reading is not None and held.beside(planned.session, reading)
    detail, _ = _detail()

    out = sent(schema.ActivityDetail, {**detail, "session": service.held_block(planned, reading)})

    assert len(out["session"]["repetitions"]) == planned.session.reps
    assert out["session"]["repetitions"][0]["max_bpm"] == 172
    assert out["session"]["recoveries"][0] == {"seconds": 90.0, "metres": 200.0}
    assert sent(schema.ActivityDetail, {**detail, "session": None})["session"] is None


def test_a_block_with_its_sessions():
    flat = Line(repetitions=6, shortest=118.4, longest=121.0, seconds=720.5, metres=3456.2, max_bpm=176)
    hills = Line(repetitions=8, shortest=40.0, longest=41.5, seconds=322.0, metres=None, max_bpm=None)
    sessions = [
        service.block_session(9101, date(2026, 4, 22), flat, "vo2max"),
        service.block_session(9102, date(2026, 4, 29), hills, None),
    ]

    out = sent(
        schema.Block,
        {
            "start_date": date(2026, 4, 20),
            "end_date": date(2026, 5, 17),
            "block": None,
            "weeks": [],
            "sessions": sessions,
        },
    )

    assert out["sessions"][0]["work_metres"] == 3456.2 and out["sessions"][0]["max_bpm"] == 176
    assert out["sessions"][1]["work_metres"] is None and out["sessions"][1]["max_bpm"] is None
    assert [s["type"] for s in out["sessions"]] == ["vo2max", None]
    assert sent(schema.Block, {**out, "block": "hills"})["block"] == "hills"


def test_small_answers():
    sent(schema.FatigueRating, {"date": "2026-06-01", "rating": 4})
    sent(schema.FatigueRating, {"date": "2026-06-01", "rating": None})
    sent(schema.Settings, {"easy_hr": 150})
    sent(schema.RaceFlagResult, {"activity_id": 3, "is_race": None, "version": 2})
    sent(schema.EffortFlagResult, {"activity_id": 3, "ignored": True, "version": 2})


def test_the_upkeep_the_endurance_profile_chose_is_in_the_schema():
    plan, _ = suggest.plan(view(MONDAY, long_end_strong=True))
    days = [sent(schema.SuggestedDay, suggest.describe(s)) for s in plan.values()]
    assert {"code": "profile_upkeep", "block": "hills"} in [r for d in days for r in d["reasons"]]


def test_every_status_the_engine_can_give_is_in_the_schema():
    source = Path(status.__file__).read_text()
    given = set(re.findall(r'code, reasons = "(\w+)"', source)) | set(re.findall(r'"code": "(\w+)"', source))
    given -= {v for v in get_args(schema.LevelVerdict.model_fields["code"].annotation)}
    assert given == set(get_args(schema.StatusCode))
    assert set(status.ALERTS) <= given


def test_every_load_method_is_in_the_schema():
    assert set(load.UNCERTAINTY) == set(get_args(schema.LoadMethod))


def test_every_exercise_and_load_is_in_the_schema():
    assert {code for code, _ in strength.GARMIN} == set(get_args(schema.StrengthExerciseCode))
    assert {source for _, source in strength.GARMIN} == set(get_args(schema.StrengthLoad))


@pytest.mark.parametrize("equipment", [(), strength.EQUIPMENT, ("dumbbells", "bench"), ("kettlebell", "gym_ball")])
@pytest.mark.parametrize("mode", ["normal", "light"])
def test_every_strength_week_fits_the_schema(equipment, mode):
    monday = date(2026, 11, 30)
    tuesday = monday + timedelta(days=1)
    kinds = dict(zip((tuesday + timedelta(days=i) for i in range(6)), ("easy", "quality") * 3, strict=True))
    # none yet, a return after five weeks off, the heavy stage with one session done this week
    for done in ([], [*range(40, 80, 4)], [*range(4, 44, 4), 0]):
        lifted = [activity(tuesday - timedelta(days=k), 100 + k, 40.0, sport="strength") for k in done]
        for block in suggest.BLOCKS:
            for moves, preferred in (({}, {}), ({"strength_b": tuesday + timedelta(days=5)}, {"a": 4})):
                week = strength.week(
                    lifted, tuesday, block, 0, mode, False, True, False, kinds, equipment, preferred, moves, 400
                )
                assert week["sessions"]
                sent(schema.StrengthWeek, week)


@frozen.needs_fixtures
@pytest.mark.parametrize("day", [None, "2026-09-15", "2026-04-13", "2025-12-31"])
def test_real_history(day):
    inputs = frozen.load_status_inputs()
    today = date.fromisoformat(day) if day else inputs["today"]
    body, summaries, _ = service.compute_status(
        [a for a in inputs["activities"] if a.day <= today],
        [h for h in inputs["health"] if h.day <= today],
        inputs["hr_max"],
        inputs["hr_max_source"],
        inputs["sex"],
        today,
        inputs["easy_hr"],
    )
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    if day is None:
        saved("contract_real.json", out)
        for summary in summaries.values():
            sent(schema.ActivitySummary, summary)


MARATHON_AT_12600 = [
    (5.0, 1495),
    (10.0, 2990),
    (15.0, 4485),
    (20.0, 5980),
    (21.0975, 6308),
    (25.0, 7475),
    (30.0, 8970),
    (35.0, 10465),
    (40.0, 11960),
]


# "predicted": the splits of a time this test does not know before it runs, the prediction.
@pytest.mark.parametrize(
    ("kind", "days_ahead", "phase", "specific_weeks", "specific_weeks_left", "target", "shown_target", "splits"),
    [
        ("10k", 6, "race", 6, 0, 2400, 2400, (240, [(2.0, 480), (4.0, 960), (5.0, 1200), (6.0, 1440), (8.0, 1920)])),
        ("half", 10, "taper", 8, 0, None, None, "predicted"),
        ("marathon", 45, "specific", 8, 3, 12600, 12600, (299, MARATHON_AT_12600)),
        ("trail", 55, "specific", 8, 5, 14400, None, (None, [])),
        ("half", -2, "recovery", 8, 0, 5400, None, (None, [])),
        ("5k", 120, "general", 6, 6, None, None, "predicted"),
    ],
)
def test_a_race_goal(kind, days_ahead, phase, specific_weeks, specific_weeks_left, target, shown_target, splits):
    day = histories.END
    metres = {"5k": 5000.0, "10k": 10000.0, "half": 21097.5, "marathon": 42195.0, "trail": 25000.0}[kind]
    climb = 1200.0 if kind == "trail" else 0.0
    goal = suggest.Goal(day + timedelta(days=days_ahead), metres, kind, climb, target_seconds=target)
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day, goal=goal)
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    race = {} if kind == "trail" or days_ahead < 0 else out["predictions"]["races"][kind]
    if splits == "predicted":
        pace, marks = suggest.race_splits(kind, race["seconds"], None)
        splits = (pace, [(m["km"], m["seconds"]) for m in marks])
    pace, shown_passages = splits
    shown_goal = out["suggestion"]["goal"]
    taper_start = date.fromisoformat(shown_goal.pop("taper_start_date"))
    assert (goal.day - taper_start).days in suggest.TAPER_DAYS.values()
    weeks = shown_goal.pop("weeks")
    preparation = shown_goal.pop("preparation")
    this = suggest.monday(day)
    assert (preparation is None) is (phase == "general")
    first = this if preparation is None else min(this, date.fromisoformat(preparation["start_date"]))
    starts = [date.fromisoformat(w["start_date"]) for w in weeks]
    assert starts == [first + timedelta(weeks=k) for k in range(len(weeks))]
    assert (starts[-1], weeks[-1]["phase"]) == (suggest.monday(goal.day), "race")
    if days_ahead < 0:
        assert this not in starts
        assert not any(w["is_light"] for w in weeks)
    else:
        assert weeks[starts.index(this)]["phase"] == phase
    assert [w["done"] is not None for w in weeks] == [preparation is not None and s <= this for s in starts]
    assert shown_goal == {
        "kind": kind,
        "distance_m": metres,
        "day": goal.day.isoformat(),
        "days_left": days_ahead,
        "phase": phase,
        "expected_seconds": race.get("seconds"),
        "low_seconds": race.get("low"),
        "high_seconds": race.get("high"),
        "target_seconds": shown_target,
        "pace": pace,
        "passages": [{"km": km, "seconds": s} for km, s in shown_passages],
        "specific_weeks": specific_weeks,
        "specific_weeks_left": specific_weeks_left,
    }
    if phase == "race":
        assert [d["kind"] for d in out["suggestion"]["days"]][-1] == "race"


def test_a_midweek_race_read_the_next_day_keeps_its_weeks_with_what_was_run():
    day = date(2026, 5, 29)
    goal = suggest.Goal(date(2026, 5, 28), 21097.5, "half", 0.0, target_seconds=5400)
    assert (goal.day.weekday(), day.weekday()) == (3, 4)
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day, goal=goal)
    shown_goal = sent(schema.TrainingStatus, {**HEAD, **body})["suggestion"]["goal"]
    taper_start = date.fromisoformat(shown_goal.pop("taper_start_date"))
    assert (goal.day - taper_start).days in suggest.TAPER_DAYS.values()
    weeks = shown_goal.pop("weeks")
    preparation = shown_goal.pop("preparation")
    assert (weeks[0]["start_date"], weeks[-1]["start_date"]) == (preparation["start_date"], "2026-05-25")
    assert weeks[-1]["phase"] == "race"
    assert not any(w["is_light"] for w in weeks)
    assert all(set(w["done"]) == {"run_km", "longest_run_km", "is_main_session_run"} for w in weeks)
    assert preparation["longest_run_km"] > 0 and preparation["longest_run_date"] < goal.day.isoformat()
    assert preparation["weekly_run_km"] > 0
    assert shown_goal == {
        "kind": "half",
        "distance_m": 21097.5,
        "day": "2026-05-28",
        "days_left": -1,
        "phase": "recovery",
        "expected_seconds": None,
        "low_seconds": None,
        "high_seconds": None,
        "target_seconds": None,
        "pace": None,
        "passages": [],
        "specific_weeks": 8,
        "specific_weeks_left": 0,
    }


def test_a_race_on_a_monday_ends_the_weeks_with_its_own():
    day = date(2026, 5, 27)
    goal = suggest.Goal(date(2026, 6, 29), 10000.0, "10k", 0.0)
    assert (goal.day.weekday(), day.weekday()) == (0, 2)
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day, goal=goal)
    shown_goal = sent(schema.TrainingStatus, {**HEAD, **body})["suggestion"]["goal"]
    weeks = shown_goal["weeks"]
    starts = [date.fromisoformat(w["start_date"]) for w in weeks]
    assert starts[0] == date(2026, 5, 4)
    assert all((b - a).days == 7 for a, b in pairwise(starts))
    assert (weeks[-1]["start_date"], weeks[-1]["phase"]) == ("2026-06-29", "race")
    assert [w["phase"] for w in weeks[:-1]].count("race") == 0
    assert [w["done"] is not None for w in weeks] == [s <= date(2026, 5, 25) for s in starts]
    assert shown_goal["preparation"]["start_date"] == "2026-05-04"


def test_a_road_race_at_another_distance_is_planned_and_the_predictions_keep_their_four_distances():
    day = histories.END
    goal = suggest.Goal(day + timedelta(days=45), 15000.0, "road")
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day, goal=goal)
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    races = out["predictions"]["races"]
    assert set(races) == {"5k", "10k", "half", "marathon"}
    shown_goal = out["suggestion"]["goal"]
    assert (shown_goal["kind"], shown_goal["distance_m"], shown_goal["phase"]) == ("road", 15000.0, "specific")
    assert shown_goal["pace"] == round(shown_goal["expected_seconds"] / 15)
    assert races["10k"]["pace"] < shown_goal["expected_seconds"] / 15 < races["half"]["pace"]
    assert shown_goal["low_seconds"] < shown_goal["expected_seconds"] < shown_goal["high_seconds"]
    paced = [d["session"] for d in out["suggestion"]["days"] if d["kind"] == "quality" and d["session"]["main"]]
    assert [s["type"] for s in paced] == ["pace_race"]
    assert paced[0]["pace_fast"] == pytest.approx(shown_goal["expected_seconds"] / 15)
    assert paced[0]["pace_slow"] == pytest.approx(shown_goal["high_seconds"] / 15)


def test_a_road_race_at_another_distance_waits_for_a_level():
    activities = histories.treadmill()
    goal = suggest.Goal(histories.END + timedelta(days=45), 15000.0, "road")
    body, _, _ = service.compute_status(
        activities, histories.health(), 190.0, "profile", "male", histories.END, goal=goal
    )
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    assert out["predictions"]["level_known"] is False
    assert "goal" not in out["suggestion"]
    assert set(out["predictions"]["races"]) == {"5k", "10k", "half", "marathon"}


def test_without_a_goal_the_suggestion_has_no_goal_field():
    assert "goal" not in synthetic(histories.constant(race_days_ago=100))["suggestion"]


@pytest.mark.parametrize(("days_after", "ended"), [(5, False), (92, True)])
def test_the_easy_pace_says_when_it_ended(days_after, ended):
    last = FIRST_SLOPE + timedelta(days=9)
    today = last + timedelta(days=days_after)
    activities = [*slope_runs(), *daily(FIRST_SLOPE, 10)]
    body, _, _ = service.compute_status(activities, [], 190.0, "profile", "male", today)
    fitness = sent(schema.TrainingStatus, {**HEAD, **body})["fitness"]
    assert fitness["index"]
    assert (fitness["index"][-1]["day"] == today.isoformat()) is not ended
    assert fitness["index_ended"] is ended


def test_without_an_easy_pace_it_has_not_ended():
    fitness = sent(schema.TrainingStatus, synthetic(histories.constant()))["fitness"]
    assert fitness["index"] == []
    assert fitness["index_ended"] is False


def test_paces_kept_before_the_endurance_range_still_read():
    kept = {"threshold": 250.0, "vo2max_slow": 214.0, "vo2max_fast": 205.0, "easy": 330.0}
    paces = schema.SuggestionPaces.model_validate(kept)
    assert (paces.endurance_slow, paces.endurance_fast) == (None, None)


GOAL_KEPT_BEFORE_THE_PREPARATION_FACTS = {
    "kind": "10k",
    "distance_m": 10000.0,
    "day": "2026-06-29",
    "days_left": 33,
    "phase": "specific",
    "expected_seconds": 2500.0,
    "low_seconds": 2450.0,
    "high_seconds": 2560.0,
    "target_seconds": None,
    "pace": 250,
    "passages": [],
    "specific_weeks": 6,
    "specific_weeks_left": 4,
    "taper_start_date": "2026-06-22",
    "weeks": [{"start_date": "2026-05-25", "phase": "specific", "is_light": False}],
}


def test_a_goal_kept_before_the_preparation_facts_still_reads():
    goal = schema.SuggestionGoal.model_validate(GOAL_KEPT_BEFORE_THE_PREPARATION_FACTS)
    assert goal.preparation is None
    assert goal.weeks[0].done is None


def test_a_preparation_without_a_run_nor_an_ended_week_is_sent():
    preparation = {
        "start_date": "2026-05-25",
        "longest_run_km": None,
        "longest_run_date": None,
        "weekly_run_km": None,
        "main_sessions_run": 0,
    }
    week = {"start_date": "2026-05-25", "phase": "specific", "is_light": False}
    done = {"run_km": 0.0, "longest_run_km": 0.0, "is_main_session_run": False}
    goal = {
        **GOAL_KEPT_BEFORE_THE_PREPARATION_FACTS,
        "weeks": [{**week, "done": done}, {**week, "start_date": "2026-06-01", "done": None}],
        "preparation": preparation,
    }
    out = sent(schema.SuggestionGoal, goal)
    assert out["preparation"] == preparation
    assert [w["done"] for w in out["weeks"]] == [done, None]


def test_a_field_missing_from_the_schema_is_noticed():
    payload = synthetic(histories.constant(race_days_ago=100))
    payload["balance"]["new_figure"] = 1.0
    with pytest.raises(AssertionError, match="new_figure"):
        sent(schema.TrainingStatus, payload)
