"""Activity track contracts: what other modules read of a lock."""

import uuid
from dataclasses import dataclass
from datetime import datetime

import numpy as np


@dataclass(frozen=True)
class TrackPause:
    """Time a watch lap was stopped, somewhere inside it.

    Attributes:
        started_at: Start of the lap.
        ended_at: End of the lap.
        seconds: Time the watch was stopped during the lap.
    """

    started_at: datetime
    ended_at: datetime
    seconds: float


@dataclass(frozen=True)
class TrackCorrection:
    """How to lay an activity's part on the track on its lane.

    Attributes:
        lock_id: Id of the lock, which changes when the activity is locked again.
        lat: Latitude of the track centre in that day's GPS.
        lon: Longitude of the track centre in that day's GPS.
        heading_deg: Direction of the straights in that day's GPS, in degrees.
        straight_m: Length of one straight, in metres.
        radius_m: Radius of the lane 1 measuring line in the bends, in metres.
        lane: Lane run.
        started_at: First position on the track.
        ended_at: Last position on the track.
        pauses: Stopped time of each lap of the watch.
    """

    lock_id: uuid.UUID
    lat: float
    lon: float
    heading_deg: float
    straight_m: float
    radius_m: float
    lane: int
    started_at: datetime
    ended_at: datetime
    pauses: tuple[TrackPause, ...]


@dataclass(frozen=True)
class LaidPart:
    """The part on the track laid on the lane, one value per position given.

    Attributes:
        along_m: Distance run along the lane since the first position, in metres.
        speed_ms: Speed along the lane, in metres per second.
        lat: Latitude on the lane.
        lon: Longitude on the lane.
    """

    along_m: np.ndarray
    speed_ms: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
