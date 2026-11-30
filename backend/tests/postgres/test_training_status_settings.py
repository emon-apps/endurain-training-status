"""The easy heart rate setting is versioned against real PostgreSQL."""

import threading
import time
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
from tests._helpers.db import ensure_user

_USER = uuid.UUID(int=13)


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


def _rows(factory) -> list[tuple[int | None, int]]:
    settings = ts_models.TrainingStatusSettings
    with factory() as db:
        return [tuple(row) for row in db.execute(select(settings.easy_hr, settings.version))]


def test_the_read_carries_the_version_as_etag_from_0_without_a_row(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    empty = client.get("/training_status/settings")
    assert (empty.status_code, empty.headers["ETag"], empty.json()) == (200, '"0"', {"easy_hr": None, "version": 0})

    saved = client.put("/training_status/settings", json={"easy_hr": 130}, headers={"If-Match": '"0"'})
    assert (saved.status_code, saved.headers["ETag"]) == (200, '"1"')

    read = client.get("/training_status/settings")
    assert (read.headers["ETag"], read.json()) == ('"1"', {"easy_hr": 130, "version": 1})


def test_a_write_at_the_current_version_passes_and_the_same_write_again_is_refused(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        assert ts_service.read_settings(_USER, db) == ts_schema.SettingsRead(easy_hr=None, version=0)

    with pg_factory() as db:
        saved = ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=130), db, if_match='"0"')
    assert (saved.easy_hr, saved.version) == (130, 1)

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=140), db, if_match='"0"')
    assert _rows(pg_factory) == [(130, 1)]

    with pg_factory() as db:
        replaced = ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=140), db, if_match='"1"')
    assert (replaced.easy_hr, replaced.version) == (140, 2)


def test_a_stale_version_on_an_existing_row_writes_nothing(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=130), db, if_match='"0"')
    with pg_factory() as db:
        ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=135), db, if_match='"1"')

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=None), db, if_match='"1"')

    assert _rows(pg_factory) == [(135, 2)]


def test_clearing_the_value_keeps_the_one_row(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=130), db, if_match='"0"')
    with pg_factory() as db:
        cleared = ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=None), db, if_match='"1"')

    assert (cleared.easy_hr, cleared.version) == (None, 2)
    assert _rows(pg_factory) == [(None, 2)]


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


def test_the_second_of_two_concurrent_first_saves_is_refused(pg_factory):
    """Both read no row at version 0; the unique user index refuses the second insert, which answers 412."""
    ensure_user(pg_factory, _USER)
    outcome: list[object] = []

    def second() -> None:
        with pg_factory() as db:
            try:
                outcome.append(ts_service.set_settings(_USER, ts_schema.Settings(easy_hr=150), db, if_match='"0"'))
            except Exception as err:
                outcome.append(err)

    with pg_factory() as first:
        ts_crud.save_settings(_USER, ts_schema.Settings(easy_hr=130), '"0"', first)
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        thread = threading.Thread(target=second)
        thread.start()
        _wait_until_blocked_by(pg_factory, pid)
        first.commit()
    thread.join(timeout=20)

    assert len(outcome) == 1
    assert isinstance(outcome[0], core_exceptions.PreconditionFailedError)
    assert _rows(pg_factory) == [(130, 1)]


@pytest.mark.parametrize("easy_hr", [79, 221])
def test_a_heart_rate_out_of_bounds_is_refused_and_writes_nothing(pg_factory, easy_hr):
    ensure_user(pg_factory, _USER)

    response = _client(pg_factory).put(
        "/training_status/settings", json={"easy_hr": easy_hr}, headers={"If-Match": '"0"'}
    )

    assert response.status_code == 422
    assert _rows(pg_factory) == []


def test_the_bounds_themselves_are_accepted(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    low = client.put("/training_status/settings", json={"easy_hr": 80}, headers={"If-Match": '"0"'})
    high = client.put("/training_status/settings", json={"easy_hr": 220}, headers={"If-Match": '"1"'})

    assert (low.status_code, high.status_code) == (200, 200)
    assert _rows(pg_factory) == [(220, 2)]
