"""The publication approval record's migration and store over a real SQLite database.

Library integration: the migration applied to a fresh database and the store
reading and writing it, with an injected clock; no storefront.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from market_capacity_publication import (
    GateAction,
    ListingLocks,
    PublicationApprovalMode,
    PublicationCycleReport,
    PublicationGate,
    SettlementChoices,
    SQLitePublicationApprovalStore,
    reopen_unless_marked,
    TermsDocument,
    WithdrawalState,
)
from market_capacity_publication.migrations import (
    PUBLICATION_APPROVAL_TABLES,
    PUBLICATION_APPROVALS,
)

KEY = "derivation-key-1"
DIGEST = TermsDocument.of({"asking_rate": "2.10"}).digest
OTHER = TermsDocument.of({"asking_rate": "2.40"}).digest
START = datetime(2026, 12, 1, tzinfo=timezone.utc)
DAY = 86_400


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def database(tmp_path: Path) -> str:
    path = str(tmp_path / "storefront.db")
    conn = sqlite3.connect(path)
    try:
        with conn:
            PUBLICATION_APPROVALS.apply(conn)
    finally:
        conn.close()
    return path


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(database: str, clock: Clock) -> SQLitePublicationApprovalStore:
    return SQLitePublicationApprovalStore(database, clock=clock)


def _rows(database: str, table: str) -> list[tuple]:
    conn = sqlite3.connect(database)
    try:
        return conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3").fetchall()
    finally:
        conn.close()


def test_the_migration_creates_both_tables_with_their_columns_and_keys(database: str) -> None:
    conn = sqlite3.connect(database)
    try:
        tables = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        approvals = conn.execute("PRAGMA table_info(publication_approvals)").fetchall()
        withdrawals = conn.execute("PRAGMA table_info(publication_withdrawals)").fetchall()
    finally:
        conn.close()

    assert tables == PUBLICATION_APPROVAL_TABLES == {
        "publication_approvals", "publication_withdrawals",
    }
    # (name, type, notnull, primary-key position)
    assert [(c[1], c[2], c[3], c[5]) for c in approvals] == [
        ("derivation_key", "TEXT", 1, 1),
        ("terms_digest", "TEXT", 1, 2),
        ("epoch", "INTEGER", 1, 3),
        ("approved_by", "TEXT", 1, 0),
        ("approved_at", "TEXT", 1, 0),
    ]
    assert [(c[1], c[2], c[3], c[5]) for c in withdrawals] == [
        ("derivation_key", "TEXT", 0, 1),
        ("epoch", "INTEGER", 1, 0),
        ("closed", "INTEGER", 1, 0),
        ("withdrawn_at", "TEXT", 1, 0),
    ]
    assert PUBLICATION_APPROVALS.id == "capacity_publication_approvals"


async def test_a_key_with_no_withdrawal_is_at_epoch_zero(store) -> None:
    assert await store.withdrawal(KEY) == WithdrawalState()


async def test_a_repeated_approval_leaves_one_row(store, database: str, clock: Clock) -> None:
    first = await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    clock.advance(60)
    second = await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:bob")

    assert first.recorded and not second.recorded
    assert second.approval == first.approval
    assert first.approval.approved_by == "admin:alice"
    assert first.approval.approved_at == "2026-12-01T00:00:00.000Z"
    assert len(_rows(database, "publication_approvals")) == 1
    assert await store.approved(KEY, DIGEST)
    assert not await store.approved(KEY, OTHER)


async def test_the_same_digest_after_a_raise_is_a_new_row_and_only_it_authorizes(store, database: str) -> None:
    await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    raised = await store.raise_epoch(KEY)

    assert raised.epoch == 1 and not raised.closed
    assert not await store.approved(KEY, DIGEST)

    again = await store.record_approval(KEY, DIGEST, epoch=1, approved_by="admin:alice")
    assert again.recorded and again.approval.epoch == 1
    assert await store.approved(KEY, DIGEST)
    assert [row[2] for row in _rows(database, "publication_approvals")] == [0, 1]
    assert [approval.epoch for approval in await store.approvals()] == [0, 1]


async def test_a_raise_committed_with_no_listing_write_after_it_leaves_no_earlier_approval_authorizing(
    database: str, clock: Clock,
) -> None:
    """A crash between the epoch's raise and the narrowed write: the raise is
    committed in its own transaction, so a new connection after it, as a
    restarted storefront opens, finds no earlier approval authorizing."""
    first = SQLitePublicationApprovalStore(database, clock=clock)
    await first.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    await first.raise_epoch(KEY)
    del first

    restarted = SQLitePublicationApprovalStore(database, clock=clock)
    assert (await restarted.withdrawal(KEY)).epoch == 1
    assert not await restarted.approved(KEY, DIGEST)


async def test_a_close_marks_the_key_and_a_reopen_clears_the_mark(store) -> None:
    closed = await store.raise_epoch(KEY, close=True)
    assert closed.closed and closed.epoch == 1

    await store.clear_closed(KEY)
    cleared = await store.withdrawal(KEY)
    assert not cleared.closed and cleared.epoch == 1

    narrowed = await store.raise_epoch(KEY)
    assert narrowed.epoch == 2 and not narrowed.closed


async def test_prune_removes_an_earlier_epochs_row_behind_an_old_withdrawal(store, database: str, clock: Clock) -> None:
    await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    await store.raise_epoch(KEY)
    await store.record_approval(KEY, OTHER, epoch=1, approved_by="admin:alice")
    clock.advance(31 * DAY)

    assert await store.prune(30 * DAY) == 1
    assert [(row[1], row[2]) for row in _rows(database, "publication_approvals")] == [(OTHER, 1)]
    assert _rows(database, "publication_withdrawals") == [
        (KEY, 1, 0, "2026-12-01T00:00:00.000Z"),
    ]


async def test_prune_keeps_an_old_approval_behind_a_recent_withdrawal(store, database: str, clock: Clock) -> None:
    await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    clock.advance(400 * DAY)
    await store.raise_epoch(KEY)
    clock.advance(DAY)

    assert await store.prune(30 * DAY) == 0
    assert len(_rows(database, "publication_approvals")) == 1


async def test_prune_keeps_every_current_epoch_row_and_every_withdrawal_row(store, database: str, clock: Clock) -> None:
    await store.record_approval("never-withdrawn", DIGEST, epoch=0, approved_by="admin:alice")
    await store.raise_epoch(KEY, close=True)
    await store.record_approval(KEY, DIGEST, epoch=1, approved_by="admin:alice")
    clock.advance(400 * DAY)

    assert await store.prune(DAY) == 0
    assert len(_rows(database, "publication_approvals")) == 2
    assert len(_rows(database, "publication_withdrawals")) == 1


async def test_with_no_limit_nothing_is_pruned(store, database: str, clock: Clock) -> None:
    await store.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    await store.raise_epoch(KEY)
    clock.advance(4000 * DAY)

    assert await store.prune(None) == 0
    assert len(_rows(database, "publication_approvals")) == 1


async def test_current_epochs_name_each_withdrawn_key(store) -> None:
    await store.raise_epoch(KEY)
    await store.raise_epoch(KEY)
    await store.raise_epoch("other")

    assert await store.current_epochs() == {KEY: 2, "other": 1}


@pytest.mark.parametrize("epoch", [0, 2])
async def test_an_approval_of_another_epoch_writes_nothing(
    store, database: str, epoch: int
) -> None:
    await store.record_approval(KEY, OTHER, epoch=0, approved_by="admin:alice")
    await store.raise_epoch(KEY, close=True)
    before = (
        _rows(database, "publication_approvals"),
        _rows(database, "publication_withdrawals"),
    )

    assert await store.record_approval(KEY, DIGEST, epoch=epoch, approved_by="admin:alice") is None

    assert (
        _rows(database, "publication_approvals"),
        _rows(database, "publication_withdrawals"),
    ) == before


# -- a withdrawal and an approval at once --------------------------------------


class _Holding(SQLitePublicationApprovalStore):
    """Holds its write transaction open, once it has read the key's state."""

    def __init__(self, path: str, **kwargs) -> None:
        super().__init__(path, **kwargs)
        self.holding = threading.Event()
        self.release = threading.Event()

    def _state(self, conn, key):
        state = SQLitePublicationApprovalStore._state(conn, key)
        self.holding.set()
        assert self.release.wait(timeout=4)
        return state


class _Announcing(SQLitePublicationApprovalStore):
    """Signals as it asks for the write transaction."""

    def __init__(self, path: str, **kwargs) -> None:
        super().__init__(path, **kwargs)
        self.beginning = threading.Event()

    def _connect(self):
        conn = super()._connect()
        conn.set_trace_callback(
            lambda statement: statement == "BEGIN IMMEDIATE" and self.beginning.set()
        )
        return conn


async def test_an_approval_holding_the_write_is_recorded_before_the_withdrawal_voids_it(
    database: str, clock: Clock,
) -> None:
    approving = _Holding(database, clock=clock)
    withdrawing = _Announcing(database, clock=clock)

    approval = asyncio.create_task(
        approving.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    )
    assert await asyncio.to_thread(approving.holding.wait, 4)
    withdrawal = asyncio.create_task(withdrawing.raise_epoch(KEY))
    assert await asyncio.to_thread(withdrawing.beginning.wait, 4)
    approving.release.set()
    recorded, raised = await asyncio.wait_for(asyncio.gather(approval, withdrawal), 10)

    assert recorded is not None and recorded.approval.epoch == 0
    assert raised.epoch == 1
    assert not await SQLitePublicationApprovalStore(database).approved(KEY, DIGEST)


async def test_a_withdrawal_holding_the_write_leaves_the_earlier_epochs_approval_unrecorded(
    database: str, clock: Clock,
) -> None:
    withdrawing = _Holding(database, clock=clock)
    approving = _Announcing(database, clock=clock)

    withdrawal = asyncio.create_task(withdrawing.raise_epoch(KEY))
    assert await asyncio.to_thread(withdrawing.holding.wait, 4)
    approval = asyncio.create_task(
        approving.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    )
    assert await asyncio.to_thread(approving.beginning.wait, 4)
    withdrawing.release.set()
    raised, recorded = await asyncio.wait_for(asyncio.gather(withdrawal, approval), 10)

    assert raised.epoch == 1 and recorded is None
    assert _rows(database, "publication_approvals") == []


# -- an interrupted close, and a reopen beside a withdrawal -------------------


class _Arriving(ListingLocks):
    """Signals as a second task asks for a state lock."""

    def __init__(self) -> None:
        super().__init__()
        self.second = asyncio.Event()
        self._asked = 0

    def state(self, listing_id: str):
        self._asked += 1
        if self._asked == 2:
            self.second.set()
        return super().state(listing_id)


def _gate(store, locks=None) -> PublicationGate:
    return PublicationGate(
        mode=PublicationApprovalMode.OPERATOR,
        store=store,
        report=PublicationCycleReport(),
        locks=locks,
    )


async def test_a_stop_after_the_mark_is_completed_by_the_next_process(
    database: str, clock: Clock,
) -> None:
    """The close's raise committed and the process ended before the listing
    write; a new store and gate over the same file still close it, and only a
    current-epoch approval reopens it."""
    before = SQLitePublicationApprovalStore(database, clock=clock)
    await before.record_approval(KEY, DIGEST, epoch=0, approved_by="admin:alice")
    await _gate(before).closing(
        KEY, listing_id="lst_1", choices=SettlementChoices.REMOVED
    )

    store = SQLitePublicationApprovalStore(database, clock=clock)
    decision = await _gate(store).closing(
        KEY, listing_id="lst_1", choices=SettlementChoices.STATED
    )

    assert decision is not None and decision.action is GateAction.CLOSE
    assert (await store.withdrawal(KEY)).epoch == 1
    assert not await store.approved(KEY, DIGEST)


async def _close(gate) -> None:
    await gate.closing(KEY, listing_id="lst_1", choices=SettlementChoices.REMOVED)


async def test_a_reopen_holding_the_state_lock_lands_before_the_withdrawal(
    database: str, clock: Clock,
) -> None:
    store = SQLitePublicationApprovalStore(database, clock=clock)
    locks = _Arriving()
    writing, release = asyncio.Event(), asyncio.Event()
    order: list[str] = []

    async def write() -> None:
        writing.set()
        await asyncio.wait_for(release.wait(), 4)
        order.append(f"reopened in epoch {(await store.withdrawal(KEY)).epoch}")

    reopening = asyncio.create_task(
        reopen_unless_marked(store, locks, KEY, listing_id="lst_1", write=write)
    )
    await asyncio.wait_for(writing.wait(), 4)
    withdrawing = asyncio.create_task(_close(_gate(store, locks)))
    await asyncio.wait_for(locks.second.wait(), 4)
    release.set()
    reopened, _ = await asyncio.wait_for(asyncio.gather(reopening, withdrawing), 10)

    assert reopened is True
    assert order == ["reopened in epoch 0"]
    assert (await store.withdrawal(KEY)).closed


async def test_a_reopen_after_the_withdrawal_leaves_the_marked_key_alone(
    database: str, clock: Clock,
) -> None:
    store = SQLitePublicationApprovalStore(database, clock=clock)
    locks = ListingLocks()
    written: list[str] = []

    async def write() -> None:
        written.append("reopened")

    await _close(_gate(store, locks))

    assert not await reopen_unless_marked(
        store, locks, KEY, listing_id="lst_1", write=write
    )
    assert written == []
