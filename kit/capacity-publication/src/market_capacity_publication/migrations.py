"""The publication kit's migrations, for a storefront chain holding its records.

A compute storefront's chain appends :data:`PUBLICATION_APPROVALS` after its
own head, then :data:`PUBLICATION_ACCEPTANCES`. The first adds the approval
record's two tables only, with no backfill: a stored listing is
its own approved baseline, so a storefront upgrading with published listings,
or switching to ``operator`` mode, records nothing for them. A later change to
either table is a migration after this one, never an edit to it.

The second adds the acceptance record and copies into it the publication
records that show an acceptance only by reading ``published``, so it follows
the core migration that keeps each record's accepted payload. It changes no
publication record and records no approval.
See openspec/specs/deployment-state/spec.md.
"""

from __future__ import annotations

import sqlite3

from market_schema_migrations import Migration

from .acceptances import PUBLICATION_ACCEPTANCES_TABLE
from .approvals import PUBLICATION_APPROVALS_TABLE, PUBLICATION_WITHDRAWALS_TABLE

_DDL: tuple[str, ...] = (
    f"""
    CREATE TABLE {PUBLICATION_APPROVALS_TABLE} (
      derivation_key TEXT NOT NULL,
      terms_digest   TEXT NOT NULL,
      epoch          INTEGER NOT NULL,
      approved_by    TEXT NOT NULL,
      approved_at    TEXT NOT NULL,
      PRIMARY KEY (derivation_key, terms_digest, epoch)
    )
    """,
    # `closed` is 1 while a close for having no settlement option awaits a
    # fresh approval of the key's current epoch.
    f"""
    CREATE TABLE {PUBLICATION_WITHDRAWALS_TABLE} (
      derivation_key TEXT PRIMARY KEY,
      epoch          INTEGER NOT NULL,
      closed         INTEGER NOT NULL,
      withdrawn_at   TEXT NOT NULL
    )
    """,
)

PUBLICATION_APPROVAL_TABLES: frozenset[str] = frozenset(
    {PUBLICATION_APPROVALS_TABLE, PUBLICATION_WITHDRAWALS_TABLE}
)
"""The tables :data:`PUBLICATION_APPROVALS` creates."""


def _create(connection: sqlite3.Connection) -> None:
    for statement in _DDL:
        connection.execute(statement)


PUBLICATION_APPROVALS: Migration[sqlite3.Connection] = Migration(
    "capacity_publication_approvals", _create
)
"""The approval record and each derivation key's withdrawal epoch."""


_ACCEPTANCE_DDL: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS {PUBLICATION_ACCEPTANCES_TABLE} (
      listing_id   TEXT NOT NULL,
      registry_url TEXT NOT NULL,
      PRIMARY KEY (listing_id, registry_url)
    )
    """,
    f"""
    INSERT OR IGNORE INTO {PUBLICATION_ACCEPTANCES_TABLE} (listing_id, registry_url)
    SELECT listing_id, registry_url FROM publications
    WHERE status = 'published' AND published_payload_json IS NULL
    """,
)


def _record_acceptances(connection: sqlite3.Connection) -> None:
    for statement in _ACCEPTANCE_DDL:
        connection.execute(statement)


PUBLICATION_ACCEPTANCES: Migration[sqlite3.Connection] = Migration(
    "capacity_publication_acceptances", _record_acceptances
)
"""The acceptance record of publications that show one only by their status."""


__all__ = [
    "PUBLICATION_ACCEPTANCES",
    "PUBLICATION_APPROVALS",
    "PUBLICATION_APPROVAL_TABLES",
]
