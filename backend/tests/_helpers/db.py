import contextlib
import os
import re
import sqlite3
import time
import uuid
from collections.abc import Iterator, Sequence
from typing import Any
from unittest.mock import MagicMock

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import model_registry as orm_model_registry


def setup_mock_execute(
    mock_db: MagicMock,
    return_all: Sequence[Any] | None = None,
    return_scalar: Any | None = None,
    return_one_or_none: Any | None = None,
    return_scalars_all: Sequence[Any] | None = None,
):
    execute_mock = MagicMock()
    scalars_mock = MagicMock()
    execute_mock.scalars.return_value = scalars_mock
    if return_scalars_all is not None:
        scalars_mock.all.return_value = return_scalars_all
    elif return_all is not None:
        scalars_mock.all.return_value = return_all
    if return_scalar is not None:
        scalars_mock.scalar.return_value = return_scalar
    scalars_mock.first.return_value = return_one_or_none
    if return_one_or_none is not None:
        scalars_mock.one_or_none.return_value = return_one_or_none
        execute_mock.scalar_one_or_none.return_value = return_one_or_none
    else:
        execute_mock.scalar_one_or_none.return_value = None
    execute_mock.scalar.return_value = return_scalar
    mock_db.execute.return_value = execute_mock
    # Support db.scalars(stmt) pattern (used by some sub-module CRUDs)
    scalars_direct_mock = MagicMock()
    scalars_direct_mock.first.return_value = return_one_or_none
    if return_scalars_all is not None:
        scalars_direct_mock.all.return_value = return_scalars_all
    elif return_all is not None:
        scalars_direct_mock.all.return_value = return_all
    mock_db.scalars.return_value = scalars_direct_mock
    return execute_mock


def setup_mock_query(
    mock_db: MagicMock,
    model_class: type,
    return_all: Sequence[Any] | None = None,
    return_one: Any | None = None,
    return_first: Any | None = None,
    return_scalar: Any | None = None,
    return_count: int = 0,
):
    mock_query = mock_db.query.return_value
    mock_query.filter.return_value = mock_query
    mock_query.filter_by.return_value = mock_query
    mock_query.order_by.return_value = mock_query
    mock_query.offset.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.all.return_value = return_all if return_all is not None else []
    mock_query.first.return_value = return_first
    mock_query.one.return_value = return_one
    mock_query.one_or_none.return_value = return_one
    mock_query.scalar.return_value = return_scalar if return_scalar is not None else return_count
    mock_query.count.return_value = return_count
    return mock_query


def _import_all_models() -> None:
    """Import model contributions through the application composition root."""
    orm_model_registry.import_all_models()


_sqlite_model: Engine | None = None


def _sqlite_engine() -> Engine:
    """Return a new engine over a private in-memory copy of the schema, built once per process.

    The copy is one ``sqlite3`` connection held by ``StaticPool``, so every session of the engine sees the same data
    and no other engine does.
    """
    global _sqlite_model
    if _sqlite_model is None:
        from core.database import Base

        _import_all_models()
        model = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(model)
        _sqlite_model = model
    source = _sqlite_model

    def copy_of_the_model() -> sqlite3.Connection:
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        model = source.raw_connection()
        try:
            model.driver_connection.backup(connection)
        finally:
            model.close()
        return connection

    return create_engine("sqlite://", creator=copy_of_the_model, poolclass=StaticPool)


def create_sqlite_session() -> Session:
    """Create a real in-memory SQLite session with all tables created.

    Use only for the rare CRUD test that must exercise SQL ``WHERE`` filtering
    behavior, which a mocked ``Session`` cannot evaluate (e.g. access-control
    filters). Prefer the mock-DB helpers for ordinary unit tests. The caller is
    responsible for closing the returned session.
    """
    return Session(_sqlite_engine())


def create_sqlite_session_factory() -> sessionmaker[Session]:
    """Create a sessionmaker over one shared in-memory SQLite engine.

    Unlike ``create_sqlite_session``, sessions produced by this factory share a
    single engine/connection (``StaticPool``), so many short-lived sessions see
    the same data. Use it to test code that opens a fresh session per operation
    (e.g. the durable job runner). Dispose the engine in teardown via
    ``factory.kw["bind"].dispose()`` to avoid a ``ResourceWarning``.
    """
    return sessionmaker(bind=_sqlite_engine())


#: Environment variable naming a *disposable* PostgreSQL database for the tests
#: marked ``postgres``. Unset, those tests are skipped.
POSTGRES_TEST_URL_ENV = "TEST_DATABASE_URL"


def postgres_test_url() -> str | None:
    """Return the PostgreSQL test database URL of this test process, or ``None``.

    Under pytest-xdist each worker gets its own database, ``<database>_<worker>``, because every Postgres test empties
    or rebuilds the schema and two workers sharing one database would erase each other's tables.

    Returns:
        The URL of ``TEST_DATABASE_URL``, with the database suffixed by ``PYTEST_XDIST_WORKER`` when it is set, or
        ``None`` when ``TEST_DATABASE_URL`` is unset.
    """
    url = os.environ.get(POSTGRES_TEST_URL_ENV) or None
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if url is None or not worker:
        return url
    parsed = make_url(url)
    # ``str(URL)`` masks the password as ``***``.
    return parsed.set(database=f"{parsed.database}_{worker}").render_as_string(hide_password=False)


def disposable_postgres_url() -> str:
    """Return the URL of :func:`postgres_test_url` after checking that it names a disposable database.

    Raises:
        RuntimeError: If ``TEST_DATABASE_URL`` is unset or the database name does not contain ``test``.
    """
    url = postgres_test_url()
    if url is None:
        raise RuntimeError(f"{POSTGRES_TEST_URL_ENV} is not set")
    database = make_url(url).database or ""
    if "test" not in database:
        raise RuntimeError(
            f"Refusing to recreate the schema of '{database}': {POSTGRES_TEST_URL_ENV} must name a "
            "disposable database whose name contains 'test'."
        )
    return url


_postgres_schema_ready = False

# ``DO`` blocks are matched too: a migration can run its DDL inside one.
_POSTGRES_DDL = re.compile(r"\s*(?:(?:--[^\n]*(?:\n|$)|/\*.*?\*/)\s*)*(?:ALTER|CREATE|DROP|COMMENT|DO)\b", re.I | re.S)


def mark_postgres_schema_stale() -> None:
    """Make the next :func:`create_postgres_session_factory` drop and recreate the whole schema."""
    global _postgres_schema_ready
    _postgres_schema_ready = False


def _mark_stale_on_ddl(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
    if _POSTGRES_DDL.match(statement):
        mark_postgres_schema_stale()


def create_postgres_session_factory() -> sessionmaker[Session]:
    """Create a sessionmaker over a real PostgreSQL test database, with every table empty.

    Unlike the SQLite helpers, sessions here get their own pooled connection, so
    one session's uncommitted work is invisible to another and a failed flush
    leaves the session unusable until it is rolled back, exactly as in
    production. The schema is built once per process, then every table is
    truncated and its identity restarted, so the database of
    :func:`postgres_test_url` must be disposable: anything whose name does not
    contain ``test`` is refused. A schema statement run through the returned
    factory's engine, such as a migration step a test replays, makes the next
    call rebuild the schema instead. Release the connections in teardown with
    :func:`dispose_postgres_factory`.

    Raises:
        RuntimeError: If ``TEST_DATABASE_URL`` is unset or the database name does not contain ``test``.
    """
    global _postgres_schema_ready
    from core.database import Base

    url = disposable_postgres_url()

    _import_all_models()
    engine = create_engine(url)
    if _postgres_schema_ready:
        quote = engine.dialect.identifier_preparer.format_table
        tables = ", ".join(quote(table) for table in Base.metadata.sorted_tables)
        with engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    else:
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        _postgres_schema_ready = True
    event.listen(engine, "before_cursor_execute", _mark_stale_on_ddl)
    return sessionmaker(bind=engine)


def dispose_postgres_factory(factory: sessionmaker[Session]) -> None:
    """Release the connections of a factory from :func:`create_postgres_session_factory`."""
    factory.kw["bind"].dispose()


@contextlib.contextmanager
def recorded_statements(factory: sessionmaker[Session]) -> Iterator[list[str]]:
    """Collect every statement the database of a factory runs, until the block ends."""
    statements: list[str] = []
    engine = factory.kw["bind"]

    def record(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def ensure_user(factory: sessionmaker[Session], user_id: uuid.UUID) -> None:
    """Insert a minimal user row if it is missing.

    PostgreSQL enforces the ``users.id`` foreign keys that SQLite leaves
    unchecked, so a row that references a user needs the user to exist.
    """
    import modules.users.users.models as users_models

    with factory() as db:
        if db.get(users_models.Users, user_id) is None:
            db.add(
                users_models.Users(
                    id=user_id,
                    name=f"User {user_id.hex[-12:]}",
                    username=f"user{user_id.hex}",
                    email=f"user{user_id.hex}@example.com",
                    preferred_language="en",
                    access_type="regular",
                )
            )
            db.commit()


def wait_until_blocked_by(factory: sessionmaker[Session], pid: int) -> None:
    """Wait until a PostgreSQL session is blocked by the backend ``pid``, or fail after ten seconds."""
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
