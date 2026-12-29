"""Operator-mode convergence after a storefront stops, over core's real database.

Library integration: the runtime reading and writing core storefront's SQLite
client, with a registries double. A stop is the runtime abandoned at that point
-- by an error no handler catches, or by sending nothing more -- and a new one
built over the same file.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from core_storefront.migrations import ADMISSION_MIGRATIONS, BASELINE, MIGRATIONS
from core_storefront.sqlite_client import SQLiteClient
from market_identity import Identity, IdentityScheme
from market_resource_pools_contracts.backing import BACKED
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate

from market_capacity_publication import (
    BoundListing,
    ListingLocks,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
)

A = "https://registry-a.example"
B = "https://registry-b.example"
STOREFRONT = "https://seller.example"
BINDING = PublicationBinding("site-a", "vm", "pool-a", BACKED)
LISTING = "listing-1"

CHAIN: Chain[sqlite3.Connection] = Chain(
    service="core storefront",
    command="(the publication kit's tests)",
    baselines=(BASELINE,),
    migrations=(*MIGRATIONS, *ADMISSION_MIGRATIONS),
    floor=Floor("0.0.0"),
)


class Stop(BaseException):
    """The process ending: no publication path catches it."""


class Registries:
    """Two registries keeping each listing's last accepted document and status."""

    urls = (A, B)

    def __init__(self) -> None:
        self.documents: dict[str, dict] = {}
        self.statuses: dict[str, str] = {}
        self.sent: list[tuple[str, str]] = []
        self.failing: set[str] = set()
        #: Raise after the registries accept the next publication.
        self.stop_after_accepting = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _results(self, operation, payloads, accept):
        results = []
        for url, request in payloads.items():
            self.sent.append((operation, url))
            ok = url not in self.failing
            if ok:
                accept(url, request)
            results.append(
                {
                    "registry_url": url,
                    "success": ok,
                    "response": {"ok": True} if ok else None,
                    "error": None if ok else "unreachable",
                    **(
                        {"payload": dict(request)} if operation == "publish" else {}
                    ),
                }
            )
        return results

    async def publish_listing_per_registry(self, *, payloads):
        def accept(url, request):
            # The document as the registry would parse it off the wire.
            self.documents[url] = json.loads(json.dumps(request))
            self.statuses.setdefault(url, "open")

        results = self._results("publish", payloads, accept)
        if self.stop_after_accepting:
            raise Stop
        return results

    async def update_listing_per_registry(self, *, listing_id, payloads):
        status = next(iter(payloads.values()))["status"]

        def accept(url, _request):
            self.statuses[url] = status

        return self._results(status, payloads, accept)


class Hooks:
    def validate_candidate(self, candidate):
        return None

    async def binding_for_listing(self, listing_id):
        return BINDING

    async def publication_candidate(self, stored):
        return PublicationCandidate(stored["listing_id"], BINDING, dict(stored))


class Storefront:
    def __init__(self, path: str) -> None:
        self.path = path
        self.db = SQLiteClient(path)
        self.registries = Registries()
        self.withheld = False

    async def _is_withheld(self, _listing) -> bool:
        return self.withheld

    def runtime(self, *, operator: bool = True) -> PublicationRuntime:
        """A runtime as a storefront process builds one, locks included."""
        return PublicationRuntime(
            repository=self.db,
            hooks=Hooks(),
            enabled=True,
            registry_urls=self.registries.urls,
            registry_client_factory=lambda: self.registries,
            listing_request_factory=dict,
            update_listing_request_factory=lambda *, updates: dict(updates),
            storefront_url=STOREFRONT,
            operator_sends=ListingLocks() if operator else None,
            withheld=self._is_withheld,
        )

    async def store(self, *, ram_gb: int = 16) -> None:
        await self.db.upsert_listing(
            listing_id=LISTING,
            status="open",
            created_at="2026-12-01T00:00:00Z",
            updated_at="2026-12-01T00:00:00Z",
            listing_resource={"offering_mode": "vm", "ram_gb": ram_gb},
            fulfillment_resource=None,
            max_duration_seconds=None,
            storefront_url=STOREFRONT,
            seller_principal=Identity(
                scheme=IdentityScheme.EIP191, identifier="0x" + "a" * 40
            ),
        )

    async def publish(self, runtime: PublicationRuntime) -> None:
        stored = await self.db.load_listing(listing_id=LISTING)
        await runtime.publish(PublicationCandidate(LISTING, BINDING, stored))

    async def narrow(self) -> None:
        await self.db.update_listing(
            listing_id=LISTING,
            listing_resource={"offering_mode": "vm", "ram_gb": 8},
        )

    def advertised(self) -> dict[str, int]:
        return {
            url: document["listing_resource"]["ram_gb"]
            for url, document in self.registries.documents.items()
        }

    async def records(self) -> dict[str, str]:
        return {
            row["registry_url"]: row["status"]
            for row in await self.db.load_publications(listing_id=LISTING)
        }


@pytest.fixture
def storefront(tmp_path: Path) -> Storefront:
    path = str(tmp_path / "storefront.db")
    connection = sqlite3.connect(path)
    try:
        migrate(CHAIN, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    return Storefront(path)


async def _restart_and_converge(storefront: Storefront):
    """A new process's runtime converging, then what it sends on a second pass."""
    result = await storefront.runtime().converge()
    sent = list(storefront.registries.sent)
    storefront.registries.sent.clear()
    await storefront.runtime().converge()
    assert storefront.registries.sent == []
    return result, sent


_REPUBLISHED = [("publish", A), ("publish", B), ("open", A), ("open", B)]


@pytest.mark.asyncio
async def test_a_stop_after_a_narrowed_write_reaches_the_registries(storefront):
    await storefront.store()
    await storefront.publish(storefront.runtime())
    await storefront.narrow()
    storefront.registries.sent.clear()

    result, sent = await _restart_and_converge(storefront)

    assert sent == _REPUBLISHED
    assert result["repaired"] == (LISTING,)
    assert storefront.advertised() == {A: 8, B: 8}


@pytest.mark.asyncio
async def test_a_stop_after_a_registry_accepted_and_before_its_record(storefront):
    await storefront.store()
    storefront.registries.stop_after_accepting = True
    with pytest.raises(Stop):
        await storefront.publish(storefront.runtime())
    assert await storefront.records() == {A: "failed", B: "failed"}
    storefront.registries.stop_after_accepting = False
    storefront.registries.sent.clear()

    result, sent = await _restart_and_converge(storefront)

    assert sent == _REPUBLISHED
    assert result["repaired"] == (LISTING,)
    assert await storefront.records() == {A: "published", B: "published"}


@pytest.mark.asyncio
async def test_a_new_listing_stopped_before_its_first_send_is_published(storefront):
    await storefront.store()

    result, sent = await _restart_and_converge(storefront)

    assert sent == _REPUBLISHED
    assert result["repaired"] == (LISTING,)
    assert storefront.advertised() == {A: 16, B: 16}


@pytest.mark.asyncio
async def test_only_the_registry_behind_is_resent_to(storefront):
    await storefront.store()
    await storefront.publish(storefront.runtime())
    await storefront.narrow()
    storefront.registries.failing = {B}
    await storefront.publish(storefront.runtime())
    storefront.registries.failing = set()
    storefront.registries.sent.clear()

    _, sent = await _restart_and_converge(storefront)

    assert sent == [("publish", B), ("open", B)]
    assert storefront.advertised() == {A: 8, B: 8}


@pytest.mark.asyncio
@pytest.mark.parametrize("kept", [None, "earlier-release"])
async def test_a_record_without_the_current_payload_is_resent_once(storefront, kept):
    await storefront.store()
    await storefront.publish(storefront.runtime())
    accepted = await storefront.db.load_published_payloads(listing_id=LISTING)
    with sqlite3.connect(storefront.path) as conn:
        conn.execute(
            "UPDATE publications SET published_payload_json = ? "
            "WHERE registry_url = ?",
            (
                None if kept is None else json.dumps({**accepted[B], "extra": {}}),
                B,
            ),
        )
    storefront.registries.sent.clear()

    _, sent = await _restart_and_converge(storefront)

    assert [url for _, url in sent] == [B, B]
    assert await storefront.db.load_published_payloads(listing_id=LISTING) == accepted


@pytest.mark.asyncio
async def test_nothing_is_sent_for_a_listing_whose_payloads_match(storefront):
    await storefront.store()
    await storefront.publish(storefront.runtime())
    storefront.registries.sent.clear()

    assert await storefront.runtime().publication_divergence() == ()
    assert (await storefront.runtime().converge())["repaired"] == ()
    assert storefront.registries.sent == []


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["closed", "withheld", "automatic"])
async def test_no_terms_are_resent_for_a_listing_that_owes_none(storefront, state):
    await storefront.store()
    await storefront.publish(storefront.runtime())
    if state == "closed":
        await storefront.runtime().close(
            BoundListing(LISTING, BINDING), closed_by="seller"
        )
    else:
        await storefront.narrow()
    storefront.withheld = state == "withheld"
    storefront.registries.sent.clear()

    await storefront.runtime(operator=state != "automatic").converge()

    assert storefront.registries.sent == []


def _priced_terms(rate: str) -> dict:
    escrow = {"rates": [{"field": "amount", "per": "hour", "value": rate}]}
    return {
        "accepted_escrows": [escrow],
        "settlement_options": [{"option_id": "option-" + rate, "price": escrow}],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["accepted_escrows", "settlement_options"])
async def test_a_changed_rate_or_option_differs_from_the_accepted_payload(storefront, field):
    await storefront.store()
    await storefront.db.update_listing(listing_id=LISTING, **_priced_terms("100"))
    await storefront.publish(storefront.runtime())
    assert await storefront.runtime().publication_divergence() == ()
    storefront.registries.sent.clear()
    await storefront.db.update_listing(
        listing_id=LISTING, **{field: _priced_terms("200")[field]}
    )

    _, sent = await _restart_and_converge(storefront)

    assert sorted(url for operation, url in sent if operation == "publish") == sorted([A, B])
