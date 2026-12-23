"""The registry's engine and sessions over the database its settings name.

The application never creates or migrates its schema: ``registry-migrate``
does, before the application starts, and startup refuses a database the
command has not brought to its script head (``core_registry.db.migrations``).

Beside the application's engine, the key issuance routes and the exact-key
revoke take sessions of their own (:func:`get_issuance_db`), over an engine
startup opens on the same database (:func:`open_issuance_database`). The application's SQLite engine
shares one connection between every session while its synchronous handlers run
on a thread pool, so two requests' transactions can interleave on it, one
reading the other's uncommitted write and one's rollback undoing the other's.
An issuance must serialize on its record, and a revocation on its key, each
committing alone, so each session of the issuance engine holds a connection of
its own and opens its transaction with the database's write lock.
"""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool, StaticPool

from core_registry.config import settings
from core_registry.db.models import Base

__all__ = [
    "Base",
    "ISSUANCE_LOCK_WAIT_SECONDS",
    "ISSUANCE_POOL_SIZE",
    "SessionLocal",
    "close_issuance_database",
    "engine",
    "get_db",
    "get_issuance_db",
    "issuance_engine",
    "open_issuance_database",
]

if settings.is_sqlite:
    engine = create_engine(
        settings.database_url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
else:
    engine = create_engine(
        settings.database_url,
        pool_size=20,
        max_overflow=0,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Session:
    """Yield one registry-owned database session."""

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


ISSUANCE_LOCK_WAIT_SECONDS = 5.0
"""How long an issuance, a withdrawal or a revocation waits for another's lock
before it rolls back and is answered busy: SQLite's busy timeout, PostgreSQL's
``lock_timeout``. One mint or revocation holds the lock for a few statements, so a wait this
long means the database is stalled, and the caller, told the outcome is
uncertain, repeats the same request rather than holding its connection. The
wait for a pooled connection is bounded by the same figure."""

ISSUANCE_POOL_SIZE = 5
"""The connections the issuance engine holds at most, with no overflow: beside
the application's own pool, a replica's recovery requests never hold more."""


def issuance_engine(
    database_url: str, *, lock_wait_seconds: float = ISSUANCE_LOCK_WAIT_SECONDS
) -> Engine:
    """An engine on the registry's database whose every transaction holds the
    lock that serializes key issuance and the exact-key revoke, waiting at most
    ``lock_wait_seconds``. A session waits at most as long for a connection of
    the engine's pool of :data:`ISSUANCE_POOL_SIZE`.

    On SQLite each session takes a connection of its own to the database file,
    never the application's shared one, and opens its transaction with
    ``BEGIN IMMEDIATE``, which takes the database's write lock before the
    transaction reads anything: SQLite ignores ``SELECT ... FOR UPDATE``, and a
    transaction that read before taking the lock could act on a record another
    is about to change. The driver's own transaction control is turned off, as
    it would begin a deferred transaction itself. On PostgreSQL every session
    already holds its own connection, and each transaction bounds its lock waits
    with ``lock_timeout``; a second writer of one issuance id waits on the
    first's uncommitted row, and a second revocation of one key on the row the
    first's update wrote.

    ``database_url`` names the database file on SQLite: startup serves no
    database ``registry-migrate`` did not build, which an in-memory one never is.
    """

    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        made = create_engine(
            url,
            pool_size=ISSUANCE_POOL_SIZE,
            max_overflow=0,
            pool_timeout=lock_wait_seconds,
        )
        timeout_ms = round(lock_wait_seconds * 1000)

        @event.listens_for(made, "begin")
        def bound_lock_waits(connection) -> None:
            connection.exec_driver_sql(f"SET LOCAL lock_timeout = {timeout_ms}")

        return made

    made = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": lock_wait_seconds},
        poolclass=QueuePool,
        pool_size=ISSUANCE_POOL_SIZE,
        max_overflow=0,
        pool_timeout=lock_wait_seconds,
    )

    @event.listens_for(made, "connect")
    def without_driver_transactions(dbapi_connection, connection_record) -> None:
        dbapi_connection.isolation_level = None

    @event.listens_for(made, "begin")
    def take_the_write_lock(connection) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return made


_issuance_engine: Engine | None = None
_issuance_sessions: sessionmaker | None = None


def open_issuance_database(
    database_url: str, *, lock_wait_seconds: float = ISSUANCE_LOCK_WAIT_SECONDS
) -> Engine:
    """Open the issuance engine on ``database_url`` and serve its sessions from
    :func:`get_issuance_db`, until :func:`close_issuance_database`. Startup opens
    it once it has found the database compatible with the migrations."""

    global _issuance_engine, _issuance_sessions
    close_issuance_database()
    _issuance_engine = issuance_engine(
        database_url, lock_wait_seconds=lock_wait_seconds
    )
    _issuance_sessions = sessionmaker(autoflush=False, bind=_issuance_engine)
    return _issuance_engine


def close_issuance_database() -> None:
    """Stop serving issuance sessions and close the engine's connections."""

    global _issuance_engine, _issuance_sessions
    if _issuance_engine is not None:
        _issuance_engine.dispose()
    _issuance_engine = None
    _issuance_sessions = None


def get_issuance_db() -> Iterator[Session]:
    """Yield one session of the issuance engine, holding a connection of its own
    once it first reaches the database."""

    sessions = _issuance_sessions
    if sessions is None:
        raise RuntimeError("the registry's issuance database is not open")
    db = sessions()
    try:
        yield db
    finally:
        db.close()
