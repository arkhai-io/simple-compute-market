"""The publication approval record's migration, for a storefront chain holding it.

A compute storefront's chain appends :data:`PUBLICATION_APPROVALS` after its
own head. It adds the two tables only, with no backfill: a stored listing is
its own approved baseline, so a storefront upgrading with published listings,
or switching to ``operator`` mode, records nothing for them. A later change to
either table is a migration after this one, never an edit to it.
See openspec/specs/deployment-state/spec.md.
"""

from __future__ import annotations

import sqlite3

from market_schema_migrations import Migration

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


__all__ = ["PUBLICATION_APPROVALS", "PUBLICATION_APPROVAL_TABLES"]
