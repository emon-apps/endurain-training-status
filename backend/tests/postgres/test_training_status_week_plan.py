"""Preferred session days and moved sessions of the training status against real PostgreSQL."""

import uuid
from datetime import date, timedelta

import pytest

import core.exceptions as core_exceptions
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from modules.training_status import suggest
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=8)


def test_preferred_days_start_empty_and_follow_their_version(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        assert ts_service.read_session_days(_USER, db) == ts_schema.SessionDaysRead(
            vo2max=None, threshold=None, hills=None, runs_per_week=None, version=0
        )

    with pg_factory() as db:
        saved = ts_service.set_session_days(
            _USER, ts_schema.SessionDays(vo2max=1, threshold=None, hills=3, runs_per_week=5), db, if_match='"0"'
        )
    assert (saved.vo2max, saved.threshold, saved.hills, saved.runs_per_week, saved.version) == (1, None, 3, 5, 1)
    with pg_factory() as db:
        assert ts_service.read_session_days(_USER, db).runs_per_week == 5

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_session_days(
            _USER,
            ts_schema.SessionDays(vo2max=None, threshold=None, hills=None, runs_per_week=None),
            db,
            if_match='"0"',
        )

    with pg_factory() as db:
        cleared = ts_service.set_session_days(
            _USER, ts_schema.SessionDays(vo2max=None, threshold=4, hills=None, runs_per_week=None), db, if_match='"1"'
        )
    assert (cleared.vo2max, cleared.threshold, cleared.hills, cleared.runs_per_week, cleared.version) == (
        None,
        4,
        None,
        None,
        2,
    )


def test_a_second_move_of_a_session_replaces_the_first(pg_factory):
    ensure_user(pg_factory, _USER)
    today = date.today()
    sunday = suggest.monday(today) + timedelta(days=6)
    with pg_factory() as db:
        ts_service.create_move(_USER, ts_schema.MoveCreate(role="main", day=today), db)
    with pg_factory() as db:
        second = ts_service.create_move(_USER, ts_schema.MoveCreate(role="main", day=sunday), db)
    with pg_factory() as db:
        ts_service.create_move(_USER, ts_schema.MoveCreate(role="long", day=sunday), db)

    with pg_factory() as db:
        moves = ts_service.ts_crud.get_moves(_USER, suggest.monday(today), db)
    assert sorted((m.role, m.day) for m in moves) == [("long", sunday), ("main", sunday)]
    assert second.id in {m.id for m in moves}


def test_a_session_moves_only_within_the_rest_of_the_week(pg_factory):
    ensure_user(pg_factory, _USER)
    today = date.today()
    for day in (today - timedelta(days=1), suggest.monday(today) + timedelta(days=7)):
        with pg_factory() as db, pytest.raises(core_exceptions.InvalidInputError):
            ts_service.create_move(_USER, ts_schema.MoveCreate(role="upkeep", day=day), db)


def test_a_cancelled_move_is_gone_and_an_unknown_one_is_not_found(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        move = ts_service.create_move(_USER, ts_schema.MoveCreate(role="upkeep", day=date.today()), db)
    with pg_factory() as db:
        ts_service.cancel_move(_USER, move.id, db)
    with pg_factory() as db:
        assert ts_service.ts_crud.get_moves(_USER, suggest.monday(date.today()), db) == []
    with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
        ts_service.cancel_move(_USER, move.id, db)


def test_each_strength_session_moves_on_its_own_and_its_move_is_cancelled(pg_factory):
    ensure_user(pg_factory, _USER)
    today = date.today()
    sunday = suggest.monday(today) + timedelta(days=6)
    with pg_factory() as db:
        a = ts_service.create_move(_USER, ts_schema.MoveCreate(role="strength_a", day=today), db)
    with pg_factory() as db:
        ts_service.create_move(_USER, ts_schema.MoveCreate(role="strength_b", day=sunday), db)
    with pg_factory() as db:
        assert sorted((m.role, m.day) for m in ts_service.ts_crud.get_moves(_USER, suggest.monday(today), db)) == [
            ("strength_a", today),
            ("strength_b", sunday),
        ]

    with pg_factory() as db:
        ts_service.cancel_move(_USER, a.id, db)
    with pg_factory() as db:
        moves = ts_service.ts_crud.get_moves(_USER, suggest.monday(today), db)
    assert [(m.role, m.day) for m in moves] == [("strength_b", sunday)]
