"""The revision that adds the running days set, run on real PostgreSQL over preferred days saved before it."""

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from tests._helpers import alembic_chain
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=42)
_BEFORE = "3e8b5d1c9f27"
_RUNS = "7c4e2a9d1b63"
_COLUMNS = sa.text(
    "SELECT column_name FROM information_schema.columns WHERE table_name = 'training_status_session_days'"
)


def test_days_saved_before_the_setting_stay_automatic_and_the_downgrade_drops_it(upgrade_db):
    alembic_chain.upgrade(upgrade_db, _BEFORE)
    ensure_user(sessionmaker(bind=upgrade_db), _USER)
    with upgrade_db.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO training_status_session_days (id, user_id, vo2max_day, threshold_day, hills_day, version) "
                "VALUES (gen_random_uuid(), :user_id, 1, NULL, 4, 3)"
            ),
            {"user_id": _USER},
        )

    alembic_chain.upgrade(upgrade_db, _RUNS)
    with upgrade_db.connect() as connection:
        rows = connection.execute(
            sa.text("SELECT runs_per_week, vo2max_day, hills_day, version FROM training_status_session_days")
        ).all()
    assert rows == [(None, 1, 4, 3)]

    alembic_chain.downgrade(upgrade_db, _BEFORE)
    with upgrade_db.connect() as connection:
        assert "runs_per_week" not in connection.execute(_COLUMNS).scalars().all()
        assert connection.execute(sa.text("SELECT vo2max_day FROM training_status_session_days")).all() == [(1,)]
