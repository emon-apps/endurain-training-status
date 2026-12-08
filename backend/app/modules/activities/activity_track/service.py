"""Activity track service: locking an activity on a lane of a track.

Only the owner of an activity locks it or reads its lock: the laid trace is a position record, so it is served to
no one else. Locking writes nothing in the activity; removing the lock leaves it as it was recorded.
"""

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import core.exceptions as core_exceptions
import core.logger as core_logger
import modules.activities.activity.integration_service as activity_integration
import modules.activities.activity.schema as activity_schema
import modules.activities.activity_laps.contracts as activity_laps_contracts
import modules.activities.activity_laps.integration_service as activity_laps_integration
import modules.activities.activity_laps.schema as activity_laps_schema
import modules.activities.activity_streams.constants as activity_streams_constants
import modules.activities.activity_streams.integration_service as activity_streams_integration
import modules.activities.activity_track.contracts as activity_track_contracts
import modules.activities.activity_track.crud as activity_track_crud
import modules.activities.activity_track.geometry as geometry
import modules.activities.activity_track.schema as activity_track_schema

logger = core_logger.get_logger(__name__)

# A track is proposed for an activity that comes this close to its centre.
NEAR_TRACK_M = 300.0


@dataclass(frozen=True)
class _Trace:
    """The positions of an activity, in seconds from its start."""

    start: datetime
    times: np.ndarray
    lat: np.ndarray
    lon: np.ndarray


def _owned_activity(activity_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> activity_schema.ActivityRead:
    activity = activity_integration.get_readable_activity(activity_id, user_id, db)
    if activity.user_id != user_id:
        raise core_exceptions.NotFoundError("Activity not found")
    return activity


def _trace(activity: activity_schema.ActivityRead, db: Session) -> _Trace:
    """The activity's GPS positions, from its map stream."""
    stream = activity_streams_integration.get_stream_for_derivation(
        activity.id, activity_streams_constants.STREAM_TYPE_MAP, db
    )
    start = (activity.start_time or datetime.now(UTC)).astimezone(UTC)
    points = []
    for point in stream.stream_waypoints if stream is not None else []:
        when = point.get("time")
        if when is None or point.get("lat") is None or point.get("lon") is None:
            continue
        if isinstance(when, int | float):
            seconds = float(when)
        else:
            stamp = datetime.fromisoformat(str(when))
            seconds = (stamp.replace(tzinfo=stamp.tzinfo or UTC) - start).total_seconds()
        points.append((seconds, float(point["lat"]), float(point["lon"])))
    if len(points) < 2:
        raise core_exceptions.InvalidInputError("This activity has no GPS trace")
    points.sort()
    times, lat, lon = (np.array(column) for column in zip(*points, strict=True))
    return _Trace(start=start, times=times, lat=lat, lon=lon)


def _distance_to(shape: geometry.Shape, trace: _Trace) -> float:
    """How close the trace comes to the centre of a track, in metres."""
    ky = geometry.EARTH_RADIUS_M * math.pi / 180
    kx = math.cos(math.radians(shape.lat)) * ky
    return float(np.hypot((trace.lon - shape.lon) * kx, (trace.lat - shape.lat) * ky).min())


def list_tracks(
    user_id: uuid.UUID,
    near_activity_id: uuid.UUID | None,
    page_number: int,
    num_records: int,
    db: Session,
) -> activity_track_schema.TrackPage:
    """Return one page of the user's tracks; near an activity, only those it passes by, nearest first.

    Args:
        user_id: The owner.
        near_activity_id: An activity of the user's, or ``None`` for every track.
        page_number: 1-based page number.
        num_records: Page size.
        db: Database session.

    Returns:
        The page of tracks.

    Raises:
        NotFoundError: When the activity is not the user's.
    """
    trace = _trace(_owned_activity(near_activity_id, user_id, db), db) if near_activity_id is not None else None
    lanes = activity_track_crud.last_lanes(user_id, db)
    tracks = [
        activity_track_schema.TrackRead(
            id=track.id,
            name=track.name,
            lap_m=track.shape.lap_m(1),
            last_lane=lanes.get(track.id),
            distance_m=_distance_to(track.shape, trace) if trace is not None else None,
        )
        for track in activity_track_crud.get_tracks(user_id, db)
    ]
    if trace is not None:
        near = [track for track in tracks if track.distance_m is not None and track.distance_m <= NEAR_TRACK_M]
        tracks = sorted(near, key=lambda track: track.distance_m or 0.0)
    first = (page_number - 1) * num_records
    return activity_track_schema.TrackPage.build(
        tracks[first : first + num_records], len(tracks), page_number, num_records
    )


def track_lock_eligibility(
    activity_id: uuid.UUID, user_id: uuid.UUID, db: Session
) -> activity_track_schema.TrackLockEligibility:
    """Tell whether an activity can be locked now: not locked yet, and run on a track known or learnable.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        db: Database session.

    Returns:
        Whether it can be locked.

    Raises:
        NotFoundError: When the activity is not the user's.
    """
    activity = _owned_activity(activity_id, user_id, db)
    if activity_track_crud.get_lock(activity_id, db) is not None:
        return activity_track_schema.TrackLockEligibility(eligible=False)
    try:
        trace = _trace(activity, db)
    except core_exceptions.InvalidInputError:
        # the only refusal of `_trace`: an activity without a GPS trace has nothing to lock
        return activity_track_schema.TrackLockEligibility(eligible=False)
    tracks = activity_track_crud.get_tracks(user_id, db)
    distances = [(_distance_to(track.shape, trace), track.shape) for track in tracks]
    near = [shape for distance, shape in sorted(distances, key=lambda pair: pair[0]) if distance <= NEAR_TRACK_M]
    eligible = geometry.lockable(trace.times, trace.lat, trace.lon, near)
    return activity_track_schema.TrackLockEligibility(eligible=eligible)


def lap_pauses(
    laps: Iterable[activity_laps_schema.ActivityLapsRead | activity_laps_contracts.ActivityLapRef],
) -> tuple[activity_track_contracts.TrackPause, ...]:
    """Return the stopped time of each lap of the watch; a lap without a start or both durations has none.

    Args:
        laps: The laps of an activity.

    Returns:
        The pause of each lap that says it.
    """
    pauses = []
    for lap in laps:
        if lap.start_time is None or lap.total_elapsed_time is None or lap.total_timer_time is None:
            continue
        start = lap.start_time.astimezone(UTC)
        elapsed = float(lap.total_elapsed_time)
        pauses.append(
            activity_track_contracts.TrackPause(
                started_at=start,
                ended_at=start + timedelta(seconds=elapsed),
                seconds=max(0.0, elapsed - float(lap.total_timer_time)),
            )
        )
    return tuple(pauses)


def on_clock(pauses: Sequence[activity_track_contracts.TrackPause], origin: datetime) -> list[geometry.Pause]:
    """Return pauses on the clock of times counted in seconds from ``origin``.

    Args:
        pauses: The pauses.
        origin: The instant of time 0.

    Returns:
        The pauses with their laps in seconds from ``origin``.
    """
    return [
        geometry.Pause(
            start=(pause.started_at - origin).total_seconds(),
            end=(pause.ended_at - origin).total_seconds(),
            seconds=pause.seconds,
        )
        for pause in pauses
    ]


def _instant(trace: _Trace, seconds: float) -> datetime:
    return trace.start + timedelta(seconds=float(seconds))


def _layer(
    activity: activity_schema.ActivityRead,
    trace: _Trace,
    track: activity_track_schema.TrackRef,
    day_shape: geometry.Shape,
    lane: int,
    part: slice,
    db: Session,
) -> activity_track_schema.TrackLockPreview:
    """What the lock gives for the part of the trace run on the track."""
    times = trace.times[part]
    watch_laps = activity_laps_integration.list_for_activity(activity, activity.user_id, db).items
    pauses = on_clock(lap_pauses(watch_laps), trace.start)
    projection = geometry.project(times, trace.lat[part], trace.lon[part], day_shape, lane, pauses)
    along = projection.along_m
    distance = float(along[-1])
    gps = geometry.gps_length(trace.lat[part], trace.lon[part])
    speed = geometry.speeds(times, along, projection.gaps)

    def laid_between(first: float, last: float) -> tuple[float, float]:
        """Distance on the lane and by GPS between two times of the part."""
        inside = (trace.times >= first) & (trace.times <= last)
        on_lane = float(np.interp(last, times, along) - np.interp(first, times, along))
        return on_lane, geometry.gps_length(trace.lat[inside], trace.lon[inside])

    laps = []
    for lap in watch_laps:
        if lap.start_time is None or lap.total_distance is None or lap.total_elapsed_time is None:
            continue
        start = (lap.start_time.astimezone(UTC) - trace.start).total_seconds()
        end = start + float(lap.total_elapsed_time)
        first, last = max(start, float(times[0])), min(end, float(times[-1]))
        if last <= first:
            continue
        on_lane, by_gps = laid_between(first, last)
        # The watch and the GPS trace differ by a few metres on any one lap, so a lap run all on the track is the
        # lane alone; a lap that enters or leaves it keeps the watch's distance off the track.
        whole = start >= float(times[0]) - 1 and end <= float(times[-1]) + 1
        lap_distance = on_lane if whole else float(lap.total_distance) - by_gps + on_lane
        laps.append(activity_track_schema.LapDistance(lap_id=lap.id, distance_m=lap_distance))
    return activity_track_schema.TrackLockPreview(
        track=track,
        lane=lane,
        started_at=_instant(trace, times[0]),
        ended_at=_instant(trace, times[-1]),
        distance_m=distance,
        gps_distance_m=gps,
        total_distance_m=float(activity.distance) - gps + distance,
        lap_seconds=geometry.lap_times(times, along, day_shape.lap_m(lane)),
        laps=laps,
        points=[
            activity_track_schema.TrackPoint(time=_instant(trace, t), lat=float(a), lon=float(o), speed_ms=float(v))
            for t, a, o, v in zip(times, projection.lat, projection.lon, speed, strict=True)
        ],
    )


@dataclass(frozen=True)
class _Plan:
    """A lock worked out but not stored yet."""

    activity: activity_schema.ActivityRead
    trace: _Trace
    track: activity_track_crud.StoredTrack | None
    shape: geometry.Shape
    laid: geometry.Laid
    preview: activity_track_schema.TrackLockPreview


def _plan(
    activity: activity_schema.ActivityRead,
    user_id: uuid.UUID,
    request: activity_track_schema.TrackLockCreate,
    db: Session,
) -> _Plan:
    trace = _trace(activity, db)
    track = None
    if request.track_id is not None:
        track = activity_track_crud.get_track(request.track_id, user_id, db)
        if track is None:
            raise core_exceptions.NotFoundError("Track not found")
        shape = track.shape
        ref = activity_track_schema.TrackRef(id=track.id, name=track.name, lap_m=track.shape.lap_m(1))
    elif request.new_track is not None:
        learned = geometry.learn(trace.lat, trace.lon, request.new_track.lap_m, request.lane)
        if learned is None:
            raise core_exceptions.InvalidInputError("No track of that length was found in this activity")
        shape = learned
        ref = activity_track_schema.TrackRef(id=None, name=request.new_track.name, lap_m=request.new_track.lap_m)
    else:
        raise core_exceptions.InvalidInputError("Give either a track or a new track")
    laid = geometry.lay(trace.times, trace.lat, trace.lon, shape, request.lane)
    if laid is None:
        raise core_exceptions.InvalidInputError("This activity has no lap run on that track")
    preview = _layer(activity, trace, ref, laid.shape, request.lane, slice(laid.start, laid.end + 1), db)
    return _Plan(activity=activity, trace=trace, track=track, shape=shape, laid=laid, preview=preview)


def preview_lock(
    activity_id: uuid.UUID, user_id: uuid.UUID, request: activity_track_schema.TrackLockCreate, db: Session
) -> activity_track_schema.TrackLockPreview:
    """Work out what locking an activity on a lane gives, without storing anything.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        request: The track and the lane.
        db: Database session.

    Returns:
        The lock as it would be.

    Raises:
        NotFoundError: When the activity or the track is not the user's.
        InvalidInputError: When the activity has no GPS trace, no track is found or no lap is run on it.
    """
    return _plan(_owned_activity(activity_id, user_id, db), user_id, request, db).preview


def _read(
    lock: activity_track_crud.StoredLock, preview: activity_track_schema.TrackLockPreview
) -> activity_track_schema.TrackLockRead:
    return activity_track_schema.TrackLockRead(
        **preview.model_dump(), id=lock.id, activity_id=lock.activity_id, created_at=lock.created_at
    )


def create_lock(
    activity_id: uuid.UUID, user_id: uuid.UUID, request: activity_track_schema.TrackLockCreate, db: Session
) -> activity_track_schema.TrackLockRead:
    """Lock an activity on a lane, learning the track first when it is new.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        request: The track and the lane.
        db: Database session.

    Returns:
        The lock.

    Raises:
        NotFoundError: When the activity or the track is not the user's.
        InvalidInputError: When the activity has no GPS trace, no track is found or no lap is run on it.
        ConflictError: When the activity is already locked.
    """
    activity = _owned_activity(activity_id, user_id, db)
    if activity_track_crud.get_lock(activity_id, db) is not None:
        raise core_exceptions.ConflictError("This activity is already locked on a track")
    plan = _plan(activity, user_id, request, db)
    # a plan without a stored track has learned a new one
    track = plan.track or activity_track_crud.create_track(user_id, plan.preview.track.name, plan.shape, db)
    preview = plan.preview.model_copy(
        update={"track": activity_track_schema.TrackRef(id=track.id, name=track.name, lap_m=track.shape.lap_m(1))}
    )
    try:
        lock = activity_track_crud.create_lock(
            activity_id,
            user_id,
            track,
            request.lane,
            plan.laid.shape,
            preview.started_at,
            preview.ended_at,
            preview.distance_m,
            preview.gps_distance_m,
            db,
        )
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise core_exceptions.ConflictError("This activity is already locked on a track") from err
    logger.info(
        "Locked activity on a track lane",
        extra=core_logger.context(activity_id=activity_id, requester_user_id=user_id, track_id=track.id),
    )
    return _read(lock, preview)


def read_lock(activity_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> activity_track_schema.TrackLockRead | None:
    """Return the lock of an activity with what it gives, or ``None`` when it is not locked.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        db: Database session.

    Returns:
        The lock, or ``None``.

    Raises:
        NotFoundError: When the activity is not the user's.
    """
    activity = _owned_activity(activity_id, user_id, db)
    lock = activity_track_crud.get_lock(activity_id, db)
    if lock is None:
        return None
    trace = _trace(activity, db)
    first = (lock.started_at.astimezone(UTC) - trace.start).total_seconds()
    last = (lock.ended_at.astimezone(UTC) - trace.start).total_seconds()
    indices = np.flatnonzero((trace.times >= first - 0.5) & (trace.times <= last + 0.5))
    if len(indices) < 2:
        raise core_exceptions.InvalidInputError("The GPS trace of this activity no longer covers its track part")
    ref = activity_track_schema.TrackRef(id=lock.track.id, name=lock.track.name, lap_m=lock.track.shape.lap_m(1))
    preview = _layer(activity, trace, ref, lock.day_shape, lock.lane, slice(indices[0], indices[-1] + 1), db)
    return _read(lock, preview)


def delete_lock(activity_id: uuid.UUID, user_id: uuid.UUID, db: Session) -> None:
    """Remove the lock of an activity; the activity reads as recorded again.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        db: Database session.

    Raises:
        NotFoundError: When the activity is not the user's or is not locked.
    """
    _owned_activity(activity_id, user_id, db)
    if not activity_track_crud.delete_lock(activity_id, db):
        raise core_exceptions.NotFoundError("This activity is not locked on a track")
    db.commit()
    logger.info(
        "Removed the track lock of an activity",
        extra=core_logger.context(activity_id=activity_id, requester_user_id=user_id),
    )
