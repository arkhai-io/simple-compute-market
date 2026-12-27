"""Registries converge on each listing's local status.

A registry that misses a close or a reopen is recorded as failed, and the next
``converge`` resends what the local listing implies to that registry alone.
"""

from __future__ import annotations

import operator_doubles as operator
import pytest
from market_resource_pools_contracts.backing import BACKED

from market_capacity_publication import (
    ListingLocks,
    PublicationBinding,
    BoundListing,
    PublicationCandidate,
    PublicationRuntime,
    RegistryDivergence,
)

_A = "https://registry-a.example"
_B = "https://registry-b.example"
_STOREFRONT = "https://seller.example"
_BINDING = PublicationBinding("site-a", "vm", "pool-a", BACKED)


class _Repository:
    """Listings and the latest record per listing and registry, with the
    divergence rule the storefront's persistence applies."""

    def __init__(self):
        self.listings = {}
        self.records = {}

    async def update_listing(self, *, listing_id, status, closed_by=None, reopened_by=None):
        self.listings[listing_id]["status"] = status

    async def load_listing(self, *, listing_id):
        return dict(self.listings[listing_id])

    async def load_publications(self, *, listing_id):
        return [
            {"listing_id": listing, "registry_url": url, "status": status}
            for (listing, url), status in self.records.items()
            if listing == listing_id
        ]

    async def upsert_publication(self, *, listing_id, registry_url, status, **_):
        self.records[(listing_id, registry_url)] = status

    async def list_publication_divergence(self, *, registry_urls):
        wanted = {"open": "published", "closed": "unpublished"}
        return [
            {
                "listing_id": listing,
                "listing_status": self.listings[listing]["status"],
                "registry_url": url,
            }
            for (listing, url), status in sorted(self.records.items())
            if url in registry_urls
            and self.listings[listing]["status"] in wanted
            and status != wanted[self.listings[listing]["status"]]
        ]


class _Registries:
    """Two registries; ``failing`` names (operation, url) pairs that fail."""

    urls = (_A, _B)

    def __init__(self):
        self.failing = set()
        self.sent = []
        self.published = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _results(self, operation, payloads):
        results = []
        for url in payloads:
            self.sent.append((operation, url))
            ok = (operation, url) not in self.failing
            results.append(
                {"registry_url": url, "success": ok, "response": {"ok": ok} if ok else None,
                 "error": None if ok else "unreachable"}
            )
        return results

    async def publish_listing_per_registry(self, *, payloads):
        self.published.extend(payloads.items())
        return self._results("publish", payloads)

    async def update_listing_per_registry(self, *, listing_id, payloads):
        status = next(iter(payloads.values()))["status"]
        return self._results(status, payloads)


class _Hooks:
    def __init__(self, codec=None):
        self._codec = codec or dict

    async def binding_for_listing(self, listing_id):
        return _BINDING

    def validate_candidate(self, candidate):
        return None

    async def publication_candidate(self, listing):
        return PublicationCandidate(listing["listing_id"], _BINDING, self._codec(listing))


def _runtime(repository, registries, hooks=None):
    return PublicationRuntime(
        repository=repository,
        hooks=hooks or _Hooks(),
        enabled=True,
        registry_urls=registries.urls,
        registry_client_factory=lambda: registries,
        listing_request_factory=dict,
        update_listing_request_factory=lambda *, updates: dict(updates),
        storefront_url=_STOREFRONT,
    )


def _listing(listing_id="listing-1", status="open"):
    return {
        "listing_id": listing_id,
        "status": status,
        "listing_resource": {"offering_mode": "vm"},
        "accepted_escrows": [],
        "settlement_options": [],
        "demands": [],
        "storefront_url": _STOREFRONT,
    }


def _candidate(repository, listing_id="listing-1"):
    return PublicationCandidate(listing_id, _BINDING, repository.listings[listing_id])


@pytest.fixture
def world():
    repository, registries = _Repository(), _Registries()
    runtime = _runtime(repository, registries)
    repository.listings["listing-1"] = _listing()
    return repository, registries, runtime


@pytest.mark.asyncio
async def test_a_registry_that_missed_a_close_is_sent_the_close_alone(world):
    repository, registries, runtime = world
    await runtime.publish(_candidate(repository))
    registries.failing = {("closed", _B)}

    await runtime.close(BoundListing("listing-1", _BINDING), closed_by="seller")

    (divergence,) = await runtime.publication_divergence()
    assert (divergence.listing_status, divergence.registry_urls) == ("closed", (_B,))
    registries.failing.clear()
    registries.sent.clear()

    result = await runtime.converge()

    assert registries.sent == [("closed", _B)]
    assert result == {"repaired": ("listing-1",), "unrepaired": ()}
    assert await runtime.publication_divergence() == ()


@pytest.mark.asyncio
async def test_a_registry_left_closed_by_a_failed_reopen_is_republished_and_reopened(world):
    repository, registries, runtime = world
    await runtime.publish(_candidate(repository))
    await runtime.close(BoundListing("listing-1", _BINDING), closed_by="reconciliation")
    registries.failing = {("open", _B)}

    await runtime.reopen(_candidate(repository), reopened_by="reconciliation")

    (divergence,) = await runtime.publication_divergence()
    assert (divergence.listing_status, divergence.registry_urls) == ("open", (_B,))
    registries.failing.clear()
    registries.sent.clear()

    result = await runtime.converge()

    assert registries.sent == [("publish", _B), ("open", _B)]
    assert result == {"repaired": ("listing-1",), "unrepaired": ()}


def _published_view(listing):
    """A domain codec whose publication differs from the stored row: it omits
    a stored null and carries a listing-level term the row does not hold."""
    payload = dict(listing)
    payload["listing_resource"] = {
        name: value for name, value in listing["listing_resource"].items() if value is not None
    }
    payload["publication_terms"] = {"pricing": {"asking_rate": "7"}}
    return payload


@pytest.mark.asyncio
async def test_a_repair_republishes_the_domain_candidate_not_the_stored_row():
    repository, registries = _Repository(), _Registries()
    runtime = _runtime(repository, registries, hooks=_Hooks(codec=_published_view))
    repository.listings["listing-1"] = {
        **_listing(),
        "listing_resource": {"offering_mode": "vm", "ram_gb": None},
    }
    candidate = PublicationCandidate(
        "listing-1", _BINDING, _published_view(repository.listings["listing-1"])
    )
    await runtime.publish(candidate)
    await runtime.close(BoundListing("listing-1", _BINDING), closed_by="reconciliation")
    registries.failing = {("open", _B)}
    await runtime.reopen(candidate, reopened_by="reconciliation")
    registries.failing.clear()
    registries.published.clear()

    result = await runtime.converge()

    assert result == {"repaired": ("listing-1",), "unrepaired": ()}
    ((url, request),) = registries.published
    assert url == _B
    assert request["listing_resource"] == {"offering_mode": "vm"}
    assert request["extra"] == {"pricing": {"asking_rate": "7"}}


@pytest.mark.asyncio
async def test_a_registry_still_unreachable_stays_diverged_for_the_next_pass(world):
    repository, registries, runtime = world
    await runtime.publish(_candidate(repository))
    registries.failing = {("closed", _B)}
    await runtime.close(BoundListing("listing-1", _BINDING), closed_by="seller")

    result = await runtime.converge()

    assert result == {"repaired": (), "unrepaired": ("listing-1",)}
    assert repository.records[("listing-1", _B)] == "failed"
    assert repository.records[("listing-1", _A)] == "unpublished"


# -- a runtime holding listing locks -----------------------------------------


async def _published(*, urls=(operator.A, operator.B), hooks=None, **listing):
    """A listing every registry accepted, under a runtime holding locks."""
    repository = operator.Repository(operator.listing(**listing))
    registries = operator.Registries(repository, urls=urls)
    publication = operator.runtime(
        repository, registries, locks=ListingLocks(), hooks=hooks
    )
    await publication.publish(operator.candidate(repository))
    registries.requests.clear()
    return repository, registries, publication


@pytest.mark.asyncio
async def test_a_changed_term_is_behind_and_member_order_is_not():
    repository, registries, publication = await _published()
    stored = repository.listings["listing-1"]
    stored["listing_resource"] = dict(reversed(stored["listing_resource"].items()))

    assert await publication.publication_divergence() == ()

    stored["listing_resource"]["ram_gb"] = 32

    (divergence,) = await publication.publication_divergence()
    assert divergence.registry_urls == (operator.A, operator.B)
    result = await publication.converge()
    assert result == {"repaired": ("listing-1",), "unrepaired": ()}
    assert registries.sent() == [
        ("publish", operator.A),
        ("publish", operator.B),
        ("open", operator.A),
        ("open", operator.B),
    ]


@pytest.mark.asyncio
async def test_a_large_integer_differs_from_its_nearest_neighbour():
    repository, _, publication = await _published(ram_gb=2**53)
    repository.listings["listing-1"]["listing_resource"]["ram_gb"] = 2**53 + 1

    assert len(await publication.publication_divergence()) == 1


class _Unbuildable(operator.Hooks):
    broken = False

    async def publication_candidate(self, stored):
        if self.broken:
            raise ValueError("no document can be built")
        return await super().publication_candidate(stored)


@pytest.mark.asyncio
async def test_a_listing_whose_document_cannot_be_built_stays_unrepaired():
    hooks = _Unbuildable()
    _, registries, publication = await _published(hooks=hooks)
    hooks.broken = True

    (divergence,) = await publication.publication_divergence()
    result = await publication.converge()

    assert divergence.registry_urls == (operator.A, operator.B)
    assert result == {"repaired": (), "unrepaired": ("listing-1",)}
    assert registries.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [True, False], ids=["locks", "no-locks"])
async def test_a_withheld_listing_is_sent_its_close_and_nothing_else(locked):
    repository = operator.Repository(operator.listing())
    registries = operator.Registries(repository, urls=(operator.A, operator.B))

    async def withheld(stored):
        return True

    publication = operator.runtime(
        repository,
        registries,
        locks=ListingLocks() if locked else None,
        withheld=withheld,
    )
    for url in registries.urls:
        await repository.upsert_publication(
            listing_id="listing-1", registry_url=url, payload={}, status="failed"
        )

    assert await publication.publication_divergence() == ()
    await publication.converge(
        (RegistryDivergence("listing-1", "open", registries.urls),)
    )
    assert registries.requests == []

    repository.listings["listing-1"]["status"] = "closed"
    result = await publication.converge()

    assert registries.sent() == [("closed", operator.A), ("closed", operator.B)]
    assert result == {"repaired": ("listing-1",), "unrepaired": ()}
