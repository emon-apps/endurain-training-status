"""A planned run as the workout Garmin Connect stores."""

import math
from datetime import date

import pytest

import modules.garmin.workout_utils as garmin_workout_utils
import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_strength_utils as ts_planned_strength_utils
from modules.training_status import strength
from tests.training_status.helpers import activity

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


def lunge(**fields) -> ts_contracts.PlannedExercise:
    """A loaded set on each side, timed and standing for its reps, as `strength.content` plans one."""
    planned = {
        "category": "LUNGE",
        "exercise_name": "BARBELL_REVERSE_LUNGE",
        "sets": 3,
        "reps": 6,
        "seconds": 25,
        "per_side": True,
        "rest_seconds": 90,
        "note": "≈ 6 répétitions",
    }
    return Exercise.model_validate({**planned, **fields})


def test_a_set_with_a_duration_and_reps_is_timed_so_the_watch_goes_on_by_itself():
    (group,) = strength_steps(lunge())

    first, second, rest = group["workoutSteps"]
    expected = ("interval", "BARBELL_REVERSE_LUNGE", "time", 25, "≈ 6 répétitions")
    assert _timed_side(first) == _timed_side(second) == expected
    assert (rest["stepType"]["stepTypeKey"], rest["endConditionValue"]) == ("rest", 90)


def test_a_timed_set_on_one_side_only_is_one_timed_step():
    (step,) = strength_steps(lunge(sets=1, per_side=False))

    assert (step["endCondition"]["conditionTypeKey"], step["endConditionValue"]) == ("time", 25)


def test_a_rest_to_change_sides_sits_between_them_and_the_rest_of_the_last_set_is_still_skipped():
    (group,) = strength_steps(lunge(side_switch_seconds=5))

    assert (group["numberOfIterations"], group["skipLastRestStep"]) == (3, True)
    first, switch, second, rest = group["workoutSteps"]
    assert _timed_side(first) == _timed_side(second)
    assert (switch["stepType"]["stepTypeKey"], switch["endConditionValue"]) == ("rest", 5)
    assert (rest["stepType"]["stepTypeKey"], rest["endConditionValue"]) == ("rest", 90)


def test_a_set_up_rest_comes_before_the_exercise_outside_its_repeat():
    first, setup, group = strength_steps(PLANK, lunge(setup_seconds=15))

    assert first["exerciseName"] == "PLANK"
    assert (setup["stepType"]["stepTypeKey"], setup["endConditionValue"]) == ("rest", 15)
    assert (group["stepType"]["stepTypeKey"], group["numberOfIterations"]) == ("repeat", 3)


def test_steps_are_numbered_in_order_through_the_set_up_and_the_change_of_sides():
    steps = strength_steps(
        lunge(sets=1, side_switch_seconds=5), lunge(setup_seconds=15, side_switch_seconds=5), lunge(setup_seconds=15)
    )

    orders = [(s["stepOrder"], [c["stepOrder"] for c in s.get("workoutSteps", [])]) for s in steps]
    assert orders == [(1, []), (2, []), (3, []), (4, []), (5, [6, 7, 8, 9]), (10, []), (11, [12, 13, 14])]


def todays(slot: str, value: int, equipment: tuple[str, ...], light: bool = False, block: str = "threshold"):
    """Today's session as `strength.content` plans it and as the watch is sent it."""
    content = strength.content(slot, value, equipment, block, light)
    session = {"slot": slot, "is_done": False, **content, "day": DAY.isoformat()}
    suggestion = {"day": DAY.isoformat(), "days": [], "strength": {"sessions": [session]}}
    plan = ts_planned_strength_utils.planned_strength(suggestion, slot, DAY, equipment, "fr")
    assert plan is not None
    return content, plan, garmin_workout_utils.to_strength_workout(plan).to_dict()


def played(steps: list[dict]) -> list[dict]:
    """The steps in the order the watch plays them, each repeat unrolled and its last rest dropped if skipped."""
    out: list[dict] = []
    for step in steps:
        if step["stepType"]["stepTypeKey"] != "repeat":
            out.append(step)
            continue
        for i in range(step["numberOfIterations"]):
            children = played(step["workoutSteps"])
            last = i == step["numberOfIterations"] - 1
            out += children[:-1] if last and step["skipLastRestStep"] else children
    return out


def is_rest(step: dict) -> bool:
    return step["stepType"]["stepTypeKey"] == "rest"


def test_today_s_session_rests_to_set_up_every_exercise_but_the_first():
    _, plan, workout = todays("a", 8, ("barbell",))

    steps = played(workout["workoutSegments"][0]["workoutSteps"])

    names = [s.get("exerciseName") for s in steps]
    firsts = [i for i, name in enumerate(names) if name is not None and name not in names[:i]]
    assert firsts[0] == 0
    assert len(firsts) == len(plan.exercises) + 1, "the calves done in the rests are set up too"
    setups = [steps[i - 1] for i in firsts[1:]]
    assert [(s["stepType"]["stepTypeKey"], s["endConditionValue"]) for s in setups] == [("rest", 15)] * len(setups)
    worked = [s for s in steps if not is_rest(s)]
    assert {s["endCondition"]["conditionTypeKey"] for s in worked} == {"time"}


def _watch_seconds(step: dict) -> int:
    """How long a step of the workout lasts on the watch, a repeat skipping its last rest when it says so."""
    if step["stepType"]["stepTypeKey"] == "repeat":
        children = step["workoutSteps"]
        skipped = children[-1]["endConditionValue"] if step["skipLastRestStep"] else 0
        return step["numberOfIterations"] * sum(_watch_seconds(c) for c in children) - skipped
    assert step["endCondition"]["conditionTypeKey"] == "time", step
    return step["endConditionValue"]


EQUIPMENT_SETS = [
    (),
    *((code,) for code in strength.EQUIPMENT),
    strength.EQUIPMENT,
    ("dumbbells", "bench"),
    ("kettlebell", "gym_ball"),
    ("barbell", "jump_rope"),
]


@pytest.mark.parametrize("equipment", EQUIPMENT_SETS)
def test_a_strength_session_lasts_the_steps_sent_to_the_watch_rounded_up_to_the_minute(equipment):
    for value in range(strength.STRENGTH_TOP + 1):
        for slot in strength.SLOTS:
            for light in (False, True):
                content, _, workout = todays(slot, value, equipment, light)

                sent = sum(_watch_seconds(s) for s in workout["workoutSegments"][0]["workoutSteps"])
                assert content["minutes"] == math.ceil(sent / 60), (value, slot, light)
                assert workout["estimatedDurationInSecs"] == content["minutes"] * 60


@pytest.mark.parametrize("equipment", EQUIPMENT_SETS)
def test_every_session_sent_lasts_20_minutes_at_most(equipment):
    for value in range(strength.STRENGTH_TOP + 1):
        for slot in strength.SLOTS:
            for light in (False, True):
                for block in strength.PLYO_BY_BLOCK:
                    content, _, workout = todays(slot, value, equipment, light, block)

                    sent = sum(_watch_seconds(s) for s in workout["workoutSegments"][0]["workoutSteps"])
                    assert sent <= 20 * 60, (value, slot, light, block)
                    assert content["minutes"] <= 20, (value, slot, light, block)


@pytest.mark.parametrize("equipment", EQUIPMENT_SETS)
def test_every_session_done_as_sent_to_the_watch_is_counted(equipment):
    for value in range(strength.STRENGTH_TOP + 1):
        for slot in strength.SLOTS:
            for light in (False, True):
                for block in strength.PLYO_BY_BLOCK:
                    _, _, workout = todays(slot, value, equipment, light, block)

                    sent = sum(_watch_seconds(s) for s in workout["workoutSegments"][0]["workoutSteps"])
                    done = activity(DAY, 1, sent / 60, sport="strength")
                    assert strength.counted([done], DAY, 1) == [DAY], (value, slot, light, block, sent)


CALF_RAISE = Exercise(
    category="CALF_RAISE",
    exercise_name="SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE",
    sets=2,
    reps=8,
    seconds=40,
    per_side=True,
    rest_seconds=30,
    setup_seconds=15,
    side_switch_seconds=5,
)


def _step(step: dict) -> tuple:
    """What a step is: an exercise and its time, or a rest and its time."""
    return (step.get("exerciseName", "rest"), step["endConditionValue"])


HEAVY_SET = [("BARBELL_REVERSE_LUNGE", 25), ("rest", 5), ("BARBELL_REVERSE_LUNGE", 25)]
CALF_SET = [("rest", 15), ("SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE", 40), ("rest", 5)]
CALF_SET += [("SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE", 40)]


def test_the_calves_follow_each_of_the_first_heavy_sets_then_what_is_left_of_the_rest_then_the_heavy_sets_left():
    first, *left = strength_steps(lunge(sets=3, side_switch_seconds=5, during_rest=CALF_RAISE))

    assert (first["stepType"]["stepTypeKey"], first["numberOfIterations"], first["skipLastRestStep"]) == (
        "repeat",
        2,
        False,
    )
    assert [_step(s) for s in first["workoutSteps"]] == [*HEAVY_SET, *CALF_SET, ("rest", 30)]
    assert [_step(s) for s in left] == HEAVY_SET, "the last heavy set alone, without its rest"


def test_the_calves_of_the_last_heavy_set_are_done_and_only_its_rest_is_skipped():
    (group,) = strength_steps(lunge(sets=2, side_switch_seconds=5, during_rest=CALF_RAISE))

    assert (group["numberOfIterations"], group["skipLastRestStep"]) == (2, True)
    assert [_step(s) for s in group["workoutSteps"]] == [*HEAVY_SET, *CALF_SET, ("rest", 30)]


def test_the_heavy_sets_left_after_the_calves_repeat_with_their_own_rest():
    first, second = strength_steps(lunge(sets=4, side_switch_seconds=5, during_rest=CALF_RAISE))

    assert (first["numberOfIterations"], first["skipLastRestStep"]) == (2, False)
    assert (second["stepType"]["stepTypeKey"], second["numberOfIterations"], second["skipLastRestStep"]) == (
        "repeat",
        2,
        True,
    )
    assert [_step(s) for s in second["workoutSteps"]] == [*HEAVY_SET, ("rest", 90)]


def test_steps_are_numbered_in_order_through_the_calves_done_in_the_rests():
    steps = strength_steps(PLANK, lunge(sets=3, setup_seconds=15, side_switch_seconds=5, during_rest=CALF_RAISE))

    orders = [(s["stepOrder"], [c["stepOrder"] for c in s.get("workoutSteps", [])]) for s in steps]
    assert orders == [(1, []), (2, []), (3, list(range(4, 12))), (12, []), (13, []), (14, [])]


@pytest.mark.parametrize(
    ("value", "equipment", "heavy", "calves", "sets"),
    [
        (0, (), "LUNGE", "SINGLE_LEG_STANDING_CALF_RAISE", 2),
        (6, ("dumbbells",), "DUMBBELL_BULGARIAN_SPLIT_SQUAT", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE", 3),
    ],
)
def test_the_watch_plays_every_set_of_the_calves_when_they_have_as_many_as_the_heavy_exercise(
    value, equipment, heavy, calves, sets
):
    _, _, workout = todays("a", value, equipment)

    steps = played(workout["workoutSegments"][0]["workoutSteps"])

    names = [s.get("exerciseName") for s in steps]
    assert (names.count(heavy), names.count(calves)) == (2 * sets, 2 * sets), "a step a side"
    last_heavy = max(i for i, name in enumerate(names) if name == heavy)
    assert names[last_heavy + 1 :].count(calves) == 2, "the last heavy set has its calves"


@pytest.mark.parametrize(
    ("value", "equipment", "left", "count"),
    [(4, ("dumbbells",), 30, 2), (14, ("heavy_dumbbells",), 70, 3), (14, ("barbell",), 30, 2)],
)
def test_at_least_30_s_of_rest_part_the_calves_from_the_next_heavy_set(value, equipment, left, count):
    _, plan, workout = todays("a", value, equipment)
    (heavy,) = [e for e in plan.exercises if e.during_rest is not None]
    assert heavy.during_rest is not None

    steps = played(workout["workoutSegments"][0]["workoutSteps"])

    after_calves = [
        steps[i + 1]["endConditionValue"]
        for i, s in enumerate(steps[:-2])
        if s.get("exerciseName") == heavy.during_rest.exercise_name
        and is_rest(steps[i + 1])
        and steps[i + 2].get("exerciseName") == heavy.exercise_name
    ]
    assert after_calves == [left] * count
