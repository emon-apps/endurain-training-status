"""A planned run as the workout Garmin Connect stores."""

from datetime import date

import pytest

import modules.garmin.workout_utils as garmin_workout_utils
import modules.training_status.contracts as ts_contracts

DAY = date(2026, 11, 27)
Step = ts_contracts.PlannedStep


def intervals(
    slow: float | None = 214, fast: float | None = 205, *, until_lap: bool = False
) -> ts_contracts.PlannedRun:
    return ts_contracts.PlannedRun(
        day=DAY,
        kind="quality",
        name="VO2max: 6 × 1 min 30",
        steps=[
            Step(kind="warmup", seconds=1110, until_lap=until_lap),
            ts_contracts.PlannedRepeat(
                times=6,
                steps=[
                    Step(kind="interval", seconds=90, pace_slow=slow, pace_fast=fast),
                    Step(kind="recovery", seconds=90),
                ],
            ),
            Step(kind="cooldown", seconds=600),
        ],
    )


def test_a_session_becomes_warmup_repeat_and_cooldown_with_their_durations():
    workout = garmin_workout_utils.to_running_workout(intervals()).to_dict()

    assert workout["workoutName"] == "VO2max: 6 × 1 min 30"
    assert workout["sportType"]["sportTypeKey"] == "running"
    steps = workout["workoutSegments"][0]["workoutSteps"]
    assert [(s["stepOrder"], s["stepType"]["stepTypeKey"]) for s in steps] == [
        (1, "warmup"),
        (2, "repeat"),
        (5, "cooldown"),
    ]
    assert (steps[0]["endConditionValue"], steps[2]["endConditionValue"]) == (1110, 600)
    repeat = steps[1]
    assert (repeat["numberOfIterations"], repeat["skipLastRestStep"]) == (6, True)
    assert [(s["stepOrder"], s["stepType"]["stepTypeKey"], s["endConditionValue"]) for s in repeat["workoutSteps"]] == [
        (3, "interval", 90),
        (4, "recovery", 90),
    ]
    # warm-up, six repetitions, five recoveries, cool-down
    assert workout["estimatedDurationInSecs"] == 1110 + 6 * 90 + 5 * 90 + 600


def test_a_warmup_ended_by_the_lap_button_has_no_duration_on_the_watch_but_still_counts_in_the_estimate():
    workout = garmin_workout_utils.to_running_workout(intervals(until_lap=True)).to_dict()

    steps = workout["workoutSegments"][0]["workoutSteps"]
    warmup, repeat, cooldown = steps
    assert warmup["stepType"]["stepTypeKey"] == "warmup"
    assert (warmup["endCondition"]["conditionTypeId"], warmup["endCondition"]["conditionTypeKey"]) == (1, "lap.button")
    assert "endConditionValue" not in warmup
    assert [s["endCondition"]["conditionTypeKey"] for s in (*repeat["workoutSteps"], cooldown)] == [
        "time",
        "time",
        "time",
    ]
    assert workout["estimatedDurationInSecs"] == 1110 + 6 * 90 + 5 * 90 + 600


def test_any_step_flagged_until_lap_ends_on_the_lap_button_whatever_its_kind():
    run = ts_contracts.PlannedRun(
        day=DAY, kind="easy", name="Easy run", steps=[Step(kind="run", seconds=1200, until_lap=True)]
    )

    step = garmin_workout_utils.to_running_workout(run).to_dict()["workoutSegments"][0]["workoutSteps"][0]

    assert step["endCondition"]["conditionTypeKey"] == "lap.button"
    assert "endConditionValue" not in step


def test_the_pace_range_is_in_metres_per_second_with_the_slower_pace_first():
    workout = garmin_workout_utils.to_running_workout(intervals()).to_dict()

    rep = workout["workoutSegments"][0]["workoutSteps"][1]["workoutSteps"][0]
    assert rep["targetType"]["workoutTargetTypeKey"] == "pace.zone"
    assert rep["targetValueOne"] == pytest.approx(1000 / 214)
    assert rep["targetValueTwo"] == pytest.approx(1000 / 205)


def test_a_step_run_by_feel_has_no_target():
    workout = garmin_workout_utils.to_running_workout(intervals(None, None)).to_dict()

    rep = workout["workoutSegments"][0]["workoutSteps"][1]["workoutSteps"][0]
    assert rep["targetType"]["workoutTargetTypeKey"] == "no.target"
    assert "targetValueOne" not in rep


def test_a_long_run_ends_on_its_distance():
    run = ts_contracts.PlannedRun(day=DAY, kind="long", name="Easy long run", steps=[Step(kind="run", metres=12500)])

    step = garmin_workout_utils.to_running_workout(run).to_dict()["workoutSegments"][0]["workoutSteps"][0]

    assert step["endCondition"]["conditionTypeKey"] == "distance"
    assert step["endConditionValue"] == 12500


def test_a_long_run_with_blocks_runs_easy_by_time_then_the_blocks_then_easy_to_its_distance():
    run = ts_contracts.PlannedRun(
        day=DAY,
        kind="long",
        name="Long run: 3 × 15 min at marathon pace",
        steps=[
            Step(kind="run", seconds=1800),
            ts_contracts.PlannedRepeat(
                times=3,
                steps=[
                    Step(kind="interval", seconds=900, pace_slow=262, pace_fast=250),
                    Step(kind="recovery", seconds=180),
                ],
            ),
            Step(kind="run", metres=5400),
        ],
    )

    steps = garmin_workout_utils.to_running_workout(run).to_dict()["workoutSegments"][0]["workoutSteps"]

    assert [(s["stepOrder"], s["stepType"]["stepTypeKey"]) for s in steps] == [
        (1, "interval"),
        (2, "repeat"),
        (5, "interval"),
    ]
    lead, repeat, tail = steps
    assert (lead["endCondition"]["conditionTypeKey"], lead["endConditionValue"]) == ("time", 1800)
    assert lead["targetType"]["workoutTargetTypeKey"] == "no.target"
    assert (repeat["numberOfIterations"], repeat["skipLastRestStep"]) == (3, True)
    block = repeat["workoutSteps"][0]
    assert block["targetType"]["workoutTargetTypeKey"] == "pace.zone"
    assert (block["targetValueOne"], block["targetValueTwo"]) == (pytest.approx(1000 / 262), pytest.approx(1000 / 250))
    assert (tail["endCondition"]["conditionTypeKey"], tail["endConditionValue"]) == ("distance", 5400)
    assert tail["targetType"]["workoutTargetTypeKey"] == "no.target"


def test_the_fingerprint_follows_the_content():
    assert garmin_workout_utils.fingerprint(intervals()) == garmin_workout_utils.fingerprint(intervals())
    assert garmin_workout_utils.fingerprint(intervals()) != garmin_workout_utils.fingerprint(intervals(215, 205))


def test_a_run_renamed_alone_has_another_fingerprint():
    renamed = intervals().model_copy(update={"name": "VMA : 6 × 1 min 30"})

    assert garmin_workout_utils.fingerprint(renamed) != garmin_workout_utils.fingerprint(intervals())


def test_a_warmup_without_a_duration_is_refused_rather_than_sent_empty():
    run = ts_contracts.PlannedRun(day=DAY, kind="easy", name="Easy run", steps=[Step(kind="warmup", metres=1000)])
    with pytest.raises(ValueError, match="needs a duration"):
        garmin_workout_utils.to_running_workout(run)


Exercise = ts_contracts.PlannedExercise


def lifting(*exercises: ts_contracts.PlannedExercise) -> ts_contracts.PlannedStrength:
    return ts_contracts.PlannedStrength(day=DAY, slot="a", name="Renfo A", minutes=40, exercises=list(exercises))


SWINGS = Exercise(
    category="WARM_UP",
    exercise_name="FORWARD_AND_BACKWARD_LEG_SWINGS",
    sets=1,
    reps=10,
    per_side=True,
    rest_seconds=0,
    note="par côté",
)
ROPE = Exercise(category="CARDIO", exercise_name="JUMP_ROPE", sets=2, seconds=60, per_side=False, rest_seconds=0)
DEADLIFT = Exercise(
    category="DEADLIFT",
    exercise_name="BARBELL_DEADLIFT",
    sets=3,
    reps=6,
    per_side=False,
    rest_seconds=150,
    note="gardez 2 répétitions en réserve",
)
PLANK = Exercise(category="PLANK", exercise_name="PLANK", sets=1, seconds=30, per_side=False, rest_seconds=20)
SIDE_PLANK = Exercise(
    category="PLANK", exercise_name="SIDE_PLANK", sets=2, seconds=30, per_side=True, rest_seconds=20, note="par côté"
)


def strength_steps(*exercises: ts_contracts.PlannedExercise) -> list[dict]:
    return garmin_workout_utils.to_strength_workout(lifting(*exercises)).to_dict()["workoutSegments"][0]["workoutSteps"]


def test_a_strength_session_is_a_strength_workout_named_and_timed_as_the_app_shows_it():
    workout = garmin_workout_utils.to_strength_workout(lifting(SWINGS, DEADLIFT)).to_dict()

    assert workout["workoutName"] == "Renfo A"
    assert workout["sportType"]["sportTypeKey"] == "strength_training"
    assert workout["estimatedDurationInSecs"] == 40 * 60
    (segment,) = workout["workoutSegments"]
    assert segment["sportType"] == {"sportTypeId": 5, "sportTypeKey": "strength_training"}


def test_a_single_set_without_rest_is_the_exercise_step_alone():
    (step,) = strength_steps(SWINGS)

    assert (step["stepOrder"], step["stepType"]["stepTypeKey"]) == (1, "interval")
    assert (step["category"], step["exerciseName"]) == ("WARM_UP", "FORWARD_AND_BACKWARD_LEG_SWINGS")
    assert (step["endCondition"]["conditionTypeKey"], step["endConditionValue"]) == ("reps", 10)
    assert step["description"] == "par côté"


def test_a_single_set_with_a_rest_is_still_the_exercise_step_alone():
    (step,) = strength_steps(PLANK)

    assert (step["stepType"]["stepTypeKey"], step["endCondition"]["conditionTypeKey"]) == ("interval", "time")
    assert step["endConditionValue"] == 30
    assert "description" not in step


def test_several_sets_repeat_the_exercise_and_its_rest_skipping_the_last_rest():
    (group,) = strength_steps(DEADLIFT)

    assert (group["stepType"]["stepTypeKey"], group["numberOfIterations"], group["skipLastRestStep"]) == (
        "repeat",
        3,
        True,
    )
    exercise, rest = group["workoutSteps"]
    assert (exercise["exerciseName"], exercise["endConditionValue"]) == ("BARBELL_DEADLIFT", 6)
    assert exercise["description"] == "gardez 2 répétitions en réserve"
    assert (rest["stepType"]["stepTypeKey"], rest["endCondition"]["conditionTypeKey"]) == ("rest", "time")
    assert rest["endConditionValue"] == 150


def test_several_sets_without_rest_repeat_the_exercise_alone():
    (group,) = strength_steps(ROPE)

    assert (group["stepType"]["stepTypeKey"], group["numberOfIterations"], group["skipLastRestStep"]) == (
        "repeat",
        2,
        False,
    )
    (exercise,) = group["workoutSteps"]
    assert (exercise["exerciseName"], exercise["endCondition"]["conditionTypeKey"]) == ("JUMP_ROPE", "time")
    assert exercise["endConditionValue"] == 60


def _timed_side(step: dict) -> tuple:
    return (
        step["stepType"]["stepTypeKey"],
        step["exerciseName"],
        step["endCondition"]["conditionTypeKey"],
        step["endConditionValue"],
        step["description"],
    )


def test_a_set_held_on_each_side_is_both_sides_in_a_row_then_the_rest():
    (group,) = strength_steps(SIDE_PLANK)

    assert (group["stepType"]["stepTypeKey"], group["numberOfIterations"], group["skipLastRestStep"]) == (
        "repeat",
        2,
        True,
    )
    first, second, rest = group["workoutSteps"]
    assert _timed_side(first) == _timed_side(second) == ("interval", "SIDE_PLANK", "time", 30, "par côté")
    assert (rest["stepType"]["stepTypeKey"], rest["endConditionValue"]) == ("rest", 20)


def test_a_single_set_held_on_each_side_is_both_sides_in_a_row_without_a_repeat():
    steps = strength_steps(SIDE_PLANK.model_copy(update={"sets": 1}))

    assert [_timed_side(s) for s in steps] == [("interval", "SIDE_PLANK", "time", 30, "par côté")] * 2
    assert [s["stepOrder"] for s in steps] == [1, 2]


def test_a_set_counted_in_reps_on_each_side_stays_one_step():
    (group,) = strength_steps(SWINGS.model_copy(update={"sets": 2, "rest_seconds": 15}))

    exercise, rest = group["workoutSteps"]
    assert (exercise["endCondition"]["conditionTypeKey"], exercise["endConditionValue"]) == ("reps", 10)
    assert rest["stepType"]["stepTypeKey"] == "rest"


def test_strength_steps_are_numbered_in_order_through_the_repeats():
    steps = strength_steps(SWINGS, DEADLIFT, ROPE, PLANK, SIDE_PLANK.model_copy(update={"sets": 1}), SIDE_PLANK)

    orders = [(s["stepOrder"], [c["stepOrder"] for c in s.get("workoutSteps", [])]) for s in steps]
    assert orders == [(1, []), (2, [3, 4]), (5, [6]), (7, []), (8, []), (9, []), (10, [11, 12, 13])]
