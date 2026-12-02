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


def by_pair(plan: ts_contracts.PlannedStrength, exercise_name: str) -> ts_contracts.PlannedExercise:
    return next(e for e in plan.exercises if e.exercise_name == exercise_name)


def test_today_s_session_holds_every_exercise_of_the_page_in_order():
    today = session("a", equipment=("dumbbells",))

    plan = ts_planned_strength_utils.planned_strength(suggestion(today), "a", ["dumbbells"], "fr")

    assert plan is not None
    assert (plan.day, plan.slot, plan.name, plan.minutes) == (TODAY, "a", "Renfo A", today["minutes"])
    expected = [strength.garmin_pair(e, ["dumbbells"]) for b in today["blocks"] for e in b["exercises"]]
    assert [(e.category, e.exercise_name) for e in plan.exercises] == expected
    assert plan.exercises[0] == ts_contracts.PlannedExercise(
        category="WARM_UP",
        exercise_name="FORWARD_AND_BACKWARD_LEG_SWINGS",
        sets=1,
        reps=10,
        per_side=True,
        rest_seconds=0,
        note="par côté",
    )


def test_session_b_is_named_as_the_app_names_it():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("b")), "b", [], "en")

    assert plan is not None
    assert plan.name == "Strength B"


def test_a_session_done_is_not_sent():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("a", done=True)), "a", [], "fr")

    assert plan is None


def test_a_session_given_another_day_is_not_sent():
    later = session("a", day=date(2026, 11, 28))

    assert ts_planned_strength_utils.planned_strength(suggestion(later), "a", [], "fr") is None


def test_a_slot_not_listed_this_week_is_not_sent():
    assert ts_planned_strength_utils.planned_strength(suggestion(session("b")), "a", [], "fr") is None


def test_each_note_says_per_side_then_the_reserve_then_the_hold_in_the_runner_s_language():
    today = suggestion(session("b", equipment=("barbell",)))

    fr = ts_planned_strength_utils.planned_strength(today, "b", ["barbell"], "fr")
    en = ts_planned_strength_utils.planned_strength(today, "b", ["barbell"], "en")

    assert fr is not None and en is not None
    assert by_pair(fr, "AIR_SQUAT").note is None
    assert by_pair(fr, "BARBELL_DEADLIFT").note == "gardez 2 répétitions en réserve"
    assert by_pair(fr, "BARBELL_REVERSE_LUNGE").note == "par côté · gardez 2 répétitions en réserve"
    assert by_pair(fr, "SINGLE_LEG_STANDING_CALF_RAISE").note == "par côté · tenez 3 s en haut"
    assert by_pair(en, "SINGLE_LEG_STANDING_CALF_RAISE").note == "per side · hold 3 s at the top"


def test_the_reserve_is_said_in_the_runner_s_language():
    today = suggestion(session("b", equipment=("barbell",)))

    en = ts_planned_strength_utils.planned_strength(today, "b", ["barbell"], "en")

    assert en is not None
    assert by_pair(en, "BARBELL_DEADLIFT").note == "keep 2 reps in reserve"
    assert by_pair(en, "BARBELL_REVERSE_LUNGE").note == "per side · keep 2 reps in reserve"


def test_each_exercise_keeps_the_rest_the_page_gives_it():
    today = session("b", equipment=("barbell",))

    plan = ts_planned_strength_utils.planned_strength(suggestion(today), "b", ["barbell"], "fr")

    assert plan is not None
    assert [e.rest_seconds for e in plan.exercises] == [
        item["rest_seconds"] for b in today["blocks"] for item in b["exercises"]
    ]
    assert by_pair(plan, "BARBELL_DEADLIFT").rest_seconds == 150
    assert by_pair(plan, "BARBELL_REVERSE_LUNGE").rest_seconds == 90
    assert by_pair(plan, "SINGLE_LEG_STANDING_CALF_RAISE").rest_seconds == 45


def test_an_exercise_done_on_each_side_says_so():
    plan = ts_planned_strength_utils.planned_strength(
        suggestion(session("b", equipment=("barbell",))), "b", ["barbell"], "fr"
    )

    assert plan is not None
    assert by_pair(plan, "SIDE_PLANK").per_side is True
    assert by_pair(plan, "BARBELL_REVERSE_LUNGE").per_side is True
    assert by_pair(plan, "BARBELL_DEADLIFT").per_side is False
    assert by_pair(plan, "AIR_SQUAT").per_side is False


def test_a_plank_is_held_for_a_time_and_counts_no_reps():
    plan = ts_planned_strength_utils.planned_strength(suggestion(session("a")), "a", [], "fr")

    assert plan is not None
    plank = by_pair(plan, "SIDE_PLANK")
    assert (plank.sets, plank.reps, plank.seconds, plank.per_side, plank.rest_seconds, plank.note) == (
        2,
        None,
        30,
        True,
        20,
        "par côté",
    )


def test_the_bench_puts_the_foot_on_it_in_the_hip_raise():
    today = suggestion(session("a", equipment=("bench",)))

    plan = ts_planned_strength_utils.planned_strength(today, "a", ["bench"], "fr")

    assert plan is not None
    assert any(e.exercise_name == "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH" for e in plan.exercises)


@pytest.mark.parametrize("ends", [{"reps": 8, "seconds": 30}, {}])
def test_an_exercise_ends_on_its_reps_or_on_a_duration_never_both_nor_neither(ends):
    with pytest.raises(ValidationError):
        ts_contracts.PlannedExercise(
            category="PLANK", exercise_name="SIDE_PLANK", sets=2, per_side=True, rest_seconds=20, **ends
        )
