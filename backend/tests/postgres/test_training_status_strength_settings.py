"""The strength settings are versioned against real PostgreSQL, and each account keeps its own."""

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

_USER = uuid.UUID(int=17)
_OTHER = uuid.UUID(int=18)
_PATH = "/training_status/strength-settings"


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
    settings = ts_models.TrainingStatusStrengthSettings
    with factory() as db:
        return [
            tuple(row)
            for row in db.execute(
                select(settings.equipment, settings.day_a, settings.day_b, settings.version).where(
                    settings.user_id == user_id
                )
            )
        ]


def _settings(equipment: list[str], day_a: int | None = None, day_b: int | None = None) -> "ts_schema.StrengthSettings":
    return ts_schema.StrengthSettings.model_validate(
        {"enabled": True, "equipment": equipment, "day_a": day_a, "day_b": day_b}
    )


def test_the_read_carries_the_version_as_etag_from_0_without_a_row(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)

    empty = client.get(_PATH)
    assert (empty.status_code, empty.headers["ETag"]) == (200, '"0"')
    assert empty.json() == {"enabled": True, "equipment": [], "day_a": None, "day_b": None, "version": 0}

    body = {"enabled": False, "equipment": ["bench", "bench", "barbell"], "day_a": 0, "day_b": 3}
    saved = client.put(_PATH, json=body, headers={"If-Match": '"0"'})
    assert (saved.status_code, saved.headers["ETag"]) == (200, '"1"')
    assert saved.json() == {"enabled": False, "equipment": ["barbell", "bench"], "day_a": 0, "day_b": 3, "version": 1}

    read = client.get(_PATH)
    assert (read.headers["ETag"], read.json()) == ('"1"', saved.json())
    assert _rows(pg_factory) == [(["barbell", "bench"], 0, 3, 1)]


def test_a_band_stored_before_it_left_the_choices_is_served_without_it_and_saved_over(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        settings = ts_models.TrainingStatusStrengthSettings(user_id=_USER, equipment=["bands", "bench"], day_a=1)
        db.add(settings)
        db.commit()
    client = _client(pg_factory)

    read = client.get(_PATH)
    assert (read.status_code, read.headers["ETag"]) == (200, '"1"')
    assert read.json() == {"enabled": True, "equipment": ["bench"], "day_a": 1, "day_b": None, "version": 1}
    assert _rows(pg_factory) == [(["bands", "bench"], 1, None, 1)]

    body = {key: value for key, value in read.json().items() if key != "version"}
    assert client.put(_PATH, json=body, headers={"If-Match": '"1"'}).status_code == 200
    assert _rows(pg_factory) == [(["bench"], 1, None, 2)]


def test_a_write_at_the_current_version_passes_and_the_same_write_again_is_refused(pg_factory):
    ensure_user(pg_factory, _USER)
    client = _client(pg_factory)
    body = {"enabled": True, "equipment": ["dumbbells"], "day_a": 1, "day_b": None}

    first = client.put(_PATH, json=body, headers={"If-Match": '"0"'})
    again = client.put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert (first.status_code, again.status_code) == (200, 412)
    assert _rows(pg_factory) == [(["dumbbells"], 1, None, 1)]

    with pg_factory() as db:
        replaced = ts_service.set_strength_settings(_USER, _settings(["kettlebell"]), db, if_match='"1"')
    assert (replaced.equipment, replaced.day_a, replaced.version) == (["kettlebell"], None, 2)


def test_a_stale_version_on_an_existing_row_writes_nothing(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.set_strength_settings(_USER, _settings(["bench"], 1, 4), db, if_match='"0"')
    with pg_factory() as db:
        ts_service.set_strength_settings(_USER, _settings(["barbell"], 2, 5), db, if_match='"1"')

    with pg_factory() as db, pytest.raises(core_exceptions.PreconditionFailedError):
        ts_service.set_strength_settings(_USER, _settings([]), db, if_match='"1"')

    assert _rows(pg_factory) == [(["barbell"], 2, 5, 2)]


def test_the_settings_of_someone_else_are_neither_read_nor_touched(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        ts_service.set_strength_settings(_OTHER, _settings(["barbell", "bench"], 2, 5), db, if_match='"0"')
    client = _client(pg_factory)

    read = client.get(_PATH)
    assert read.json() == {"enabled": True, "equipment": [], "day_a": None, "day_b": None, "version": 0}

    for equipment, version in ((["bench"], '"0"'), ([], '"1"')):
        body = {"enabled": True, "equipment": equipment, "day_a": None, "day_b": 6}
        assert client.put(_PATH, json=body, headers={"If-Match": version}).status_code == 200

    assert _rows(pg_factory) == [([], None, 6, 2)]
    assert _rows(pg_factory, _OTHER) == [(["barbell", "bench"], 2, 5, 1)]
    assert _client(pg_factory, _OTHER).get(_PATH).json() == {
        "enabled": True,
        "equipment": ["barbell", "bench"],
        "day_a": 2,
        "day_b": 5,
        "version": 1,
    }


def test_the_second_of_two_concurrent_first_saves_is_refused(pg_factory):
    """Both read no row at version 0; the unique user index refuses the second insert, which answers 412."""
    ensure_user(pg_factory, _USER)
    outcome: list[object] = []

    def second() -> None:
        with pg_factory() as db:
            try:
                outcome.append(ts_service.set_strength_settings(_USER, _settings(["bench"]), db, if_match='"0"'))
            except Exception as err:
                outcome.append(err)

    with pg_factory() as first:
        ts_crud.save_strength_settings(_USER, _settings(["dumbbells"], 3), '"0"', first)
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        thread = threading.Thread(target=second)
        thread.start()
        wait_until_blocked_by(pg_factory, pid)
        first.commit()
    thread.join(timeout=20)

    assert len(outcome) == 1
    assert isinstance(outcome[0], core_exceptions.PreconditionFailedError)
    assert _rows(pg_factory) == [(["dumbbells"], 3, None, 1)]


def test_the_second_of_two_concurrent_updates_at_the_same_version_is_refused(pg_factory):
    """Both read version 1; the second update waits on the first one's row, then matches no row and answers 412."""
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        ts_service.set_strength_settings(_USER, _settings(["bench"]), db, if_match='"0"')
    outcome: list[object] = []

    def second() -> None:
        with pg_factory() as db:
            try:
                outcome.append(ts_service.set_strength_settings(_USER, _settings(["barbell"], 4), db, if_match='"1"'))
            except Exception as err:
                outcome.append(err)

    with pg_factory() as first:
        ts_crud.save_strength_settings(_USER, _settings(["dumbbells"], 3), '"1"', first)
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        thread = threading.Thread(target=second)
        thread.start()
        wait_until_blocked_by(pg_factory, pid)
        first.commit()
    thread.join(timeout=20)

    assert len(outcome) == 1
    assert isinstance(outcome[0], core_exceptions.PreconditionFailedError), repr(outcome[0])
    assert _rows(pg_factory) == [(["dumbbells"], 3, None, 2)]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"enabled": True, "equipment": ["bench"], "day_a": 1}, id="without day_b"),
        pytest.param({"enabled": True, "equipment": ["mat"], "day_a": None, "day_b": None}, id="an unknown code"),
        pytest.param({"equipment": ["bench"], "day_a": None, "day_b": None}, id="without enabled"),
        pytest.param({"enabled": True, "equipment": ["bands"], "day_a": None, "day_b": None}, id="the band"),
    ],
)
def test_a_body_that_does_not_match_writes_nothing(pg_factory, body):
    ensure_user(pg_factory, _USER)

    response = _client(pg_factory).put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    assert _rows(pg_factory) == []


@pytest.mark.parametrize(("day_a", "day_b"), [(1, 2), (0, 6)])
def test_two_sessions_on_neighbouring_days_are_refused_and_nothing_is_written(pg_factory, day_a, day_b):
    ensure_user(pg_factory, _USER)

    body = {"enabled": True, "equipment": [], "day_a": day_a, "day_b": day_b}
    response = _client(pg_factory).put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 422
    assert _rows(pg_factory) == []


def test_two_sessions_a_day_apart_are_saved(pg_factory):
    ensure_user(pg_factory, _USER)

    body = {"enabled": True, "equipment": [], "day_a": 1, "day_b": 3}
    response = _client(pg_factory).put(_PATH, json=body, headers={"If-Match": '"0"'})

    assert response.status_code == 200
    assert _rows(pg_factory) == [([], 1, 3, 1)]


def test_neighbouring_days_stored_before_the_rule_are_still_read_but_not_saved_again(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.add(ts_models.TrainingStatusStrengthSettings(user_id=_USER, equipment=[], day_a=6, day_b=0))
        db.commit()
    client = _client(pg_factory)

    read = client.get(_PATH)
    assert read.status_code == 200
    assert read.json() == {"enabled": True, "equipment": [], "day_a": 6, "day_b": 0, "version": 1}
    with pg_factory() as db:
        assert ts_service.get_status(_USER, db)["activities_total"] == 0

    body = {key: value for key, value in read.json().items() if key != "version"}
    assert client.put(_PATH, json=body, headers={"If-Match": '"1"'}).status_code == 422
    assert _rows(pg_factory) == [([], 6, 0, 1)]
