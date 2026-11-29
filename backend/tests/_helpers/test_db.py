"""Tests for the test database helpers: the PostgreSQL URL each process uses and the schema each test starts from.

Under pytest-xdist two test functions may run in two processes, so each case that spans two openings of a helper
chains them inside one test function.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from core.database import Base
from modules.activities.activity_exercise_titles.models import ActivityExerciseTitles
from tests._helpers import alembic_chain
from tests._helpers.db import (
    create_postgres_session_factory,
    create_sqlite_session,
    create_sqlite_session_factory,
    dispose_postgres_factory,
    postgres_test_url,
)

_BASE_URL = "postgresql+psycopg://endurain:secret@db:5432/endurain_test"


def test_postgres_test_url_names_one_database_per_xdist_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", _BASE_URL)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw3")

    url = postgres_test_url()

    assert url == "postgresql+psycopg://endurain:secret@db:5432/endurain_test_gw3"
    parsed = make_url(url)
    assert parsed.database == "endurain_test_gw3"
    assert parsed.password == "secret"


def test_postgres_test_url_is_unchanged_outside_xdist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", _BASE_URL)
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)

    assert postgres_test_url() == _BASE_URL


@pytest.fixture
def schema_builds() -> Iterator[list[str]]:
    """Record every ``Base.metadata.create_all``, whatever engine runs it, without changing what it does."""
    builds: list[str] = []

    def record(_target: Any, connection: Any, **_kw: Any) -> None:
        builds.append(connection.dialect.name)

    event.listen(Base.metadata, "before_create", record)
    try:
        yield builds
    finally:
        event.remove(Base.metadata, "before_create", record)


def _title(category: int = 1) -> ActivityExerciseTitles:
    return ActivityExerciseTitles(exercise_category=category, exercise_name=1, wkt_step_name="Run")


def _titles(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(ActivityExerciseTitles)) or 0


@contextmanager
def _postgres_factory() -> Iterator[sessionmaker[Session]]:
    factory = create_postgres_session_factory()
    try:
        yield factory
    finally:
        dispose_postgres_factory(factory)


@pytest.mark.postgres
@pytest.mark.skipif(postgres_test_url() is None, reason="TEST_DATABASE_URL is not set")
def test_a_postgres_test_starts_empty_without_rebuilding_the_schema(schema_builds: list[str]) -> None:
    with _postgres_factory() as factory, factory() as db:
        db.add_all([_title(1), _title(2)])
        db.commit()

    schema_builds.clear()
    with _postgres_factory() as factory, factory() as db:
        assert _titles(db) == 0
        title = _title()
        db.add(title)
        db.commit()
        assert title.id == 1
    assert schema_builds == []

    engine = alembic_chain.upgrade_engine()
    try:
        alembic_chain.reset_public_schema(engine)
    finally:
        engine.dispose()

    schema_builds.clear()
    with _postgres_factory() as factory, factory() as db:
        assert _titles(db) == 0
    assert schema_builds == ["postgresql"]

    with _postgres_factory() as factory, factory() as db:
        db.execute(text("ALTER TABLE activity_exercise_titles DROP COLUMN wkt_step_name"))
        db.commit()

    schema_builds.clear()
    with _postgres_factory() as factory, factory() as db:
        db.add(_title())
        db.commit()
        assert _titles(db) == 1
    assert schema_builds == ["postgresql"]


def test_a_sqlite_session_starts_empty_without_rebuilding_the_schema(schema_builds: list[str]) -> None:
    first = create_sqlite_session()
    try:
        first.add(_title())
        first.commit()

        schema_builds.clear()
        second = create_sqlite_session()
        try:
            assert _titles(second) == 0
            assert _titles(first) == 1
        finally:
            second.close()
            second.get_bind().dispose()
    finally:
        first.close()
        first.get_bind().dispose()
    assert schema_builds == []


def test_a_sqlite_session_factory_starts_empty_without_rebuilding_the_schema(schema_builds: list[str]) -> None:
    first = create_sqlite_session_factory()
    try:
        with first() as db:
            db.add(_title())
            db.commit()

        schema_builds.clear()
        second = create_sqlite_session_factory()
        try:
            with second() as db:
                assert _titles(db) == 0
            with first() as db:
                assert _titles(db) == 1
        finally:
            second.kw["bind"].dispose()
    finally:
        first.kw["bind"].dispose()
    assert schema_builds == []
