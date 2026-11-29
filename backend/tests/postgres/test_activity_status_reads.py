"""What the activities surface hands to the training status about a user's activities, against real PostgreSQL.

The training status counts, lists and orders every activity of its owner: a private, hidden or live Strava activity
is still the athlete's own training, so none of these reads applies the visibility a non-owner sees. Each read is for
one owner, and a neighbour's activities are seeded so that a missing owner filter shows.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

import modules.activities.activity.constants as activity_constants
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity.integration_service as activity_integration
import modules.activities.activity.models as activity_models
from tests._helpers.db import ensure_user

_FIRST = uuid.UUID("11111111-1111-4111-8111-111111111111")
_IDLE = uuid.UUID("22222222-2222-4222-8222-222222222222")
_THIRD = uuid.UUID("33333333-3333-4333-8333-333333333333")
_START = datetime(2026, 3, 1, 7, tzinfo=UTC)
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
    for user_id in (_FIRST, _IDLE, _THIRD):
        ensure_user(pg_factory, user_id)
    with pg_factory() as session:
        yield session


def _activity(
    db,
    user_id: uuid.UUID,
    hours: int,
    *,
    name: str | None = "Session",
    workout_rpe: int | None = None,
    activity_type: int = 1,
    **stored: object,
) -> uuid.UUID:
    start = _START + timedelta(hours=hours)
    activity = activity_crud.create_activity(
        activity_contracts.ActivityCore(
            user_id=user_id,
            name="Session",
            distance=5000,
            activity_type=activity_type,
            start_time=start.isoformat(),
            end_time=(start + timedelta(minutes=30)).isoformat(),
            timezone="UTC",
            total_elapsed_time=1800,
            total_timer_time=1800,
            workout_rpe=workout_rpe,
            visibility=0,
            **{flag: False for flag in _PRIVACY_FLAGS},
        ),
        db,
    )
    assert activity.id is not None
    # Written past the schema, which would not store a null name or the flags a non-owner read filters on.
    db.execute(
        update(activity_models.Activity).where(activity_models.Activity.id == activity.id).values(name=name, **stored)
    )
    db.commit()
    return activity.id


def _masked(db, user_id: uuid.UUID) -> list[uuid.UUID]:
    """One activity of each kind a non-owner read leaves out, oldest first."""
    return [
        _activity(db, user_id, 1, visibility=activity_constants.ActivityVisibility.PRIVATE.stored),
        _activity(db, user_id, 2, is_hidden=True),
        _activity(db, user_id, 3, strava_activity_id=123456789),
        _activity(db, user_id, 4, hide_start_time=True, hide_location=True),
    ]


def test_the_users_with_an_activity_come_a_page_at_a_time_ascending(db):
    _activity(db, _THIRD, 0)
    _activity(db, _FIRST, 1)
    _activity(db, _FIRST, 2)

    assert activity_integration.list_user_ids_with_activities(None, 10, db) == [_FIRST, _THIRD]
    assert activity_integration.list_user_ids_with_activities(None, 1, db) == [_FIRST]
    assert activity_integration.list_user_ids_with_activities(_FIRST, 1, db) == [_THIRD]
    assert activity_integration.list_user_ids_with_activities(_IDLE, 10, db) == [_THIRD]
    assert activity_integration.list_user_ids_with_activities(_THIRD, 10, db) == []


def test_the_count_is_every_activity_of_the_owner_masked_or_not(db):
    _activity(db, _FIRST, 0)
    _masked(db, _FIRST)
    _activity(db, _THIRD, 0)

    assert activity_integration.count_owned_activities(_FIRST, db) == 5
    assert activity_integration.count_owned_activities(_THIRD, db) == 1
    assert activity_integration.count_owned_activities(_IDLE, db) == 0


def test_the_ids_are_every_activity_of_the_owner_newest_first(db):
    # inserted out of order, so that only the sort puts them newest first
    middle = _activity(db, _FIRST, 10, activity_type=4)
    masked = _masked(db, _FIRST)
    newest = _activity(db, _FIRST, 20)
    _activity(db, _THIRD, 15)

    assert activity_integration.list_owned_activity_ids_newest_first(_FIRST, db) == [newest, middle, *masked[::-1]]
    assert activity_integration.list_owned_activity_ids_newest_first(_IDLE, db) == []


def test_the_status_refs_carry_the_stored_name_start_and_exertion(db):
    tempo = _activity(db, _FIRST, 0, name="Tempo", workout_rpe=70)
    unnamed = _activity(db, _FIRST, 5, name=None)
    masked = _masked(db, _FIRST)
    _activity(db, _THIRD, 0, name="Theirs", workout_rpe=90)

    refs = activity_integration.list_owned_activities_for_status(_FIRST, db)

    by_id = {ref.id: ref for ref in refs}
    assert len(refs) == len(by_id) == 6
    assert set(by_id) == {tempo, unnamed, *masked}
    assert by_id[tempo] == activity_contracts.ActivityStatusRef(
        id=tempo, name="Tempo", start_time=_START, workout_rpe=70
    )
    assert by_id[unnamed] == activity_contracts.ActivityStatusRef(
        id=unnamed, name=None, start_time=_START + timedelta(hours=5), workout_rpe=None
    )
    assert type(by_id[tempo].workout_rpe) is int
    assert activity_integration.list_owned_activities_for_status(_IDLE, db) == []
