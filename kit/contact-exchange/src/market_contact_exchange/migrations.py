"""Contact-exchange-owned SQLite persistence for revealed introductions.

Contact payloads are deliberate, bounded PII persistence: one row per
introduced deal, keyed by the neutral obligation ref, written exactly once at
introduction start. Deleting the payloads redacts that row in place rather
than removing it, because the row is also the only record that the
introduction was revealed: without it, a later start would reveal again. See
openspec/specs/contact-exchange-settlement/spec.md, "Deleting contact payloads
leaves a tombstone". Beside it, one claim row per introduction records which
start dispatches the seller-side delivery, so it is dispatched at most once.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import injected_time
from market_introduction_custody import schema_statements
from market_schema_migrations import Migration

from .introduction_routes import IntroductionPayloadsDeletedError, IntroductionRecord

#: The text form of every timestamp in ``contact_introductions``: UTC, second
#: precision, the form of the ``created_at`` column's DDL default,
#: ``strftime('%Y-%m-%dT%H:%M:%SZ','now')``. One fixed-width form is what lets
#: eligibility compare timestamps as strings, which an index serves.
_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

#: What a redacted row's contact columns hold. Not NULL: the columns are
#: ``NOT NULL`` and a redacted record still decodes as a mapping.
_REDACTED_CONTACT = "{}"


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
    # is eventually bounded, once its deal can no longer be revealed again.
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
    transaction reaches: the chain's command vacuums the database once this
    migration has committed, rewriting every page from the live rows alone.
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
            (format_introduction_timestamp(injected_time.now_datetime()),),
        )
        conn.execute("DROP TABLE contact_introductions")
    finally:
        conn.execute(f"PRAGMA secure_delete = {int(secure_delete)}")


INTRODUCTIONS_INTO_CUSTODY: Migration[sqlite3.Connection] = Migration(
    "contact_exchange_introductions_into_custody", _move_introductions_into_custody
)
"""Introduction custody's tables, every earlier introduction kept there as a
tombstone and ``contact_introductions`` dropped, for a storefront chain to
compose after :data:`BASELINE`; the chain's command vacuums the database once
it has committed. See
openspec/specs/contact-exchange-settlement/spec.md, "An upgraded storefront
holds no plaintext contact"."""


def format_introduction_timestamp(value: datetime) -> str:
    """Render a timezone-aware instant in the table's own timestamp text form."""

    if value.tzinfo is None:
        raise ValueError("introduction timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(_TIMESTAMP_FORMAT)


def insert_introduction(
    conn: sqlite3.Connection,
    record: IntroductionRecord,
) -> IntroductionRecord:
    """Persist one introduction exactly once; identical re-inserts are idempotent.

    A redacted introduction is never persisted over: its payloads were deleted,
    and storing a fresh pair would reveal it again.
    """

    existing = load_introduction(conn, record.obligation_ref)
    if existing is not None:
        if existing.payloads_deleted_at is not None:
            raise IntroductionPayloadsDeletedError(existing.payloads_deleted_at)
        if existing != record:
            raise ValueError(
                "introduction already revealed with different contact payloads"
            )
        return existing
    # The reveal time is the process time source's, never the database's: the
    # retention sweep compares it with a cutoff read from that source.
    conn.execute(
        "INSERT INTO contact_introductions "
        "(obligation_ref, agreement_ref, buyer_contact, seller_contact, "
        "introduction_package, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            record.obligation_ref,
            record.agreement_ref,
            json.dumps(record.buyer_contact, sort_keys=True),
            json.dumps(record.seller_contact, sort_keys=True),
            json.dumps(record.introduction_package, sort_keys=True),
            format_introduction_timestamp(injected_time.now_datetime()),
        ),
    )
    return record


def load_introduction(
    conn: sqlite3.Connection,
    obligation_ref: str,
) -> IntroductionRecord | None:
    """Load one introduction; a redacted one carries empty contacts."""

    row = conn.execute(
        "SELECT obligation_ref, agreement_ref, buyer_contact, seller_contact, "
        "introduction_package, payloads_deleted_at "
        "FROM contact_introductions WHERE obligation_ref=?",
        (obligation_ref,),
    ).fetchone()
    if row is None:
        return None
    return IntroductionRecord(
        obligation_ref=row[0],
        agreement_ref=row[1],
        buyer_contact=json.loads(row[2]),
        seller_contact=json.loads(row[3]),
        introduction_package=json.loads(row[4]),
        payloads_deleted_at=row[5],
    )


def delete_introduction_payloads(
    conn: sqlite3.Connection,
    obligation_ref: str,
    *,
    deleted_at: datetime,
) -> bool:
    """Redact one introduction's contact payloads in place, once.

    Both payloads empty and the tombstone time set in one statement, so a
    concurrent reader sees the whole introduction or the tombstone and never a
    record with one payload gone. Returns ``True`` when this call redacted, and
    ``False`` for an already-redacted introduction or a deal that never started
    one, so a retried deletion converges rather than failing.
    """

    cursor = conn.execute(
        "UPDATE contact_introductions "
        "SET payloads_deleted_at=?, buyer_contact=?, seller_contact=? "
        "WHERE obligation_ref=? AND payloads_deleted_at IS NULL",
        (
            format_introduction_timestamp(deleted_at),
            _REDACTED_CONTACT,
            _REDACTED_CONTACT,
            obligation_ref,
        ),
    )
    return cursor.rowcount > 0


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


def select_expired_introductions(
    conn: sqlite3.Connection,
    *,
    cutoff: datetime,
    limit: int,
) -> list[str]:
    """Obligation refs of unredacted introductions revealed at or before ``cutoff``.

    ``created_at`` is set at first persist, which is the reveal, so an
    introduction revealed at ``cutoff`` or earlier has reached a window of
    ``now - cutoff``. Oldest first, so a bounded sweep drains the backlog in
    reveal order.
    """

    if limit <= 0:
        raise ValueError("an expired-introduction query requires a positive limit")
    rows = conn.execute(
        "SELECT obligation_ref FROM contact_introductions "
        "WHERE payloads_deleted_at IS NULL AND created_at <= ? "
        "ORDER BY created_at, obligation_ref LIMIT ?",
        (format_introduction_timestamp(cutoff), int(limit)),
    ).fetchall()
    return [str(row[0]) for row in rows]


__all__ = [
    "BASELINE",
    "BASELINE_TABLES",
    "INTRODUCTIONS_INTO_CUSTODY",
    "claim_seller_dispatch",
    "delete_introduction_payloads",
    "format_introduction_timestamp",
    "insert_introduction",
    "load_introduction",
    "select_expired_introductions",
]
