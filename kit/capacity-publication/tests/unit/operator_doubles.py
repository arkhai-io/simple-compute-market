"""Doubles for a publication runtime holding listing locks.

The repository keeps the parts of core storefront's publication record the
runtime relies on: one record per listing and registry, whose accepted payload
a write without one leaves as it was. The registries double answers in the
multi-registry client's result shape, and can hold one request at an event.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass

from market_resource_pools_contracts.backing import BACKED

from market_capacity_publication import (
    ListingLocks,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
)

A = "https://registry-a.example"
B = "https://registry-b.example"
STOREFRONT = "https://seller.example"
BINDING = PublicationBinding("site-a", "vm", "pool-a", BACKED)
#: How long a test waits for a step the code under test must reach.
BOUND = 5


def listing(listing_id="listing-1", status="open", **resource):
    return {
        "listing_id": listing_id,
        "status": status,
        "listing_resource": {"offering_mode": "vm", "ram_gb": 16, **resource},
        "accepted_escrows": [],
        "settlement_options": [],
        "demands": [],
        "storefront_url": STOREFRONT,
    }


class Repository:
    def __init__(self, *listings):
        self.listings = {row["listing_id"]: row for row in listings}
        self.records: dict[tuple[str, str], dict] = {}
        self.events: list[str] = []
        self.unwritable: set[str] = set()
        self.closed = asyncio.Event()
        self.read_open = asyncio.Event()

    async def update_listing(
        self, *, listing_id, status, closed_by=None, reopened_by=None
    ):
        self.listings[listing_id]["status"] = status
        self.events.append(f"listing {status}")
        if status == "closed":
            self.closed.set()

    async def load_listing(self, *, listing_id):
        row = self.listings.get(listing_id)
        return None if row is None else deepcopy(row)

    async def load_publications(self, *, listing_id):
        return [
            dict(record)
            for (listed, _), record in self.records.items()
            if listed == listing_id
        ]

    async def load_published_payloads(self, *, listing_id):
        return {
            url: record["published_payload"]
            for (listed, url), record in self.records.items()
            if listed == listing_id and record["published_payload"] is not None
        }

    async def upsert_publication(
        self,
        *,
        listing_id,
        registry_url,
        payload,
        status,
        registry_assigned_id=None,
        last_error=None,
        published_payload=None,
    ):
        if registry_url in self.unwritable:
            raise RuntimeError("database is locked")
        kept = self.records.get((listing_id, registry_url), {})
        self.records[(listing_id, registry_url)] = {
            "listing_id": listing_id,
            "registry_url": registry_url,
            "status": status,
            "registry_assigned_id": registry_assigned_id,
            "published_payload": deepcopy(published_payload)
            or kept.get("published_payload"),
        }
        self.events.append(f"record {status}")

    async def open_listing_ids(self):
        self.read_open.set()
        return frozenset(
            listed for listed, row in self.listings.items() if row["status"] == "open"
        )

    async def list_publication_divergence(self, *, registry_urls):
        wanted = {"open": "published", "closed": "unpublished"}
        return [
            {
                "listing_id": listed,
                "listing_status": self.listings[listed]["status"],
                "registry_url": url,
            }
            for (listed, url), record in sorted(self.records.items())
            if url in registry_urls
            and self.listings[listed]["status"] in wanted
            and record["status"] != wanted[self.listings[listed]["status"]]
        ]


@dataclass
class Request:
    """One request a registry double received."""

    operation: str
    url: str
    #: The document published, or the status set.
    body: object
    #: Each record's status and accepted payload as the request arrived.
    records: dict


class Registries:
    """``failing`` names (operation, url) pairs a registry refuses, and
    ``losing`` the operations whose answer never arrives. ``hold`` names one
    operation whose next request waits until ``release``."""

    def __init__(self, repository, *, urls=(A,), locks=None):
        self.urls = urls
        self.repository = repository
        self.locks = locks
        self.requests: list[Request] = []
        self.failing: set[tuple[str, str]] = set()
        self.losing: set[str] = set()
        self.hold: str | None = None
        self.held = asyncio.Event()
        self.release = asyncio.Event()
        self.published_listings: tuple = ()
        #: One entry per request whose sender held no state lock.
        self.unlocked: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def sent(self):
        return [(request.operation, request.url) for request in self.requests]

    async def _answer(self, operation, listing_id, payloads, body):
        if self.locks is not None:
            # A task takes one state lock at a time, so taking it here is
            # refused if the sender still holds it.
            try:
                async with self.locks.state(listing_id):
                    self.unlocked.append(operation)
            except RuntimeError:
                pass
        results = []
        for url, request in payloads.items():
            self.requests.append(
                Request(
                    operation,
                    url,
                    deepcopy(body(request)),
                    {
                        key: (record["status"], record["published_payload"])
                        for key, record in self.repository.records.items()
                    },
                )
            )
        if self.hold == operation:
            self.hold = None
            self.held.set()
            await asyncio.wait_for(self.release.wait(), BOUND)
        if operation in self.losing:
            raise TimeoutError(f"no answer to {operation}")
        for url, request in payloads.items():
            ok = (operation, url) not in self.failing
            result = {
                "registry_url": url,
                "success": ok,
                "response": {"ok": True} if ok else None,
                "error": None if ok else "refused",
            }
            if operation == "publish":
                result["payload"] = dict(request)
            results.append(result)
        return results

    async def publish_listing_per_registry(self, *, payloads):
        listing_id = next(iter(payloads.values()))["listing_id"]
        return await self._answer("publish", listing_id, payloads, dict)

    async def update_listing_per_registry(self, *, listing_id, payloads):
        status = next(iter(payloads.values()))["status"]
        return await self._answer(
            status, listing_id, payloads, lambda request: request["status"]
        )

    async def list_publisher_listings_per_registry(self, publisher):
        return [
            _Read(url, self.published_listings)
            for url in self.urls
        ]


@dataclass
class _Read:
    registry_url: str
    listings: tuple


class Hooks:
    def __init__(self):
        #: Set once a candidate is validated, the last step before a publisher
        #: waits for its turn.
        self.validated = asyncio.Event()

    def validate_candidate(self, candidate):
        self.validated.set()

    async def binding_for_listing(self, listing_id):
        return BINDING

    async def publication_candidate(self, stored):
        return PublicationCandidate(stored["listing_id"], BINDING, dict(stored))

    def registry_publisher(self):
        return "seller"

    def served_offering_modes(self):
        return ("vm",)


def runtime(repository, registries, *, locks: ListingLocks | None, **kwargs):
    return PublicationRuntime(
        repository=repository,
        hooks=kwargs.pop("hooks", None) or Hooks(),
        enabled=True,
        registry_urls=registries.urls,
        registry_client_factory=lambda: registries,
        listing_request_factory=dict,
        update_listing_request_factory=lambda *, updates: dict(updates),
        storefront_url=STOREFRONT,
        operator_sends=locks,
        **kwargs,
    )


def candidate(repository, listing_id="listing-1"):
    return PublicationCandidate(
        listing_id, BINDING, dict(repository.listings[listing_id])
    )
