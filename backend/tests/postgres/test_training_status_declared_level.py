"""The declared level of the training status against real PostgreSQL: its version, its clearing, its owner."""

import uuid
from datetime import date, timedelta

import pytest

import core.exceptions as core_exceptions
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=71)
_OTHER = uuid.UUID(int=72)
_NONE = {"race_kind": None, "race_seconds": None, "race_day": None, "vma_kmh": None, "vma_day": None}


def _level(days_ago: int, vma_kmh: float | None = 16.5) -> ts_schema.DeclaredLevel:
    day = date.today() - timedelta(days=days_ago)
    return ts_schema.DeclaredLevel(
        race_kind="10k", race_seconds=2700, race_day=day, vma_kmh=vma_kmh, vma_day=None if vma_kmh is None else day
    )


def test_the_declared_level_starts_empty_and_follows_its_version(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        assert ts_service.read_declared_level(_USER, db) == ts_schema.DeclaredLevelRead(**_NONE, version=0)

    level = _level(60)
    with pg_factory() as db:
        saved = ts_service.set_declared_level(_USER, level, db, if_match='"0"')
    assert saved == ts_schema.DeclaredLevelRead(**level.model_dump(), version=1)

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_declared_level(_USER, _level(10), db, if_match='"0"')

    with pg_factory() as db:
        assert ts_service.read_declared_level(_USER, db) == saved

    with pg_factory() as db:
        cleared = ts_service.set_declared_level(_USER, ts_schema.DeclaredLevel(**_NONE), db, if_match='"1"')
    assert cleared == ts_schema.DeclaredLevelRead(**_NONE, version=2)
    with pg_factory() as db:
        assert ts_service.read_declared_level(_USER, db) == cleared


def test_a_user_neither_reads_nor_writes_another_users_level(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        mine = ts_service.set_declared_level(_USER, _level(60), db, if_match='"0"')

    with pg_factory() as db:
        assert ts_service.read_declared_level(_OTHER, db).version == 0
    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_declared_level(_OTHER, _level(20, None), db, if_match=f'"{mine.version}"')
    with pg_factory() as db:
        theirs = ts_service.set_declared_level(_OTHER, _level(20, None), db, if_match='"0"')

    assert theirs.vma_kmh is None
    with pg_factory() as db:
        assert ts_service.read_declared_level(_USER, db) == mine


def test_a_level_grown_older_than_two_years_is_still_read(pg_factory):
    ensure_user(pg_factory, _USER)
    old = date.today() - timedelta(days=900)
    with pg_factory() as db:
        ts_service.ts_crud.save_declared_level(
            _USER,
            ts_schema.DeclaredLevel.model_construct(
                race_kind="half", race_seconds=4955, race_day=old, vma_kmh=None, vma_day=None
            ),
            '"0"',
            db,
        )
        db.commit()

    with pg_factory() as db:
        assert ts_service.read_declared_level(_USER, db) == ts_schema.DeclaredLevelRead(
            race_kind="half", race_seconds=4955, race_day=old, vma_kmh=None, vma_day=None, version=1
        )
