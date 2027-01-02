"""What a repeated close sends, records and answers.

Library integration: the publication runtime over core's client on a real SQLite
database its migration chain built, with a registry double that counts what it is
asked. The process time source is injected and moved between calls, so a record
rewritten is a record changed.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import Ed25519Signer
from market_resource_pools_contracts.backing import BACKED
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate

from core_storefront.migrations import ADMISSION_MIGRATIONS, BASELINE, MIGRATIONS
from core_storefront.sqlite_client import ListingWriteNotCommitted, SQLiteClient
from market_capacity_publication import (
    BoundListing,
    PublicationBinding,
    PublicationRuntime,
)

_A = "https://registry-a.invalid"
_B = "https://registry-b.invalid"
_RETIRED = "https://registry-retired.invalid"
_STOREFRONT = "https://seller.invalid"
_LISTING = "listing-1"
_BINDING = PublicationBinding("site-a", "vm", "pool-a", BACKED)
_INSTANT = 1794821400
#: A development key, never used on a public network.
_SELLER = Ed25519Signer(b"\x62" * 32).identity

_CHAIN: Chain[sqlite3.Connection] = Chain(
    service="core storefront",
    command="(the publication kit's tests)",
    baselines=(BASELINE,),
    migrations=(*MIGRATIONS, *ADMISSION_MIGRATIONS),
    floor=Floor("0.0.0"),
)


class _Registries:
    """Two registries; a URL in ``down`` fails whatever it is sent."""

    urls = (_A, _B)

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.opened = 0
        self.sent: list[str] = []
        #: Holds the next send's reply, a failure, until ``release`` is set.
        self.hold_next_as_failure = False
        self.held = asyncio.Event()
        self.release = asyncio.Event()

    async def __aenter__(self):
        self.opened += 1
        return self

    async def __aexit__(self, *exc):
        return False

    async def update_listing_per_registry(self, *, listing_id, payloads):
        held = self.hold_next_as_failure
        if held:
            self.hold_next_as_failure = False
            self.sent.extend(payloads)
            self.held.set()
            await self.release.wait()
        results = []
        for url in payloads:
            if not held:
                self.sent.append(url)
            ok = not held and url not in self.down
            results.append(
                {
                    "registry_url": url,
                    "success": ok,
                    "response": {"ok": True} if ok else None,
                    "error": None if ok else "unreachable",
                }
            )
        return results


class _Hooks:
    def __init__(self) -> None:
        self.failure: Exception | None = None

    async def binding_for_listing(self, listing_id):
        if self.failure is not None:
            raise self.failure
        return _BINDING


class _UnreadableRecords(SQLiteClient):
    """Core's client where reading the publication records fails."""

    async def load_publications(self, *, listing_id):
        raise sqlite3.OperationalError("disk I/O error")


class _NoBusyWait(SQLiteClient):
    """Core's client whose listing write meets a held lock with no busy timeout."""

    writes = 0

    def _connect_listing_write(self) -> sqlite3.Connection:
        self.writes += 1
        return sqlite3.connect(self.db_path, timeout=0)


class _World:
    def __init__(self, path: str, source: InjectedTime) -> None:
        self.source = source
        self.client = SQLiteClient(path)
        self.registries = _Registries()
        self.hooks = _Hooks()

    def runtime(self, *, client=None, enabled: bool = True) -> PublicationRuntime:
        return PublicationRuntime(
            repository=client or self.client,
            hooks=self.hooks,
            enabled=enabled,
            registry_urls=self.registries.urls,
            registry_client_factory=lambda: self.registries,
            listing_request_factory=dict,
            update_listing_request_factory=dict,
            storefront_url=_STOREFRONT,
        )

    async def close(self, closed_by: str = "seller", **runtime) -> dict:
        return await self.runtime(**runtime).close(
            BoundListing(_LISTING, _BINDING), closed_by=closed_by
        )

    async def closed_listing(
        self, records: dict[str, str], *, closed_by: str = "seller"
    ) -> None:
        """A listing already closed, holding ``records``, at an earlier instant."""

        await self.client.update_listing(
            listing_id=_LISTING, status="closed", closed_by=closed_by
        )
        for url, status in records.items():
            await self.client.upsert_publication(
                listing_id=_LISTING, registry_url=url, payload={}, status=status
            )
        self.source.set(self.source.now() + 60)

    async def records(self) -> dict[str, dict]:
        rows = await self.client.load_publications(listing_id=_LISTING)
        return {row["registry_url"]: row for row in rows}

    async def statuses(self) -> dict[str, str]:
        return {url: row["status"] for url, row in (await self.records()).items()}


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    installed = InjectedTime(start=_INSTANT)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest.fixture
async def world(tmp_path, source) -> _World:
    path = str(tmp_path / "storefront.db")
    connection = sqlite3.connect(path)
    try:
        migrate(_CHAIN, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    world = _World(path, source)
    await world.client.upsert_listing(
        listing_id=_LISTING,
        status="open",
        created_at="2026-11-16T09:30:00",
        updated_at="2026-11-16T09:30:00",
        listing_resource={"offering_mode": "vm"},
        fulfillment_resource=None,
        max_duration_seconds=3600,
        storefront_url=_STOREFRONT,
        seller_principal=_SELLER,
    )
    return world


@pytest.mark.parametrize(
    ("down", "recorded"), [(set(), "unpublished"), ({_B}, "failed")]
)
async def test_a_repeat_sends_only_where_the_record_disagrees(world, down, recorded):
    await world.closed_listing({_A: "unpublished", _B: "failed"})
    before = await world.records()
    world.registries.down = down

    answer = await world.close()

    after = await world.records()
    assert world.registries.sent == [_B]
    assert after[_A] == before[_A]
    assert after[_B]["status"] == recorded
    assert answer["status"] == "closed"


@pytest.mark.parametrize("closed_by", ["seller", "reconciliation"])
async def test_a_repeat_of_a_close_every_registry_took_sends_nothing(world, closed_by):
    await world.closed_listing({_A: "unpublished", _B: "unpublished"})
    before = await world.records()
    world.registries.down = {_B}

    answer = await world.close(closed_by)

    assert (world.registries.opened, world.registries.sent) == (0, [])
    assert await world.records() == before
    assert answer["status"] == "closed"


@pytest.mark.parametrize(
    ("down", "records"),
    [
        (set(), {_A: "unpublished", _B: "unpublished"}),
        ({_B}, {_A: "unpublished"}),
    ],
)
async def test_a_sellers_repeat_probes_a_registry_with_no_record(world, down, records):
    await world.closed_listing({_A: "unpublished"})
    world.registries.down = down

    answer = await world.close()

    assert world.registries.sent == [_B]
    assert await world.statuses() == records
    assert answer["status"] == "closed"


async def test_a_reconciliation_repeat_does_not_probe(world):
    await world.closed_listing({_A: "unpublished"}, closed_by="reconciliation")
    before = await world.records()

    answer = await world.close("reconciliation")

    assert world.registries.opened == 0
    assert await world.records() == before
    assert answer["status"] == "closed"


@pytest.mark.parametrize(
    ("down", "status"), [(set(), "closed"), ({_A}, "error")]
)
async def test_a_disagreeing_record_is_sent_alone_beside_a_missing_one(
    world, down, status
):
    await world.closed_listing({_A: "failed"})
    world.registries.down = down

    answer = await world.close()

    assert world.registries.sent == [_A]
    assert set(await world.records()) == {_A}
    assert answer["status"] == status


@pytest.mark.parametrize("closed_by", ["seller", "reconciliation"])
@pytest.mark.parametrize(
    ("down", "records", "status"),
    [
        (set(), {_A: "unpublished", _B: "unpublished"}, "closed"),
        ({_B}, {_A: "unpublished"}, "closed"),
        ({_A, _B}, {}, "error"),
    ],
)
async def test_with_no_record_a_repeat_sends_to_all_and_records_successes(
    world, closed_by, down, records, status
):
    await world.closed_listing({}, closed_by=closed_by)
    world.registries.down = down

    answer = await world.close(closed_by)

    assert world.registries.sent == [_A, _B]
    assert await world.statuses() == records
    assert answer["status"] == status


@pytest.mark.parametrize(
    ("down", "records", "status"),
    [
        ({_A, _B}, {_A: "unpublished"}, "error"),
        ({_A}, {_A: "unpublished", _B: "unpublished"}, "closed"),
    ],
)
async def test_with_unreadable_records_a_failure_records_nothing(
    world, down, records, status
):
    await world.closed_listing({_A: "unpublished"})
    before = (await world.records())[_A]
    world.registries.down = down

    answer = await world.close(client=_UnreadableRecords(world.client.db_path))

    assert world.registries.sent == [_A, _B]
    assert await world.statuses() == records
    assert (await world.records())[_A] == before
    assert answer["status"] == status


async def test_a_record_at_an_unconfigured_url_is_left_alone(world):
    await world.closed_listing(
        {_A: "unpublished", _B: "unpublished", _RETIRED: "failed"}
    )
    before = await world.records()

    answer = await world.close()

    assert world.registries.opened == 0
    assert await world.records() == before
    assert answer["status"] == "closed"


async def test_a_repeat_after_the_records_turned_published_sends_again(world):
    await world.closed_listing({_A: "published", _B: "published"})
    world.registries.down = {_B}

    answer = await world.close()

    assert world.registries.sent == [_A, _B]
    assert await world.statuses() == {_A: "unpublished", _B: "failed"}
    assert answer["status"] == "closed"


async def test_a_sellers_close_of_a_reconciliation_close_is_a_first_close(world):
    await world.closed_listing(
        {_A: "unpublished", _B: "unpublished"}, closed_by="reconciliation"
    )
    world.registries.down = {_B}

    answer = await world.close("seller")

    listing = await world.client.load_listing(listing_id=_LISTING)
    assert listing["closed_by"] == "seller"
    assert world.registries.sent == [_A, _B]
    assert await world.statuses() == {_A: "unpublished", _B: "failed"}
    assert answer["status"] == "closed"


async def test_a_repeat_with_publication_disabled_is_skipped(world):
    await world.closed_listing({_A: "failed"})
    before = await world.records()

    answer = await world.close(enabled=False)

    assert world.registries.opened == 0
    assert await world.records() == before
    assert answer["status"] == "skipped"


async def test_a_failed_local_read_tells_no_registry(world):
    world.hooks.failure = RuntimeError("binding read failed")

    with pytest.raises(RuntimeError, match="binding read failed"):
        await world.close()

    assert world.registries.opened == 0


async def test_an_operational_error_reading_the_binding_is_not_committed(world):
    world.hooks.failure = sqlite3.OperationalError("database is locked")

    with pytest.raises(ListingWriteNotCommitted):
        await world.close()

    assert world.registries.opened == 0
    listing = await world.client.load_listing(listing_id=_LISTING)
    assert listing["status"] == "open"


async def test_a_listing_write_locked_out_is_not_committed(world):
    locked_out = _NoBusyWait(world.client.db_path)
    holder = sqlite3.connect(world.client.db_path, isolation_level=None)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(ListingWriteNotCommitted):
            await world.close(client=locked_out)
    finally:
        holder.close()

    assert locked_out.writes == 1
    assert world.registries.opened == 0
    listing = await world.client.load_listing(listing_id=_LISTING)
    assert listing["status"] == "open"


async def test_a_convergence_pass_repairs_a_missed_close(world):
    for url in world.registries.urls:
        await world.client.upsert_publication(
            listing_id=_LISTING, registry_url=url, payload={}, status="published"
        )
    world.registries.down = {_B}
    await world.close()
    world.registries.down = set()
    world.registries.sent.clear()

    result = await world.runtime().converge()

    assert world.registries.sent == [_B]
    assert result["repaired"] == (_LISTING,)
    assert await world.statuses() == {_A: "unpublished", _B: "unpublished"}


async def test_a_repeats_late_failure_leaves_a_recorded_success(world):
    await world.closed_listing({_B: "failed"})
    world.registries.hold_next_as_failure = True
    runtime = world.runtime()
    listing = BoundListing(_LISTING, _BINDING)

    first = asyncio.create_task(runtime.close(listing, closed_by="seller"))
    try:
        await asyncio.wait_for(world.registries.held.wait(), timeout=10)
        second = await runtime.close(listing, closed_by="seller")
        recorded = (await world.records())[_B]
        world.source.set(world.source.now() + 60)
    finally:
        world.registries.release.set()
    answer = await asyncio.wait_for(first, timeout=10)

    assert world.registries.sent == [_B, _B]
    assert second["status"] == "closed"
    assert recorded["status"] == "unpublished"
    assert answer["status"] == "error"
    assert (await world.records())[_B] == recorded
    assert await world.client.list_publication_divergence(
        registry_urls=world.registries.urls
    ) == []
    await runtime.converge()
    assert world.registries.sent == [_B, _B]
