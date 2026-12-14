"""The pause of each lap of the watch, as the lock reads it."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from modules.activities.activity_laps.contracts import ActivityLapRef
from modules.activities.activity_track import contracts, service

START = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)


def lap(start: datetime, elapsed: str | None, timer: str | None) -> ActivityLapRef:
    return ActivityLapRef(
        id=uuid.uuid4(),
        start_time=start,
        total_elapsed_time=None if elapsed is None else Decimal(elapsed),
        total_timer_time=None if timer is None else Decimal(timer),
        total_distance=Decimal(1000),
        intensity=None,
        max_heart_rate=None,
        total_ascent=None,
    )


def test_a_lap_without_both_durations_has_no_pause():
    laps = [lap(START, "447", "285"), lap(START + timedelta(seconds=447), "300", None), lap(START, None, "300")]
    assert service.lap_pauses(laps) == (
        contracts.TrackPause(started_at=START, ended_at=START + timedelta(seconds=447), seconds=162.0),
    )


def test_pauses_are_put_on_the_clock_of_the_times_laid():
    pause = contracts.TrackPause(started_at=START, ended_at=START + timedelta(seconds=447), seconds=162.0)
    on_clock = service.on_clock([pause], START - timedelta(seconds=100))
    assert [(p.start, p.end, p.seconds) for p in on_clock] == [(100.0, 547.0, 162.0)]
