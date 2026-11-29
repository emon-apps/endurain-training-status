"""Package-owned internal data shapes for activity streams.

Separate from ``schema.py`` (the client-facing stream payloads) because these
never reach a client. They carry parser output into generic activity ingestion.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypedDict

import modules.activities.activity_streams.schema as activity_streams_schema


class TimedWaypoint(TypedDict):
    """The key every stream sample carries.

    Attributes:
        time: UTC timestamp of the sample, as ``YYYY-MM-DDTHH:MM:SS``.
    """

    time: str


class LatLonWaypoint(TimedWaypoint):
    """A GPS sample of the map stream.

    Attributes:
        lat: Latitude in decimal degrees.
        lon: Longitude in decimal degrees.
    """

    lat: float
    lon: float


class ElevationWaypoint(TimedWaypoint):
    """A sample of the elevation stream.

    Attributes:
        ele: Elevation in meters.
    """

    ele: float


class HeartRateWaypoint(TimedWaypoint):
    """A sample of the heart-rate stream.

    Attributes:
        hr: Heart rate in bpm.
    """

    hr: int


class CadenceWaypoint(TimedWaypoint):
    """A sample of the cadence stream.

    Attributes:
        cad: Cadence in rpm (or spm for running).
    """

    cad: float


class PowerWaypoint(TimedWaypoint):
    """A sample of the power stream.

    Attributes:
        power: Power in watts.
    """

    power: float


class VelocityWaypoint(TimedWaypoint):
    """A sample of the speed stream.

    Attributes:
        vel: Speed in m/s.
    """

    vel: float


class PaceWaypoint(TimedWaypoint):
    """A sample of the pace stream.

    Attributes:
        pace: Pace in s/m; 0 where the speed is 0.
    """

    pace: float


class TemperatureWaypoint(TimedWaypoint):
    """A sample of the temperature stream.

    Attributes:
        temp: Temperature in degrees Celsius.
    """

    temp: float


@dataclass(frozen=True)
class ParsedStream:
    """A parsed stream before its parent activity identifier is assigned.

    Attributes:
        stream_type: Stream type code (see ``constants``).
        stream_waypoints: The stream's samples, each a JSON object with a ``time`` and the stream's value key(s).
    """

    stream_type: int
    stream_waypoints: Sequence[Mapping[str, object]]


@dataclass(frozen=True)
class ActivityStreamRef:
    """A stored stream as a derived reader takes it: its type and its points, unchecked.

    Not ``ActivityStreamsRead``: that schema validates the points as a list of objects, and a single old row holding
    anything else would make the whole read fail, taking down the derivation that only wanted the other streams.

    Attributes:
        stream_type: Stored stream type code.
        stream_waypoints: The stored JSON, as it is: normally a list of point objects, possibly null.
    """

    stream_type: int
    stream_waypoints: Any


class ActivityStreamsCreate(activity_streams_schema.ActivityStreamsBase):
    """A parsed or archived stream to persist for an activity.

    Inherits all fields from ``ActivityStreamsBase``. Internal: it never reaches
    a client, so it is not part of ``schema``.
    """
