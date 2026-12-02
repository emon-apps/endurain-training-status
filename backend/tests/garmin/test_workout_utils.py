"""A planned run as the workout Garmin Connect stores."""

from datetime import date

import pytest

import modules.garmin.workout_utils as garmin_workout_utils
import modules.training_status.contracts as ts_contracts

DAY = date(2026, 11, 27)
Step = ts_contracts.PlannedStep


def intervals(slow: float | None = 214, fast: float | None = 205) -> ts_contracts.PlannedRun:
    return ts_contracts.PlannedRun(
        day=DAY,
        kind="quality",
        name="VO2max: 6 × 1 min 30",
        steps=[
            Step(kind="warmup", seconds=1110),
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
