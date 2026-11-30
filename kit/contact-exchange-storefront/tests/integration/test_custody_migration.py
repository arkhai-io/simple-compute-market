"""The migration keeping every earlier introduction in custody as a tombstone.

Library integration: the migration over real SQLite databases holding the
introduction tables as marketplace 0.3.0 and 0.4.0 storefronts built them, with
introductions revealed, redacted and claimed for seller-side delivery, applied
in an explicit transaction as the migration engine applies it, with the process
time source injected. Every introduction becomes a tombstone answering the
deleted outcome, no contact stays readable in the file once the database is
compacted as the engine compacts after a migration that frees space, and the
claims are untouched.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import pytest
from injected_time import InjectedTime
from market_contact_exchange_storefront import (
    CustodyIntroductionStore,
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
)
from market_contact_exchange_storefront.migrations import BASELINE, INTRODUCTIONS_INTO_CUSTODY
from market_introduction_custody import (
    IntroductionCustody,
    RedactedIntroduction,
    schema_statements,
)
from market_schema_migrations import SqliteMigrationConnection
from sqlalchemy import create_engine

#: The introduction tables as the marketplace 0.3.0 release's storefronts built
#: them: the table, then its tombstone column added, its triggers and index, and
#: the seller-dispatch claims, each in its own step.
_V0_3_0_STEPS = (
    """
    CREATE TABLE IF NOT EXISTS contact_introductions (
        obligation_ref TEXT PRIMARY KEY,
        agreement_ref TEXT NOT NULL,
        buyer_contact TEXT NOT NULL,
        seller_contact TEXT NOT NULL,
        introduction_package TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
    )
    """,
    "ALTER TABLE contact_introductions ADD COLUMN payloads_deleted_at TEXT",
    """
    CREATE TRIGGER IF NOT EXISTS contact_introductions_redaction_only
    BEFORE UPDATE ON contact_introductions
    WHEN NOT (
        OLD.payloads_deleted_at IS NULL
        AND NEW.payloads_deleted_at IS NOT NULL
        AND NEW.payloads_deleted_at <> ''
        AND NEW.buyer_contact = '{}'
        AND NEW.seller_contact = '{}'
        AND NEW.obligation_ref IS OLD.obligation_ref
        AND NEW.agreement_ref IS OLD.agreement_ref
        AND NEW.introduction_package IS OLD.introduction_package
        AND NEW.created_at IS OLD.created_at
    )
    BEGIN
        SELECT RAISE(
            ABORT,
            'a contact introduction changes only by one-way payload redaction'
        );
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS contact_introductions_keep_unredacted
    BEFORE DELETE ON contact_introductions
    WHEN OLD.payloads_deleted_at IS NULL
    BEGIN
        SELECT RAISE(
            ABORT,
            'an unredacted contact introduction cannot be removed'
        );
    END
    """,
    "CREATE INDEX IF NOT EXISTS contact_introductions_retention "
    "ON contact_introductions (created_at) WHERE payloads_deleted_at IS NULL",
    """
    CREATE TABLE IF NOT EXISTS contact_introduction_seller_dispatches (
        obligation_ref TEXT NOT NULL PRIMARY KEY,
        claimed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
    )
    """,
)


def _v0_3_0(conn: sqlite3.Connection) -> None:
    for statement in _V0_3_0_STEPS:
        conn.execute(statement)


def _v0_4_0(conn: sqlite3.Connection) -> None:
    # The 0.4.0 release's chain built these tables with this baseline.
    BASELINE.apply(conn)


_REVEALED = "aa" * 32
_REDACTED = "bb" * 32
_PACKAGE = '{"channel": "telegram", "profile": "default", "terms": "Net-30 prose."}'
_BUYER = '{"email": "buyer@example.com"}'
_SELLER = '{"telegram": "@capacity_broker"}'


def _release_database(path: Path, build: Callable[[sqlite3.Connection], None]) -> Path:
    """A release's database holding a revealed, a redacted and a claimed introduction."""
    conn = sqlite3.connect(path)
    try:
        build(conn)
        conn.execute(
            "INSERT INTO contact_introductions (obligation_ref, agreement_ref, "
            "buyer_contact, seller_contact, introduction_package, created_at) "
            "VALUES (?, 'neg-1', ?, ?, ?, '2026-10-01T09:00:00Z')",
            (_REVEALED, _BUYER, _SELLER, _PACKAGE),
        )
        conn.execute(
            "INSERT INTO contact_introductions (obligation_ref, agreement_ref, "
            "buyer_contact, seller_contact, introduction_package, created_at) "
            "VALUES (?, 'neg-2', ?, ?, ?, '2026-09-01T09:00:00Z')",
            (_REDACTED, _BUYER, _SELLER, _PACKAGE),
        )
        conn.execute(
            "UPDATE contact_introductions SET payloads_deleted_at='2026-10-15T08:00:00Z', "
            "buyer_contact='{}', seller_contact='{}' WHERE obligation_ref=?",
            (_REDACTED,),
        )
        conn.execute(
            "INSERT INTO contact_introduction_seller_dispatches (obligation_ref, claimed_at) "
            "VALUES (?, '2026-10-01T09:00:05Z')",
            (_REVEALED,),
        )
        conn.commit()
    finally:
        conn.close()
    return path


def _migrate(path: Path, *, compact: bool = False) -> None:
    """Apply the migration in the engine's own transaction, recording the
    compaction it owes as the engine does, then compact if asked, as the engine
    does after the chain."""
    conn = sqlite3.connect(path)
    try:
        engine = SqliteMigrationConnection(conn)
        with engine.transaction():
            INTRODUCTIONS_INTO_CUSTODY.apply(engine.native)
            if INTRODUCTIONS_INTO_CUSTODY.frees_space:
                engine.owe_compaction()
        if compact and engine.compaction_owed():
            engine.compact()
    finally:
        conn.close()


def _schema(conn: sqlite3.Connection, names: str) -> list[tuple[str, str, str]]:
    return conn.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name LIKE ? ORDER BY name",
        (names,),
    ).fetchall()


_RELEASES = pytest.mark.parametrize(
    "build", [_v0_3_0, _v0_4_0], ids=["marketplace-0.3.0", "marketplace-0.4.0"]
)


@_RELEASES
def test_every_introduction_becomes_a_tombstone_and_the_claims_are_untouched(
    build: Callable[[sqlite3.Connection], None],
    tmp_path: Path,
    clock: InjectedTime,
    custody: IntroductionCustody,
) -> None:
    path = _release_database(tmp_path / "storefront.db", build)
    conn = sqlite3.connect(path)
    try:
        claims_before = conn.execute(
            "SELECT * FROM contact_introduction_seller_dispatches"
        ).fetchall()
        claims_schema = _schema(conn, "contact_introduction_seller_dispatches%")
    finally:
        conn.close()

    _migrate(path)

    engine = create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as conn:
            revealed = custody.read(conn, _REVEALED)
            redacted = custody.read(conn, _REDACTED)
    finally:
        engine.dispose()
    package = {"channel": "telegram", "profile": "default", "terms": "Net-30 prose."}
    migrated_at = datetime.fromtimestamp(clock.now(), tz=timezone.utc)
    assert revealed == RedactedIntroduction(
        introduction_id=_REVEALED,
        role_a="buyer",
        role_b="seller",
        context=package,
        revealed_at=datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc),
        redacted_at=migrated_at,
        promoted_from=None,
    )
    assert redacted == RedactedIntroduction(
        introduction_id=_REDACTED,
        role_a="buyer",
        role_b="seller",
        context=package,
        revealed_at=datetime(2026, 9, 1, 9, 0, tzinfo=timezone.utc),
        redacted_at=datetime(2026, 10, 15, 8, 0, tzinfo=timezone.utc),
        promoted_from=None,
    )
    conn = sqlite3.connect(path)
    try:
        assert conn.execute(
            "SELECT * FROM contact_introduction_seller_dispatches"
        ).fetchall() == claims_before
        assert _schema(conn, "contact_introduction_seller_dispatches%") == claims_schema
        # The old table goes with its triggers and index.
        assert _schema(conn, "contact_introduction%") == claims_schema
    finally:
        conn.close()


@_RELEASES
def test_custody_s_schema_is_exactly_its_statements(
    build: Callable[[sqlite3.Connection], None], tmp_path: Path, clock: InjectedTime
) -> None:
    path = _release_database(tmp_path / "storefront.db", build)
    _migrate(path)
    fresh = sqlite3.connect(":memory:")
    migrated = sqlite3.connect(path)
    try:
        for statement in schema_statements("sqlite"):
            fresh.execute(statement)
        assert _schema(migrated, "custody_%") == _schema(fresh, "custody_%")
    finally:
        fresh.close()
        migrated.close()


@_RELEASES
def test_the_dropped_table_s_contacts_are_overwritten(
    build: Callable[[sqlite3.Connection], None], tmp_path: Path, clock: InjectedTime
) -> None:
    path = _release_database(tmp_path / "storefront.db", build)
    assert b"buyer@example.com" in path.read_bytes()
    _migrate(path)
    raw = path.read_bytes()
    assert b"buyer@example.com" not in raw
    assert b"@capacity_broker" not in raw


@_RELEASES
def test_no_contact_stays_readable_once_the_migrated_database_is_compacted(
    build: Callable[[sqlite3.Connection], None], tmp_path: Path, clock: InjectedTime
) -> None:
    """Rows as long as the validator and the package bounds admit overflow their
    page; redacting one under the release freed its overflow pages with the
    contacts still on them, where no statement in a transaction reaches them,
    so the migration frees space and the run compacts once it commits."""
    path = tmp_path / "storefront.db"
    buyer = json.dumps(
        {f"key{index}": f"buyer-contact-{index}-" + "x" * 480 for index in range(16)},
        sort_keys=True,
    )
    seller = json.dumps({"telegram": "@overflowing_seller"}, sort_keys=True)
    package = json.dumps({"channel": "telegram", "terms": "t" * 4000}, sort_keys=True)
    conn = sqlite3.connect(path)
    try:
        build(conn)
        for index in range(8):
            conn.execute(
                "INSERT INTO contact_introductions (obligation_ref, agreement_ref, "
                "buyer_contact, seller_contact, introduction_package) "
                "VALUES (?, 'neg-1', ?, ?, ?)",
                (f"{index:064x}", buyer, seller, package),
            )
        conn.commit()
        conn.execute(
            "UPDATE contact_introductions SET payloads_deleted_at='2026-10-15T08:00:00Z', "
            "buyer_contact='{}', seller_contact='{}' WHERE CAST(substr(obligation_ref, 64) AS "
            "INTEGER) % 2 = 0"
        )
        conn.commit()
        assert conn.execute("PRAGMA freelist_count").fetchone()[0] > 0
    finally:
        conn.close()

    _migrate(path, compact=True)

    raw = path.read_bytes()
    assert b"buyer-contact-" not in raw
    assert b"@overflowing_seller" not in raw
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM custody_introductions").fetchone() == (8,)
    finally:
        conn.close()


@_RELEASES
async def test_a_read_or_reveal_of_an_earlier_introduction_answers_the_deleted_outcome(
    build: Callable[[sqlite3.Connection], None],
    tmp_path: Path,
    clock: InjectedTime,
    custody: IntroductionCustody,
) -> None:
    path = _release_database(tmp_path / "storefront.db", build)
    _migrate(path)
    engine = create_engine(f"sqlite:///{path}")
    try:
        store = CustodyIntroductionStore(engine, custody)
        for ref in (_REVEALED, _REDACTED):
            record = await store.read(ref, agreement_ref="neg")
            assert record is not None and record.payloads_deleted_at is not None
            with pytest.raises(IntroductionPayloadsDeletedError):
                await store.reveal(
                    IntroductionRecord(
                        obligation_ref=ref,
                        agreement_ref="neg",
                        buyer_contact={"email": "buyer@example.com"},
                        seller_contact={"telegram": "@capacity_broker"},
                        introduction_package={"channel": "telegram"},
                    )
                )
    finally:
        engine.dispose()


def test_a_database_holding_no_introduction_migrates_to_empty_custody(
    tmp_path: Path, clock: InjectedTime
) -> None:
    path = tmp_path / "storefront.db"
    conn = sqlite3.connect(path)
    try:
        engine = SqliteMigrationConnection(conn)
        with engine.transaction():
            BASELINE.apply(engine.native)
            INTRODUCTIONS_INTO_CUSTODY.apply(engine.native)
        # The chain's connection keeps its own setting.
        assert conn.execute("PRAGMA secure_delete").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM custody_introductions").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM custody_held_contacts").fetchone() == (0,)
    finally:
        conn.close()


@pytest.mark.parametrize("setting", ["ON", "FAST"])
def test_the_chain_s_connection_keeps_a_secure_delete_it_set(
    tmp_path: Path, clock: InjectedTime, setting: str
) -> None:
    path = tmp_path / "storefront.db"
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"PRAGMA secure_delete = {setting}")
        before = conn.execute("PRAGMA secure_delete").fetchone()
        engine = SqliteMigrationConnection(conn)
        with engine.transaction():
            BASELINE.apply(engine.native)
            INTRODUCTIONS_INTO_CUSTODY.apply(engine.native)
        assert conn.execute("PRAGMA secure_delete").fetchone() == before
    finally:
        conn.close()
