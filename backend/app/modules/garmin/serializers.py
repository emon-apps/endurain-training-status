"""ORM to schema mapping of the workouts sent to Garmin Connect."""

import modules.garmin.models as garmin_models
import modules.garmin.schema as garmin_schema


def to_read_schema(row: garmin_models.GarminWorkout) -> garmin_schema.SentWorkout:
    """Map a sent workout row to its schema.

    Args:
        row: The stored row.

    Returns:
        The sent workout.
    """
    return garmin_schema.SentWorkout(
        day=row.day,
        workout_id=row.workout_id,
        is_scheduled=row.is_scheduled,
        scheduled_id=row.scheduled_id,
        fingerprint=row.fingerprint,
    )
