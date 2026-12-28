from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import operator_doubles as operator
import pytest
from market_resource_pools_contracts.backing import BACKED, UNBACKED

from core_storefront.sqlite_client import SellerClosedListingError
from market_capacity_publication import (
    ListingLocks,
    PublicationBinding,
    BoundListing,
    CapacityBindingError,
    PublicationCandidate,
    PublicationRuntime,
    ReconciliationPlan,
)


class Repository:
    """Records listing writes and applies the storefront's reopen rule."""

    def __init__(self, *, fail_updates=()):
        self.statuses = {}
        self.closed_by = {}
        self.reopened_by = {}
        self.publications = []
        self.fail_updates = set(fail_updates)

    async def update_listing(
        self, *, listing_id, status, closed_by=None, reopened_by=None
    ):
        if listing_id in self.fail_updates:
            raise RuntimeError("database is locked")
        if (
            status == "open"
            and self.closed_by.get(listing_id) == "seller"
            and reopened_by != "seller"
        ):
            raise SellerClosedListingError(listing_id)
        self.statuses[listing_id] = status
        self.closed_by[listing_id] = closed_by
        if reopened_by is not None:
            self.reopened_by[listing_id] = reopened_by

    async def load_publications(self, *, listing_id):
        return [row for row in self.publications if row["listing_id"] == listing_id]

    async def upsert_publication(self, **row):
        self.publications.append(row)


class Hooks:
    def __init__(self, bindings):
        self.bindings = bindings
        self.validated = []

    def validate_candidate(self, candidate):
        listing_resource = candidate.payload["listing_resource"]
        if listing_resource["offering_mode"] != candidate.binding.offering_mode:
            raise CapacityBindingError("advertised offering mode differs from binding")
        self.validated.append(candidate.listing_id)

    async def binding_for_listing(self, listing_id):
        return self.bindings.get(listing_id)


def runtime(repository, hooks):
    return PublicationRuntime(
        repository=repository,
        hooks=hooks,
        enabled=False,
        registry_urls=(),
        registry_client_factory=AsyncMock(),
        listing_request_factory=dict,
        update_listing_request_factory=dict,
        storefront_url="https://seller.example",
    )


def candidate(listing_id="listing-1", binding=None):
    binding = binding or PublicationBinding("site-a", "vm", "pool-a", BACKED)
    return PublicationCandidate(
        listing_id=listing_id,
        binding=binding,
        payload={
            "listing_id": listing_id,
            "seller_principal": {"scheme": "ed25519", "identifier": "seller"},
            "listing_resource": {"offering_mode": "vm"},
            "accepted_escrows": [],
            "settlement_options": [],
            "demands": [],
        },
    )


@pytest.mark.asyncio
async def test_publish_requires_exact_durable_site_and_mode_binding():
    repository = Repository()
    expected = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": expected})

    result = await runtime(repository, hooks).publish(candidate())

    assert result["status"] == "disabled"
    assert hooks.validated == ["listing-1"]

    with pytest.raises(CapacityBindingError, match="does not match"):
        await runtime(repository, hooks).publish(
            candidate(binding=PublicationBinding("site-b", "vm", "pool-a", BACKED))
        )


@pytest.mark.asyncio
async def test_candidate_codec_must_project_exact_offering_mode():
    repository = Repository()
    binding = PublicationBinding("site-a", "bare_metal", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})

    with pytest.raises(CapacityBindingError, match="advertised offering mode"):
        await runtime(repository, hooks).publish(candidate(binding=binding))


@pytest.mark.asyncio
async def test_reconciliation_owns_close_then_reopen_mechanics():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"close-me": binding, "reopen-me": binding})
    publication = runtime(repository, hooks)

    result = await publication.reconcile(
        ReconciliationPlan(
            close=(BoundListing("close-me", binding),),
            reopen=(candidate("reopen-me", binding),),
        )
    )

    assert repository.statuses == {"close-me": "closed", "reopen-me": "open"}
    assert repository.closed_by == {"close-me": "reconciliation", "reopen-me": None}
    assert repository.reopened_by == {"reopen-me": "reconciliation"}
    assert result == {
        "closed": ("close-me",),
        "failed_closes": (),
        "reopened": ("reopen-me",),
        "seller_closed": (),
    }


@pytest.mark.asyncio
async def test_reconciliation_leaves_a_seller_close_closed_and_continues():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"withdrawn": binding, "restorable": binding})
    repository.statuses = {"withdrawn": "closed", "restorable": "closed"}
    repository.closed_by = {"withdrawn": "seller", "restorable": "reconciliation"}

    result = await runtime(repository, hooks).reconcile(
        ReconciliationPlan(
            reopen=(candidate("withdrawn", binding), candidate("restorable", binding))
        )
    )

    assert result["seller_closed"] == ("withdrawn",)
    assert result["reopened"] == ("restorable",)
    assert repository.statuses == {"withdrawn": "closed", "restorable": "open"}
    assert repository.closed_by["withdrawn"] == "seller"


@pytest.mark.asyncio
async def test_seller_reopen_is_named_to_the_repository():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})
    repository.statuses = {"listing-1": "closed"}
    repository.closed_by = {"listing-1": "seller"}

    await runtime(repository, hooks).reopen(candidate(binding=binding), reopened_by="seller")

    assert repository.statuses == {"listing-1": "open"}
    assert repository.reopened_by == {"listing-1": "seller"}


@pytest.mark.asyncio
@pytest.mark.parametrize("reopened_by", [None, "", "operator"])
async def test_reopen_without_a_known_reopener_is_refused_before_any_write(
    reopened_by,
):
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})

    with pytest.raises(ValueError, match="reopened_by"):
        await runtime(repository, hooks).reopen(
            candidate(binding=binding), reopened_by=reopened_by
        )

    assert repository.statuses == {}


@pytest.mark.asyncio
async def test_reconciliation_rejects_conflicting_plan():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})

    with pytest.raises(ValueError, match="cannot close and reopen"):
        await runtime(repository, hooks).reconcile(
            ReconciliationPlan(
                close=(BoundListing("listing-1", binding),),
                reopen=(candidate(binding=binding),),
            )
        )


@pytest.mark.asyncio
async def test_unbacked_listing_publishes_under_its_own_binding():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", UNBACKED)
    hooks = Hooks({"listing-1": binding})

    await runtime(repository, hooks).publish(candidate(binding=binding))

    assert hooks.validated == ["listing-1"]


@pytest.mark.asyncio
async def test_backing_mismatch_with_durable_binding_is_refused():
    repository = Repository()
    hooks = Hooks({"listing-1": PublicationBinding("site-a", "vm", "pool-a", UNBACKED)})

    with pytest.raises(CapacityBindingError, match="does not match"):
        await runtime(repository, hooks).publish(
            candidate(binding=PublicationBinding("site-a", "vm", "pool-a", BACKED))
        )


@pytest.mark.asyncio
async def test_seller_close_records_its_reason():
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})

    await runtime(repository, hooks).close(
        BoundListing("listing-1", binding), closed_by="seller"
    )

    assert repository.closed_by == {"listing-1": "seller"}


@pytest.mark.asyncio
@pytest.mark.parametrize("closed_by", [None, "", "operator"])
async def test_close_without_a_known_reason_is_refused_before_any_write(closed_by):
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})

    with pytest.raises(ValueError, match="closed_by"):
        await runtime(repository, hooks).close(
            BoundListing("listing-1", binding), closed_by=closed_by
        )

    assert repository.statuses == {}


class _RecordingRegistry:
    urls = ("https://registry.example",)

    def __init__(self):
        self.published = []
        self.updates = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def publish_listing_per_registry(self, *, payloads):
        self.published.extend(payloads.values())
        return [
            {"registry_url": url, "success": True, "response": {"ok": True}}
            for url in payloads
        ]

    async def update_listing_per_registry(self, *, listing_id, payloads):
        self.updates.extend((listing_id, request) for request in payloads.values())
        return [
            {"registry_url": url, "success": True, "response": {"ok": True}}
            for url in payloads
        ]


@pytest.mark.asyncio
async def test_reopen_marks_the_listing_open_at_every_registry():
    """A registry keeps a republished listing's status, so reopen sets it."""
    repository = Repository()
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})
    registry = _RecordingRegistry()
    publication = PublicationRuntime(
        repository=repository,
        hooks=hooks,
        enabled=True,
        registry_urls=registry.urls,
        registry_client_factory=lambda: registry,
        listing_request_factory=dict,
        update_listing_request_factory=dict,
        storefront_url="https://seller.example",
    )
    listing = candidate(binding=binding)
    listing.payload["storefront_url"] = "https://seller.example"

    result = await publication.reopen(listing, reopened_by="reconciliation")

    assert result["status"] == "published"
    assert repository.statuses == {"listing-1": "open"}
    assert registry.updates == [("listing-1", {"updates": {"status": "open"}})]


def _enabled_runtime(repository, hooks, registry):
    return PublicationRuntime(
        repository=repository,
        hooks=hooks,
        enabled=True,
        registry_urls=registry.urls,
        registry_client_factory=lambda: registry,
        listing_request_factory=dict,
        update_listing_request_factory=dict,
        storefront_url="https://seller.example",
    )


class _PayloadRegistry(_RecordingRegistry):
    """Reports each request's payload, as the multi-registry client does."""

    def __init__(self, *, publish_succeeds=True):
        super().__init__()
        self.publish_succeeds = publish_succeeds

    async def publish_listing_per_registry(self, *, payloads):
        self.published.extend(payloads.values())
        return [
            {
                "registry_url": url,
                "success": self.publish_succeeds,
                "response": {"ok": True} if self.publish_succeeds else None,
                "error": None if self.publish_succeeds else "registry unavailable",
                "payload": dict(request),
            }
            for url, request in payloads.items()
        ]

    async def update_listing_per_registry(self, *, listing_id, payloads):
        self.updates.extend((listing_id, request) for request in payloads.values())
        return [
            {
                "registry_url": url,
                "success": True,
                "response": {"ok": True},
                "payload": dict(request["updates"]),
            }
            for url, request in payloads.items()
        ]


def _published_candidate(binding):
    listing = candidate(binding=binding)
    listing.payload["storefront_url"] = "https://seller.example"
    return listing


@pytest.mark.asyncio
async def test_only_an_accepted_publish_records_the_published_payload():
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})
    accepted, refused = Repository(), Repository()

    await _enabled_runtime(accepted, hooks, _PayloadRegistry()).publish(
        _published_candidate(binding)
    )
    await _enabled_runtime(
        refused, hooks, _PayloadRegistry(publish_succeeds=False)
    ).publish(_published_candidate(binding))

    (row,) = accepted.publications
    assert row["status"] == "published"
    assert row["published_payload"] == row["payload"]
    assert row["published_payload"]["listing_id"] == "listing-1"
    (failed,) = refused.publications
    assert failed["status"] == "failed"
    assert failed["published_payload"] is None


@pytest.mark.asyncio
async def test_a_reopen_status_update_records_no_published_payload():
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    repository = Repository()

    await _enabled_runtime(
        repository, Hooks({"listing-1": binding}), _PayloadRegistry()
    ).reopen(_published_candidate(binding), reopened_by="reconciliation")

    published, reopened = repository.publications
    assert published["published_payload"] == published["payload"]
    assert reopened["payload"] == {"status": "open"}
    assert reopened["published_payload"] is None


@pytest.mark.asyncio
async def test_a_failed_local_close_is_raised_before_any_registry_is_told():
    repository = Repository(fail_updates={"listing-1"})
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    registry = _RecordingRegistry()

    with pytest.raises(RuntimeError, match="database is locked"):
        await _enabled_runtime(repository, Hooks({"listing-1": binding}), registry).close(
            BoundListing("listing-1", binding), closed_by="seller"
        )

    assert registry.updates == []
    assert repository.publications == []


@pytest.mark.asyncio
async def test_reconciliation_records_a_failed_close_and_continues():
    repository = Repository(fail_updates={"stuck"})
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    registry = _RecordingRegistry()
    hooks = Hooks({"stuck": binding, "stale": binding})

    result = await _enabled_runtime(repository, hooks, registry).reconcile(
        ReconciliationPlan(
            close=(BoundListing("stuck", binding), BoundListing("stale", binding))
        )
    )

    assert result["failed_closes"] == ("stuck",)
    assert result["closed"] == ("stale",)
    assert [listing_id for listing_id, _ in registry.updates] == ["stale"]


def _operator_world(*, urls=(operator.A,), status="open"):
    """A runtime holding listing locks over one listing."""
    repository = operator.Repository(operator.listing(status=status))
    locks = ListingLocks()
    registries = operator.Registries(repository, urls=urls, locks=locks)
    return repository, registries, locks, operator.runtime(
        repository, registries, locks=locks
    )


_KEY = ("listing-1", operator.A)


@pytest.mark.asyncio
async def test_a_close_commits_while_a_publication_waits_and_follows_it():
    repository, registries, locks, publication = _operator_world()
    registries.hold = "publish"
    publishing = asyncio.create_task(
        publication.publish(operator.candidate(repository))
    )
    await asyncio.wait_for(registries.held.wait(), operator.BOUND)

    closing = asyncio.create_task(
        publication.close(
            BoundListing("listing-1", operator.BINDING), closed_by="seller"
        )
    )
    await asyncio.wait_for(repository.closed.wait(), operator.BOUND)

    assert repository.listings["listing-1"]["status"] == "closed"
    assert registries.sent() == [("publish", operator.A)]

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(publishing, closing), operator.BOUND)

    assert registries.sent() == [("publish", operator.A), ("closed", operator.A)]
    assert repository.records[_KEY]["status"] == "unpublished"
    assert registries.unlocked == ["publish", "closed"]


@pytest.mark.asyncio
async def test_a_late_answer_acknowledges_only_the_terms_it_accepted():
    repository, registries, locks, publication = _operator_world()
    arriving = operator.Hooks()
    waiting = operator.runtime(repository, registries, locks=locks, hooks=arriving)
    registries.hold = "publish"
    first = asyncio.create_task(publication.publish(operator.candidate(repository)))
    await asyncio.wait_for(registries.held.wait(), operator.BOUND)
    second = asyncio.create_task(waiting.publish(operator.candidate(repository)))
    await asyncio.wait_for(arriving.validated.wait(), operator.BOUND)
    # Stored while the second sender waits for its turn.
    repository.listings["listing-1"]["listing_resource"] = {
        "offering_mode": "vm",
        "ram_gb": 32,
    }

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(first, second), operator.BOUND)

    older, newer = registries.requests
    assert older.body["listing_resource"]["ram_gb"] == 16
    # The second sender built from the listing as stored once its turn came,
    # neither from the candidate it was given nor as stored when it began.
    assert newer.body["listing_resource"]["ram_gb"] == 32
    # As it was sent, the older request had been answered and recorded with the
    # terms it sent, and this one's record had been written failed.
    assert newer.records[_KEY] == ("failed", older.body)
    assert repository.records[_KEY]["status"] == "published"
    assert repository.records[_KEY]["published_payload"] == newer.body


@pytest.mark.asyncio
async def test_every_record_reads_failed_before_the_first_request():
    repository, registries, _, publication = _operator_world(
        urls=(operator.A, operator.B)
    )

    await publication.publish(operator.candidate(repository))

    arrived = registries.requests[0]
    assert arrived.records == {
        ("listing-1", operator.A): ("failed", None),
        ("listing-1", operator.B): ("failed", None),
    }


@pytest.mark.asyncio
async def test_no_send_is_made_whose_record_cannot_be_written_first():
    repository, registries, _, publication = _operator_world(
        urls=(operator.A, operator.B)
    )
    repository.unwritable = {operator.B}

    await publication.publish(operator.candidate(repository))

    assert registries.sent() == [("publish", operator.A)]

    repository.unwritable = {operator.A, operator.B}
    registries.requests.clear()

    result = await publication.publish(operator.candidate(repository))

    assert result["status"] == "error"
    assert registries.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["refused", "lost", "half-finished"])
async def test_a_reopen_reads_published_only_after_both_requests(outcome):
    repository, registries, _, publication = _operator_world()
    await publication.publish(operator.candidate(repository))
    await publication.close(
        BoundListing("listing-1", operator.BINDING), closed_by="reconciliation"
    )
    accepted_before = repository.records[_KEY]["published_payload"]
    repository.listings["listing-1"]["listing_resource"] = {
        "offering_mode": "vm",
        "ram_gb": 32,
    }
    if outcome == "refused":
        registries.failing = {("publish", operator.A)}
    elif outcome == "lost":
        registries.losing = {"publish"}
    else:
        registries.losing = {"open"}
    registries.requests.clear()
    registries.unlocked.clear()
    repository.records[_KEY]["registry_assigned_id"] = "assigned-1"

    await publication.reopen(
        operator.candidate(repository), reopened_by="reconciliation"
    )

    # No request, the open status's included, was made under the state lock.
    assert registries.unlocked == [operation for operation, _ in registries.sent()]
    record = repository.records[_KEY]
    assert record["status"] == "failed"
    if outcome == "lost":
        assert record["registry_assigned_id"] == "assigned-1"
    if outcome == "half-finished":
        assert registries.sent() == [("publish", operator.A), ("open", operator.A)]
        opening = registries.requests[1]
        # The accepted terms are kept from the first request, before the
        # second is answered.
        assert opening.records[_KEY] == ("failed", registries.requests[0].body)
        assert record["published_payload"] == registries.requests[0].body
    else:
        assert registries.sent() == [("publish", operator.A)]
        assert record["published_payload"] == accepted_before

    registries.failing.clear()
    registries.losing.clear()
    registries.requests.clear()
    await publication.converge()

    assert registries.sent() == [("publish", operator.A), ("open", operator.A)]
    assert repository.records[_KEY]["status"] == "published"


@pytest.mark.asyncio
async def test_a_sweeps_close_waits_its_turn_and_spares_a_listing_opened_meanwhile():
    repository, registries, locks, publication = _operator_world(status="closed")
    repository.listings["listing-2"] = operator.listing("listing-2", status="closed")
    registries.published_listings = tuple(
        SimpleNamespace(id=listed, listing_resource={"offering_mode": "vm"})
        for listed in ("listing-1", "listing-2")
    )
    repository.read_open.clear()

    async with locks.send_turn("listing-1"):
        sweeping = asyncio.create_task(publication.retire_unheld())
        await asyncio.wait_for(repository.read_open.wait(), operator.BOUND)
        assert registries.requests == []
        repository.listings["listing-1"]["status"] = "open"
    sweep = await asyncio.wait_for(sweeping, operator.BOUND)

    assert [close.listing_id for close in sweep.closes] == ["listing-2"]
    assert registries.sent() == [("closed", operator.A)]


def _log(repository, registries):
    """Record each request among the repository's writes, in order."""
    answer = registries._answer

    async def logged(operation, *args):
        repository.events.append(f"send {operation}")
        return await answer(operation, *args)

    registries._answer = logged


@pytest.mark.asyncio
async def test_without_listing_locks_nothing_is_recorded_before_a_send():
    repository = operator.Repository(operator.listing())
    registries = operator.Registries(repository)
    publication = operator.runtime(repository, registries, locks=None)
    _log(repository, registries)

    await publication.publish(operator.candidate(repository))
    await publication.close(
        BoundListing("listing-1", operator.BINDING), closed_by="reconciliation"
    )
    await publication.reopen(
        operator.candidate(repository), reopened_by="reconciliation"
    )

    assert repository.events == [
        "send publish",
        "record published",
        "listing closed",
        "send closed",
        "record unpublished",
        "listing open",
        "send publish",
        "record published",
        "send open",
        "record published",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["publish", "close", "reopen"])
async def test_local_reads_and_writes_wait_for_the_state_lock(operation):
    repository, registries, locks, publication = _operator_world(
        status="closed" if operation == "reopen" else "open"
    )
    listed = operator.candidate(repository)
    calls = {
        "publish": lambda: publication.publish(listed),
        "close": lambda: publication.close(
            BoundListing("listing-1", operator.BINDING), closed_by="seller"
        ),
        "reopen": lambda: publication.reopen(listed, reopened_by="seller"),
    }
    arriving = asyncio.Event()

    async def call():
        arriving.set()
        return await calls[operation]()

    async with locks.state("listing-1"):
        pending = asyncio.create_task(call())
        await asyncio.wait_for(arriving.wait(), operator.BOUND)
        assert repository.events == []
        assert registries.requests == []
    await asyncio.wait_for(pending, operator.BOUND)

    assert registries.requests


@pytest.mark.asyncio
async def test_a_send_that_cannot_build_its_listing_answers_an_error():
    class Unbuildable(operator.Hooks):
        async def publication_candidate(self, stored):
            raise ValueError("no document can be built")

    repository = operator.Repository(operator.listing())
    registries = operator.Registries(repository)
    publication = operator.runtime(
        repository, registries, locks=ListingLocks(), hooks=Unbuildable()
    )

    result = await publication.publish(operator.candidate(repository))

    assert result["status"] == "error"
    assert registries.requests == []


class _RefusingFirstRegistry(_RecordingRegistry):
    """Two registries, the first of which refuses every publication."""

    urls = ("https://refusing.example", "https://accepting.example")

    def __init__(self):
        super().__init__()
        self.opened = []

    async def publish_listing_per_registry(self, *, payloads):
        return [
            {"registry_url": url, "success": url != self.urls[0], "payload": {}}
            for url in payloads
        ]

    async def update_listing_per_registry(self, *, listing_id, payloads):
        self.opened.extend(payloads)
        return await super().update_listing_per_registry(
            listing_id=listing_id, payloads=payloads
        )


@pytest.mark.asyncio
async def test_a_publish_asked_to_open_opens_only_where_it_was_accepted():
    binding = PublicationBinding("site-a", "vm", "pool-a", BACKED)
    hooks = Hooks({"listing-1": binding})
    repository, registry = Repository(), _RefusingFirstRegistry()

    result = await _enabled_runtime(repository, hooks, registry).publish(
        _published_candidate(binding), open_status=True
    )

    assert result["status"] == "published"
    assert registry.opened == [registry.urls[1]]
    refused = [
        row for row in repository.publications if row["registry_url"] == registry.urls[0]
    ]
    assert [row["status"] for row in refused] == ["failed"]
