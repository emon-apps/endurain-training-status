"""Operations other modules may call on activity track locks."""

import uuid
from datetime import datetime

import numpy as np
from sqlalchemy.orm import Session

import modules.activities.activity_laps.integration_service as activity_laps_integration
import modules.activities.activity_track.contracts as activity_track_contracts
import modules.activities.activity_track.crud as activity_track_crud
import modules.activities.activity_track.geometry as geometry
import modules.activities.activity_track.service as activity_track_service


def get_lock_ids(user_id: uuid.UUID, db: Session) -> dict[uuid.UUID, uuid.UUID]:
    """Return the lock id of each locked activity of a user.

    A new lock has a new id, so a reader that kept the id it used knows when to read an activity again.

    Args:
        user_id: The owner.
        db: Database session.

    Returns:
        The lock id by activity id.
    """
    return activity_track_crud.get_lock_ids(user_id, db)


def get_correction(activity_id: uuid.UUID, db: Session) -> activity_track_contracts.TrackCorrection | None:
    """Return how to lay an activity's part on the track on its lane, or ``None`` when it is not locked.

    Performs no access check: the caller reads the activity for its owner.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        The correction, or ``None``.
    """
    lock = activity_track_crud.get_lock(activity_id, db)
    if lock is None:
        return None
    shape = lock.day_shape
    return activity_track_contracts.TrackCorrection(
        lock_id=lock.id,
        lat=shape.lat,
        lon=shape.lon,
        heading_deg=shape.heading_deg,
        straight_m=shape.straight_m,
        radius_m=shape.radius_m,
        lane=lock.lane,
        started_at=lock.started_at,
        ended_at=lock.ended_at,
        pauses=activity_track_service.lap_pauses(activity_laps_integration.list_laps_for_derivation(activity_id, db)),
    )


def lay_on_lane(
    correction: activity_track_contracts.TrackCorrection,
    origin: datetime,
    times: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
) -> activity_track_contracts.LaidPart:
    """Lay positions of the part run on the track on its lane.

    Args:
        correction: The lock of the activity.
        origin: The instant ``times`` count from.
        times: Time of each position, in seconds from ``origin``.
        lat: Latitudes, NaN where none was recorded.
        lon: Longitudes, NaN where none was recorded.

    Returns:
        Distance, speed and position on the lane of each position.
    """
    shape = geometry.Shape(
        correction.lat, correction.lon, correction.heading_deg, correction.straight_m, correction.radius_m
    )
    pauses = activity_track_service.on_clock(correction.pauses, origin)
    projection = geometry.project(times, lat, lon, shape, correction.lane, pauses)
    return activity_track_contracts.LaidPart(
        along_m=projection.along_m,
        speed_ms=geometry.speeds(times, projection.along_m, projection.gaps),
        lat=projection.lat,
        lon=projection.lon,
    )
