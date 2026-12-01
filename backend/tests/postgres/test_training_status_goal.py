"""The goal race of the training status against real PostgreSQL: its version, its removal, its owner."""

import uuid
from datetime import date, timedelta

import pytest

import core.exceptions as core_exceptions
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=61)
_OTHER = uuid.UUID(int=62)
_EMPTY = ts_schema.GoalRead(day=None, kind=None, distance_m=None, ascent_m=None, version=0)


def _trail(days: int) -> ts_schema.Goal:
    return ts_schema.Goal(day=date.today() + timedelta(days=days), kind="trail", distance_m=32000.0, ascent_m=1500.0)


def test_the_goal_starts_empty_and_follows_its_version(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        assert ts_service.read_goal(_USER, db) == _EMPTY

    goal = _trail(90)
    with pg_factory() as db:
        saved = ts_service.set_goal(_USER, goal, db, if_match='"0"')
    assert saved == ts_schema.GoalRead(**goal.model_dump(), version=1)

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_goal(_USER, _trail(30), db, if_match='"0"')

    with pg_factory() as db:
        assert ts_service.read_goal(_USER, db) == saved

    with pg_factory() as db:
        cleared = ts_service.set_goal(
            _USER, ts_schema.Goal(day=None, kind=None, distance_m=None, ascent_m=None), db, if_match='"1"'
        )
    assert cleared == _EMPTY.model_copy(update={"version": 2})
    with pg_factory() as db:
        assert ts_service.read_goal(_USER, db) == cleared


def test_a_user_neither_reads_nor_writes_another_users_goal(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        mine = ts_service.set_goal(_USER, _trail(60), db, if_match='"0"')

    with pg_factory() as db:
        assert ts_service.read_goal(_OTHER, db) == _EMPTY
    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_goal(_OTHER, _trail(20), db, if_match=f'"{mine.version}"')
    their_goal = _trail(20)
    with pg_factory() as db:
        theirs = ts_service.set_goal(_OTHER, their_goal, db, if_match='"0"')

    assert theirs.day == their_goal.day
    with pg_factory() as db:
        assert ts_service.read_goal(_USER, db) == mine


def test_a_goal_whose_day_has_passed_is_still_read(pg_factory):
    ensure_user(pg_factory, _USER)
    past = date.today() - timedelta(days=3)
    with pg_factory() as db:
        ts_service.ts_crud.save_goal(
            _USER, ts_schema.Goal.model_construct(day=past, kind="10k", distance_m=10000.0, ascent_m=None), '"0"', db
        )
        db.commit()

    with pg_factory() as db:
        assert ts_service.read_goal(_USER, db) == ts_schema.GoalRead(
            day=past, kind="10k", distance_m=10000.0, ascent_m=None, version=1
        )
