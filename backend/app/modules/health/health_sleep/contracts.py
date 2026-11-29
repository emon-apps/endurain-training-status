"""Internal sleep contracts: the CRUD read projections other modules receive.

Separate from ``schema.py`` (which holds the API request/response payloads) because these are inter-module
interfaces, never serialized to a client, so the generated OpenAPI stays free of them.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Night:
    """A night's sleep and recovery values, under the names of their columns, as stored.

    Not ``HealthSleepRead``: its validator refuses a night whose start is not before its end, and one stored night
    refused would fail a reader that needs every night.

    Attributes:
        date: The night.
        total_sleep_seconds: Time asleep, in seconds.
        resting_heart_rate: Resting heart rate, in beats per minute.
        avg_overnight_hrv: Overnight heart rate variability, in milliseconds.
    """

    date: date
    total_sleep_seconds: int | None
    resting_heart_rate: int | None
    avg_overnight_hrv: int | None
