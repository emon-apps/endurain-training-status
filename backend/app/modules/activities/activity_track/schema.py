"""Activity track schemas."""

import uuid

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

import core.pagination as core_pagination
import modules.activities.activity_track.geometry as geometry


class NewTrack(BaseModel):
    """A track not known yet, learned from the activity.

    Attributes:
        name: Name to give it.
        lap_m: Length of one lap of lane 1, in metres.
    """

    model_config = ConfigDict(extra="forbid")

    name: StrictStr = Field(min_length=1, max_length=100, description="Name to give the track")
    lap_m: float = Field(
        ge=geometry.MIN_LAP_M, le=geometry.MAX_LAP_M, description="Length of one lap of lane 1, in metres"
    )


class TrackLockCreate(BaseModel):
    """The track and lane an activity was run on: a known track, or a new one to learn.

    Attributes:
        track_id: A track of the user's.
        new_track: A track to learn from this activity, when ``track_id`` is not given.
        lane: The lane run.
    """

    model_config = ConfigDict(extra="forbid")

    track_id: uuid.UUID | None = Field(default=None, description="A track of the user's")
    new_track: NewTrack | None = Field(default=None, description="A track to learn from this activity")
    lane: StrictInt = Field(ge=1, le=geometry.LANE_COUNT, description="Lane run, 1 to 8")

    @model_validator(mode="after")
    def _one_track(self) -> "TrackLockCreate":
        if (self.track_id is None) == (self.new_track is None):
            raise ValueError("Give either track_id or new_track")
        return self


class TrackRead(BaseModel):
    """A track the user has run on.

    Attributes:
        id: Track id.
        name: Name given by the user.
        lap_m: Length of one lap of lane 1, in metres.
        last_lane: Lane of the user's latest activity locked on it.
        distance_m: Distance from the activity named in the request to the track, in metres.
    """

    id: uuid.UUID
    name: StrictStr
    lap_m: float = Field(description="Length of one lap of lane 1, in metres")
    last_lane: StrictInt | None = Field(default=None, description="Lane of the latest activity locked on it")
    distance_m: float | None = Field(
        default=None, description="Distance from the activity to the track, in metres, when an activity is named"
    )


TrackPage = core_pagination.Page[TrackRead]


class TrackRef(BaseModel):
    """The track of a lock.

    Attributes:
        id: Track id, or ``None`` for a track the preview would learn.
        name: Name of the track.
        lap_m: Length of one lap of lane 1, in metres.
    """

    id: uuid.UUID | None
    name: StrictStr
    lap_m: float = Field(description="Length of one lap of lane 1, in metres")


class LapDistance(BaseModel):
    """A lap of the activity with its distance on the lane.

    Attributes:
        lap_id: Id of the activity lap.
        distance_m: Its distance once the part on the track is laid on the lane, in metres.
    """

    lap_id: uuid.UUID
    distance_m: float = Field(description="Distance of the lap on the lane, in metres")


class TrackPoint(BaseModel):
    """A position of the part run on the track, laid on the lane.

    Attributes:
        time: When the position was recorded.
        lat: Latitude on the lane, in degrees.
        lon: Longitude on the lane, in degrees.
        speed_ms: Speed along the lane, in metres per second.
    """

    time: AwareDatetime
    lat: float = Field(description="Latitude on the lane, in degrees")
    lon: float = Field(description="Longitude on the lane, in degrees")
    speed_ms: float = Field(description="Speed along the lane, in metres per second")


class TrackLockPreview(BaseModel):
    """What locking an activity on a lane gives.

    Attributes:
        track: The track.
        lane: The lane run.
        started_at: First position on the track.
        ended_at: Last position on the track.
        distance_m: Distance run on the lane, in metres.
        gps_distance_m: Distance of the same part by GPS, in metres.
        total_distance_m: Distance of the whole activity with the part on the track laid on the lane, in metres.
        lap_seconds: Time of each full lap of the lane, in seconds.
        laps: The activity laps with their distance on the lane.
        points: The positions of the part run on the track, laid on the lane.
    """

    track: TrackRef
    lane: StrictInt = Field(description="Lane run, numbered 1 to 8 from the inside")
    started_at: AwareDatetime
    ended_at: AwareDatetime
    distance_m: float = Field(description="Distance run on the lane, in metres")
    gps_distance_m: float = Field(description="Distance of the same part by GPS, in metres")
    total_distance_m: float = Field(description="Distance of the activity with the track part on the lane, in metres")
    lap_seconds: list[float] = Field(description="Time of each full lap of the lane, in seconds")
    laps: list[LapDistance]
    points: list[TrackPoint]


class TrackLockRead(TrackLockPreview):
    """An activity locked on a lane.

    Attributes:
        id: Lock id.
        activity_id: The activity locked.
        created_at: When it was locked.
    """

    id: uuid.UUID
    activity_id: uuid.UUID
    created_at: AwareDatetime


class TrackLockEligibility(BaseModel):
    """Whether an activity can be locked on a track now.

    Attributes:
        eligible: Whether it runs a lap on a track and is not locked yet.
    """

    eligible: bool = Field(description="Whether the activity runs a lap on a track and is not locked yet")
