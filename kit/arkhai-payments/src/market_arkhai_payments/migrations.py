"""The payments kit's segment of a storefront's migration chain.

A storefront taking Arkhai payments keeps the signed fee quote that governed
each paid acceptance, in the one table :data:`FEE_QUOTES` creates. The table
is this kit's own: a storefront composes :data:`MIGRATIONS` into its chain
after its last migration, as it composes any kit's, and reaches the rows only
through :mod:`market_arkhai_payments.quote_store`. No other table refers to a
row, so retention can delete any row without leaving a reference dangling.
"""

from __future__ import annotations

import sqlite3

from market_schema_migrations import Migration

FEE_QUOTE_TABLE = "arkhai_payments_fee_quotes"
"""The table holding each recorded fee quote."""

_FEE_QUOTES_DDL: tuple[str, ...] = (
    # One row per quote that verified for an acceptance, keyed by the
    # negotiation and the terms hash the quote is bound to. ``signed_quote`` is
    # the signed quote as read from the payments service; ``deadline`` is its
    # ``expires`` and ``recorded_at`` when the storefront recorded it, both in
    # Unix seconds.
    f"""
    CREATE TABLE {FEE_QUOTE_TABLE} (
        negotiation_id TEXT NOT NULL,
        terms_hash TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        signed_quote TEXT NOT NULL,
        deadline INTEGER NOT NULL,
        recorded_at INTEGER NOT NULL,
        PRIMARY KEY (negotiation_id, terms_hash)
    )
    """,
    # Retention selects rows by deadline.
    f"CREATE INDEX {FEE_QUOTE_TABLE}_deadline ON {FEE_QUOTE_TABLE} (deadline)",
)


def _create_fee_quotes(conn: sqlite3.Connection) -> None:
    for statement in _FEE_QUOTES_DDL:
        conn.execute(statement)


FEE_QUOTES: Migration[sqlite3.Connection] = Migration(
    "arkhai_payments_fee_quotes", _create_fee_quotes
)
"""Creates the fee-quote table. A later change to it is a migration after it,
never an edit to it, since a migrated database records it as applied."""

MIGRATIONS: tuple[Migration[sqlite3.Connection], ...] = (FEE_QUOTES,)
"""The kit's migrations, in order, for a storefront chain to compose after its
last migration."""

__all__ = ["FEE_QUOTES", "FEE_QUOTE_TABLE", "MIGRATIONS"]
