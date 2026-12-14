"""Contributor surface for activity laps."""

import uuid
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy.orm import Session

import modules.activities.activity.schema as activity_schema
import modules.activities.activity_laps.contracts as activity_laps_contracts
import modules.activities.activity_laps.crud as activity_laps_crud
import modules.activities.activity_laps.schema as activity_laps_schema
import modules.activities.activity_laps.service as activity_laps_service
import modules.activities.contributors as activities_contributors


def _list_laps_for_activities(
    activity_ids: list[uuid.UUID],
    db: Session,
) -> list[activity_laps_schema.ActivityLapsRead]:
    """Return laps for activity IDs already scoped by the caller.

    Args:
        activity_ids: IDs of the activities to read.
        db: Database session.

    Returns:
        Laps for activity IDs already scoped by the caller.
    """
    return activity_laps_crud.get_activities_laps(activity_ids, db)


#: The parsed laps: one row of lap fields per lap, in recorded order.
_PAYLOAD: TypeAdapter[list[dict[str, object]]] = TypeAdapter(list[dict[str, object]])


def _store_laps(
    laps: list[dict[str, object]],
    activity_id: uuid.UUID,
    db: Session,
) -> None:
    """Store parsed laps for an activity.

    Args:
        laps: Laps to store.
        activity_id: ID of the parent activity.
        db: Database session.
    """
    activity_laps_crud.create_activity_laps(laps, activity_id, db)


def _parse_profile_record(record: dict[str, Any], _activity_id: uuid.UUID) -> dict[str, object]:
    """Validate one archived lap record.

    Laps are stored from plain dicts and carry no parent id of their own, so the
    archived ``activity_id`` is dropped rather than re-keyed.

    Args:
        record: The archived record, without its ``id``.
        _activity_id: ID of the restored activity (unused: the store re-keys laps).

    Returns:
        The validated lap as a dict.
    """
    data = {key: value for key, value in record.items() if key != "activity_id"}
    return activity_laps_schema.ActivityLapsCreate.model_validate(data).model_dump()


def ingestion_contributor() -> activities_contributors.ActivityIngestionContributor:
    """Return the activity-laps ingestion contribution.

    Returns:
        The contributor.
    """
    return activities_contributors.child_ingestion_contributor(key="laps", payload=_PAYLOAD, store=_store_laps)


def profile_contributor() -> activities_contributors.ProfileActivityContributor:
    """Return the activity-laps profile contribution.

    Returns:
        The contributor.
    """
    return activities_contributors.child_profile_contributor(
        key="laps",
        archive_path="data/activity_laps.json",
        count_key="activity_laps",
        split=True,
        export=_list_laps_for_activities,
        store=_store_laps,
        parse_record=_parse_profile_record,
    )


def list_for_activity(
    activity: activity_schema.ActivityRead,
    requester_user_id: uuid.UUID | None,
    db: Session,
) -> activity_laps_schema.ActivityLapsPage:
    """Return the first page of an activity's laps for a viewer who may already see the activity.

    Args:
        activity: The parent activity, as the viewer is allowed to see it.
        requester_user_id: The authenticated viewer, or ``None`` for an anonymous one.
        db: Database session.

    Returns:
        The page envelope, empty when the laps are hidden from this viewer.
    """
    return activity_laps_service.list_for_activity(activity, requester_user_id, db)


def list_laps_for_derivation(activity_id: uuid.UUID, db: Session) -> list[activity_laps_contracts.ActivityLapRef]:
    """Return every unmasked lap of an activity for an internal derived artifact, in recorded order.

    No masking and no page: the caller derives an artifact for the owner rather
    than serving a viewer, and has already resolved the activity for that owner.

    Args:
        activity_id: ID of the activity.
        db: Database session.

    Returns:
        The laps by start time then id, empty when the activity has none.
    """
    return activity_laps_crud.get_activity_lap_refs(activity_id, db)


def list_laps_for_activities_derivation(
    activity_ids: list[uuid.UUID], db: Session
) -> dict[uuid.UUID, list[activity_laps_contracts.ActivityLapRef]]:
    """Return every unmasked lap of several activities for an internal derived artifact, each in recorded order.

    No access check and no masking: the caller passes ids taken from its own read filtered by ``user_id``, and
    derives an artifact for that owner rather than serving a viewer.

    Args:
        activity_ids: IDs of the activities, already scoped to their owner by the caller.
        db: Database session.

    Returns:
        The laps of each requested activity by start time then id, an empty list for one without laps.
    """
    return activity_laps_crud.get_activities_lap_refs(activity_ids, db)
