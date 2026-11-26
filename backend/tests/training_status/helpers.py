"""Synthetic athletes for the training status engine tests. No database, no real recordings."""

from datetime import UTC, date, datetime, timedelta

import numpy as np

from modules.training_status.engine import status
from modules.training_status.engine.track import Track

TODAY = date(2026, 6, 1)
HR_MAX = 190.0


def activity(day: date, activity_id: int, minutes: float = 50.0, bpm: int = 140, **fields) -> status.Activity:
    """A steady run at one heart rate."""
    values = {
        "activity_id": activity_id,
        "day": day,
        "name": f"run {activity_id}",
        "sport": "running",
        "sub_sport": "generic",
        "hr_source": "strap",
        "minutes": minutes,
        "moving_seconds": int(minutes * 60),
        "distance": minutes * 60 * 3.0,
        "ascent": 0.0,
        "hr_score": 1.0,
        "speed_score": 1.0,
        "gap_factor": 1.0,
        "stopped_share": 0.0,
        "hr_seconds": {bpm: int(minutes * 60)},
        "gap_seconds": {},
        "efforts": {},
        "blocks": [],
    }
    values.update(fields)
    return status.Activity(**values)


def steady_history(days: int = 300, every: int = 2, today: date = TODAY, **fields) -> list[status.Activity]:
    """One identical run every `every` days up to today. Long enough for the usual load to have settled."""
    return [activity(today - timedelta(days=i), days - i, **fields) for i in range(days - 1, -1, -every)]


def nights(days: int = 60, today: date = TODAY, hrv: float = 60.0, resting: float = 48.0, sleep: float = 7.5):
    """Nights with a little spread, so that the usual range is not empty."""
    out = []
    for i in range(days):
        wobble = 1 + 0.03 * ((i % 5) - 2)
        out.append(
            status.HealthDay(
                day=today - timedelta(days=i),
                resting_hr=resting + (i % 3) - 1,
                hrv=hrv * wobble,
                sleep_seconds=sleep * 3600 + 600 * ((i % 3) - 1),
            )
        )
    return out


def computation(activities, health=(), today: date = TODAY) -> status.StatusComputation:
    comp = status.StatusComputation(list(activities), list(health), HR_MAX, "male", today)
    comp.compute_loads()
    return comp


def label_of(comp: status.StatusComputation) -> tuple[dict, dict]:
    return comp.label(comp.daily_series(), []), comp.recovery()


def track(seconds: int, speed: float = 3.0, hr: float = 140.0, sport: str = "running") -> Track:
    """A flat recording at constant speed, one sample per second."""
    n = seconds
    return Track(
        start=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
        sport=sport,
        sub_sport="generic",
        hr_source="strap",
        hr=np.full(n, hr),
        speed=np.full(n, speed),
        dist=np.cumsum(np.full(n, speed)),
        ele=np.full(n, 100.0),
        cad=np.full(n, 170.0),
        lat=np.full(n, np.nan),
        lon=np.full(n, np.nan),
        temp=np.full(n, 15.0),
        recorded=np.ones(n, dtype=bool),
    )
