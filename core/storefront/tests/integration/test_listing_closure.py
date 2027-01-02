"""Closure provenance on the listing row: who closed it, and who may reopen it.

These run against a real SQLite database because the rule is enforced at the
listing write inside one transaction, alongside the closure-reason triggers.
"""

from __future__ import annotations

import base64
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import injected_time
import pytest
from injected_time import InjectedTime

from market_core import DomainIdentity
from market_identity import Identity, IdentityScheme
from core_storefront.domain_registry import (
    StorefrontDomainBinding,
    StorefrontListingBinding,
    build_storefront_derivation_key,
)
from core_storefront.sqlite_client import (
    ListingWriteNotCommitted,
    SellerClosedListingError,
    SQLiteClient,
    write_listing_update,
)
from core_database import core_database

_SELLER = Identity(
    scheme=IdentityScheme.ED25519,
    identifier=base64.urlsafe_b64encode(bytes([0x11]) * 32).rstrip(b"=").decode(),
)


#: 2026-11-16T09:30:00Z.
INSTANT = 1794821400


def _binding(listing_id: str = "listing-a") -> StorefrontListingBinding:
    domain = StorefrontDomainBinding(
        offering_mode="vm",
        domain_identity=DomainIdentity("compute.v1"),
        contract_major=1,
        contract_minor=0,
    )
    source = {"pool_id": "pool-a", "listing": listing_id}
    return StorefrontListingBinding.from_source_envelope(
        listing_id=listing_id,
        site_id="site-a",
        pool_id="pool-a",
        binding=domain,
        derivation_key=build_storefront_derivation_key(
            site_id="site-a",
            offering_mode="vm",
            binding=domain,
            source_identity=source,
        ),
        source_envelope={
            "kind": "vm.listing-source.v1",
            "schema_version": 1,
            "payload": source,
        },
        last_reconciled_at=datetime.now(UTC).isoformat(),
        capacity_backing="backed",
    )


async def _persist(
    client: SQLiteClient,
    listing_id: str = "listing-a",
    *,
    status: str = "open",
    closed_by: str | None = None,
) -> str:
    binding = _binding(listing_id)
    await client.upsert_listing_with_binding(
        binding=binding,
        status=status,
        closed_by=closed_by,
        created_at="2026-08-15T00:00:00Z",
        updated_at="2026-08-15T00:00:00Z",
        listing_resource={"resource_type": "compute.gpu", "offering_mode": "vm"},
        fulfillment_resource=None,
        max_duration_seconds=3600,
        storefront_url="https://seller.example",
        seller_principal=_SELLER,
    )
    return binding.listing_id


@pytest.fixture
def client(tmp_path) -> SQLiteClient:
    return SQLiteClient(core_database(tmp_path / "storefront.db"))


def _listing_row(client: SQLiteClient, listing_id: str) -> dict[str, object]:
    """The listing's row as stored, every column of it."""
    with sqlite3.connect(client.db_path) as conn:
        conn.row_factory = sqlite3.Row
        return dict(
            conn.execute("SELECT * FROM listings WHERE listing_id = ?", (listing_id,)).fetchone()
        )


async def test_close_requires_a_reason_and_the_listing_reports_it(client):
    listing_id = await _persist(client)
    with pytest.raises(ValueError, match="closed_by"):
        await client.update_listing(listing_id=listing_id, status="closed")
    with pytest.raises(ValueError, match="closed_by"):
        await client.update_listing(
            listing_id=listing_id, status="open", closed_by="seller"
        )

    assert (await client.load_listing(listing_id=listing_id))["closed_by"] is None
    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by="reconciliation"
    )
    assert (await client.load_listing(listing_id=listing_id))["closed_by"] == (
        "reconciliation"
    )
    (row,) = await client.list_listings(status="closed")
    assert row["closed_by"] == "reconciliation"


async def test_reconciliation_cannot_reopen_a_seller_close(client):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    with pytest.raises(SellerClosedListingError, match="closed by its seller"):
        await client.update_listing(listing_id=listing_id, status="open")
    with pytest.raises(SellerClosedListingError):
        await client.update_listing(
            listing_id=listing_id, status="open", reopened_by="reconciliation"
        )

    row = await client.load_listing(listing_id=listing_id)
    assert (row["status"], row["closed_by"]) == ("closed", "seller")


async def test_seller_reopen_clears_the_reason(client):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    await client.update_listing(listing_id=listing_id, status="open", reopened_by="seller")

    row = await client.load_listing(listing_id=listing_id)
    assert (row["status"], row["closed_by"]) == ("open", None)


async def test_reconciliation_reopens_its_own_close(client):
    listing_id = await _persist(client)
    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by="reconciliation"
    )

    await client.update_listing(
        listing_id=listing_id, status="open", reopened_by="reconciliation"
    )

    row = await client.load_listing(listing_id=listing_id)
    assert (row["status"], row["closed_by"]) == ("open", None)


async def test_reconciliation_close_keeps_a_seller_close(client):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by="reconciliation"
    )

    assert (await client.load_listing(listing_id=listing_id))["closed_by"] == "seller"


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    installed = InjectedTime(start=INSTANT)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest.mark.parametrize(
    ("first", "repeat"),
    [
        ("seller", "seller"),
        ("reconciliation", "reconciliation"),
        ("seller", "reconciliation"),
    ],
)
async def test_a_close_that_changes_nothing_leaves_the_row_alone(client, source, first, repeat):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by=first)
    await client.set_listing_paused(listing_id=listing_id, paused=True)
    before = _listing_row(client, listing_id)

    source.set(INSTANT + 60)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by=repeat)
    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by=repeat, updated_at="2026-11-16T10:00:00"
    )

    assert _listing_row(client, listing_id) == before


async def test_a_seller_close_of_a_reconciliation_close_is_recorded(client, source):
    listing_id = await _persist(client)
    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by="reconciliation"
    )

    source.set(INSTANT + 60)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    row = _listing_row(client, listing_id)
    assert (row["closed_by"], row["updated_at"]) == ("seller", "2026-11-16T09:31:00")


async def test_a_repeated_close_supplying_another_column_is_written(client, source):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    source.set(INSTANT + 60)
    await client.update_listing(
        listing_id=listing_id, status="closed", closed_by="seller", max_duration_seconds=None
    )

    row = _listing_row(client, listing_id)
    assert (row["status"], row["closed_by"]) == ("closed", "seller")
    assert (row["max_duration_seconds"], row["updated_at"]) == (None, "2026-11-16T09:31:00")


async def test_reopener_is_recorded_only_with_a_reopen(client):
    listing_id = await _persist(client)
    with pytest.raises(ValueError, match="reopened_by"):
        await client.update_listing(
            listing_id=listing_id,
            status="closed",
            closed_by="seller",
            reopened_by="seller",
        )
    with pytest.raises(ValueError, match="reopened_by"):
        await client.update_listing(
            listing_id=listing_id, status="open", reopened_by="operator"
        )


async def test_upsert_cannot_overwrite_a_seller_close(client):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    with pytest.raises(SellerClosedListingError):
        await _persist(client, listing_id)

    row = await client.load_listing(listing_id=listing_id)
    assert (row["status"], row["closed_by"]) == ("closed", "seller")


async def test_an_upserted_close_keeps_a_seller_close(client):
    """A reconciliation close arriving by upsert cannot downgrade the reason,
    which would let the next reconciliation reopen the listing."""
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    await _persist(client, listing_id, status="closed", closed_by="reconciliation")

    row = await client.load_listing(listing_id=listing_id)
    assert (row["status"], row["closed_by"]) == ("closed", "seller")
    with pytest.raises(SellerClosedListingError):
        await client.update_listing(
            listing_id=listing_id, status="open", reopened_by="reconciliation"
        )


async def test_connection_level_write_applies_the_same_guard(client):
    listing_id = await _persist(client)
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")

    conn = sqlite3.connect(client.db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(SellerClosedListingError):
            write_listing_update(conn, listing_id=listing_id, status="open")
        conn.rollback()
    finally:
        conn.close()
    assert (await client.load_listing(listing_id=listing_id))["status"] == "closed"


async def test_a_bound_source_names_its_listing_even_once_closed(client):
    """Closing a listing never releases its binding, so a refused publication
    can still name the closed listing that holds the source."""
    listing_id = await _persist(client)
    key = _binding(listing_id).derivation_key

    assert await client.listing_id_for_derivation_key(key) == listing_id
    await client.update_listing(listing_id=listing_id, status="closed", closed_by="seller")
    assert await client.listing_id_for_derivation_key(key) == listing_id
    assert await client.listing_id_for_derivation_key("no-such-key") is None


async def test_divergence_is_every_configured_record_disagreeing_with_local_status(
    client,
):
    await _persist(client, "open-listing")
    await _persist(client, "closed-listing")
    await client.update_listing(
        listing_id="closed-listing", status="closed", closed_by="seller"
    )
    records = {
        ("open-listing", "https://a.example"): "published",
        ("open-listing", "https://b.example"): "failed",
        ("closed-listing", "https://a.example"): "unpublished",
        ("closed-listing", "https://b.example"): "published",
        ("closed-listing", "https://retired.example"): "failed",
    }
    for (listing_id, registry_url), status in records.items():
        await client.upsert_publication(
            listing_id=listing_id,
            registry_url=registry_url,
            payload={},
            status=status,
        )

    divergence = await client.list_publication_divergence(
        registry_urls=["https://a.example", "https://b.example"]
    )

    assert divergence == [
        {
            "listing_id": "closed-listing",
            "listing_status": "closed",
            "registry_url": "https://b.example",
        },
        {
            "listing_id": "open-listing",
            "listing_status": "open",
            "registry_url": "https://b.example",
        },
    ]


#: 2026-11-16T09:30:00 UTC, and the same instant and a later one as stored.
_FIRST_INSTANT = 1794821400
_FIRST_STORED = "2026-11-16T09:30:00"
_LATER_STORED = "2026-11-16T09:31:00"


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    installed = InjectedTime(start=_FIRST_INSTANT)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


class _NoBusyWait(SQLiteClient):
    """Core's client whose listing write meets a held lock with no busy timeout."""

    writes = 0

    def _connect_listing_write(self) -> sqlite3.Connection:
        self.writes += 1
        return sqlite3.connect(self.db_path, timeout=0)


def _stored_row(client: SQLiteClient, listing_id: str = "listing-a") -> dict:
    conn = sqlite3.connect(client.db_path)
    try:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM listings WHERE listing_id = ?", (listing_id,)
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


async def _closed_at_the_first_instant(client, closed_by: str | None) -> dict:
    await _persist(client)
    if closed_by is not None:
        assert await client.update_listing(
            listing_id="listing-a", status="closed", closed_by=closed_by
        )
    return _stored_row(client)


@pytest.mark.parametrize(
    ("stored", "asked", "recorded"),
    [
        (None, "seller", "seller"),
        (None, "reconciliation", "reconciliation"),
        ("reconciliation", "seller", "seller"),
    ],
)
async def test_a_close_that_changes_the_reason_is_written(
    source, client, stored, asked, recorded
):
    await _closed_at_the_first_instant(client, stored)
    source.set(_FIRST_INSTANT + 60)

    assert await client.update_listing(
        listing_id="listing-a", status="closed", closed_by=asked
    )

    row = _stored_row(client)
    assert (row["status"], row["closed_by"], row["updated_at"]) == (
        "closed",
        recorded,
        _LATER_STORED,
    )


@pytest.mark.parametrize(
    ("stored", "asked"),
    [
        ("seller", "seller"),
        ("seller", "reconciliation"),
        ("reconciliation", "reconciliation"),
    ],
)
@pytest.mark.parametrize("supplied_time", [None, "2030-01-01T00:00:00"])
async def test_a_repeated_close_writes_nothing(
    source, client, stored, asked, supplied_time
):
    before = await _closed_at_the_first_instant(client, stored)
    assert before["updated_at"] == _FIRST_STORED
    source.set(_FIRST_INSTANT + 60)

    wrote = await client.update_listing(
        listing_id="listing-a",
        status="closed",
        closed_by=asked,
        updated_at=supplied_time,
    )

    assert wrote is False
    assert _stored_row(client) == before


async def test_a_repeated_close_with_another_column_is_written(source, client):
    await _closed_at_the_first_instant(client, "seller")
    source.set(_FIRST_INSTANT + 60)

    assert await client.update_listing(
        listing_id="listing-a",
        status="closed",
        closed_by="seller",
        max_duration_seconds=60,
    )

    row = _stored_row(client)
    assert (row["max_duration_seconds"], row["updated_at"]) == (60, _LATER_STORED)


async def test_closing_a_listing_the_database_does_not_hold_is_not_a_repeat(client):
    assert await client.update_listing(
        listing_id="no-such-listing", status="closed", closed_by="seller"
    )
    assert await client.load_listing(listing_id="no-such-listing") is None


async def test_a_close_locked_out_of_writing_is_not_committed(client):
    await _persist(client)
    before = _stored_row(client)
    locked_out = _NoBusyWait(client.db_path)
    holder = sqlite3.connect(client.db_path, isolation_level=None)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(ListingWriteNotCommitted):
            await locked_out.update_listing(
                listing_id="listing-a", status="closed", closed_by="seller"
            )
    finally:
        holder.close()

    assert locked_out.writes == 1
    assert _stored_row(client) == before


async def test_a_failed_commit_is_not_reported_as_uncommitted(client):
    """Another connection's open read blocks the commit, not the write before it,
    under the rollback journal."""

    await _persist(client)
    before = _stored_row(client)
    locked_out = _NoBusyWait(client.db_path)
    holder = sqlite3.connect(client.db_path, isolation_level=None)
    try:
        assert holder.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        holder.execute("BEGIN")
        holder.execute("SELECT listing_id FROM listings").fetchall()
        with pytest.raises(sqlite3.OperationalError) as refused:
            await locked_out.update_listing(
                listing_id="listing-a", status="closed", closed_by="seller"
            )
    finally:
        holder.close()

    assert locked_out.writes == 1
    assert not isinstance(refused.value, ListingWriteNotCommitted)
    assert _stored_row(client) == before
