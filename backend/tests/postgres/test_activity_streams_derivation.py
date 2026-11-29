"""Every stream of an activity, as the streams surface hands them to a derived reader, against real PostgreSQL.

Nothing is masked: the owner's privacy flags hide a stream from a viewer, not from what is derived for the owner.
Nothing is checked either: a stored stream whose points are not a list comes back as stored, beside the others.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity_streams.constants as stream_constants
import modules.activities.activity_streams.integration_service as activity_streams_integration
import modules.activities.activity_streams.models as stream_models
from tests._helpers.db import ensure_user

_USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
_START = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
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
_HR = [{"time": "2026-03-01T09:00:00", "hr": 120}, {"time": "2026-03-01T09:00:01", "hr": 121}]
_SPEED = [{"time": "2026-03-01T09:00:00", "vel": 3.25}, {"time": "2026-03-01T09:00:01", "vel": 3}]


@pytest.fixture
def db(pg_factory):
    ensure_user(pg_factory, _USER_ID)
    with pg_factory() as session:
        yield session


def _activity(db) -> uuid.UUID:
    activity = activity_crud.create_activity(
        activity_contracts.ActivityCore(
            user_id=_USER_ID,
            name="Session",
            distance=6000,
            activity_type=1,
            start_time=_START.isoformat(),
            end_time=(_START + timedelta(hours=1)).isoformat(),
            timezone="UTC",
            total_elapsed_time=3600,
            total_timer_time=3600,
            visibility=0,
            **{flag: True for flag in _PRIVACY_FLAGS},
        ),
        db,
    )
    assert activity.id is not None
    return activity.id


def test_every_stream_of_the_activity_comes_back_unmasked(db):
    activity_id = _activity(db)
    other_id = _activity(db)
    db.add_all(
        [
            stream_models.ActivityStreams(
                activity_id=activity_id, stream_type=stream_constants.STREAM_TYPE_HR, stream_waypoints=_HR
            ),
            stream_models.ActivityStreams(
                activity_id=activity_id, stream_type=stream_constants.STREAM_TYPE_SPEED, stream_waypoints=_SPEED
            ),
            stream_models.ActivityStreams(
                activity_id=other_id, stream_type=stream_constants.STREAM_TYPE_HR, stream_waypoints=_HR[:1]
            ),
        ]
    )
    db.commit()

    streams = activity_streams_integration.list_streams_for_derivation(activity_id, db)

    assert sorted((stream.stream_type, stream.stream_waypoints) for stream in streams) == sorted(
        [(stream_constants.STREAM_TYPE_HR, _HR), (stream_constants.STREAM_TYPE_SPEED, _SPEED)]
    )
    assert all(type(stream.stream_type) is int for stream in streams)


def test_a_stream_stored_with_null_points_comes_back_as_stored(db):
    activity_id = _activity(db)
    broken = stream_models.ActivityStreams(
        activity_id=activity_id, stream_type=stream_constants.STREAM_TYPE_SPEED, stream_waypoints=_SPEED
    )
    db.add_all(
        [
            stream_models.ActivityStreams(
                activity_id=activity_id, stream_type=stream_constants.STREAM_TYPE_HR, stream_waypoints=_HR
            ),
            broken,
        ]
    )
    db.flush()
    # Written past the model, as an old row could hold it: a JSON null, which the column's NOT NULL lets through.
    db.execute(text("UPDATE activities_streams SET stream_waypoints = 'null' WHERE id = :id"), {"id": broken.id})
    db.commit()

    streams = activity_streams_integration.list_streams_for_derivation(activity_id, db)

    assert sorted((stream.stream_type, stream.stream_waypoints) for stream in streams) == [
        (stream_constants.STREAM_TYPE_HR, _HR),
        (stream_constants.STREAM_TYPE_SPEED, None),
    ]


def test_an_activity_without_streams_has_none(db):
    assert activity_streams_integration.list_streams_for_derivation(_activity(db), db) == []
