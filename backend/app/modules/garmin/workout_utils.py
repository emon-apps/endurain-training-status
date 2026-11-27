"""Build the Garmin Connect workout of a planned run."""

import hashlib

from garminconnect import workout as garmin_workout

import modules.training_status.contracts as ts_contracts


def fingerprint(run: ts_contracts.PlannedRun) -> str:
    """Digest of a planned run, to tell whether the workout sent for its day still matches it.

    Args:
        run: The planned run.

    Returns:
        A hex SHA-256 of the run's content.
    """
    return hashlib.sha256(run.model_dump_json().encode()).hexdigest()


def _target(step: ts_contracts.PlannedStep) -> garmin_workout.PaceTarget | None:
    if step.pace_slow is None or step.pace_fast is None:
        return None
    # Garmin takes speeds in m/s, the slower one as the lower limit.
    return garmin_workout.PaceTarget(lower_limit=1000 / step.pace_slow, upper_limit=1000 / step.pace_fast)


def _duration(step: ts_contracts.PlannedStep) -> int:
    if step.seconds is None:
        raise ValueError(f"a {step.kind} step without a distance needs a duration")
    return step.seconds


def _step(step: ts_contracts.PlannedStep, order: int) -> garmin_workout.ExecutableStep:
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
