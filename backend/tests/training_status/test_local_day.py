"""The day of an activity, read in its own time zone, whatever name the column holds."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

import modules.activities.activity.contracts as activity_contracts
import modules.training_status.service as ts_service

# 23:30 UTC is already the next day east of Greenwich
_START = datetime(2026, 3, 1, 23, 30, tzinfo=UTC)


def _activity(timezone: str | None) -> activity_contracts.ActivityAnalysisRef:
    return activity_contracts.ActivityAnalysisRef(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        activity_type=1,
        start_time=_START,
        end_time=_START + timedelta(hours=1),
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
