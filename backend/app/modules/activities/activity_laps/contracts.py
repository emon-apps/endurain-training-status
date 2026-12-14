"""Package-owned internal data shapes for activity laps.

Separate from ``schema.py`` (the client-facing lap payloads) because these never reach a client.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class ActivityLapRef:
    """What a derived reader takes of a stored lap, as stored.

    Not ``ActivityLapsRead``: its ``start_time`` is optional because a viewer may have it masked, while a stored lap
    always has one.

    Attributes:
        id: The lap id.
        start_time: When it started.
        total_elapsed_time: Elapsed duration, in seconds.
        total_timer_time: Timed duration, in seconds.
        total_distance: Distance, in metres.
        intensity: Step the device gave it, if any.
        max_heart_rate: Highest heart rate, in beats per minute, if recorded.
        total_ascent: Height climbed, in metres, if recorded.
    """

    id: uuid.UUID
    start_time: datetime
    total_elapsed_time: Decimal | None
    total_timer_time: Decimal | None
    total_distance: Decimal | None
    intensity: str | None
    max_heart_rate: int | None
    total_ascent: int | None
