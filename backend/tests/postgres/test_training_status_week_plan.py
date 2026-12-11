"""Preferred session days and moved sessions of the training status against real PostgreSQL."""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

import pytest

import core.exceptions as core_exceptions
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from modules.training_status import suggest
from tests._helpers.db import ensure_user
from tests.training_status import helpers, histories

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


def test_one_running_day_a_week_is_stored_and_read_back(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        saved = ts_service.set_session_days(
            _USER, ts_schema.SessionDays(vo2max=None, threshold=None, hills=None, runs_per_week=1), db, if_match='"0"'
        )
    assert (saved.runs_per_week, saved.version) == (1, 1)
    with pg_factory() as db:
        assert ts_service.read_session_days(_USER, db).runs_per_week == 1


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


_MONDAY = date(2026, 12, 7)
_WEEK = [_MONDAY + timedelta(days=k) for k in range(7)]


@pytest.fixture
def week(pg_factory) -> Iterator[list[Any]]:
    """Monday of a week the real engine plans from two months of running; strength done in it is appended."""
    ensure_user(pg_factory, _USER)
    done: list[Any] = []

    class Clock(date):
        @classmethod
        def today(cls) -> date:
            return _MONDAY

    def inputs(_user_id: uuid.UUID, _db: object) -> tuple[list[Any], list[Any], dict[Any, int]]:
        activities = [*histories.training(_MONDAY - timedelta(days=60), _MONDAY - timedelta(days=2)), *done]
        return activities, helpers.nights(60, today=_MONDAY - timedelta(days=1)), {a.activity_id: 0 for a in activities}

    with patch.object(ts_service, "date", Clock), patch.object(ts_service, "load_inputs", inputs):
        yield done
    for state in (ts_service._cache, ts_service._summaries, ts_service._context, ts_service._building):
        state.clear()


def _lift(day: date) -> Any:
    return helpers.activity(day, 1000, minutes=40, sport="strength")


def _sessions(pg_factory) -> dict[str, dict[str, Any]]:
    with pg_factory() as db:
        return {s["slot"]: s for s in ts_service.get_status(_USER, db)["suggestion"]["strength"]["sessions"]}


def _move(pg_factory, slot: str, day: date) -> bool:
    """Whether the move is taken; a refusal writes nothing."""
    try:
        with pg_factory() as db:
            ts_service.create_move(_USER, ts_schema.MoveCreate(role=f"strength_{slot}", day=day), db)
    except core_exceptions.InvalidInputError:
        return False
    return True


def _moved(pg_factory) -> list[tuple[str, date]]:
    with pg_factory() as db:
        return sorted((m.role, m.day) for m in ts_service.ts_crud.get_moves(_USER, _MONDAY, db))


def test_each_strength_session_moves_on_its_own_and_its_move_is_cancelled(pg_factory, week):
    sunday = _WEEK[-1]
    with pg_factory() as db:
        a = ts_service.create_move(_USER, ts_schema.MoveCreate(role="strength_a", day=_MONDAY), db)
    with pg_factory() as db:
        ts_service.create_move(_USER, ts_schema.MoveCreate(role="strength_b", day=sunday), db)
    assert _moved(pg_factory) == [("strength_a", _MONDAY), ("strength_b", sunday)]

    with pg_factory() as db:
        ts_service.cancel_move(_USER, a.id, db)
    assert _moved(pg_factory) == [("strength_b", sunday)]


def test_a_strength_session_moves_to_a_day_if_and_only_if_the_week_offers_it(pg_factory, week):
    week.append(_lift(_MONDAY))
    sessions = _sessions(pg_factory)
    (done,) = [slot for slot, s in sessions.items() if s["is_done"]]
    (other,) = [slot for slot in sessions if slot != done]
    offered = sessions[other]["move_days"]

    taken = {day for day in _WEEK if _move(pg_factory, other, day)}

    assert taken == {day for day in _WEEK if day.isoformat() in offered}
    assert _WEEK[1] not in taken and taken
    assert _moved(pg_factory) == [(f"strength_{other}", max(taken))]


def test_a_strength_session_done_does_not_move(pg_factory, week):
    week.append(_lift(_MONDAY))
    (done,) = [slot for slot, s in _sessions(pg_factory).items() if s["is_done"]]

    assert not any(_move(pg_factory, done, day) for day in _WEEK)
    assert _moved(pg_factory) == []


def test_a_strength_session_does_not_move_next_to_a_session_done_yesterday(pg_factory, week):
    week.append(_lift(_MONDAY - timedelta(days=1)))
    slot = next(iter(_sessions(pg_factory)))

    assert not _move(pg_factory, slot, _MONDAY)
    assert _move(pg_factory, slot, _WEEK[1])


def test_a_strength_session_does_not_move_next_to_the_other_one_moved(pg_factory, week):
    first, second = _sessions(pg_factory)
    assert _move(pg_factory, second, _WEEK[3])

    assert not _move(pg_factory, first, _WEEK[2])
    assert not _move(pg_factory, first, _WEEK[4])
    assert _move(pg_factory, first, _WEEK[5])
    assert _moved(pg_factory) == sorted([(f"strength_{second}", _WEEK[3]), (f"strength_{first}", _WEEK[5])])


def test_a_strength_session_moves_next_to_the_other_one_where_the_week_put_it(pg_factory, week):
    sessions = _sessions(pg_factory)
    first, second = sessions
    assert not any(r["code"] in ("moved", "preferred") for r in sessions[second]["reasons"])
    placed = date.fromisoformat(sessions[second]["day"])
    beside = placed + timedelta(days=1) if placed < _WEEK[-1] else placed - timedelta(days=1)

    assert _move(pg_factory, first, beside)
    assert _moved(pg_factory) == [(f"strength_{first}", beside)]
