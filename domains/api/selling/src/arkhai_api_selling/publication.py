"""Publishing quota-backed listings and reconciling them with their quota authorities."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

from market_capacity_publication import (
    BoundListing,
    CapacityBindingError,
    CapacityReconcileContext,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
    ReconciliationPlan,
    RegistrySweep,
    backing_changed,
)
from market_identity import Identity
from registry_client import ListingRequest, UpdateListingRequest

from arkhai_api_selling.capacity import QuotaCapacity, Reconcile, SQLiteClientFactory
from arkhai_api_selling.contributions import SellingContributions
from arkhai_api_selling.issuance import decode_stored
from arkhai_api_selling.pricing import domain_listing_resource
from arkhai_api_selling.quota_listing import (
    BoundQuotaSource,
    QuotaListingSource,
    QuotaPool,
    BOUND_BEFORE_ROUTES,
    QuotaPoolUnavailable,
    QuotaPoolUnresolvable,
    ROUTE_UNREADABLE,
    ROUTE_WITHDRAWN,
    build_listing_source_check,
    listing_binding,
    listing_source,
    quota_pool,
    reopenable_listing_ids,
    route_source_verdict,
    stale_open_listing_ids,
)

logger = logging.getLogger(__name__)

#: The listing's bound pool, its declarations, or its route's served facts
#: could not be read; nothing about its source is known.
SOURCE_UNCONFIRMED = "source_unconfirmed"
#: The bound pool does not hold, enable, or advertise the listing's resource, or
#: the listing's route is withdrawn, or the listing was bound before routes.
SOURCE_MISMATCH = "source_mismatch"
#: The bound pool declares a backing other than the listing's.
BACKING_CHANGED = "backing_changed"

#: A resumed listing records no settlement term, so no registry is told of it.
WITHHELD = "withheld"

LISTING_PAGE = 200

_CONSUMING = frozenset({"reserved", "committed", "lease_truncated"})
_MIXED = frozenset({"capacity_changed"})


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

    async def _sources(
        self, db: Any, rows: list[dict[str, Any]]
    ) -> tuple[list[QuotaListingSource], dict[str, BoundQuotaSource]]:
        """Each listing's status and durable binding, read for reconciliation."""
        sources: list[QuotaListingSource] = []
        bound: dict[str, BoundQuotaSource] = {}
        for row in rows:
            listing_id = str(row.get("listing_id") or "")
            source = await listing_source(db, listing_id)
            if source is None:
                raise CapacityBindingError(
                    f"{self._contributions.refusal_noun} listing has no durable capacity binding"
                )
            bound[listing_id] = source
            sources.append(
                QuotaListingSource(
                    listing_id=listing_id,
                    status=str(row.get("status") or ""),
                    closed_by=row.get("closed_by"),
                    site_id=source.binding.site_id,
                    resource_id=source.binding.source_id,
                )
            )
        return sources, bound

    async def close_after_capacity_change(self, db: Any, availability: dict) -> list[str]:
        sources, bound = await self._sources(db, await all_listings(db, status="open"))
        ids = stale_open_listing_ids(
            sources,
            availability=availability,
            judge=lambda source, available: bound[source.listing_id].binding.backing.judge(
                lambda: None, available
            ),
        )
        if ids:
            # A listing whose pool's declarations do not resolve is held, exhausted or not.
            pools = await self._bound_pools({listing_id: bound[listing_id] for listing_id in ids}, db)
            ids = [
                listing_id
                for listing_id in ids
                if not isinstance(pools[listing_id], QuotaPoolUnresolvable)
            ]
        plan = ReconciliationPlan(
            close=tuple(BoundListing(listing_id, bound[listing_id].binding) for listing_id in ids)
        )
        result = await self.runtime(db).reconcile(plan)
        return list(result["closed"])

    async def _bound_pools(
        self, bound: dict[str, BoundQuotaSource], db: Any
    ) -> dict[str, QuotaPool | QuotaPoolUnavailable | None]:
        """Each listing's bound pool as its site declares it now.

        ``None`` where the site, or the route's served facts, cannot be read,
        and for a listing bound before routes; a ``QuotaPoolUnresolvable``
        where the pool's declarations do not resolve, which confirms nothing
        either; any other ``QuotaPoolUnavailable`` where the pool, or the
        listing's route, does not support the listing.
        """
        capacity = self._capacity.runtime(lambda: db)
        pools_by_site: dict[str, list[dict[str, Any]] | None] = {}
        pools: dict[str, QuotaPool | QuotaPoolUnavailable | None] = {}
        for listing_id, source in bound.items():
            binding = source.binding
            if binding.site_id not in pools_by_site:
                try:
                    projection = await capacity.site_client(
                        binding.site_id
                    ).resource_pool_projection()
                    pools_by_site[binding.site_id] = list(projection["resource_pools"])
                except Exception:  # noqa: BLE001 - an unreadable site confirms nothing
                    pools_by_site[binding.site_id] = None
            site_pools = pools_by_site[binding.site_id]
            if site_pools is None:
                pools[listing_id] = None
                continue
            route = route_source_verdict(self._contributions, site_pools, source)
            if route is not None and route.reason == ROUTE_WITHDRAWN:
                # A withdrawn route closes its listing whatever its pool declares.
                pools[listing_id] = QuotaPoolUnavailable(route.detail)
                continue
            try:
                pool = quota_pool(
                    self._contributions,
                    site_pools,
                    resource_id=binding.source_id,
                    pool_id=source.pool_id,
                )
            except QuotaPoolUnresolvable as exc:
                # Declarations that cannot be read confirm nothing.
                pools[listing_id] = exc
                continue
            except QuotaPoolUnavailable as exc:
                pools[listing_id] = exc
                continue
            if route is None:
                pools[listing_id] = pool
            elif route.reason in (ROUTE_UNREADABLE, BOUND_BEFORE_ROUTES):
                # A listing bound before routes is closed by the derivation
                # cycle alone, once its seller's state is carried.
                pools[listing_id] = None
            else:
                pools[listing_id] = QuotaPoolUnavailable(route.detail)
        return pools

    async def close_on_source_mismatch(self, db: Any) -> list[str]:
        """Close every open listing its bound pool definitely does not support; an unreadable site closes nothing."""
        _sources, bound = await self._sources(db, await all_listings(db, status="open"))
        if not bound:
            return []
        pools = await self._bound_pools(bound, db)
        plan = ReconciliationPlan(
            close=tuple(
                BoundListing(listing_id, source.binding)
                for listing_id, source in bound.items()
                if _source_problem(source, pools[listing_id])
                in (SOURCE_MISMATCH, BACKING_CHANGED)
            )
        )
        if not plan.close:
            return []
        result = await self.runtime(db).reconcile(plan)
        return list(result["closed"])

    async def reopen_after_capacity_change(self, db: Any, availability: dict) -> list[str]:
        sources, bound = await self._sources(db, await all_listings(db, status="closed"))
        if availability is None or not sources:
            return []
        pools = await self._bound_pools(bound, db)

        def declared(listing_id: str) -> str | None:
            # A listing reopens only while its bound pool is known to support it.
            return _source_problem(bound[listing_id], pools[listing_id])

        ids = reopenable_listing_ids(
            sources,
            availability=availability,
            judge=lambda source, available: bound[source.listing_id].binding.backing.judge(
                lambda: declared(source.listing_id), available
            ),
        )
        candidates = []
        for listing_id in ids:
            row = await db.load_listing(listing_id=listing_id)
            if row is not None and self.refusal(row) is None and records_settlement_terms(row):
                candidates.append(await publication_candidate(self._contributions, db, row))
        result = await self.runtime(db).reconcile(ReconciliationPlan(reopen=tuple(candidates)))
        return list(result["reopened"])

    def reconciler(self, sqlite_client_factory: SQLiteClientFactory) -> Reconcile:
        """The pass each capacity event, or a resync, runs."""

        async def reconcile(context: CapacityReconcileContext) -> None:
            delta = context.delta
            db = sqlite_client_factory()
            # Every pass: a pool move changes no capacity and arrives as a release.
            await self.close_on_source_mismatch(db)
            if delta is None or delta.kind in _CONSUMING or delta.kind in _MIXED:
                await self.close_after_capacity_change(db, dict(context.availability))
            if delta is None or delta.kind == "released" or delta.kind in _MIXED:
                await self.reopen_after_capacity_change(db, dict(context.availability))
            await self.converge(db)
            # After convergence, so a listing it repairs is not also swept.
            await self.retire_unheld(db)

        return reconcile


def _source_problem(
    source: BoundQuotaSource, pool: QuotaPool | QuotaPoolUnavailable | None
) -> str | None:
    """Why ``source`` does not match its bound pool, or ``None``; a changed backing always mismatches."""
    if pool is None or isinstance(pool, QuotaPoolUnresolvable):
        return SOURCE_UNCONFIRMED
    if isinstance(pool, QuotaPoolUnavailable):
        return SOURCE_MISMATCH
    if backing_changed(source.binding, pool.declaration.backing):
        return BACKING_CHANGED
    return None
