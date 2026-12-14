"""The chosen quality is versioned against real PostgreSQL, counts its weeks from the week it was saved, and ends."""

import uuid
from collections.abc import Generator
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.models as ts_models
import modules.training_status.router as ts_router
import modules.training_status.service as ts_service
import modules.users.users.crud as users_crud
from modules.training_status import suggest
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=81)
_OTHER = uuid.UUID(int=82)
_PATH = "/training_status/focus"
_EMPTY = {"quality": None, "weeks": None, "last_day": None}


@pytest.fixture(autouse=True)
def _no_cached_status():
    yield
    for user_id in (_USER, _OTHER):
        ts_service._cache.pop(user_id, None)


def _client(factory, user_id: uuid.UUID = _USER) -> TestClient:
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: user_id
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None

    def session() -> Generator[Session]:
        with factory() as db:
            yield db

    app.dependency_overrides[core_database.get_db] = session
    return TestClient(app)


def _rows(factory, user_id: uuid.UUID = _USER) -> list[tuple]:
    focuses = ts_models.TrainingStatusFocus
    with factory() as db:
        query = select(focuses.quality, focuses.weeks, focuses.first_day, focuses.version)
        return [tuple(row) for row in db.execute(query.where(focuses.user_id == user_id))]


def _move_first_day(factory, first_day: date, user_id: uuid.UUID = _USER) -> None:
    """Stands for a choice saved in an earlier week: the row as it would be, its version untouched."""
    with factory() as db:
        db.execute(
            update(ts_models.TrainingStatusFocus)
            .where(ts_models.TrainingStatusFocus.user_id == user_id)
            .values(first_day=first_day)
        )
        db.commit()


def _monday() -> date:
    return suggest.monday(date.today())


def test_without_a_row_the_choice_reads_empty_at_version_0(pg_factory):
    ensure_user(pg_factory, _USER)

    response = _client(pg_factory).get(_PATH)

    assert (response.status_code, response.headers["ETag"]) == (200, '"0"')
    assert response.json() == {**_EMPTY, "version": 0}
    assert _rows(pg_factory) == []


def test_a_saved_choice_lasts_its_weeks_from_the_monday_of_this_week(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    last_day = _monday() + timedelta(days=7 * 3 - 1)

    saved = client.put(_PATH, json={"quality": "vo2max", "weeks": 3}, headers={"If-Match": '"0"'})

    expected = {"quality": "vo2max", "weeks": 3, "last_day": last_day.isoformat(), "version": 1}
    assert (saved.status_code, saved.headers["ETag"], saved.json()) == (200, '"1"', expected)
    read = client.get(_PATH)
    assert (read.headers["ETag"], read.json()) == ('"1"', expected)
    assert _rows(pg_factory) == [("vo2max", 3, _monday(), 1)]


def test_saving_the_same_choice_a_week_later_counts_its_weeks_from_the_new_week(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    client.put(_PATH, json={"quality": "hills", "weeks": 2}, headers={"If-Match": '"0"'})
    _move_first_day(pg_factory, _monday() - timedelta(days=7))
    assert client.get(_PATH).json()["last_day"] == (_monday() + timedelta(days=6)).isoformat()

    again = client.put(_PATH, json={"quality": "hills", "weeks": 2}, headers={"If-Match": '"1"'})

    assert again.status_code == 200
    assert again.json()["last_day"] == (_monday() + timedelta(days=13)).isoformat()
    assert _rows(pg_factory) == [("hills", 2, _monday(), 2)]


def test_a_choice_whose_weeks_have_run_reads_as_none_and_keeps_its_version(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    client.put(_PATH, json={"quality": "threshold", "weeks": 2}, headers={"If-Match": '"0"'})
    _move_first_day(pg_factory, _monday() - timedelta(days=14))

    ended = client.get(_PATH)

    assert (ended.headers["ETag"], ended.json()) == ('"1"', {**_EMPTY, "version": 1})
    assert _rows(pg_factory) == [("threshold", 2, _monday() - timedelta(days=14), 1)]
    chosen = client.put(_PATH, json={"quality": "hills", "weeks": 1}, headers={"If-Match": '"1"'})
    assert (chosen.status_code, chosen.json()["quality"]) == (200, "hills")


def test_clearing_the_choice_empties_the_row_and_moves_the_version(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    client.put(_PATH, json={"quality": "hills", "weeks": 4}, headers={"If-Match": '"0"'})

    cleared = client.put(_PATH, json={"quality": None, "weeks": None}, headers={"If-Match": '"1"'})

    assert (cleared.status_code, cleared.headers["ETag"]) == (200, '"2"')
    assert cleared.json() == {**_EMPTY, "version": 2}
    assert client.get(_PATH).json() == {**_EMPTY, "version": 2}
    assert _rows(pg_factory) == [(None, None, None, 2)]


def test_a_stale_version_writes_no_choice(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    client.put(_PATH, json={"quality": "hills", "weeks": 4}, headers={"If-Match": '"0"'})

    stale = client.put(_PATH, json={"quality": "vo2max", "weeks": 2}, headers={"If-Match": '"0"'})

    assert stale.status_code == 412
    assert _rows(pg_factory) == [("hills", 4, _monday(), 1)]


def test_the_choice_of_someone_else_is_neither_read_nor_touched(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    _client(pg_factory, _OTHER).put(_PATH, json={"quality": "hills", "weeks": 6}, headers={"If-Match": '"0"'})
    client = _client(pg_factory)

    assert client.get(_PATH).json() == {**_EMPTY, "version": 0}
    assert client.put(_PATH, json={"quality": "vo2max", "weeks": 2}, headers={"If-Match": '"1"'}).status_code == 412
    assert client.put(_PATH, json={"quality": "vo2max", "weeks": 2}, headers={"If-Match": '"0"'}).status_code == 200

    assert _rows(pg_factory) == [("vo2max", 2, _monday(), 1)]
    assert _rows(pg_factory, _OTHER) == [("hills", 6, _monday(), 1)]


def test_the_choice_goes_with_the_account(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    for user_id in (_USER, _OTHER):
        _client(pg_factory, user_id).put(_PATH, json={"quality": "hills", "weeks": 6}, headers={"If-Match": '"0"'})

    with pg_factory() as db:
        users_crud.delete_user(_USER, db)
        db.commit()

    assert _rows(pg_factory) == []
    assert _rows(pg_factory, _OTHER) == [("hills", 6, _monday(), 1)]
