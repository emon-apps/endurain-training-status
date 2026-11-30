"""The fatigue rating of a day is versioned against real PostgreSQL."""

import threading
import time
import uuid
from collections.abc import Generator
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.crud as ts_crud
import modules.training_status.models as ts_models
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=15)
_OTHER = uuid.UUID(int=16)
_DAY = date(2026, 11, 20)


@pytest.fixture(autouse=True)
def _no_cached_status():
    yield
    ts_service._cache.pop(_USER, None)


def _client(factory) -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: _USER
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None

    def session() -> Generator[Session]:
        with factory() as db:
            yield db

    app.dependency_overrides[core_database.get_db] = session
    return TestClient(app)


def _rows(factory, user_id: uuid.UUID = _USER) -> list[tuple[date, int | None, int]]:
    fatigue = ts_models.TrainingStatusFatigue
    with factory() as db:
        query = select(fatigue.date, fatigue.rating, fatigue.version).where(fatigue.user_id == user_id)
        return sorted(tuple(row) for row in db.execute(query))


def _save(factory, rating: int | None, if_match: str, day: date = _DAY) -> ts_schema.FatigueRatingRead:
    with factory() as db:
        return ts_service.set_fatigue_rating(_USER, day, ts_schema.FatigueLevel(rating=rating), db, if_match=if_match)


def test_the_read_carries_the_version_as_etag_from_0_without_a_row(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    path = f"/training_status/fatigue/{_DAY.isoformat()}"

    empty = client.get(path)
    assert (empty.status_code, empty.headers["ETag"], empty.json()) == (
        200,
        '"0"',
        {"date": "2026-11-20", "rating": None, "version": 0},
    )

    saved = client.put(path, json={"rating": 3}, headers={"If-Match": '"0"'})
    assert (saved.status_code, saved.headers["ETag"], saved.json()) == (
        200,
        '"1"',
        {"date": "2026-11-20", "rating": 3, "version": 1},
    )

    read = client.get(path)
    assert (read.headers["ETag"], read.json()) == ('"1"', {"date": "2026-11-20", "rating": 3, "version": 1})


def test_a_write_at_the_current_version_passes_and_the_same_write_again_is_refused(pg_factory):
    ensure_user(pg_factory, _USER)

    saved = _save(pg_factory, 3, '"0"')
    assert (saved.date, saved.rating, saved.version) == (_DAY, 3, 1)

    with pytest.raises(core_exceptions.PreconditionFailedError):
        _save(pg_factory, 4, '"0"')
    assert _rows(pg_factory) == [(_DAY, 3, 1)]

    replaced = _save(pg_factory, 4, '"1"')
    assert (replaced.rating, replaced.version) == (4, 2)


def test_a_stale_version_on_an_existing_row_writes_nothing(pg_factory):
    ensure_user(pg_factory, _USER)
    _save(pg_factory, 3, '"0"')
    _save(pg_factory, 5, '"1"')

    with pytest.raises(core_exceptions.PreconditionFailedError):
        _save(pg_factory, None, '"1"')

    assert _rows(pg_factory) == [(_DAY, 5, 2)]


def test_a_stale_version_is_refused_by_the_route_with_412(pg_factory):
    ensure_user(pg_factory, _USER)
    _save(pg_factory, 3, '"0"')

    response = _client(pg_factory).put(
        f"/training_status/fatigue/{_DAY.isoformat()}", json={"rating": 1}, headers={"If-Match": '"0"'}
    )

    assert response.status_code == 412
    assert _rows(pg_factory) == [(_DAY, 3, 1)]


def test_a_cleared_rating_keeps_its_row_and_its_version_goes_on_rising(pg_factory):
    ensure_user(pg_factory, _USER)
    _save(pg_factory, 3, '"0"')

    cleared = _save(pg_factory, None, '"1"')
    assert (cleared.rating, cleared.version) == (None, 2)
    assert _rows(pg_factory) == [(_DAY, None, 2)]

    # a client still holding version 1 cannot write over the clearing
    with pytest.raises(core_exceptions.PreconditionFailedError):
        _save(pg_factory, 4, '"1"')

    rated_again = _save(pg_factory, 4, '"2"')
    assert (rated_again.rating, rated_again.version) == (4, 3)
    assert _rows(pg_factory) == [(_DAY, 4, 3)]


def test_clearing_a_day_without_a_row_creates_nothing(pg_factory):
    ensure_user(pg_factory, _USER)

    response = _client(pg_factory).put(
        f"/training_status/fatigue/{_DAY.isoformat()}", json={"rating": None}, headers={"If-Match": '"0"'}
    )

    assert (response.status_code, response.headers["ETag"], response.json()) == (
        200,
        '"0"',
        {"date": "2026-11-20", "rating": None, "version": 0},
    )
    assert _rows(pg_factory) == []


def test_a_cleared_rating_is_not_handed_to_the_engine(pg_factory):
    ensure_user(pg_factory, _USER)
    other_day = _DAY - timedelta(days=1)
    _save(pg_factory, 2, '"0"', other_day)
    _save(pg_factory, 3, '"0"')
    _save(pg_factory, None, '"1"')

    with pg_factory() as db:
        ratings = ts_crud.get_fatigue_ratings(_USER, db)
        stamp = ts_crud.get_fatigue_stamp(_USER, db)

    assert [(r.date, r.rating) for r in ratings] == [(other_day, 2)]
    # one day still rated; the versions of both rows, the cleared one included
    assert stamp == (1, 3)


def test_the_rating_of_someone_else_is_neither_read_nor_touched(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        db.add(ts_models.TrainingStatusFatigue(user_id=_OTHER, date=_DAY, rating=5))
        db.commit()
    client = _client(pg_factory)
    path = f"/training_status/fatigue/{_DAY.isoformat()}"

    read = client.get(path)
    assert read.json() == {"date": "2026-11-20", "rating": None, "version": 0}

    for rating, version in ((2, '"0"'), (None, '"1"')):
        assert client.put(path, json={"rating": rating}, headers={"If-Match": version}).status_code == 200

    assert _rows(pg_factory) == [(_DAY, None, 2)]
    assert _rows(pg_factory, _OTHER) == [(_DAY, 5, 1)]
    with pg_factory() as db:
        assert ts_crud.get_fatigue_ratings(_USER, db) == []
        assert [(r.date, r.rating) for r in ts_crud.get_fatigue_ratings(_OTHER, db)] == [(_DAY, 5)]


def _wait_until_blocked_by(factory, pid: int) -> None:
    blocked = text("SELECT count(*) FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid))")
    deadline = time.monotonic() + 10
    # One session per look: pg_stat_activity is a snapshot held until the end of the transaction.
    while True:
        with factory() as db:
            if db.execute(blocked, {"pid": pid}).scalar_one():
                return
        if time.monotonic() > deadline:
            raise AssertionError("the second save never waited on the first one's row")
        time.sleep(0.05)


def test_the_second_of_two_concurrent_first_ratings_of_a_day_is_refused(pg_factory):
    """Both read no row at version 0; the unique day index refuses the second insert, which answers 412."""
    ensure_user(pg_factory, _USER)
    outcome: list[object] = []

    def second() -> None:
        try:
            outcome.append(_save(pg_factory, 5, '"0"'))
        except Exception as err:
            outcome.append(err)

    with pg_factory() as first:
        ts_crud.save_fatigue_rating(_USER, _DAY, ts_schema.FatigueLevel(rating=2), '"0"', first)
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        thread = threading.Thread(target=second)
        thread.start()
        _wait_until_blocked_by(pg_factory, pid)
        first.commit()
    thread.join(timeout=20)

    assert len(outcome) == 1
    assert isinstance(outcome[0], core_exceptions.PreconditionFailedError)
    assert "uq_training_status_fatigue_user_date" in str(outcome[0].__cause__)
    assert _rows(pg_factory) == [(_DAY, 2, 1)]
