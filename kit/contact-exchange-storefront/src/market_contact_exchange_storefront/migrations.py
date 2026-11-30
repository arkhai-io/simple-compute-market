"""Contact exchange's migrations in a storefront chain, and its seller-dispatch claim.

A storefront's introductions are held in introduction custody, whose tables
:data:`INTRODUCTIONS_INTO_CUSTODY` creates. :data:`BASELINE` is the plaintext
introduction table the marketplace 0.3.0 and 0.4.0 storefronts held, which
that migration empties into custody as tombstones and drops; both stay in every
chain, since an adopted database records them. Beside custody, one claim row
per introduction records which start dispatches the seller-side delivery, so it
is dispatched at most once: delivery state is contact exchange's, never
custody's.
"""

from __future__ import annotations

import sqlite3

import injected_time
from market_introduction_custody import format_timestamp, schema_statements
from market_schema_migrations import Migration

_BASELINE_DDL: tuple[str, ...] = (
    """
    CREATE TABLE contact_introductions (
        obligation_ref TEXT PRIMARY KEY,
        agreement_ref TEXT NOT NULL,
        buyer_contact TEXT NOT NULL,
        seller_contact TEXT NOT NULL,
        introduction_package TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
        payloads_deleted_at TEXT
    )
    """,
    # A row is written once at reveal and changed at most once afterwards, by
    # the one-way redaction. Enforced by the database rather than by callers so
    # that no code path can restore a payload, rewrite the agreed context, or
    # clear a tombstone and let the introduction be revealed again.
    """
    CREATE TRIGGER contact_introductions_redaction_only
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
    # Removing an unredacted row would erase both its payloads and the fact
    # that it was revealed. A tombstone may be removed: that is how its growth
    # is eventually bounded, once its deal cannot be revealed again.
    """
    CREATE TRIGGER contact_introductions_keep_unredacted
    BEFORE DELETE ON contact_introductions
    WHEN OLD.payloads_deleted_at IS NULL
    BEGIN
        SELECT RAISE(
            ABORT,
            'an unredacted contact introduction cannot be removed'
        );
    END
    """,
    "CREATE INDEX contact_introductions_retention"
    " ON contact_introductions (created_at) WHERE payloads_deleted_at IS NULL",
    # One row per introduction whose seller-side delivery has been claimed by
    # the start that completed its reveal. A table of its own, not a column on
    # contact_introductions: that row's trigger admits no update but the
    # one-way redaction, which is what keeps a revealed row from being
    # rewritten.
    """
    CREATE TABLE contact_introduction_seller_dispatches (
        obligation_ref TEXT NOT NULL PRIMARY KEY,
        claimed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
    )
    """,
)

BASELINE_TABLES: frozenset[str] = frozenset(
    {"contact_introductions", "contact_introduction_seller_dispatches"}
)
"""The tables :data:`BASELINE` creates."""


def _create_baseline(conn: sqlite3.Connection) -> None:
    for statement in _BASELINE_DDL:
        conn.execute(statement)


BASELINE: Migration[sqlite3.Connection] = Migration(
    "v0_3_0_baseline_contact_exchange", _create_baseline
)
"""The introduction tables as the marketplace v0.3.0 release's storefronts built
them, for a storefront chain to compose after core storefront's baseline. A later
change to them is a migration after it, never an edit to it, since an adopted
v0.3.0 database records the baseline without running it.
See openspec/specs/deployment-state/spec.md."""


def _move_introductions_into_custody(conn: sqlite3.Connection) -> None:
    """Create custody's tables and keep every introduction there as a tombstone.

    Every introduction a storefront held in ``contact_introductions`` was
    stored in plaintext, so none is carried into custody with its contacts:
    each becomes a tombstone under its obligation ref, roles ``buyer`` and
    ``seller``, revealed when it was persisted, redacted when its payloads were
    deleted or, if they were not, now, and keeping its agreed introduction
    package as stored. A later start or read of one answers the deleted
    outcome, so nothing is revealed twice; both parties already hold the reveal.
    Dropping the table takes its triggers and index with it. The seller-dispatch
    claims stay as they are, keyed by the same obligation ref. Needs no key.

    The migration runs with ``secure_delete`` on, so every page and cell it
    frees is overwritten, the dropped table's among them. A page SQLite freed
    earlier, when a redaction shrank a row that had overflowed it, can still
    hold a contact wherever it has since been reused, which no statement in a
    transaction reaches: the migration frees space, so the run compacts the
    database after the chain, rewriting every page from the live rows alone.
    """

    secure_delete = conn.execute("PRAGMA secure_delete").fetchone()[0]
    conn.execute("PRAGMA secure_delete = ON")
    try:
        for statement in schema_statements("sqlite"):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO custody_introductions "
            "(introduction_id, role_a, contact_a, role_b, contact_b, context, "
            "revealed_at, redacted_at) "
            "SELECT obligation_ref, 'buyer', NULL, 'seller', NULL, introduction_package, "
            "created_at, COALESCE(payloads_deleted_at, ?) FROM contact_introductions",
            (format_timestamp(injected_time.now_datetime()),),
        )
        conn.execute("DROP TABLE contact_introductions")
    finally:
        # The pragma reads back 2 for FAST, which it is not set by.
        conn.execute(
            f"PRAGMA secure_delete = {'FAST' if secure_delete == 2 else int(secure_delete)}"
        )


INTRODUCTIONS_INTO_CUSTODY: Migration[sqlite3.Connection] = Migration(
    "contact_exchange_introductions_into_custody",
    _move_introductions_into_custody,
    frees_space=True,
)
"""Introduction custody's tables, every earlier introduction kept there as a
tombstone and ``contact_introductions`` dropped, for a storefront chain to
compose after :data:`BASELINE`. It frees space, so the run applying it compacts
the database after the chain: a page an earlier release freed with a contact on
it may since have been reused by any table, where no statement in a transaction
reaches it, and only the compaction, which rewrites every page from the live
rows, removes it. See
openspec/specs/contact-exchange-settlement/spec.md, "An upgraded storefront
holds no plaintext contact"."""


def claim_seller_dispatch(conn: sqlite3.Connection, obligation_ref: str) -> bool:
    """Claim one introduction's seller-side delivery; ``True`` for the one winner.

    The primary key makes the insert succeed for exactly one caller, however
    many starts complete the same reveal, concurrently or later. The claim
    holds only once the caller commits.
    """

    cursor = conn.execute(
        "INSERT OR IGNORE INTO contact_introduction_seller_dispatches "
        "(obligation_ref) VALUES (?)",
        (obligation_ref,),
    )
    return cursor.rowcount == 1
