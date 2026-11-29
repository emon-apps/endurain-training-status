"""The activity the activities surface hands to the training analysis, against real PostgreSQL.

The reference carries the stored values: the time zone as the column holds it (the read schema canonicalises a legacy
alias), the activity type as its stored integer and the timed duration as a ``Decimal``. It is read for one owner, and
the activity of anyone else is no activity at all.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity.integration_service as activity_integration
import modules.activities.activity.models as activity_models
from tests._helpers.db import ensure_user

_USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
_OTHER_USER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
_START = datetime(2026, 3, 1, 23, 30, tzinfo=UTC)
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
    for user_id in (_USER_ID, _OTHER_USER_ID):
        ensure_user(pg_factory, user_id)
    with pg_factory() as session:
        yield session


def _activity(db, user_id: uuid.UUID, *, timezone: str | None, elevation_gain: int | None) -> uuid.UUID:
    activity = activity_crud.create_activity(
        activity_contracts.ActivityCore(
            user_id=user_id,
            name="Session",
            distance=10500,
            activity_type=3,
            start_time=_START.isoformat(),
            end_time=(_START + timedelta(seconds=3725)).isoformat(),
            timezone="UTC",
            total_elapsed_time=3725,
            total_timer_time=3600.5,
            elevation_gain=elevation_gain,
            visibility=0,
            **{flag: False for flag in _PRIVACY_FLAGS},
        ),
        db,
    )
    assert activity.id is not None
    # Written past the schema, which would store the canonical name of a legacy alias.
    db.execute(
        update(activity_models.Activity).where(activity_models.Activity.id == activity.id).values(timezone=timezone)
    )
    db.commit()
    return activity.id


def test_the_reference_carries_the_stored_values(db):
    activity_id = _activity(db, _USER_ID, timezone="America/Buenos_Aires", elevation_gain=120)

    ref = activity_integration.get_owned_activity_for_analysis(activity_id, _USER_ID, db)

    assert ref == activity_contracts.ActivityAnalysisRef(
        id=activity_id,
        user_id=_USER_ID,
        activity_type=3,
        start_time=_START,
        end_time=_START + timedelta(seconds=3725),
        timezone="America/Buenos_Aires",
        total_timer_time=Decimal("3600.5"),
        distance=10500,
        elevation_gain=120,
    )
    assert type(ref.activity_type) is int
    assert type(ref.total_timer_time) is Decimal


def test_an_unknown_time_zone_and_no_elevation_come_back_as_stored(db):
    activity_id = _activity(db, _USER_ID, timezone=None, elevation_gain=None)

    ref = activity_integration.get_owned_activity_for_analysis(activity_id, _USER_ID, db)

    assert ref is not None
    assert (ref.timezone, ref.elevation_gain) == (None, None)


def test_the_activity_of_another_user_is_none(db):
    activity_id = _activity(db, _OTHER_USER_ID, timezone="Europe/Paris", elevation_gain=None)

    assert activity_integration.get_owned_activity_for_analysis(activity_id, _USER_ID, db) is None
    assert activity_integration.get_owned_activity_for_analysis(activity_id, _OTHER_USER_ID, db) is not None


def test_a_missing_activity_is_none(db):
    assert activity_integration.get_owned_activity_for_analysis(uuid.uuid4(), _USER_ID, db) is None
