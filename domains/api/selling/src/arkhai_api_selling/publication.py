"""Publishing quota-backed listings and reconciling them with their quota authorities."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

from market_capacity_publication import (
    BoundListing,
    CapacityBindingError,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
    RegistrySweep,
)
from market_identity import Identity
from registry_client import ListingRequest, UpdateListingRequest

from arkhai_api_selling.capacity import QuotaCapacity
from arkhai_api_selling.contributions import SellingContributions
from arkhai_api_selling.issuance import decode_stored
from arkhai_api_selling.pricing import domain_listing_resource
from arkhai_api_selling.quota_listing import (
    build_listing_source_check,
    listing_binding,
    listing_source,
)

logger = logging.getLogger(__name__)

#: The bound pool declares a backing other than the listing's.
BACKING_CHANGED = "backing_changed"

#: A resumed listing records no settlement term, so no registry is told of it.
WITHHELD = "withheld"

LISTING_PAGE = 200



class ResumeRefused(Exception):
    """A resume the listing's source does not allow; nothing was written.

    ``confirmed`` is whether the source was read: unset, it could not be, and
    a later resume may succeed.
    """

    def __init__(self, *, confirmed: bool, reason: str) -> None:
        super().__init__(reason)
        self.confirmed = confirmed
        self.reason = reason


class PublicationRefused(CapacityBindingError):
    """A domain's publication guard refuses the listing."""


def publication_refusal(
    contributions: SellingContributions, listing_resource: Mapping[str, Any]
) -> str | None:
    """The first of the domain's publication guards to refuse ``listing_resource``, or None."""
    for guard in contributions.publication_guards:
        reason = guard(listing_resource)
        if reason is not None:
            return reason
    return None


@dataclass(frozen=True)
class RegistryPublication:
    """Where and whether the storefront publishes, as configured when a pass runs."""

    enabled: bool
    registry_urls: tuple[str, ...]
    storefront_url: str
    client_factory: Callable[[], Any]
    # The principal the storefront publishes under at every registry.
    publisher: Callable[[], Identity]


def records_settlement_terms(listing: Mapping[str, Any]) -> bool:
    """Whether a stored listing records a settlement option or an accepted escrow."""
    return any(
        decode_stored(listing.get(name)) for name in ("settlement_options", "accepted_escrows")
    )


async def publication_candidate(
    contributions: SellingContributions, db: Any, row: Mapping[str, Any]
) -> PublicationCandidate[dict[str, Any]]:
    """The stored listing ``row`` as the storefront publishes it, with its durable binding."""
    listing_id = str(row.get("listing_id") or "")
    binding = await listing_binding(db, listing_id)
    if binding is None:
        raise CapacityBindingError(
            f"{contributions.refusal_noun} listing has no durable capacity binding"
        )
    return PublicationCandidate(str(row["listing_id"]), binding, dict(row))


class QuotaPublicationHooks:
    def __init__(
        self,
        contributions: SellingContributions,
        db: Any,
        *,
        publisher: Callable[[], Identity],
    ) -> None:
        self._contributions = contributions
        self._db = db
        self._publisher = publisher

    def validate_candidate(self, candidate: PublicationCandidate[dict[str, Any]]) -> None:
        noun = self._contributions.refusal_noun
        resource = domain_listing_resource(
            self._contributions, candidate.payload.get("listing_resource")
        )
        if resource is None:
            raise CapacityBindingError(f"{noun} listing_resource is not the domain's")
        if self._contributions.offering_mode != candidate.binding.offering_mode:
            raise CapacityBindingError(f"{noun} listing_resource mode differs from binding")
        reason = publication_refusal(self._contributions, resource)
        if reason is not None:
            raise PublicationRefused(reason)
        if not records_settlement_terms(candidate.payload):
            raise PublicationRefused(
                f"{noun} listing records neither a settlement option nor an accepted escrow"
            )

    async def binding_for_listing(self, listing_id: str) -> PublicationBinding | None:
        return await listing_binding(self._db, listing_id)

    async def publication_candidate(
        self, listing: dict[str, Any]
    ) -> PublicationCandidate[dict[str, Any]]:
        return await publication_candidate(self._contributions, self._db, listing)

    def registry_publisher(self) -> Identity:
        return self._publisher()

    def served_offering_modes(self) -> Collection[str]:
        return (self._contributions.offering_mode,)


async def all_listings(db: Any, *, status: str) -> list[dict[str, Any]]:
    """Every listing with ``status``, each read once.

    Pages run over every status by the store's keyset, which no write changes, so a
    pass that changes statuses while reading neither repeats nor skips a listing.
    """
    rows: list[dict[str, Any]] = []
    before: tuple[str, str] | None = None
    while True:
        page = await db.list_listings(limit=LISTING_PAGE, before=before)
        rows.extend(page)
        if len(page) < LISTING_PAGE:
            break
        before = (page[-1]["created_at"], page[-1]["listing_id"])
    return [row for row in rows if row.get("status") == status]


class QuotaPublication:
    """Publication, closure, and reconciliation of one storefront's quota-backed listings."""

    def __init__(
        self,
        contributions: SellingContributions,
        *,
        capacity: QuotaCapacity,
        registry: Callable[[], RegistryPublication],
    ) -> None:
        self._contributions = contributions
        self._capacity = capacity
        self._registry = registry
        # The check an acceptance runs, over the same capacity client.
        self._source_check = build_listing_source_check(
            contributions, lambda repository: capacity.client(lambda: repository)
        )

    def runtime(self, db: Any) -> PublicationRuntime[dict[str, Any]]:
        registry = self._registry()
        return PublicationRuntime(
            repository=db,
            hooks=QuotaPublicationHooks(
                self._contributions, db, publisher=registry.publisher
            ),
            enabled=registry.enabled,
            registry_urls=registry.registry_urls,
            registry_client_factory=registry.client_factory,
            listing_request_factory=ListingRequest,
            update_listing_request_factory=UpdateListingRequest,
            storefront_url=registry.storefront_url,
        )

    def refusal(self, listing: Mapping[str, Any]) -> str | None:
        """Why the domain's publication guards refuse a stored listing, or None."""
        resource = domain_listing_resource(self._contributions, listing.get("listing_resource"))
        return None if resource is None else publication_refusal(self._contributions, resource)

    async def publish(self, db: Any, listing: Mapping[str, Any]) -> dict[str, Any]:
        return await self.runtime(db).publish(
            await publication_candidate(self._contributions, db, listing)
        )

    async def bound_before_routes(self, db: Any, listing_id: str) -> bool:
        """Whether the listing was bound before its domain derived listings from routes."""
        if self._contributions.route_publication is None:
            return False
        source = await listing_source(db, listing_id)
        return source is not None and not source.derived_from_route

    async def resume(self, db: Any, listing: Mapping[str, Any]) -> dict[str, Any]:
        """Publish a listing its seller resumes, or refuse and write nothing.

        The source check an acceptance runs decides before any write. Where
        it supports the listing, the seller's close and the pause are cleared
        and the listing is published. Where it cannot confirm the source, or
        answers that the source does not support the listing, the resume is
        refused with ``ResumeRefused`` and the listing stays as its seller
        left it. A listing recording neither a settlement option nor an
        accepted escrow is opened and withheld from every registry. A registry
        that fails after the listing is opened leaves it open, for convergence
        to repair.
        """
        listing_id = str(listing["listing_id"])
        closed = listing.get("status") == "closed"
        if not records_settlement_terms(listing):
            await db.set_listing_paused(listing_id=listing_id, paused=False)
            if closed:
                await db.update_listing(listing_id=listing_id, status="open", reopened_by="seller")
            return {"status": WITHHELD}
        verdict = await self._source_check(db, listing_id)
        if verdict.outcome != "matches":
            raise ResumeRefused(
                confirmed=verdict.outcome != "unverifiable", reason=verdict.reason or verdict.outcome
            )
        candidate = await publication_candidate(self._contributions, db, listing)
        QuotaPublicationHooks(
            self._contributions, db, publisher=self._registry().publisher
        ).validate_candidate(candidate)
        await db.set_listing_paused(listing_id=listing_id, paused=False)
        if closed:
            return await self.runtime(db).reopen(candidate, reopened_by="seller")
        return await self.runtime(db).publish(candidate)

    async def close(self, db: Any, listing_id: Any) -> dict[str, Any]:
        """Close the listing as its seller."""
        if not isinstance(listing_id, str) or not listing_id.strip():
            return {"status": "error", "message": "Missing listing_id for close_listing"}
        binding = await listing_binding(db, listing_id)
        if binding is None:
            raise CapacityBindingError(
                f"{self._contributions.refusal_noun} listing has no durable capacity binding"
            )
        return await self.runtime(db).close(BoundListing(listing_id, binding), closed_by="seller")

    async def converge(self, db: Any) -> dict[str, tuple[str, ...]]:
        """Repair every registry that missed a publish, close, or reopen.

        An open listing is republished as its publication candidate; one the
        publication hook refuses now is never republished and is reported
        unrepaired. The report reads the store after the repairs, so it holds
        what is still diverged, however it was repaired.
        """
        return await self.runtime(db).converge()

    async def retire_unheld(self, db: Any) -> RegistrySweep:
        """Close at each registry the open listings of this offering mode the storefront does not hold open.

        Nothing is kept of a pass but its log lines: a registry that could not
        be read, or a close a registry refused, is found again by a later pass.
        """
        sweep = await self.runtime(db).retire_unheld()
        for url in sweep.unreachable:
            logger.warning(
                "[REGISTRY] could not read open listings at %s; sweeping it next pass", url
            )
        for close in sweep.closes:
            if close.status == "failed":
                logger.warning(
                    "[REGISTRY] could not close listing %s, which the storefront does "
                    "not hold, at %s: %s",
                    close.listing_id,
                    close.registry_url,
                    close.error,
                )
            else:
                logger.info(
                    "[REGISTRY] closed listing %s at %s: the storefront does not hold it",
                    close.listing_id,
                    close.registry_url,
                )
        return sweep
