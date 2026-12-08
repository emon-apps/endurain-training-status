"""Activity laps CRUD operations."""

import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import modules.activities.activity_laps.contracts as activity_laps_contracts
import modules.activities.activity_laps.models as activity_laps_models
import modules.activities.activity_laps.schema as activity_laps_schema
import modules.activities.activity_laps.serializers as activity_laps_serializers


def get_activity_laps(
    activity_id: uuid.UUID,
    db: Session,
    *,
    page_number: int = 1,
    num_records: int = 200,
) -> list[activity_laps_schema.ActivityLapsRead]:
    """Retrieve one page of an activity's laps, in recorded order.

    Performs no access check: whether the caller may read these rows is decided
    by :mod:`modules.activities.activity_laps.service`.

    Args:
        activity_id: The activity ID.
        db: Database session.
        page_number: 1-based page number.
        num_records: Page size.

    Returns:
        The page of laps, empty when the activity has none.
    """
    stmt = (
        select(activity_laps_models.ActivityLaps)
        .where(activity_laps_models.ActivityLaps.activity_id == activity_id)
        # Laps are recorded in start order; the id only breaks a tie so paging is stable.
        .order_by(activity_laps_models.ActivityLaps.start_time, activity_laps_models.ActivityLaps.id)
        .offset((page_number - 1) * num_records)
        .limit(num_records)
    )
    activity_laps = db.scalars(stmt).all()

    return [activity_laps_serializers.to_read_schema(lap) for lap in activity_laps]


def get_activity_lap_refs(activity_id: uuid.UUID, db: Session) -> list[activity_laps_contracts.ActivityLapRef]:
    """Retrieve every lap of an activity, unpaged, in recorded order.

    Performs no access check and no masking: the caller has already resolved the
    activity for its owner.

    Args:
        activity_id: The activity ID.
        db: Database session.

    Returns:
        The laps, empty when the activity has none.
    """
    lap = activity_laps_models.ActivityLaps
    rows = db.execute(
        select(
            lap.id,
            lap.start_time,
            lap.total_elapsed_time,
            lap.total_timer_time,
            lap.total_distance,
            lap.intensity,
            lap.max_heart_rate,
        )
        .where(lap.activity_id == activity_id)
        .order_by(lap.start_time, lap.id)
    )
    return [
        activity_laps_contracts.ActivityLapRef(
            id=row.id,
            start_time=row.start_time,
            total_elapsed_time=row.total_elapsed_time,
            total_timer_time=row.total_timer_time,
            total_distance=row.total_distance,
            intensity=row.intensity,
            max_heart_rate=row.max_heart_rate,
        )
        for row in rows
    ]


def count_activity_laps(activity_id: uuid.UUID, db: Session) -> int:
    """Count an activity's laps.

    Args:
        activity_id: The activity ID.
        db: Database session.

    Returns:
        The total number of laps.
    """
    stmt = select(func.count()).select_from(
        select(activity_laps_models.ActivityLaps.id)
        .where(activity_laps_models.ActivityLaps.activity_id == activity_id)
        .subquery()
    )
    return db.scalar(stmt) or 0


def get_activities_laps(
    activity_ids: list[uuid.UUID],
    db: Session,
) -> list[activity_laps_schema.ActivityLapsRead]:
    """Retrieve the laps of several activities at once.

    Performs no access check and joins no parent row: which activities the
    caller may read is decided before this is reached, by the activities
    integration service that owns them.

    Args:
        activity_ids: The activities to read, already scoped to the caller.
        db: Database session.

    Returns:
        The laps of those activities, empty when there are none.
    """
    if not activity_ids:
        return []

    stmt = select(activity_laps_models.ActivityLaps).where(
        activity_laps_models.ActivityLaps.activity_id.in_(activity_ids)
    )
    return [activity_laps_serializers.to_read_schema(row) for row in db.scalars(stmt).all()]


def create_activity_laps(
    activity_laps: Sequence[Mapping[str, object]],
    activity_id: uuid.UUID,
    db: Session,
) -> None:
    """Stage activity laps for an activity (flushed, not committed).

    Args:
        activity_laps: Lap rows from a parser, a provider or a profile archive.
        activity_id: The parent activity ID.
        db: Database session.
    """
    laps = [activity_laps_serializers.to_orm(lap, activity_id) for lap in activity_laps]

    db.add_all(laps)
    db.flush()
