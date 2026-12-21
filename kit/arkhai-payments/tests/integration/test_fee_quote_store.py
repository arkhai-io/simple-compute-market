"""The fee-quote store and its retention over a real SQLite file.

Library integration: the database is migrated through the kit's own segment,
and the store and the sweep run against it with no application. The time is
the process's injected source.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import injected_time
import pytest
from market_arkhai_payments.migrations import FEE_QUOTE_TABLE, MIGRATIONS
from market_arkhai_payments.quote_retention import (
    FEE_QUOTE_RETENTION_LOOP,
    FeeQuoteRetention,
    FeeQuoteRetentionSweep,
    fee_quote_retention,
    preview_fee_quote_retention,
    run_fee_quote_retention,
)
from market_arkhai_payments.quote_store import FeeQuoteConflict, RecordedFeeQuote, SQLiteFeeQuoteStore
from market_arkhai_payments.settlement_config import ArkhaiPaymentsConfig
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate

NOW = 1_900_000_000
DAY = 86_400

_KIT_CHAIN: Chain[sqlite3.Connection] = Chain(
    service="the payments kit's segment",
    command="(test)",
    baselines=MIGRATIONS,
    floor=Floor("0.0.0"),
)


@pytest.fixture(autouse=True)
def _held_time() -> Iterator[injected_time.InjectedTime]:
    before = injected_time.installed()
    source = injected_time.InjectedTime(NOW)
    injected_time.install(source)
    try:
        yield source
    finally:
        injected_time.install(before)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "storefront.db"
    conn = sqlite3.connect(path)
    try:
        migrate(_KIT_CHAIN, SqliteMigrationConnection(conn))
        # A table of the storefront's own holding settlement data, which the
        # store must never read or write.
        conn.execute(
            "CREATE TABLE negotiation_threads (negotiation_id TEXT PRIMARY KEY, settlement_data TEXT)"
        )
        conn.execute(
            "INSERT INTO negotiation_threads VALUES (?, ?)",
            ("neg-accepted", json.dumps({"mandate": {}, "transaction_id": "a" * 64})),
        )
        conn.commit()
    finally:
        conn.close()
    return path


def _signed_quote(terms_hash: str) -> str:
    return json.dumps({"quote": {"terms": terms_hash}, "proof": {"scheme": "ed25519"}})


async def _record(store: SQLiteFeeQuoteStore, negotiation_id: str, deadline: int) -> None:
    terms_hash = f"{negotiation_id}-terms"
    await store.record(
        negotiation_id=negotiation_id,
        terms_hash=terms_hash,
        transaction_id=f"{negotiation_id}-transaction",
        signed_quote=_signed_quote(terms_hash),
        deadline=deadline,
    )


def _rows(db_path: Path, table: str) -> list[tuple]:
    conn = sqlite3.connect(db_path)
    try:
        return sorted(conn.execute(f"SELECT * FROM {table}").fetchall())
    finally:
        conn.close()


def _negotiations(db_path: Path) -> list[str]:
    return [row[0] for row in _rows(db_path, FEE_QUOTE_TABLE)]


def test_a_recorded_quote_reads_back_by_negotiation_and_terms_hash(db_path: Path) -> None:
    async def scenario() -> None:
        store = SQLiteFeeQuoteStore(db_path)

        await _record(store, "neg-accepted", NOW + 600)

        assert await store.read("neg-accepted", "neg-accepted-terms") == RecordedFeeQuote(
            negotiation_id="neg-accepted",
            terms_hash="neg-accepted-terms",
            transaction_id="neg-accepted-transaction",
            signed_quote=_signed_quote("neg-accepted-terms"),
            deadline=NOW + 600,
            recorded_at=NOW,
        )
        assert await store.read("neg-accepted", "other-terms") is None
        assert await store.read("neg-other", "neg-accepted-terms") is None

    asyncio.run(scenario())


def test_a_repeated_record_keeps_the_first(
    db_path: Path, _held_time: injected_time.InjectedTime
) -> None:
    async def scenario() -> None:
        store = SQLiteFeeQuoteStore(db_path)
        await _record(store, "neg-accepted", NOW + 600)
        _held_time.set(NOW + 5)

        await _record(store, "neg-accepted", NOW + 600)

        recorded = await store.read("neg-accepted", "neg-accepted-terms")
        assert recorded is not None and recorded.recorded_at == NOW
        assert _negotiations(db_path) == ["neg-accepted"]

    asyncio.run(scenario())


@pytest.mark.parametrize("changed", ["transaction", "quote", "deadline"])
def test_a_different_quote_under_a_recorded_key_is_refused_and_the_first_stands(
    db_path: Path, changed: str
) -> None:
    async def scenario() -> None:
        store = SQLiteFeeQuoteStore(db_path)
        await _record(store, "neg-accepted", NOW + 600)
        values = {
            "negotiation_id": "neg-accepted",
            "terms_hash": "neg-accepted-terms",
            "transaction_id": "neg-accepted-transaction",
            "signed_quote": _signed_quote("neg-accepted-terms"),
            "deadline": NOW + 600,
        }
        values.update({
            "transaction": {"transaction_id": "another-transaction"},
            "quote": {"signed_quote": _signed_quote("another-terms")},
            "deadline": {"deadline": NOW + 700},
        }[changed])

        with pytest.raises(FeeQuoteConflict):
            await store.record(**values)

        recorded = await store.read("neg-accepted", "neg-accepted-terms")
        assert recorded is not None
        assert recorded.transaction_id == "neg-accepted-transaction"
        assert recorded.signed_quote == _signed_quote("neg-accepted-terms")
        assert recorded.deadline == NOW + 600

    asyncio.run(scenario())


def test_a_finite_retention_prunes_only_quotes_past_it(db_path: Path) -> None:
    async def scenario() -> None:
        store = SQLiteFeeQuoteStore(db_path)
        # A quote past the window, one inside it, one whose deadline is exactly at
        # the window's edge, and an orphan past the window: a quote recorded for an
        # acceptance that was never recorded, which retention treats as any other.
        await _record(store, "neg-old", NOW - 31 * DAY)
        await _record(store, "neg-recent", NOW - 29 * DAY)
        await _record(store, "neg-edge", NOW - 30 * DAY)
        await _record(store, "neg-orphan", NOW - 40 * DAY)
        sweep = FeeQuoteRetentionSweep(store, FeeQuoteRetention(30 * DAY, 3600))

        preview = await preview_fee_quote_retention(sweep)
        assert preview == {
            "loop": FEE_QUOTE_RETENTION_LOOP,
            "dry_run": True,
            "eligible_count": 2,
            "window_seconds": 30 * DAY,
        }
        assert len(_negotiations(db_path)) == 4

        report = await run_fee_quote_retention(sweep)

        assert report == {
            "loop": FEE_QUOTE_RETENTION_LOOP,
            "deleted": 2,
            "window_seconds": 30 * DAY,
        }
        assert _negotiations(db_path) == ["neg-edge", "neg-recent"]

    asyncio.run(scenario())


def test_the_default_retention_keeps_every_quote(db_path: Path) -> None:
    async def scenario() -> None:
        store = SQLiteFeeQuoteStore(db_path)
        await _record(store, "neg-ancient", NOW - 3650 * DAY)
        await _record(store, "neg-recent", NOW - DAY)
        # The default configuration, which states no retention.
        sweep = FeeQuoteRetentionSweep(store, fee_quote_retention(ArkhaiPaymentsConfig()))

        assert (await preview_fee_quote_retention(sweep))["eligible_count"] == 0
        report = await run_fee_quote_retention(sweep)

        assert report["deleted"] == 0
        assert report["window_seconds"] is None
        assert _negotiations(db_path) == ["neg-ancient", "neg-recent"]

    asyncio.run(scenario())


def test_the_store_never_touches_settlement_data(db_path: Path) -> None:
    async def scenario() -> None:
        before = _rows(db_path, "negotiation_threads")
        store = SQLiteFeeQuoteStore(db_path)

        await _record(store, "neg-accepted", NOW - 40 * DAY)
        await run_fee_quote_retention(FeeQuoteRetentionSweep(store, FeeQuoteRetention(DAY, 3600)))

        assert _rows(db_path, "negotiation_threads") == before

    asyncio.run(scenario())
