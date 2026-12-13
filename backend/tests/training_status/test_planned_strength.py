"""The day's strength session as the exercises a watch can guide, named after its title in the app."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_strength_utils as ts_planned_strength_utils
from modules.training_status import strength

TODAY = date(2026, 11, 27)


def session(slot: str = "a", *, equipment: tuple[str, ...] = (), day: date = TODAY, done: bool = False) -> dict:
    content = strength.content(slot, 8, equipment, "threshold", False)
    return {"slot": slot, "is_done": done, **content, "day": day.isoformat()}


def suggestion(*sessions: dict[str, Any]) -> dict[str, Any]:
    return {"day": TODAY.isoformat(), "days": [], "strength": {"sessions": list(sessions)}}


def every_exercise(plan: ts_contracts.PlannedStrength) -> list[ts_contracts.PlannedExercise]:
    return [x for e in plan.exercises for x in ([e] if e.during_rest is None else [e, e.during_rest])]


def by_pair(plan: ts_contracts.PlannedStrength, exercise_name: str) -> ts_contracts.PlannedExercise:
    return next(e for e in every_exercise(plan) if e.exercise_name == exercise_name)


def test_today_s_session_holds_every_exercise_of_the_page_in_order():
    today = session("a", equipment=("dumbbells",))

    plan = ts_planned_strength_utils.planned_strength(suggestion(today), "a", TODAY, ["dumbbells"], "fr")

    assert plan is not None
    assert (plan.day, plan.slot, plan.name, plan.minutes) == (TODAY, "a", "Renfo A", today["minutes"])
    expected = [strength.garmin_pair(e, ["dumbbells"]) for b in today["blocks"] for e in b["exercises"]]
    assert [(e.category, e.exercise_name) for e in plan.exercises] == expected
    assert plan.exercises[0] == ts_contracts.PlannedExercise(
        category="PLYO",
        exercise_name="BODY_WEIGHT_JUMP_SQUAT",
        sets=3,
        reps=10,
        seconds=20,
        per_side=False,
        rest_seconds=30,
        note="≈ 10 répétitions",
    )


def test_session_b_is_named_as_the_app_names_it():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("b")), "b", TODAY, [], "en")

    assert plan is not None
    assert plan.name == "Strength B"


def test_a_session_done_is_not_sent():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("a", done=True)), "a", TODAY, [], "fr")

    assert plan is None


def test_a_session_given_another_day_is_not_sent_for_this_one():
    later = session("a", day=date(2026, 11, 28))

    assert ts_planned_strength_utils.planned_strength(suggestion(later), "a", TODAY, [], "fr") is None


def test_a_session_to_come_is_sent_for_its_own_day():
    later = session("a", day=date(2026, 11, 28))

    plan = ts_planned_strength_utils.planned_strength(suggestion(later), "a", date(2026, 11, 28), [], "fr")

    assert plan is not None
    assert (plan.day, plan.slot, plan.name) == (date(2026, 11, 28), "a", "Renfo A")


def test_a_slot_not_listed_this_week_is_not_sent():
    assert ts_planned_strength_utils.planned_strength(suggestion(session("b")), "a", TODAY, [], "fr") is None


def test_each_note_says_the_reps_then_the_reserve_then_the_hold_in_the_runner_s_language():
    today = suggestion(session("b", equipment=("barbell",)))

    fr = ts_planned_strength_utils.planned_strength(today, "b", TODAY, ["barbell"], "fr")
    en = ts_planned_strength_utils.planned_strength(today, "b", TODAY, ["barbell"], "en")

    assert fr is not None and en is not None
    assert by_pair(fr, "BODY_WEIGHT_JUMP_SQUAT").note == "≈ 10 répétitions"
    assert by_pair(fr, "BARBELL_DEADLIFT").note == "≈ 6 répétitions · gardez 2 répétitions en réserve"
    assert by_pair(fr, "SINGLE_LEG_STANDING_CALF_RAISE").note == "≈ 15 répétitions · tenez 3 s en haut"
    assert by_pair(en, "SINGLE_LEG_STANDING_CALF_RAISE").note == "≈ 15 reps · hold 3 s at the top"


def test_the_kettlebell_swing_says_its_reps_alone():
    today = suggestion(session("b", equipment=("kettlebell",)))

    plan = ts_planned_strength_utils.planned_strength(today, "b", TODAY, ["kettlebell"], "fr")

    assert plan is not None
    swing = by_pair(plan, "KETTLEBELL_SWING")
    assert (swing.category, swing.per_side, swing.note) == ("HIP_RAISE", False, "≈ 15 répétitions")


def test_a_session_planned_with_reps_alone_still_says_per_side():
    old = session("a", equipment=("barbell",))
    for b in old["blocks"]:
        for e in b["exercises"]:
            if e["reps"] is not None:
                e["seconds"] = None

    plan = ts_planned_strength_utils.planned_strength(suggestion(old), "a", TODAY, ["barbell"], "fr")

    assert plan is not None
    lunge = by_pair(plan, "BARBELL_SPLIT_SQUAT")
    assert (lunge.reps, lunge.seconds) == (6, None)
    assert lunge.note == "par côté · gardez 2 répétitions en réserve"


def test_the_reserve_is_said_in_the_runner_s_language():
    today = suggestion(session("b", equipment=("barbell",)))

    en = ts_planned_strength_utils.planned_strength(today, "b", TODAY, ["barbell"], "en")

    assert en is not None
    assert by_pair(en, "BARBELL_DEADLIFT").note == "≈ 6 reps · keep 2 reps in reserve"


def test_each_exercise_keeps_the_rest_the_page_gives_it():
    today = session("b", equipment=("barbell",))

    plan = ts_planned_strength_utils.planned_strength(suggestion(today), "b", TODAY, ["barbell"], "fr")

    assert plan is not None
    assert [e.rest_seconds for e in plan.exercises] == [
        item["rest_seconds"] for b in today["blocks"] for item in b["exercises"]
    ]
    assert by_pair(plan, "BARBELL_DEADLIFT").rest_seconds == 150
    assert by_pair(plan, "BODY_WEIGHT_JUMP_SQUAT").rest_seconds == 30
    assert by_pair(plan, "SINGLE_LEG_STANDING_CALF_RAISE").rest_seconds == 30


def test_an_exercise_done_on_each_side_says_so():
    plan = ts_planned_strength_utils.planned_strength(
        suggestion(session("b", equipment=("barbell",))), "b", TODAY, ["barbell"], "fr"
    )

    assert plan is not None
    assert by_pair(plan, "SIDE_PLANK").per_side is True
    assert by_pair(plan, "SINGLE_LEG_STANDING_CALF_RAISE").per_side is True
    assert by_pair(plan, "BARBELL_DEADLIFT").per_side is False
    assert by_pair(plan, "BODY_WEIGHT_JUMP_SQUAT").per_side is False


def test_a_plank_is_held_for_a_time_and_counts_no_reps():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("a")), "a", TODAY, [], "fr")

    assert plan is not None
    plank = by_pair(plan, "SIDE_PLANK")
    assert (plank.sets, plank.reps, plank.seconds, plank.per_side, plank.rest_seconds, plank.note) == (
        1,
        None,
        30,
        True,
        0,
        None,
    )


def test_the_mountain_climber_is_done_for_a_time_with_no_note():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("b")), "b", TODAY, [], "fr")

    assert plan is not None
    climber = by_pair(plan, "MOUNTAIN_CLIMBER")
    assert (climber.category, climber.sets, climber.reps, climber.seconds, climber.per_side, climber.note) == (
        "PLANK",
        1,
        None,
        30,
        False,
        None,
    )


def test_every_exercise_but_the_first_gives_time_to_set_it_up():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("a")), "a", TODAY, [], "fr")

    assert plan is not None
    assert [e.setup_seconds for e in plan.exercises] == [0] + [15] * (len(plan.exercises) - 1)
    assert [e.during_rest.setup_seconds for e in plan.exercises if e.during_rest is not None] == [15]


def test_the_heavy_exercise_carries_the_calves_done_in_its_rests_with_what_is_left_of_the_rest():
    content = strength.content("a", 14, ("heavy_dumbbells",), "threshold", False)
    today = {"slot": "a", "is_done": False, **content, "day": TODAY.isoformat()}

    plan = ts_planned_strength_utils.planned_strength(suggestion(today), "a", TODAY, ["heavy_dumbbells"], "fr")

    assert plan is not None
    (heavy,) = [e for e in plan.exercises if e.during_rest is not None]
    assert (heavy.exercise_name, heavy.sets, heavy.rest_seconds) == ("DUMBBELL_BULGARIAN_SPLIT_SQUAT", 4, 150)
    assert heavy.during_rest == ts_contracts.PlannedExercise(
        category="CALF_RAISE",
        exercise_name="SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE",
        sets=3,
        reps=6,
        seconds=30,
        per_side=True,
        rest_seconds=70,
        note="≈ 6 répétitions · tenez 3 s en haut",
        setup_seconds=15,
        side_switch_seconds=5,
    )
    assert "CALF_RAISE" not in [e.category for e in plan.exercises]


def test_only_a_loaded_exercise_done_on_each_side_gives_time_to_change_sides():
    a = ts_planned_strength_utils.planned_strength(
        suggestion(session("a", equipment=("barbell",))), "a", TODAY, ["barbell"], "fr"
    )
    b = ts_planned_strength_utils.planned_strength(
        suggestion(session("b", equipment=("barbell",))), "b", TODAY, ["barbell"], "fr"
    )

    assert a is not None and b is not None
    assert by_pair(a, "BARBELL_SPLIT_SQUAT").side_switch_seconds == 5
    assert by_pair(b, "BARBELL_DEADLIFT").side_switch_seconds == 0
    assert by_pair(a, "SINGLE_LEG_STANDING_CALF_RAISE").side_switch_seconds == 0
    dumbbells = ts_planned_strength_utils.planned_strength(
        suggestion(session("a", equipment=("dumbbells",))), "a", TODAY, ["dumbbells"], "fr"
    )
    assert dumbbells is not None
    assert by_pair(dumbbells, "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE").side_switch_seconds == 5
    assert by_pair(a, "SIDE_PLANK").side_switch_seconds == 0


def test_the_bench_puts_the_foot_on_it_in_the_hip_raise():
    today = suggestion(session("b", equipment=("bench",)))

    plan = ts_planned_strength_utils.planned_strength(today, "b", TODAY, ["bench"], "fr")

    assert plan is not None
    assert any(e.exercise_name == "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH" for e in plan.exercises)


def test_an_exercise_ends_on_a_duration_or_on_its_reps_never_on_neither():
    with pytest.raises(ValidationError):
        ts_contracts.PlannedExercise(
            category="PLANK", exercise_name="SIDE_PLANK", sets=2, per_side=True, rest_seconds=20
        )


@pytest.mark.parametrize("ends", [{"reps": 8, "seconds": 35}, {"seconds": 30}, {"reps": 8}])
def test_an_exercise_with_a_duration_its_reps_or_both_is_valid(ends):
    ts_contracts.PlannedExercise(
        category="CORE", exercise_name="DEAD_BUG", sets=2, per_side=True, rest_seconds=20, **ends
    )


def test_a_send_request_queued_with_reps_alone_still_reads():
    queued = {
        "category": "DEADLIFT",
        "exercise_name": "BARBELL_DEADLIFT",
        "sets": 3,
        "reps": 6,
        "seconds": None,
        "per_side": False,
        "rest_seconds": 150,
        "note": "gardez 2 répétitions en réserve",
    }

    exercise = ts_contracts.PlannedExercise.model_validate(queued)

    assert (exercise.reps, exercise.seconds, exercise.setup_seconds, exercise.side_switch_seconds) == (6, None, 0, 0)
    assert exercise.during_rest is None


def test_an_exercise_done_in_the_rests_never_has_more_sets_than_the_one_it_rests_in():
    calf = {
        "category": "CALF_RAISE",
        "exercise_name": "SINGLE_LEG_STANDING_CALF_RAISE",
        "sets": 3,
        "seconds": 75,
        "per_side": True,
        "rest_seconds": 30,
    }
    deadlift = {
        "category": "DEADLIFT",
        "exercise_name": "BARBELL_DEADLIFT",
        "sets": 3,
        "seconds": 25,
        "per_side": False,
        "rest_seconds": 150,
        "during_rest": calf,
    }

    assert ts_contracts.PlannedExercise.model_validate(deadlift).during_rest is not None
    with pytest.raises(ValidationError, match="no more sets"):
        ts_contracts.PlannedExercise.model_validate({**deadlift, "sets": 2})
