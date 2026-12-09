"""Deriving a storefront's listings from its authority's routes and its own offers.

One cycle reads every configured site's resource-pool projection from the held
projection state, fetching no site, and its availability from the authority.
Each enabled route carrying the domain's publication view, whose service
identity an offer names, is one candidate: what is served from the view, the
commercial terms from the offer. A candidate is published, refreshed, or
reopened; a listing whose route is withdrawn, whose offer is gone, or whose
backed route is exhausted closes; a listing bound before routes closes and is
never reopened. A site whose refresh failed keeps deriving from its last
complete generation. Nothing closes or reopens at a site never loaded, or
while the authority's availability cannot be read. A listing whose
offer, or whose route's served facts, cannot be read is held as it is. Every
cycle ends by converging the registries on each listing's local status.

A cycle publishes no listing its seller closed, and none paused before any
registry held it; an open, paused listing is not republished. Their stored
terms are kept current, so a resume publishes what a cycle would.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, TypeVar

from core_storefront.publication_runner import (
    REOPEN_UNCHANGED,
    NoSettlementOption,
    PublicationPayload,
)
from core_storefront.publication_sources import PublicationSource
from core_storefront.site_projections import ProjectionState
from core_storefront.sqlite_client import SellerClosedListingError, store_timestamp
from market_capacity_publication import (
    RESOURCE_POOL,
    BoundListing,
    PublicationCycleDriver,
    PublicationCycleReport,
    ReconciliationPlan,
    RefusedCandidates,
    SiteDerivationLog,
    SiteProjectionState,
    backing_changed,
    converge_registries,
    retire_unheld_listings,
)
from market_core import MarketDomainContract
from market_identity import Identity

from arkhai_api_selling.capacity import Reconcile, SQLiteClientFactory
from arkhai_api_selling.carryover import (
    CarryOverReport,
    EarlierListing,
    NoSuccessor,
    Successor,
    carry_over_seller_state,
    recorded_service_name,
)
from arkhai_api_selling.contributions import RouteSource, SellingContributions
from arkhai_api_selling.issuance import decode_stored, issuance_subject
from arkhai_api_selling.offers import OFFER_DUPLICATE, OFFER_UNREADABLE, Offers
from arkhai_api_selling.pricing import domain_listing_resource
from arkhai_api_selling.publication import (
    BACKING_CHANGED,
    QuotaPublication,
    all_listings,
    publication_candidate,
    publication_refusal,
)
from arkhai_api_selling.quota_listing import (
    BOUND_BEFORE_ROUTES,
    ROUTE_UNREADABLE,
    ROUTE_WITHDRAWN,
    BoundQuotaSource,
    ProjectedRoute,
    QuotaPoolUnavailable,
    QuotaPoolUnresolvable,
    listing_source,
    prepare_route_listing_binding,
    projected_routes,
    quota_pool,
    route_derivation_key,
    route_source_verdict,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

SettlementTerms = Callable[[Mapping[str, Any]], Awaitable[PublicationPayload]]
"""Builds a candidate's settlement terms from its offer and pool.

Raises ``NoSettlementOption`` where the candidate could publish none.
"""

Availability = Callable[[], Awaitable[Mapping[tuple[str, str], int]]]
"""Reads each quota resource's available units from the authority, keyed by site and resource."""

#: The site holds no generation of its projection, so nothing is known of its routes.
SITE_PROJECTION_UNKNOWN = "site_projection_unknown"
#: The authority's availability could not be read.
AVAILABILITY_UNKNOWN = "availability_unknown"
#: The route's pool is disabled, or does not advertise the offering mode.
POOL_UNAVAILABLE = "pool_unavailable"
#: The route's pool's declarations do not resolve.
POOL_UNRESOLVABLE = "pool_unresolvable"
#: The domain's mapping, schema, or guards refuse the listing the route and offer yield.
LISTING_UNBUILDABLE = "listing_unbuildable"
#: No offer names the listing's service identity.
OFFER_WITHDRAWN = "offer_withdrawn"
#: The listing's backed route has no available unit.
UNAVAILABLE = "unavailable"
#: The site could not build the route's publication view.
VIEW_UNBUILDABLE = "publication_view_unbuildable"

NO_ROUTE = "no route is registered for its resource"
OTHER_SERVICE = "its route serves another service"
NO_OFFER = "no offer names its service"

_TERMS = ("accepted_escrows", "settlement_options", "demands")
_HELD_STATES = (ProjectionState.loaded, ProjectionState.stale)


def _source_of(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "site_id": candidate.get("site_id"),
        "pool_id": candidate.get("pool_id"),
        "resource_id": candidate.get("resource_id"),
    }


def _plain(value: Any) -> Any:
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else value


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


class ListingDerivation:
    """A storefront's derivation of listings from routes; each collaborator is read when a cycle runs."""

    def __init__(
        self,
        contributions: SellingContributions,
        *,
        domain: Callable[[], MarketDomainContract],
        publication: QuotaPublication,
        projections: Callable[[], SiteProjectionState],
        site_ids: Callable[[], Sequence[str]],
        offers: Callable[[], Offers],
        settlement_terms: SettlementTerms,
        availability: Availability,
        seller_principal: Callable[[], Identity],
        storefront_url: Callable[[], str],
        stage_event: Callable[..., Any],
        derivation_log: SiteDerivationLog | None = None,
    ) -> None:
        if contributions.route_publication is None:
            raise ValueError("the domain contributes no route publication to derive listings from")
        self._contributions = contributions
        self._domain = domain
        self._publication = publication
        self._projections = projections
        self._site_ids = site_ids
        self._offers = offers
        self._settlement_terms = settlement_terms
        self._availability = availability
        self._seller_principal = seller_principal
        self._storefront_url = storefront_url
        self._stage_event = stage_event
        self._derivation_log = derivation_log
        self._carry_over = CarryOverReport()

    def _cycle(self, db: Any) -> _Cycle:
        return _Cycle(
            self._contributions,
            db,
            domain=self._domain(),
            publication=self._publication,
            projections=self._projections(),
            site_ids=tuple(self._site_ids()),
            offers=self._offers(),
            settlement_terms=self._settlement_terms,
            seller_principal=self._seller_principal(),
            storefront_url=self._storefront_url(),
            stage_event=self._stage_event,
        )

    def _record_carry_over(self, report: CarryOverReport) -> None:
        """Keep the cycle's carry-over, logging each listing with no successor once."""
        for listing_id, reason in sorted(report.not_carried.items()):
            if self._carry_over.not_carried.get(listing_id) != reason:
                logger.warning(
                    "[CARRY-OVER] listing %s bound before routes has no successor: %s",
                    listing_id,
                    reason,
                )
        self._carry_over = report

    def carry_over_report(self) -> dict[str, Any]:
        """The latest carry-over's outcome, for the storefront's status."""
        return self._carry_over.as_dict()

    async def run(
        self, db: Any, *, availability: Mapping[tuple[str, str], int] | None = None
    ) -> dict[str, Any]:
        """One derivation cycle over the held projections; ``availability`` is read where not given."""
        cycle = self._cycle(db)
        if availability is None:
            try:
                availability = await self._availability()
            except Exception as exc:  # noqa: BLE001 - an unread authority decides nothing
                for site_id in cycle.site_ids:
                    cycle.report.record(
                        "hold", site_id=site_id, reason=AVAILABILITY_UNKNOWN, error=str(exc)
                    )
        if availability is not None:
            cycle.derive(availability)
            self._record_carry_over(await cycle.carry_over())
            await cycle.publish()
        if self._derivation_log is not None:
            self._derivation_log.record(
                self._contributions.contribution_id, cycle.report, cycle.site_ids
            )
        runtime = self._publication.runtime(db)
        await converge_registries(runtime, cycle.report)
        await retire_unheld_listings(runtime, cycle.report)
        return cycle.report.as_dict()

    async def step(self, db: Any) -> dict[str, Any]:
        """Poll every site's projections, then run one cycle."""
        await self._projections().poll_once()
        return await self.run(db)

    def reconciler(self, sqlite_client_factory: SQLiteClientFactory) -> Reconcile:
        """The pass each capacity event, or a resync, runs: one cycle on the event's availability."""

        async def reconcile(context: Any) -> None:
            await self.run(sqlite_client_factory(), availability=dict(context.availability))

        return reconcile


class _Cycle:
    """One cycle's state: what it derived from the held projections, and its report."""

    def __init__(
        self,
        contributions: SellingContributions,
        db: Any,
        *,
        domain: MarketDomainContract,
        publication: QuotaPublication,
        projections: SiteProjectionState,
        site_ids: tuple[str, ...],
        offers: Offers,
        settlement_terms: SettlementTerms,
        seller_principal: Identity,
        storefront_url: str,
        stage_event: Callable[..., Any],
    ) -> None:
        self._contributions = contributions
        self._route_publication = contributions.route_publication
        self._db = db
        self._domain = domain
        self._publication = publication
        self._runtime = publication.runtime(db)
        self._offers = offers
        self._settlement_terms = settlement_terms
        self._seller_principal = seller_principal
        self._storefront_url = storefront_url
        self._stage_event = stage_event
        self.site_ids = site_ids
        self.report = PublicationCycleReport()
        self._driver = PublicationCycleDriver()
        # Every site's held generation is read together, so one cycle reads one
        # generation of each. A site whose refresh failed keeps its last
        # complete generation; one never loaded decides nothing.
        self._pools: dict[str, list[dict[str, Any]]] = {}
        for site_id in site_ids:
            view = projections.view(site_id, RESOURCE_POOL)
            if view.value is not None and view.state in _HELD_STATES:
                self._pools[site_id] = list(view.value)
            else:
                self.report.record(
                    "hold",
                    site_id=site_id,
                    reason=SITE_PROJECTION_UNKNOWN,
                    **({"error": view.last_error} if view.last_error else {}),
                )
        self._routes: dict[tuple[str, str], ProjectedRoute] = {}
        self._candidates: dict[str, dict[str, Any]] = {}
        self._unbuildable: set[str] = set()
        self._unresolvable: set[tuple[str, str]] = set()
        self._pending: dict[int, dict[str, Any]] = {}
        self._refusals = RefusedCandidates(
            self.report,
            call=self._await,
            listings=db,
            derivation_key=lambda candidate: str(candidate["derivation_key"]),
            derivation_source=_source_of,
            reconciliation_close=self._reconciliation_close,
        )

    def _await(self, awaitable: Awaitable[T]) -> T:
        return self._driver.call(awaitable)

    def _key(self, site_id: str, pool_id: str, resource_id: str, identity: str) -> str:
        return route_derivation_key(
            self._contributions,
            self._domain,
            site_id=site_id,
            pool_id=pool_id,
            resource_id=resource_id,
            service_identity=identity,
        )

    # -- derivation ------------------------------------------------------

    def derive(self, availability: Mapping[tuple[str, str], int]) -> None:
        """Read each loaded site's routes and join them with the offers into candidates."""
        for site_id in sorted(self._pools):
            for route in projected_routes(self._route_publication, self._pools[site_id]):
                self._routes[(site_id, route.resource_id)] = route
                if route.view_problems:
                    self.report.record(
                        "report",
                        site_id=site_id,
                        pool_id=route.pool_id,
                        resource_id=route.resource_id,
                        reason=VIEW_UNBUILDABLE,
                        problems=list(route.view_problems),
                    )
                if route.publishable:
                    self._derive_route(site_id, route, availability)

    def _derive_route(
        self, site_id: str, route: ProjectedRoute, availability: Mapping[tuple[str, str], int]
    ) -> None:
        identity = str(route.service_identity)
        source = {"site_id": site_id, "pool_id": route.pool_id, "resource_id": route.resource_id}
        try:
            pool = quota_pool(
                self._contributions,
                self._pools[site_id],
                resource_id=route.resource_id,
                pool_id=route.pool_id,
            )
        except QuotaPoolUnresolvable as exc:
            self._unresolvable.add((site_id, route.resource_id))
            self.report.record("refuse", **source, reason=POOL_UNRESOLVABLE, error=str(exc))
            return
        except QuotaPoolUnavailable as exc:
            self.report.record("refuse", **source, reason=POOL_UNAVAILABLE, error=str(exc))
            return
        for duplicate in self._offers.duplicates(identity):
            self.report.record("refuse", **source, reason=OFFER_DUPLICATE, error=duplicate.detail)
        offer = self._offers.offer(identity)
        if offer is None:
            # A route no offer names publishes nothing, and is no refusal.
            for problem in self._offers.refused(identity):
                self.report.record("refuse", **source, reason=problem.reason, error=problem.detail)
            if self._offers.unattributed:
                self.report.record("hold", **source, reason=OFFER_UNREADABLE)
            return
        key = self._key(site_id, route.pool_id, route.resource_id, identity)
        try:
            listing_resource = self._listing_resource(site_id, route, offer.terms)
        except Exception as exc:  # noqa: BLE001 - whatever the domain's mapping refuses
            self._unbuildable.add(key)
            self.report.record("refuse", **source, reason=LISTING_UNBUILDABLE, error=str(exc))
            return

        def exhausted() -> str | None:
            units = availability.get((site_id, route.resource_id))
            return UNAVAILABLE if units is None or units < 1 else None

        self._candidates[key] = {
            **source,
            "service_identity": identity,
            "offer": offer,
            "pool": pool,
            "listing_resource": listing_resource,
            "derivation_key": key,
            "available": pool.declaration.backing.judge(lambda: None, exhausted) is None,
        }

    def _listing_resource(
        self, site_id: str, route: ProjectedRoute, terms: Mapping[str, Any]
    ) -> dict[str, Any]:
        """The listing the route's view and the offer's terms yield, as the domain's schema reads it."""
        mapped = self._route_publication.listing_resource(
            dict(route.view or {}),
            dict(terms),
            RouteSource(
                site_id=site_id,
                pool_id=route.pool_id,
                resource_id=route.resource_id,
                offering_mode=self._contributions.offering_mode,
            ),
        )
        resource = domain_listing_resource(self._contributions, mapped)
        if resource is None:
            raise ValueError("the derived listing_resource is not the domain's")
        reason = publication_refusal(self._contributions, resource)
        if reason is not None:
            raise ValueError(reason)
        subject = issuance_subject(self._contributions, resource)
        if subject.resource_id != route.resource_id or subject.service != route.service_identity:
            raise ValueError("the derived listing names another service or resource than its route")
        return resource

    # -- carry-over ------------------------------------------------------

    def _successor(self, listing: EarlierListing) -> Successor | NoSuccessor:
        route = self._routes.get((listing.site_id, listing.resource_id))
        if route is not None and route.enabled and route.view_problems:
            return NoSuccessor(ROUTE_UNREADABLE, held=True)
        if route is None or not route.publishable:
            return NoSuccessor(NO_ROUTE)
        if (listing.site_id, route.resource_id) in self._unresolvable:
            return NoSuccessor(POOL_UNRESOLVABLE, held=True)
        identity = str(route.service_identity)
        if listing.service_name != identity:
            return NoSuccessor(OTHER_SERVICE)
        key = self._key(listing.site_id, route.pool_id, route.resource_id, identity)
        candidate = self._candidates.get(key)
        if candidate is not None:
            return Successor(
                pool=candidate["pool"],
                service_identity=identity,
                listing_resource=candidate["listing_resource"],
                derivation_key=key,
            )
        if key in self._unbuildable:
            return NoSuccessor(LISTING_UNBUILDABLE, held=True)
        if self._offers.unreadable(identity):
            return NoSuccessor(OFFER_UNREADABLE, held=True)
        return NoSuccessor(NO_OFFER if self._offers.offer(identity) is None else POOL_UNAVAILABLE)

    async def carry_over(self) -> CarryOverReport:
        return await carry_over_seller_state(
            self._contributions,
            self._db,
            domain=self._domain,
            resolve=self._successor,
            loaded_sites=frozenset(self._pools),
            seller_principal=self._seller_principal,
            storefront_url=self._storefront_url,
        )

    # -- publication -----------------------------------------------------

    async def publish(self) -> None:
        """Close what does not stand, then publish, refresh, or reopen each available candidate."""
        source = PublicationSource(
            name=self._contributions.contribution_id,
            open_keys=lambda _db_path: set(),
            close_stale=self._close_stale,
            available_candidates=lambda _db_path: [
                candidate for candidate in self._candidates.values() if candidate["available"]
            ],
            skip_keys=lambda _candidate: set(),
            listing_resource=lambda candidate: dict(candidate["listing_resource"]),
            record_published=lambda _db_path, _candidate, _listing_id: None,
            reopen_existing=self._reopen_existing,
            reopen_error_label="reconcile listing",
            close_candidate_listing=self._refusals.close_candidate_listing,
        )
        result = await self._driver.run(
            (source,),
            db_path=self._db.db_path,
            base_url=self._storefront_url,
            build_payload=self._build_payload,
            publish_listing=self._publish_listing,
            close_stale=True,
            skip_open=False,
        )
        for candidate, reason in result.failed:
            if not self._refusals.refused(candidate):
                logger.warning("derived candidate %s failed: %s", _source_of(candidate), reason)

    def _close_stale(self, _db_path: str, _base_url: str) -> list[str]:
        return self._await(self._close_unsupported())

    async def _close_unsupported(self) -> list[str]:
        """Close each open listing at a loaded site that its route, its offer, or its availability does not support."""
        reasons: dict[str, str] = {}
        for row in await all_listings(self._db, status="open"):
            listing_id = str(row.get("listing_id") or "")
            source = await listing_source(self._db, listing_id)
            if source is None or source.binding.site_id not in self._pools:
                continue
            reason = self._close_reason(source, row)
            if reason is not None:
                reasons[listing_id] = reason
        if not reasons:
            return []
        result = await self._reconciliation_close(list(reasons))
        for listing_id in result["closed"]:
            self.report.record("close", listing_id=listing_id, reason=reasons[listing_id])
        for listing_id in result["failed_closes"]:
            self.report.record("fail", listing_id=listing_id, reason="local_close_failed")
        return list(result["closed"])

    def _close_reason(self, source: BoundQuotaSource, row: Mapping[str, Any]) -> str | None:
        """Why an open listing closes this cycle, or None where it stands or is held."""
        site_id = source.binding.site_id
        pools = self._pools[site_id]
        resource_id = source.binding.source_id
        if not source.derived_from_route:
            # Held only while whether it has a successor cannot be told.
            outcome = self._successor(
                EarlierListing(
                    listing_id=str(row.get("listing_id")),
                    site_id=site_id,
                    resource_id=resource_id,
                    service_name=recorded_service_name(self._contributions, row),
                    status="open",
                    closed_by=None,
                    paused=bool(row.get("paused")),
                )
            )
            held = isinstance(outcome, NoSuccessor) and outcome.held
            return None if held else BOUND_BEFORE_ROUTES
        verdict = route_source_verdict(self._contributions, pools, source)
        if verdict is not None and verdict.reason == ROUTE_WITHDRAWN:
            # A withdrawn route closes its listing whatever its pool declares.
            return ROUTE_WITHDRAWN
        try:
            pool = quota_pool(
                self._contributions, pools, resource_id=resource_id, pool_id=source.pool_id
            )
        except QuotaPoolUnresolvable:
            return None
        except QuotaPoolUnavailable:
            return ROUTE_WITHDRAWN
        if backing_changed(source.binding, pool.declaration.backing):
            return BACKING_CHANGED
        if verdict is not None:
            return None if verdict.reason == ROUTE_UNREADABLE else verdict.reason
        identity = str(source.service_identity)
        if self._offers.offer(identity) is None:
            return None if self._offers.unreadable(identity) else OFFER_WITHDRAWN
        candidate = self._candidates.get(str(source.derivation_key))
        if candidate is not None and not candidate["available"]:
            return UNAVAILABLE
        return None

    async def _reconciliation_close(self, listing_ids: list[str]) -> dict[str, tuple[str, ...]]:
        bound: list[BoundListing] = []
        unpublished: list[str] = []
        for listing_id in listing_ids:
            source = await listing_source(self._db, listing_id)
            if source is None:
                raise RuntimeError(f"open listing {listing_id!r} has no binding")
            stored = await self._db.load_listing(listing_id=listing_id) or {}
            withheld = source.derived_from_route and stored.get("paused")
            if not withheld or await self._db.load_published_payloads(listing_id=listing_id):
                bound.append(BoundListing(listing_id, source.binding))
                continue
            # Paused before any registry accepted it, so none is told of its
            # close: a record of one would have a later pass publish it.
            await self._db.update_listing(
                listing_id=listing_id, status="closed", closed_by="reconciliation"
            )
            unpublished.append(listing_id)
        result = dict(await self._runtime.reconcile(ReconciliationPlan(close=tuple(bound))))
        result["closed"] = (*result["closed"], *unpublished)
        return result

    def _build_payload(
        self, _source: Any, candidate: dict[str, Any], listing_resource: dict[str, Any]
    ) -> PublicationPayload | NoSettlementOption | str:
        try:
            payload = self._await(self._settlement_terms(candidate))
        except Exception as exc:  # noqa: BLE001 - recorded under the candidate's site
            return self._refusals.refuse(candidate, exc)
        self._pending[id(listing_resource)] = candidate
        return payload

    def _terms(
        self,
        listing_resource: Mapping[str, Any],
        accepted_escrows: Sequence[Any],
        settlement_options: Sequence[Any],
        demands: Sequence[Any],
    ) -> dict[str, Any]:
        """The listing as the store records it, normalized by the domain's listing codec."""
        listing = self._domain.codecs.listing(
            {
                "listing_resource": dict(listing_resource),
                "accepted_escrows": list(accepted_escrows),
                "settlement_options": list(settlement_options),
                "demands": list(demands),
            }
        )
        return {
            "listing_resource": _plain(listing.listing_resource),
            **{name: [_plain(item) for item in getattr(listing, name)] for name in _TERMS},
        }

    def _publish_listing(
        self,
        listing_resource: dict[str, Any],
        accepted_escrows: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        _max_duration_seconds: int | None,
        *,
        settlement_options: list[dict[str, Any]] | None = None,
        publication_clauses: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        candidate = self._pending.pop(id(listing_resource))
        try:
            response = self._await(
                self._publish_new(
                    candidate,
                    self._terms(listing_resource, accepted_escrows, settlement_options or [], demands),
                )
            )
        except Exception as exc:
            self.report.record("fail", source=_source_of(candidate), reason=str(exc))
            raise
        self.report.record(
            "publish",
            listing_id=response.get("listing_id"),
            source=_source_of(candidate),
            status=response.get("status"),
        )
        return response

    async def _publish_new(
        self, candidate: Mapping[str, Any], terms: Mapping[str, Any]
    ) -> dict[str, Any]:
        listing_id = str(uuid.uuid4())
        now = store_timestamp()
        # Recorded with its binding before any registry is told of it.
        await self._db.upsert_listing_with_binding(
            binding=prepare_route_listing_binding(
                self._contributions,
                listing_id=listing_id,
                site_id=str(candidate["site_id"]),
                pool=candidate["pool"],
                resource_id=str(candidate["resource_id"]),
                service_identity=str(candidate["service_identity"]),
                domain=self._domain,
            ),
            status="open",
            created_at=now,
            updated_at=now,
            fulfillment_resource=None,
            max_duration_seconds=None,
            storefront_url=self._storefront_url,
            seller_principal=self._seller_principal,
            **terms,
        )
        self._stage_event(
            "discovery",
            "token_listing_created",
            listing_id=listing_id,
            resource_id=candidate["resource_id"],
            service_name=candidate["service_identity"],
        )
        row = await self._db.load_listing(listing_id=listing_id)
        published = await self._publication.publish(self._db, row or {})
        return {**published, "listing_id": listing_id}

    def _reopen_existing(
        self,
        _db_path: str,
        _base_url: str,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
        accepted_escrows: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        _max_duration_seconds: int | None,
        *,
        settlement_options: list[dict[str, Any]] | None = None,
        publication_clauses: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        try:
            result = self._await(
                self._reconcile_existing(
                    candidate,
                    self._terms(listing_resource, accepted_escrows, settlement_options or [], demands),
                )
            )
        except Exception as exc:
            self.report.record("fail", source=_source_of(candidate), reason=str(exc))
            raise
        if result is not None:
            # A new listing is created only when nothing is bound under the key.
            self._pending.pop(id(listing_resource), None)
        return result

    async def _reconcile_existing(
        self, candidate: Mapping[str, Any], terms: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        existing = await self._db.load_listing_binding_by_derivation(
            derivation_key=str(candidate["derivation_key"])
        )
        if existing is None:
            return None
        listing_id = existing.listing_id
        stored = await self._db.load_listing(listing_id=listing_id)
        if stored is None:
            raise RuntimeError(f"listing {listing_id!r} has a binding and no listing")
        changed = sorted(
            name
            for name, value in terms.items()
            if _canonical(decode_stored(stored.get(name)) or ([] if name in _TERMS else None))
            != _canonical(value)
        )
        is_open = stored.get("status") == "open"
        withheld = (
            "closed_by_seller"
            if not is_open and stored.get("closed_by") == "seller"
            else "paused"
            if is_open and stored.get("paused")
            else None
        )
        if withheld is not None:
            if changed:
                await self._db.update_listing(listing_id=listing_id, **terms)
            self.report.record("skip", listing_id=listing_id, reason=withheld)
            return {"status": REOPEN_UNCHANGED}
        source = await listing_source(self._db, listing_id)
        if source is None or backing_changed(source.binding, candidate["pool"].declaration.backing):
            # A binding's backing never changes, so the listing stays closed.
            self.report.record(
                "refuse", **_source_of(candidate), listing_id=listing_id, reason=BACKING_CHANGED
            )
            return {"status": REOPEN_UNCHANGED}
        if is_open and not changed:
            return {"status": REOPEN_UNCHANGED}
        if changed:
            await self._db.update_listing(listing_id=listing_id, **terms)
        row = await self._db.load_listing(listing_id=listing_id)
        if is_open:
            result = await self._publication.publish(self._db, row or {})
        elif stored.get("paused") and not await self._db.load_published_payloads(
            listing_id=listing_id
        ):
            # Paused before any registry accepted it: it opens as it was, unpublished.
            await self._db.update_listing(
                listing_id=listing_id, status="open", reopened_by="reconciliation"
            )
            result = {"status": "withheld"}
        else:
            try:
                result = await self._runtime.reopen(
                    await publication_candidate(self._contributions, self._db, row or {}),
                    reopened_by="reconciliation",
                )
            except SellerClosedListingError:
                self.report.record("skip", listing_id=listing_id, reason="closed_by_seller")
                return {"status": REOPEN_UNCHANGED}
        self.report.record(
            "refresh" if is_open else "reopen",
            listing_id=listing_id,
            fields=changed,
            status=result.get("status"),
        )
        return result


__all__ = [
    "AVAILABILITY_UNKNOWN",
    "LISTING_UNBUILDABLE",
    "OFFER_WITHDRAWN",
    "POOL_UNAVAILABLE",
    "POOL_UNRESOLVABLE",
    "SITE_PROJECTION_UNKNOWN",
    "UNAVAILABLE",
    "VIEW_UNBUILDABLE",
    "Availability",
    "ListingDerivation",
    "SettlementTerms",
]
