"""The revision that adds the strength switch, run on real PostgreSQL over settings saved before it."""

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from tests._helpers import alembic_chain
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=41)
_BEFORE = "a6d2f9c4e813"
_SWITCH = "3e8b5d1c9f27"
_COLUMNS = sa.text(
    "SELECT column_name FROM information_schema.columns WHERE table_name = 'training_status_strength_settings'"
)


def test_settings_saved_before_the_switch_keep_strength_suggested_and_the_downgrade_drops_it(upgrade_db):
    alembic_chain.upgrade(upgrade_db, _BEFORE)
    ensure_user(sessionmaker(bind=upgrade_db), _USER)
    with upgrade_db.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO training_status_strength_settings (id, user_id, equipment, day_a, day_b, version) "
                "VALUES (gen_random_uuid(), :user_id, '[\"bands\"]', 1, 4, 3)"
            ),
            {"user_id": _USER},
        )

    alembic_chain.upgrade(upgrade_db, _SWITCH)
    with upgrade_db.connect() as connection:
        rows = connection.execute(
            sa.text("SELECT enabled, equipment, day_a, day_b, version FROM training_status_strength_settings")
        ).all()
    assert rows == [(True, ["bands"], 1, 4, 3)]

    alembic_chain.downgrade(upgrade_db, _BEFORE)
    with upgrade_db.connect() as connection:
        assert "enabled" not in connection.execute(_COLUMNS).scalars().all()
        assert connection.execute(sa.text("SELECT day_a FROM training_status_strength_settings")).all() == [(1,)]
