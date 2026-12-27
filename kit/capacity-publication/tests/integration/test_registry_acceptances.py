"""The acceptance record's migration and the acceptance rule over a real database.

Library integration: core storefront's chain, then the kit's migrations applied
to publication records in every state a release left them, read through core
storefront's SQLite client; no storefront.
"""

from __future__ import annotations

import sqlite3

import pytest

from market_capacity_publication import (
    BoundListing,
    SQLitePublicationAcceptances,
)
from market_capacity_publication.migrations import (
    PUBLICATION_ACCEPTANCES,
    PUBLICATION_APPROVALS,
)

from .test_registry_sends import BINDING, LISTING, Storefront, storefront

__all__ = ["storefront"]

_STATUSES = ("published", "failed", "unpublished")


def _apply(path: str, migration) -> None:
    conn = sqlite3.connect(path)
    try:
        with conn:
            migration.apply(conn)
    finally:
        conn.close()


def _dump(path: str, *tables: str) -> dict[str, list[tuple]]:
    """Every value of ``tables``, as SQLite literals."""
    conn = sqlite3.connect(path)
    try:
        dumped = {}
        for table in tables:
            columns = ", ".join(
                f"quote({row[1]})"
                for row in conn.execute(f"PRAGMA table_info({table})")
            )
            dumped[table] = sorted(conn.execute(f"SELECT {columns} FROM {table}"))
        return dumped
    finally:
        conn.close()


async def _record(db, listing_id: str, status: str, *, kept: bool) -> None:
    await db.upsert_publication(
        listing_id=listing_id,
        registry_url="https://registry-a.example",
        payload={"listing_id": listing_id},
        status=status,
        published_payload={"listing_id": listing_id} if kept else None,
    )


def _entries(path: str) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return sorted(
            row[0]
            for row in conn.execute("SELECT listing_id FROM publication_acceptances")
        )
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_only_published_records_without_a_payload_are_copied(storefront):
    for status in _STATUSES:
        for kept in (True, False):
            await _record(
                storefront.db, f"{status}-{'kept' if kept else 'bare'}", status, kept=kept
            )
    _apply(storefront.path, PUBLICATION_APPROVALS)
    with sqlite3.connect(storefront.path) as conn:
        conn.execute(
            "INSERT INTO publication_approvals VALUES ('k', 'd', 0, 'admin', 'then')"
        )
        conn.execute("INSERT INTO publication_withdrawals VALUES ('k', 1, 1, 'then')")
    untouched = ("publications", "publication_approvals", "publication_withdrawals")
    before = _dump(storefront.path, *untouched)

    _apply(storefront.path, PUBLICATION_ACCEPTANCES)
    _apply(storefront.path, PUBLICATION_ACCEPTANCES)

    assert _entries(storefront.path) == ["published-bare"]
    assert _dump(storefront.path, *untouched) == before


@pytest.mark.asyncio
async def test_a_registry_is_recorded_as_having_accepted_by_any_of_three_signs(
    storefront,
):
    await _record(storefront.db, "legacy", "published", kept=False)
    _apply(storefront.path, PUBLICATION_ACCEPTANCES)
    # Written after the migration, so only the records themselves show these.
    for status in _STATUSES:
        for kept in (True, False):
            await _record(
                storefront.db, f"{status}-{'kept' if kept else 'bare'}", status, kept=kept
            )
    await _record(storefront.db, "legacy", "failed", kept=False)
    acceptances = SQLitePublicationAcceptances(storefront.path)

    accepted = {
        listing_id: await acceptances.accepted_by_a_registry(listing_id, storefront.db)
        for listing_id in (
            "legacy",
            "published-kept",
            "published-bare",
            "failed-kept",
            "failed-bare",
            "unpublished-kept",
            "unpublished-bare",
            "never-recorded",
        )
    }

    assert accepted == {
        "legacy": True,
        "published-kept": True,
        "published-bare": True,
        "failed-kept": True,
        "failed-bare": False,
        "unpublished-kept": True,
        "unpublished-bare": False,
        "never-recorded": False,
    }


@pytest.mark.asyncio
async def test_a_legacy_acceptance_outlives_a_failed_send_and_close(storefront):
    await storefront.store()
    for url in storefront.registries.urls:
        await storefront.db.upsert_publication(
            listing_id=LISTING, registry_url=url, payload={}, status="published"
        )
    _apply(storefront.path, PUBLICATION_ACCEPTANCES)
    acceptances = SQLitePublicationAcceptances(storefront.path)
    storefront.registries.failing = set(storefront.registries.urls)

    await storefront.publish(storefront.runtime())
    assert set((await storefront.records()).values()) == {"failed"}
    await storefront.runtime().close(
        BoundListing(LISTING, BINDING), closed_by="reconciliation"
    )

    assert set((await storefront.records()).values()) == {"failed"}
    assert await acceptances.has_entry(LISTING)
    assert await acceptances.accepted_by_a_registry(LISTING, storefront.db)
