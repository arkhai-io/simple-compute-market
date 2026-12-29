"""Concurrent key issuances and withdrawals under one issuance id, and
concurrent revocations of one key.

Library and application integration on SQLite and on PostgreSQL. Each case
holds a first writer inside its transaction, after its write and before its
commit, through a subclass of the issuance service pausing its narrow
persistence step, and shows a second request under the same id, or for the same
key, held at the first's lock; then it releases the first and reads what each answered and what
the database holds. Requests reach the served application, whose issuance
engine -- on SQLite a connection of each session's own over the test's database
file, never the application's shared one -- is the one startup opens. Two
cases drive the first writer through the service directly on a session of that
engine instead: one to read how often the second ran its transaction, one whose
first revocation rolls back.

The second request is seen arriving at the lock, and unanswered there: on
SQLite as it takes its connection from the engine's pool, which it does only to
open its transaction with the ``BEGIN IMMEDIATE`` that waits for the write lock
the first holds, on PostgreSQL as its backend waits on a lock
(``pg_stat_activity``). What each answered and what the database holds
then show it waited rather than wrote. Every wait is bounded, so a lock
regression fails rather than hangs, and every request a test starts is
answered before it ends.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Coroutine, Iterator
from datetime import UTC, datetime

import httpx
import injected_time
import pytest
import pytest_asyncio
from fastapi import Depends
from injected_time import InjectedTime
from market_identity import principal_text
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from core_registry.api.key_issuance_routes import key_issuance, registry_authority
from core_registry.config import settings
from core_registry.db.database import (
    get_issuance_db,
    issuance_engine,
    open_issuance_database,
)
from core_registry.key_issuance import KeyIssuance, Minted, Repeated
from core_registry.main import app
from tests.integration.conftest import served

ADMIN_KEY = "admin-token"
WRITE = {"name": "storefront-a", "scope": "write"}
#: The bound on every wait for a step a test expects, above the issuance
#: engine's lock wait, so a writer refused busy is answered within it.
BOUND = 10.0
#: The lock wait the busy cases open the issuance engine with: a lock found held
#: is refused at once. Not zero, which PostgreSQL reads as no bound at all.
NO_WAIT = 0.001


class Pause:
    """Holds the first writer it meets after its write, until released; sees a
    later writer take its connection from a watched engine; and holds the
    requests a test starts, so none outlives the test."""

    def __init__(self) -> None:
        self.written = threading.Event()
        self.release = threading.Event()
        self.arrived = threading.Event()
        self.requests: list[asyncio.Task] = []
        self._claimed = threading.Lock()
        self._taken = False

    def hold(self) -> None:
        with self._claimed:
            if self._taken:
                return
            self._taken = True
        self.written.set()
        if not self.release.wait(BOUND):
            raise AssertionError("the paused writer was never released")

    def opening(self, *_) -> None:
        if self.written.is_set():
            self.arrived.set()

    def watch(self, engine: Engine) -> None:
        """See each connection ``engine``'s pool hands out, before the
        transaction it is taken for opens and waits for the lock."""
        event.listen(engine, "checkout", self.opening)

    def unwatch(self, engine: Engine) -> None:
        if event.contains(engine, "checkout", self.opening):
            event.remove(engine, "checkout", self.opening)

    def start(self, request: Coroutine) -> asyncio.Task:
        task = asyncio.create_task(request)
        self.requests.append(task)
        return task


class PausingIssuance(KeyIssuance):
    """The issuance service, holding the first writer after its write while
    its transaction, and so its lock, is open."""

    def __init__(
        self, session: Session, pause: Pause, *, registry_authority: str
    ) -> None:
        super().__init__(session, registry_authority=registry_authority)
        self._pause = pause

    def _mint(self, issuance_id, *, name, scope):
        written = super()._mint(issuance_id, name=name, scope=scope)
        self._pause.hold()
        return written

    def _record_withdrawal(self, issuance_id, withdrawn_at) -> None:
        super()._record_withdrawal(issuance_id, withdrawn_at)
        self._pause.hold()

    def _mark_withdrawn(self, issuance_id, withdrawn_at) -> None:
        super()._mark_withdrawn(issuance_id, withdrawn_at)
        self._pause.hold()

    def _revoke(self, key_id):
        written = super()._revoke(key_id)
        self._pause.hold()
        return written


def _pausing(pause: Pause):
    """A provider of the served routes' issuance service, holding the first
    writer ``pause`` meets."""

    def paused(db: Session = Depends(get_issuance_db)) -> KeyIssuance:
        return PausingIssuance(db, pause, registry_authority=registry_authority())

    return paused


@pytest.fixture(autouse=True)
def admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest.fixture
def authority(registry_authority) -> str:
    return principal_text(registry_authority.identity)


@pytest.fixture
def headers(authority) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ADMIN_KEY}",
        "Expected-Registry-Authority": authority,
    }


@pytest_asyncio.fixture
async def pause(serve_issuances_from_the_test_database: Engine) -> AsyncIterator[Pause]:
    """The served routes' issuance service, holding the first writer, its
    engine watched; released however the test ends, and every request the test
    started answered."""
    engine = serve_issuances_from_the_test_database
    held = Pause()
    held.watch(engine)
    app.dependency_overrides[key_issuance] = _pausing(held)
    try:
        yield held
    finally:
        held.release.set()
        pending: set[asyncio.Task] = set()
        if held.requests:
            _, pending = await asyncio.wait(held.requests, timeout=BOUND)
        for task in pending:
            task.cancel()
        held.unwatch(engine)
        app.dependency_overrides.pop(key_issuance, None)
        assert not pending, "a request the test started was never answered"


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(
        transport=served(), base_url="http://test"
    ) as made:
        yield made


def _path(issuance_id: str) -> str:
    return f"/admin/api-keys/issuances/{issuance_id}"


def _lock_waiters(database: str) -> int:
    engine = create_engine(database)
    try:
        with engine.connect() as connection:
            return connection.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar_one()
    finally:
        engine.dispose()


def _arrived_at_the_lock(pause: Pause, dialect: str, database: str) -> None:
    """Return once the second writer is at the first's lock, failing past the
    bound: on SQLite once it takes its connection to open its transaction,
    whose ``BEGIN IMMEDIATE`` waits for the write lock; on PostgreSQL once a backend on the test's
    database waits on a lock."""
    if dialect != "postgresql":
        assert pause.arrived.wait(BOUND), "the second writer never took its connection"
        return
    deadline = time.monotonic() + BOUND
    while _lock_waiters(database) == 0:
        assert time.monotonic() < deadline, (
            "the second writer never reached the first's lock"
        )
        time.sleep(0.01)


async def _held_after_its_write(pause: Pause, first: asyncio.Task) -> None:
    assert await asyncio.to_thread(pause.written.wait, BOUND), (
        "the first writer never wrote"
    )
    assert not first.done()


async def _held_at_the_lock(
    pause: Pause, second: asyncio.Task, dialect: str, database: str
) -> None:
    await asyncio.to_thread(_arrived_at_the_lock, pause, dialect, database)
    assert not second.done(), "the second request took the lock the first holds"


def _count(db_session: Session, table: str) -> int:
    return db_session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


async def test_two_issuances_of_one_id_mint_one_key(
    client, headers, pause, db_session, dialect, registry_database
):
    first = pause.start(client.put(_path("race-01"), json=WRITE, headers=headers))
    await _held_after_its_write(pause, first)
    second = pause.start(client.put(_path("race-01"), json=WRITE, headers=headers))
    await _held_at_the_lock(pause, second, dialect, registry_database)

    pause.release.set()
    minted, repeated = await asyncio.wait_for(asyncio.gather(first, second), BOUND)

    assert (minted.status_code, repeated.status_code) == (201, 200)
    assert repeated.json()["id"] == minted.json()["id"] and "key" not in repeated.json()
    # The first's 201 is lost to its caller, who repeats the same request.
    recovered = await client.put(_path("race-01"), json=WRITE, headers=headers)
    assert recovered.status_code == 200 and recovered.json() == repeated.json()
    assert (
        _count(db_session, "api_keys"),
        _count(db_session, "api_key_issuances"),
    ) == (1, 1)


async def test_a_withdrawal_waits_for_an_issuance_in_flight_and_answers_its_key(
    client, headers, pause, db_session, dialect, registry_database
):
    first = pause.start(client.put(_path("race-02"), json=WRITE, headers=headers))
    await _held_after_its_write(pause, first)
    withdrawal = pause.start(client.delete(_path("race-02"), headers=headers))
    await _held_at_the_lock(pause, withdrawal, dialect, registry_database)

    pause.release.set()
    minted, withdrawn = await asyncio.wait_for(asyncio.gather(first, withdrawal), BOUND)

    assert (minted.status_code, withdrawn.status_code) == (201, 200)
    assert withdrawn.json()["key"]["id"] == minted.json()["id"]
    assert _count(db_session, "api_keys") == 1


async def test_an_issuance_after_a_withdrawal_in_flight_is_refused_minting_nothing(
    client, headers, pause, db_session, dialect, registry_database
):
    withdrawal = pause.start(client.delete(_path("race-03"), headers=headers))
    await _held_after_its_write(pause, withdrawal)
    issuance = pause.start(client.put(_path("race-03"), json=WRITE, headers=headers))
    await _held_at_the_lock(pause, issuance, dialect, registry_database)

    pause.release.set()
    withdrawn, refused = await asyncio.wait_for(
        asyncio.gather(withdrawal, issuance), BOUND
    )

    assert withdrawn.status_code == 200 and withdrawn.json()["key"] is None
    assert refused.status_code == 409 and refused.json()["code"] == "issuance_withdrawn"
    assert _count(db_session, "api_keys") == 0


async def test_overlapping_first_withdrawals_of_a_minted_id_keep_the_first_time(
    client,
    headers,
    authority,
    pause,
    clock,
    db_session,
    dialect,
    registry_database,
    serve_issuances_from_the_test_database,
):
    key_id = _issued_key(serve_issuances_from_the_test_database, authority, "race-07")
    first_time = clock.now()
    first = pause.start(client.delete(_path("race-07"), headers=headers))
    await _held_after_its_write(pause, first)
    clock.set(first_time + 60)
    second = pause.start(client.delete(_path("race-07"), headers=headers))
    await _held_at_the_lock(pause, second, dialect, registry_database)

    pause.release.set()
    answers = await asyncio.wait_for(asyncio.gather(first, second), BOUND)
    clock.set(first_time + 120)
    # The first's answer is lost to its caller, who repeats the withdrawal.
    repeat = await client.delete(_path("race-07"), headers=headers)

    for answer in (*answers, repeat):
        assert answer.status_code == 200, answer.text
        assert _utc(answer.json()["withdrawn_at"]) == _at(first_time)
        assert answer.json()["key"]["id"] == key_id
        assert answer.json()["key"]["revoked_at"] is None
    assert _count(db_session, "api_key_issuances") == 1


async def test_a_lock_wait_that_expires_is_answered_busy_and_a_repeat_answers_the_key(
    client, headers, pause, db_session, registry_database, caplog
):
    """An issuance and a withdrawal each meet the first's lock and are refused
    busy, writing nothing; once the first commits, the issuance's exact repeat
    answers the key it minted."""
    open_issuance_database(registry_database, lock_wait_seconds=NO_WAIT)
    caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
    first = pause.start(client.put(_path("race-04"), json=WRITE, headers=headers))
    await _held_after_its_write(pause, first)

    issuance = await asyncio.wait_for(
        client.put(_path("race-04"), json=WRITE, headers=headers), BOUND
    )
    withdrawal = await asyncio.wait_for(
        client.delete(_path("race-04"), headers=headers), BOUND
    )

    for busy in (issuance, withdrawal):
        assert busy.status_code == 503, busy.text
        assert busy.json() == {
            "code": "issuance_busy",
            "detail": busy.json()["detail"],
            "issuance_id": "race-04",
        }
        assert busy.headers["Retry-After"] == "1"
    assert not first.done()
    pause.release.set()
    minted = await asyncio.wait_for(first, BOUND)
    repeat = await client.put(_path("race-04"), json=WRITE, headers=headers)
    assert minted.status_code == 201
    assert repeat.status_code == 200 and repeat.json()["id"] == minted.json()["id"]
    assert _count(db_session, "api_keys") == 1
    assert (
        db_session.execute(
            text("SELECT withdrawn_at FROM api_key_issuances")
        ).scalar_one()
        is None
    )
    refusals = [record.getMessage() for record in caplog.records]
    assert (
        refusals.count("[API_KEY] issuance refused issuance=race-04 reason=busy") == 2
    )


def test_the_issuance_engine_holds_five_connections_at_most_waiting_the_lock_bound(
    registry_database,
):
    engine = issuance_engine(registry_database, lock_wait_seconds=2.5)
    try:
        assert (engine.pool.size(), engine.pool._max_overflow) == (5, 0)
        assert engine.pool.timeout() == 2.5
    finally:
        engine.dispose()


async def test_a_wait_for_a_pooled_connection_that_expires_is_answered_busy(
    client, headers, pause, db_session, registry_database, monkeypatch
):
    """With the issuance pool's one connection held by the first writer, an
    issuance and a withdrawal find none to take within the bound and are
    refused busy, as a lock wait that expires is, writing nothing."""
    monkeypatch.setattr("core_registry.db.database.ISSUANCE_POOL_SIZE", 1)
    open_issuance_database(registry_database, lock_wait_seconds=NO_WAIT)
    first = pause.start(client.put(_path("race-06"), json=WRITE, headers=headers))
    await _held_after_its_write(pause, first)

    issuance = await asyncio.wait_for(
        client.put(_path("race-06"), json=WRITE, headers=headers), BOUND
    )
    withdrawal = await asyncio.wait_for(
        client.delete(_path("race-06"), headers=headers), BOUND
    )

    for busy in (issuance, withdrawal):
        assert busy.status_code == 503, busy.text
        assert busy.json()["code"] == "issuance_busy"
        assert busy.json()["issuance_id"] == "race-06"
        assert busy.headers["Retry-After"] == "1"
    assert not first.done()
    pause.release.set()
    minted = await asyncio.wait_for(first, BOUND)
    repeat = await client.put(_path("race-06"), json=WRITE, headers=headers)
    assert minted.status_code == 201
    assert repeat.status_code == 200 and repeat.json()["id"] == minted.json()["id"]
    assert _count(db_session, "api_keys") == 1


async def test_a_revocations_wait_for_a_pooled_connection_that_expires_is_answered_busy(
    client,
    headers,
    authority,
    pause,
    clock,
    db_session,
    registry_database,
    serve_issuances_from_the_test_database,
    monkeypatch,
):
    key_id = _issued_key(
        serve_issuances_from_the_test_database, authority, "race-revoke-04"
    )
    monkeypatch.setattr("core_registry.db.database.ISSUANCE_POOL_SIZE", 1)
    open_issuance_database(registry_database, lock_wait_seconds=NO_WAIT)
    first_time = clock.now()
    first = pause.start(client.delete(f"/admin/api-keys/{key_id}", headers=headers))
    await _held_after_its_write(pause, first)

    busy = await asyncio.wait_for(
        client.delete(f"/admin/api-keys/{key_id}", headers=headers), BOUND
    )

    assert busy.status_code == 503, busy.text
    assert busy.json()["code"] == "revocation_busy"
    assert busy.json()["key_id"] == key_id
    assert busy.headers["Retry-After"] == "1"
    assert not first.done()
    pause.release.set()
    committed = await asyncio.wait_for(first, BOUND)
    repeat = await client.delete(f"/admin/api-keys/{key_id}", headers=headers)
    assert committed.status_code == 204 and repeat.status_code == 204
    assert (
        await _revocation_times(client, headers, "race-revoke-04")
        == (_at(first_time),) * 2
    )


class Transactions:
    """The transactions one session begins and rolls back, as the session's
    own events report them."""

    def __init__(self, session: Session) -> None:
        self.begun = 0
        self.rolled_back = 0
        event.listen(session, "after_begin", self._begin)
        event.listen(session, "after_rollback", self._rollback)

    def _begin(self, *_) -> None:
        self.begun += 1

    def _rollback(self, *_) -> None:
        self.rolled_back += 1


def test_a_second_writer_resolves_to_the_committed_record_rolling_back_only_its_own(
    registry_database, dialect, db_session, authority
):
    """Two sessions of the issuance engine on connections of their own, the
    service driven directly. On PostgreSQL the second reads no record, waits on
    the first's uncommitted insert, and, once the first commits, is refused the
    issuance id's key: it rolls back its own transaction and opens another,
    answering from the first's record, which stands. On SQLite it waits for the
    write lock before reading, and reads the committed record in its one
    transaction."""
    engine = issuance_engine(registry_database)
    sessions = sessionmaker(bind=engine, autoflush=False)
    pause = Pause()
    pause.watch(engine)
    answers: dict[str, object] = {}

    def run(name: str, service: KeyIssuance) -> None:
        try:
            answers[name] = service.issue(
                "race-05",
                name="storefront-a",
                scope="write",
                expected_authority=authority,
            )
        except Exception as error:  # reported by the assertions below
            answers[name] = error

    with sessions() as first_session, sessions() as second_session:
        loser = Transactions(second_session)
        first = threading.Thread(
            target=run,
            args=(
                "first",
                PausingIssuance(first_session, pause, registry_authority=authority),
            ),
        )
        second = threading.Thread(
            target=run,
            args=("second", KeyIssuance(second_session, registry_authority=authority)),
        )
        first.start()
        try:
            assert pause.written.wait(BOUND)
            second.start()
            _arrived_at_the_lock(pause, dialect, registry_database)
            assert second.is_alive(), "the second writer took the lock the first holds"
        finally:
            pause.release.set()
            first.join(BOUND)
            second.join(BOUND)
    engine.dispose()

    assert not first.is_alive() and not second.is_alive()
    assert isinstance(answers["first"], Minted), answers["first"]
    assert isinstance(answers["second"], Repeated), answers["second"]
    assert answers["second"].key == answers["first"].key
    assert (loser.begun, loser.rolled_back) == (
        (2, 1) if dialect == "postgresql" else (1, 0)
    )
    assert _count(db_session, "api_keys") == 1
    assert (
        db_session.execute(text("SELECT key_id FROM api_key_issuances")).scalar_one()
        == answers["first"].key.id
    )


@pytest.fixture
def clock() -> Iterator[InjectedTime]:
    """The process time source, injected and moved by the test, so each
    revocation would write a time of its own."""
    before = injected_time.installed()
    installed = InjectedTime(start=1_797_000_000)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


def _issued_key(engine: Engine, authority: str, issuance_id: str) -> int:
    """A key minted under ``issuance_id`` through the service, on a session of
    the issuance engine apart from the served routes' paused one."""
    with Session(engine) as session:
        issued = KeyIssuance(session, registry_authority=authority).issue(
            issuance_id,
            name="storefront-a",
            scope="write",
            expected_authority=authority,
        )
    return issued.key.id


async def _revocation_times(
    client, headers, issuance_id: str
) -> tuple[datetime, datetime]:
    """The key's revocation time as a later receipt and the list read it back."""
    receipt = (await client.put(_path(issuance_id), json=WRITE, headers=headers)).json()
    listed = (await client.get("/admin/api-keys", headers=headers)).json()
    return _utc(receipt["revoked_at"]), _utc(listed[0]["revoked_at"])


def _at(instant: int) -> datetime:
    return datetime.fromtimestamp(instant, UTC)


def _utc(value: str) -> datetime:
    """An answer's or the list's time as an aware UTC instant: the list states
    no zone, its times being UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _revocation_lines(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("[API_KEY] revoked")
    ]


async def test_overlapping_and_repeated_revocations_keep_the_first_time(
    client,
    headers,
    authority,
    pause,
    clock,
    caplog,
    dialect,
    registry_database,
    serve_issuances_from_the_test_database,
):
    caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
    key_id = _issued_key(
        serve_issuances_from_the_test_database, authority, "race-revoke-01"
    )
    first_time = clock.now()
    first = pause.start(client.delete(f"/admin/api-keys/{key_id}", headers=headers))
    await _held_after_its_write(pause, first)
    clock.set(first_time + 60)
    second = pause.start(client.delete(f"/admin/api-keys/{key_id}", headers=headers))
    await _held_at_the_lock(pause, second, dialect, registry_database)

    pause.release.set()
    answers = await asyncio.wait_for(asyncio.gather(first, second), BOUND)
    clock.set(first_time + 120)
    # The first's answer is lost to its caller, who repeats the revocation.
    repeat = await client.delete(f"/admin/api-keys/{key_id}", headers=headers)

    assert [answer.status_code for answer in (*answers, repeat)] == [204, 204, 204]
    assert (
        await _revocation_times(client, headers, "race-revoke-01")
        == (_at(first_time),) * 2
    )
    assert _revocation_lines(caplog) == [
        f"[API_KEY] revoked key id={key_id} name=storefront-a"
    ]


class RollingBack(PausingIssuance):
    """The revocation service, failing once released after its write, so its
    transaction rolls back."""

    def _revoke(self, key_id):
        super()._revoke(key_id)
        raise RuntimeError("the first revocation fails after its write")


async def test_a_revocation_waiting_on_one_that_rolls_back_sets_the_time(
    client,
    headers,
    authority,
    pause,
    clock,
    caplog,
    dialect,
    registry_database,
    serve_issuances_from_the_test_database,
):
    caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
    engine = serve_issuances_from_the_test_database
    key_id = _issued_key(engine, authority, "race-revoke-02")
    failed: list[BaseException] = []

    def first_revocation() -> None:
        with Session(engine) as session:
            try:
                RollingBack(session, pause, registry_authority=authority).revoke(key_id)
            except RuntimeError as error:
                failed.append(error)

    first = threading.Thread(target=first_revocation)
    first.start()
    try:
        assert await asyncio.to_thread(pause.written.wait, BOUND)
        clock.set(clock.now() + 60)
        waiting = pause.start(
            client.delete(f"/admin/api-keys/{key_id}", headers=headers)
        )
        await _held_at_the_lock(pause, waiting, dialect, registry_database)
        pause.release.set()
        answer = await asyncio.wait_for(waiting, BOUND)
    finally:
        pause.release.set()
        await asyncio.to_thread(first.join, BOUND)

    assert not first.is_alive() and len(failed) == 1
    assert answer.status_code == 204
    assert (
        await _revocation_times(client, headers, "race-revoke-02")
        == (_at(clock.now()),) * 2
    )
    assert _revocation_lines(caplog) == [
        f"[API_KEY] revoked key id={key_id} name=storefront-a"
    ]


async def test_a_revocations_lock_wait_that_expires_is_answered_busy_changing_nothing(
    client,
    headers,
    authority,
    pause,
    clock,
    db_session,
    registry_database,
    serve_issuances_from_the_test_database,
):
    key_id = _issued_key(
        serve_issuances_from_the_test_database, authority, "race-revoke-03"
    )
    open_issuance_database(registry_database, lock_wait_seconds=NO_WAIT)
    first_time = clock.now()
    first = pause.start(client.delete(f"/admin/api-keys/{key_id}", headers=headers))
    await _held_after_its_write(pause, first)
    clock.set(first_time + 60)

    busy = await asyncio.wait_for(
        client.delete(f"/admin/api-keys/{key_id}", headers=headers), BOUND
    )

    assert busy.status_code == 503, busy.text
    assert busy.json() == {
        "code": "revocation_busy",
        "detail": busy.json()["detail"],
        "key_id": key_id,
    }
    assert busy.headers["Retry-After"] == "1"
    assert not first.done()
    revoked_at = text("SELECT revoked_at FROM api_keys WHERE id = :id")
    assert db_session.execute(revoked_at, {"id": key_id}).scalar_one() is None
    db_session.rollback()
    pause.release.set()
    committed = await asyncio.wait_for(first, BOUND)
    repeat = await client.delete(f"/admin/api-keys/{key_id}", headers=headers)
    assert committed.status_code == 204 and repeat.status_code == 204
    assert (
        await _revocation_times(client, headers, "race-revoke-03")
        == (_at(first_time),) * 2
    )
