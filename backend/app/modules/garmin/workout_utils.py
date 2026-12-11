"""Build the Garmin Connect workout of a planned run or strength session."""

import hashlib

from garminconnect import workout as garmin_workout

import modules.garmin.constants as garmin_constants
import modules.garmin.schema as garmin_schema
import modules.training_status.contracts as ts_contracts


def fingerprint(planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength) -> str:
    """Digest of a planned run or strength session, to tell whether the workout sent for it still matches it.

    Args:
        planned: The planned run or strength session.

    Returns:
        A hex SHA-256 of its content.
    """
    return hashlib.sha256(planned.model_dump_json().encode()).hexdigest()


def kind(planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength) -> garmin_constants.WorkoutKind:
    """Name what a workout holds, so a run and the two strength sessions of a day each keep their own workout.

    Args:
        planned: The planned run or strength session.

    Returns:
        ``run``, ``strength_a`` or ``strength_b``.
    """
    if isinstance(planned, ts_contracts.PlannedRun):
        return "run"
    return "strength_a" if planned.slot == "a" else "strength_b"


def is_current(
    sent: garmin_schema.SentWorkout, planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength
) -> bool:
    """Whether the calendar already holds this very session, so sending it again would change nothing.

    Args:
        sent: The workout sent for the session's day and kind.
        planned: The session planned for that day and kind now.

    Returns:
        Whether the workout was put on the calendar and was built from this session.
    """
    return sent.is_scheduled and sent.fingerprint == fingerprint(planned)


def is_done(sent: garmin_schema.SentWorkout, week: ts_contracts.SessionsToSunday) -> bool:
    """Whether the session a workout was sent for is already done that very day: its day's run, or its strength session.

    A strength session done another day leaves the workout sent on its own day standing on Garmin, so it stays listed
    for its removal.

    Args:
        sent: The workout sent.
        week: The week from today to Sunday.

    Returns:
        Whether it is done.
    """
    if sent.kind == "run":
        return sent.day in week.run_days_done
    return (sent.kind.removeprefix("strength_"), sent.day) in week.strength_done


def state(
    sent: garmin_schema.SentWorkout, week: ts_contracts.SessionsToSunday | None
) -> garmin_constants.SentWorkoutState:
    """Tell whether a workout sent still holds the session the plan gives its day and kind.

    Args:
        sent: The workout sent.
        week: The week from today to Sunday, or None when nothing is suggested.

    Returns:
        ``current`` when it is on the calendar and built from that session, ``outdated`` otherwise, including when
        the day holds no such session any more.
    """
    planned = next((p for p in week.planned if p.day == sent.day and kind(p) == sent.kind), None) if week else None
    return "current" if planned is not None and is_current(sent, planned) else "outdated"


def _target(step: ts_contracts.PlannedStep) -> garmin_workout.PaceTarget | None:
    if step.pace_slow is None or step.pace_fast is None:
        return None
    # Garmin takes speeds in m/s, the slower one as the lower limit.
    return garmin_workout.PaceTarget(lower_limit=1000 / step.pace_slow, upper_limit=1000 / step.pace_fast)


def _duration(step: ts_contracts.PlannedStep) -> int:
    if step.seconds is None:
        raise ValueError(f"a {step.kind} step without a distance needs a duration")
    return step.seconds


_LAP_BUTTON = {
    "conditionTypeId": garmin_workout.ConditionType.LAP_BUTTON,
    "conditionTypeKey": "lap.button",
    "displayOrder": 1,
    "displayable": True,
}


def _step(step: ts_contracts.PlannedStep, order: int) -> garmin_workout.ExecutableStep:
    built = _timed_step(step, order)
    if step.until_lap:
        # `to_dict` drops None, so the step goes up without a value to end on.
        return built.model_copy(update={"endCondition": _LAP_BUTTON, "endConditionValue": None})
    return built


def _timed_step(step: ts_contracts.PlannedStep, order: int) -> garmin_workout.ExecutableStep:
    if step.kind == "warmup":
        return garmin_workout.create_warmup_step(_duration(step), order)
    if step.kind == "cooldown":
        return garmin_workout.create_cooldown_step(_duration(step), order)
    if step.kind == "recovery":
        return garmin_workout.create_recovery_step(_duration(step), order)
    if step.metres is not None:
        return garmin_workout.create_targeted_distance_interval_step(step.metres, order, _target(step))
    return garmin_workout.create_targeted_interval_step(_duration(step), order, _target(step))


def _seconds(step: ts_contracts.PlannedStep | ts_contracts.PlannedRepeat) -> int:
    if isinstance(step, ts_contracts.PlannedRepeat):
        last = step.steps[-1]
        skipped = _seconds(last) if len(step.steps) > 1 and last.kind == "recovery" else 0
        return step.times * sum(_seconds(s) for s in step.steps) - skipped
    return step.seconds or 0


def to_running_workout(run: ts_contracts.PlannedRun) -> garmin_workout.RunningWorkout:
    """Build the Garmin Connect running workout of a planned run.

    Steps are numbered in order through the repeats, as Garmin Connect numbers them. The recovery after the
    last repetition is skipped.

    Args:
        run: The planned run.

    Returns:
        The workout, ready to upload.
    """
    order = 0
    steps: list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup] = []
    for item in run.steps:
        order += 1
        if isinstance(item, ts_contracts.PlannedRepeat):
            group_order = order
            children: list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup] = []
            for child in item.steps:
                order += 1
                children.append(_step(child, order))
            steps.append(
                garmin_workout.create_repeat_group(item.times, children, group_order, skip_last_rest_step=True)
            )
        else:
            steps.append(_step(item, order))
    return garmin_workout.RunningWorkout(
        workoutName=run.name,
        estimatedDurationInSecs=sum(_seconds(s) for s in run.steps),
        workoutSegments=[
            garmin_workout.WorkoutSegment(
                segmentOrder=1, sportType={"sportTypeId": 1, "sportTypeKey": "running"}, workoutSteps=steps
            )
        ],
    )


def _exercise_steps(item: ts_contracts.PlannedExercise, order: int) -> list[garmin_workout.ExecutableStep]:
    if item.seconds is not None:
        # A watch counts no reps on a timed step: each side is a step of its own, or it would rest after the first.
        steps = [
            garmin_workout.create_strength_timed_step(
                item.category, order, item.seconds, exercise_name=item.exercise_name, description=item.note
            )
        ]
        if item.per_side:
            if item.side_switch_seconds:
                steps.append(garmin_workout.create_strength_rest_step(item.side_switch_seconds, order + len(steps)))
            steps.append(
                garmin_workout.create_strength_timed_step(
                    item.category,
                    order + len(steps),
                    item.seconds,
                    exercise_name=item.exercise_name,
                    description=item.note,
                )
            )
        return steps
    if item.reps is not None:
        return [
            garmin_workout.create_strength_exercise_step(
                item.category, order, item.reps, exercise_name=item.exercise_name, description=item.note
            )
        ]
    raise ValueError(f"{item.exercise_name} needs a duration or reps")


def _set_steps(
    item: ts_contracts.PlannedExercise, during: ts_contracts.PlannedExercise | None, order: int
) -> list[garmin_workout.ExecutableStep]:
    steps = _exercise_steps(item, order)
    if during is not None:
        if during.setup_seconds:
            steps.append(garmin_workout.create_strength_rest_step(during.setup_seconds, order + len(steps)))
        steps += _exercise_steps(during, order + len(steps))
    return steps


def _sets(
    item: ts_contracts.PlannedExercise,
    times: int,
    during: ts_contracts.PlannedExercise | None,
    rest: int,
    last: bool,
    order: int,
) -> tuple[list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup], int]:
    """`times` sets of an exercise, numbered from after `order`, and the last order they take.

    last: whether the last of these sets is the last of the exercise, whose rest is skipped.
    """
    if times == 1:
        steps: list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup] = [*_set_steps(item, during, order + 1)]
        if rest and not last:
            steps.append(garmin_workout.create_strength_rest_step(rest, order + 1 + len(steps)))
        return steps, order + len(steps)
    group_order = order + 1
    children: list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup] = [
        *_set_steps(item, during, group_order + 1)
    ]
    order = group_order + len(children)
    if rest:
        order += 1
        children.append(garmin_workout.create_strength_rest_step(rest, order))
    group = garmin_workout.create_repeat_group(times, children, group_order, skip_last_rest_step=bool(rest) and last)
    return [group], order


def to_strength_workout(plan: ts_contracts.PlannedStrength) -> garmin_workout.StrengthWorkout:
    """Build the Garmin Connect strength workout of a planned session.

    A set with a duration is a timed step, so the watch moves on by itself; on each side it is two timed steps,
    with the rest between the sides if any. A set with reps alone waits for the lap button. An exercise of one set
    is its steps alone; one of several sets repeats the steps and the rest, and the rest after the last set is
    skipped. A rest of 0 s is no step at all, and a repeat without one skips nothing. The set-up rest of an
    exercise comes before it, outside its repeat. An exercise done in the rests of another follows each of the
    first sets of it, after its own set-up rest and before its own rest, which takes the place of the other's;
    the other's remaining sets repeat with their own rest. Steps are numbered in order through the repeats.

    Args:
        plan: The planned session.

    Returns:
        The workout, ready to upload, lasting as long as the app says.
    """
    order = 0
    steps: list[garmin_workout.ExecutableStep | garmin_workout.RepeatGroup] = []
    for item in plan.exercises:
        if item.setup_seconds:
            order += 1
            steps.append(garmin_workout.create_strength_rest_step(item.setup_seconds, order))
        shared = 0
        if (during := item.during_rest) is not None:
            shared = during.sets
            built, order = _sets(item, shared, during, during.rest_seconds, shared == item.sets, order)
            steps += built
        if item.sets > shared:
            built, order = _sets(item, item.sets - shared, None, item.rest_seconds, True, order)
            steps += built
    return garmin_workout.StrengthWorkout(
        workoutName=plan.name,
        estimatedDurationInSecs=plan.minutes * 60,
        workoutSegments=[
            garmin_workout.WorkoutSegment(
                segmentOrder=1, sportType={"sportTypeId": 5, "sportTypeKey": "strength_training"}, workoutSteps=steps
            )
        ],
    )
