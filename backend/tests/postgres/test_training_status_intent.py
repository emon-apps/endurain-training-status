"""The state of mind is versioned against real PostgreSQL, and each account keeps its own."""

import threading
import uuid
from collections.abc import Generator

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
from tests._helpers.db import ensure_user, wait_until_blocked_by

_USER = uuid.UUID(int=71)
_OTHER = uuid.UUID(int=72)
_PATH = "/training_status/intent"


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
    intents = ts_models.TrainingStatusIntent
    with factory() as db:
        return [
            tuple(row) for row in db.execute(select(intents.intent, intents.version).where(intents.user_id == user_id))
        ]


def _intent(value: str) -> "ts_schema.Intent":
    return ts_schema.Intent.model_validate({"intent": value})


def test_the_read_carries_the_version_as_etag_from_0_without_a_row(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    empty = client.get(_PATH)
    assert (empty.status_code, empty.headers["ETag"]) == (200, '"0"')
    assert empty.json() == {"intent": "normal", "version": 0}
    assert _rows(pg_factory) == []

    saved = client.put(_PATH, json={"intent": "performance"}, headers={"If-Match": '"0"'})
    assert (saved.status_code, saved.headers["ETag"]) == (200, '"1"')
    assert saved.json() == {"intent": "performance", "version": 1}

    read = client.get(_PATH)
    assert (read.headers["ETag"], read.json()) == ('"1"', saved.json())
    assert _rows(pg_factory) == [("performance", 1)]


def test_a_write_at_the_current_version_passes_and_the_same_write_again_is_refused(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    first = client.put(_PATH, json={"intent": "maintain"}, headers={"If-Match": '"0"'})
    again = client.put(_PATH, json={"intent": "maintain"}, headers={"If-Match": '"0"'})

    assert (first.status_code, again.status_code) == (200, 412)
    assert _rows(pg_factory) == [("maintain", 1)]

    with pg_factory() as db:
        replaced = ts_service.set_intent(_USER, _intent("performance"), db, if_match='"1"')
    assert replaced == ts_schema.IntentRead(intent="performance", version=2)


def test_a_stale_version_on_an_existing_row_writes_nothing(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.set_intent(_USER, _intent("maintain"), db, if_match='"0"')
    with pg_factory() as db:
        ts_service.set_intent(_USER, _intent("performance"), db, if_match='"1"')

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_intent(_USER, _intent("normal"), db, if_match='"1"')

    assert _rows(pg_factory) == [("performance", 2)]


def test_a_value_out_of_the_list_is_refused_and_writes_nothing(pg_factory):
    ensure_user(pg_factory, _USER)

    response = _client(pg_factory).put(_PATH, json={"intent": "race"}, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    assert _rows(pg_factory) == []


def test_the_state_of_mind_of_someone_else_is_neither_read_nor_touched(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        ts_service.set_intent(_OTHER, _intent("performance"), db, if_match='"0"')
    client = _client(pg_factory)

    assert client.get(_PATH).json() == {"intent": "normal", "version": 0}
    assert client.put(_PATH, json={"intent": "maintain"}, headers={"If-Match": '"1"'}).status_code == 412
    for value, version in (("maintain", '"0"'), ("normal", '"1"')):
        assert client.put(_PATH, json={"intent": value}, headers={"If-Match": version}).status_code == 200

    assert _rows(pg_factory) == [("normal", 2)]
    assert _rows(pg_factory, _OTHER) == [("performance", 1)]
    assert _client(pg_factory, _OTHER).get(_PATH).json() == {"intent": "performance", "version": 1}


def test_the_second_of_two_concurrent_first_saves_is_refused(pg_factory):
    """Both read no row at version 0; the unique user index refuses the second insert, which answers 412."""
    ensure_user(pg_factory, _USER)
    outcome: list[object] = []

    def second() -> None:
        with pg_factory() as db:
            try:
                outcome.append(ts_service.set_intent(_USER, _intent("performance"), db, if_match='"0"'))
            except Exception as err:
                outcome.append(err)

    with pg_factory() as first:
        ts_crud.save_intent(_USER, _intent("maintain"), '"0"', first)
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        thread = threading.Thread(target=second)
        thread.start()
        wait_until_blocked_by(pg_factory, pid)
        first.commit()
    thread.join(timeout=20)

    assert len(outcome) == 1
    assert isinstance(outcome[0], core_exceptions.PreconditionFailedError)
    assert _rows(pg_factory) == [("maintain", 1)]
