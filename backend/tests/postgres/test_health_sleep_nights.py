"""The nights the sleep surface hands to other modules, against real PostgreSQL.

The list carries four stored values and checks nothing on the way out: a night whose stored start is not before its
end is still a night, and refusing it would take down a reader's whole calculation.
"""

import uuid
from datetime import date, datetime

import pytest

import modules.health.health_sleep.integration_service as health_sleep_integration
import modules.health.health_sleep.models as sleep_models
from tests._helpers.db import ensure_user

_USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
_OTHER_USER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")


@pytest.fixture
def db(pg_factory):
    for user_id in (_USER_ID, _OTHER_USER_ID):
        ensure_user(pg_factory, user_id)
    with pg_factory() as session:
        yield session


def _seed(db):
    db.add_all(
        [
            sleep_models.HealthSleep(
                user_id=_USER_ID,
                date=date(2026, 3, 1),
                total_sleep_seconds=25000,
                resting_heart_rate=48,
                avg_overnight_hrv=62,
            ),
            sleep_models.HealthSleep(user_id=_USER_ID, date=date(2026, 3, 3)),
            sleep_models.HealthSleep(
                user_id=_USER_ID,
                date=date(2026, 3, 2),
                sleep_start_time_gmt=datetime(2026, 3, 2, 7, 0),
                sleep_end_time_gmt=datetime(2026, 3, 1, 23, 0),
                total_sleep_seconds=27000,
                resting_heart_rate=50,
                avg_overnight_hrv=58,
            ),
        ]
    )
    db.add_all(
        sleep_models.HealthSleep(
            user_id=_OTHER_USER_ID,
            date=date(2026, 3, day),
            total_sleep_seconds=30000 + day,
            resting_heart_rate=60 + day,
            avg_overnight_hrv=40 + day,
        )
        for day in range(4, 9)
    )
    db.commit()


def _values(nights):
    return [
        (night.date, night.total_sleep_seconds, night.resting_heart_rate, night.avg_overnight_hrv) for night in nights
    ]


def test_every_night_of_the_user_is_listed_newest_first(db):
    _seed(db)

    nights = health_sleep_integration.list_health_sleep_nights(_USER_ID, None, db)

    assert _values(nights) == [
        (date(2026, 3, 3), None, None, None),
        (date(2026, 3, 2), 27000, 50, 58),
        (date(2026, 3, 1), 25000, 48, 62),
    ]


def test_a_limit_keeps_the_newest_nights_of_the_user(db):
    _seed(db)

    nights = health_sleep_integration.list_health_sleep_nights(_USER_ID, 2, db)

    assert _values(nights) == [(date(2026, 3, 3), None, None, None), (date(2026, 3, 2), 27000, 50, 58)]


def test_the_count_holds_only_the_users_nights(db):
    _seed(db)

    assert health_sleep_integration.count_health_sleep_nights(_USER_ID, db) == 3
