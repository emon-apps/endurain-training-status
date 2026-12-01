"""The day of an activity, read in its own time zone, whatever name the column holds."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

import modules.activities.activity.contracts as activity_contracts
import modules.training_status.service as ts_service
from modules.training_status import strength

from . import histories
from .helpers import activity

# 23:30 UTC is already the next day east of Greenwich
_START = datetime(2026, 3, 1, 23, 30, tzinfo=UTC)


def _activity(timezone: str | None, start: datetime = _START) -> activity_contracts.ActivityAnalysisRef:
    return activity_contracts.ActivityAnalysisRef(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        activity_type=1,
        start_time=start,
        end_time=start + timedelta(hours=1),
        timezone=timezone,
        total_timer_time=Decimal(3600),
        distance=10000,
        elevation_gain=None,
    )


def test_the_day_is_read_in_the_activity_time_zone():
    assert ts_service.local_day(_activity("Europe/Paris")) == date(2026, 3, 2)


# Nothing checks the name when an activity is written: the column holds what the file or the client sent.
@pytest.mark.parametrize(
    "timezone",
    [
        None,
        "",
        "Nowhere/Land",
        "Europe/ Paris",
        " Europe/Paris",
        "America",
        "Europe",
        "../x",
        "/etc/passwd",
        ".",
        "x" * 250,
        "é" * 250,
    ],
)
def test_an_unreadable_time_zone_falls_back_on_utc(timezone):
    assert ts_service.local_day(_activity(timezone)) == date(2026, 3, 1)


def test_a_strength_session_at_half_past_eleven_on_sunday_counts_for_the_week_of_that_sunday():
    monday = histories.END
    sunday = monday - timedelta(days=1)
    assert monday.weekday() == 0
    # 23:30 in New York is already Monday in UTC
    ref = _activity("America/New_York", datetime(2026, 6, 1, 3, 30, tzinfo=UTC))
    lifted = activity(ts_service.local_day(ref), 10_000, 40.0, sport="strength", start=ref.start_time)
    runs = histories.constant(race_days_ago=100)

    def sessions(today: date) -> list[dict]:
        body, _, _ = ts_service.compute_status(
            [*histories.until(runs, today), lifted], histories.health(today), 190.0, "profile", "male", today
        )
        return body["suggestion"]["strength"]["sessions"]

    first = sessions(sunday)[0]
    assert (first["is_done"], first["day"]) == (True, sunday.isoformat())
    following = sessions(monday)
    assert not any(s["is_done"] for s in following)
    lead_in = next(r for r in following[0]["reasons"] if r["code"] == "lead_in")
    assert lead_in["left"] == strength.LEAD_IN_SESSIONS - 1, "the Sunday session raised the level"
