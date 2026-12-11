"""ORM to schema mapping of the workouts sent to Garmin Connect."""

import modules.garmin.constants as garmin_constants
import modules.garmin.models as garmin_models
import modules.garmin.schema as garmin_schema


def to_read_schema(row: garmin_models.GarminWorkout) -> garmin_schema.SentWorkout:
    """Map a sent workout row to its schema.

    Args:
        row: The stored row.

    Returns:
        The sent workout.
    """
    # Validated from a mapping: the column holds a plain string the schema narrows to a kind.
    return garmin_schema.SentWorkout.model_validate(
        {
            "id": row.id,
            "day": row.day,
            "kind": row.kind,
            "workout_id": row.workout_id,
            "is_scheduled": row.is_scheduled,
            "scheduled_id": row.scheduled_id,
            "fingerprint": row.fingerprint,
        }
    )


def to_api_read(
    sent: garmin_schema.SentWorkout, state: garmin_constants.SentWorkoutState
) -> garmin_schema.SentWorkoutRead:
    """Map a sent workout to what a client reads of it.

    Args:
        sent: The sent workout.
        state: Whether it still holds the session planned.

    Returns:
        The workout as the API returns it.
    """
    return garmin_schema.SentWorkoutRead(id=sent.id, date=sent.day, kind=sent.kind, state=state)
