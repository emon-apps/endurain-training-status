"""Every lap of an activity, as the laps surface hands them to a derived reader, against real PostgreSQL.

All of them, past the 200 of a page, in the order they were run with the id breaking a tie, and unmasked.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity_laps.contracts as activity_laps_contracts
import modules.activities.activity_laps.integration_service as activity_laps_integration
import modules.activities.activity_laps.models as lap_models
from tests._helpers.db import ensure_user

_USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
_START = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
_LAPS = 230
# the last two laps share a start, so only the id orders them
_TIED_LOW = uuid.UUID("00000000-0000-4000-8000-000000000001")
_TIED_HIGH = uuid.UUID("ffffffff-ffff-4fff-bfff-fffffffffffe")
_PRIVACY_FLAGS = (
    "hide_start_time",
    "hide_location",
    "hide_map",
    "hide_hr",
    "hide_power",
    "hide_cadence",
    "hide_elevation",
    "hide_speed",
    "hide_pace",
    "hide_laps",
    "hide_workout_sets_steps",
    "hide_gear",
)


@pytest.fixture
def db(pg_factory):
    ensure_user(pg_factory, _USER_ID)
    with pg_factory() as session:
        yield session


def _activity(db) -> uuid.UUID:
    activity = activity_crud.create_activity(
        activity_contracts.ActivityCore(
            user_id=_USER_ID,
            name="Ultra",
            distance=230000,
            activity_type=1,
            start_time=_START.isoformat(),
            end_time=(_START + timedelta(hours=30)).isoformat(),
            timezone="UTC",
            total_elapsed_time=108000,
            total_timer_time=108000,
            visibility=0,
            **{flag: True for flag in _PRIVACY_FLAGS},
        ),
        db,
    )
    assert activity.id is not None
    return activity.id


def _lap(activity_id: uuid.UUID, number: int, *, lap_id: uuid.UUID | None = None) -> lap_models.ActivityLaps:
    return lap_models.ActivityLaps(
        id=lap_id or uuid.uuid4(),
        activity_id=activity_id,
        start_time=_START + timedelta(minutes=min(number, _LAPS - 2)),
        total_elapsed_time=Decimal("470.25") + number,
        total_timer_time=Decimal("460.5") + number,
        total_distance=Decimal("1000.125"),
        intensity="active" if number % 2 else None,
        max_heart_rate=150 + number if number % 3 else None,
    )


def test_every_lap_comes_back_in_the_order_it_was_run(db):
    activity_id = _activity(db)
    other_id = _activity(db)
    run = [_lap(activity_id, number) for number in range(_LAPS - 2)]
    high = _lap(activity_id, _LAPS - 1, lap_id=_TIED_HIGH)
    low = _lap(activity_id, _LAPS - 2, lap_id=_TIED_LOW)
    # written last start first, and the tied pair highest id first, so that no insertion order matches the answer
    db.add(high)
    db.flush()
    db.add(low)
    db.flush()
    for lap in reversed(run):
        db.add(lap)
        db.flush()
    db.add(_lap(other_id, 0))
    db.commit()

    rows = activity_laps_integration.list_laps_for_derivation(activity_id, db)

    assert [row.id for row in rows] == [lap.id for lap in run] + [_TIED_LOW, _TIED_HIGH]
    seeded = {lap.id: lap for lap in [*run, low, high]}
    assert rows == [
        activity_laps_contracts.ActivityLapRef(
            id=row.id,
            start_time=seeded[row.id].start_time,
            total_elapsed_time=seeded[row.id].total_elapsed_time,
            total_timer_time=seeded[row.id].total_timer_time,
            total_distance=seeded[row.id].total_distance,
            intensity=seeded[row.id].intensity,
            max_heart_rate=seeded[row.id].max_heart_rate,
        )
        for row in rows
    ]
    assert type(rows[0].total_timer_time) is Decimal


def test_an_activity_without_laps_has_none(db):
    assert activity_laps_integration.list_laps_for_derivation(_activity(db), db) == []
