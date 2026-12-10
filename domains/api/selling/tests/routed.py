"""A neutral domain that derives its listings from routes, its authority doubled, and a storefront over real persistence.

The authority double answers the site projections and the availability an
api-family authority serves, built from the site client's contract fixtures. A
change a test makes to it reaches the storefront only when a cycle polls, as in
production.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from core_storefront.aggregation import AggregateCapacityClient
from core_storefront.multi_registry_client import RegistryListings
from core_storefront.publication_runner import PublicationPayload
from market_capacity_publication import SiteDerivationLog, SiteProjectionState
from market_core import ImmutableCodecCapability
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED
from market_site_client.fixtures.resource_pools import (
    build_projected_resource,
    build_resource_pool_projection,
    build_resource_pool_row,
)
from pydantic import BaseModel, ConfigDict, Field

from arkhai_api_selling.contributions import (
    IssuanceSubject,
    RoutePublication,
    RouteSource,
    SellingContributions,
)
from arkhai_api_selling.derivation import ListingDerivation
from arkhai_api_selling.offers import read_offers
from arkhai_api_selling.persistence import StorefrontSQLiteClient
from arkhai_api_selling.publication import QuotaPublication, RegistryPublication
from arkhai_api_selling.quota_listing import QuotaPool, listing_source, prepare_listing_binding
from tests.bundles import CLAIMANT, DOMAIN, EXAMPLE, create_tables

SITE = "quota"
VIEW_KIND = "example.route.v1"
REGISTRY = "https://registry.example"
STOREFRONT_URL = "https://seller.example"


class RoutedResource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str
    quota: str | None = None
    weights: str | None = None
    label: str | None = None
    url: str | None = None
    offering_mode: str | None = None


class RoutedListing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_resource: RoutedResource
    accepted_escrows: list[dict[str, Any]] = Field(default_factory=list)
    settlement_options: list[dict[str, Any]] = Field(default_factory=list)
    demands: list[dict[str, Any]] = Field(default_factory=list)


def _route_listing(
    view: Mapping[str, Any], terms: Mapping[str, Any], source: RouteSource
) -> dict[str, Any]:
    """What is served from the view; the label from the offer."""
    return {
        "product": view["product"],
        "weights": view.get("weights"),
        "label": terms.get("label"),
        "quota": source.resource_id,
        "offering_mode": source.offering_mode,
    }


def _subject(listing_resource: Mapping[str, Any]) -> IssuanceSubject:
    return IssuanceSubject(
        service=str(listing_resource.get("product") or ""),
        resource_id=listing_resource.get("quota"),
    )


ROUTED: SellingContributions = replace(
    EXAMPLE,
    listing_schema=RoutedListing,
    issuance_projection=_subject,
    route_publication=RoutePublication(
        view_kind=VIEW_KIND,
        identity_field="product",
        served_facts=frozenset({"weights"}),
        listing_resource=_route_listing,
    ),
)
"""The neutral bundle deriving its listings from routes."""

PUBLISHED_FROM_QUOTA: SellingContributions = replace(ROUTED, route_publication=None)
"""The same bundle deriving nothing from routes, as a storefront publishing from quota."""

ROUTED_DOMAIN = replace(
    DOMAIN,
    codecs=ImmutableCodecCapability(
        normalize_listing=RoutedListing.model_validate,
        normalize_message=DOMAIN.codecs.normalize_message,
        normalize_terms=DOMAIN.codecs.normalize_terms,
        normalize_materialization=DOMAIN.codecs.normalize_materialization,
        normalize_receipt=DOMAIN.codecs.normalize_receipt,
        normalize_result=DOMAIN.codecs.normalize_result,
    ),
)


class Authority:
    """The authority as the storefront's site clients reach it; ``error`` makes every call fail.

    ``backing`` is its one pool's; a label no backing is registered for leaves
    the pool's declarations unresolvable.
    """

    def __init__(self, *, backing: str = "backed") -> None:
        self.backing = backing
        self.pool_enabled = True
        self.advertised: tuple[str, ...] = ("example",)
        self.members: dict[str, dict[str, Any]] = {}
        self.units: dict[str, int] = {}
        self.error: Exception | None = None

    def route(
        self,
        route_id: str,
        product: str,
        *,
        enabled: bool = True,
        units: int = 5,
        weights: str = "w-1",
        view: bool = True,
        problems: tuple[str, ...] = (),
    ) -> None:
        """Register, or replace, a route; ``view=False`` is a declaration no route registered."""
        self.units[route_id] = units
        self.members[route_id] = build_projected_resource(
            route_id,
            capacity={"units": 100},
            available={"units": units},
            enabled=enabled,
            resource_type="example",
            publication_views=(
                {VIEW_KIND: {"kind": VIEW_KIND, "product": product, "weights": weights}}
                if view and not problems
                else None
            ),
            publication_view_problems={VIEW_KIND: list(problems)} if problems else None,
        )

    def _projection(self) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        projection = build_resource_pool_projection(
            [
                build_resource_pool_row(
                    "default",
                    capacity_backing=self.backing,
                    advertisable_modes=self.advertised,
                    enabled=self.pool_enabled,
                    resources=[self.members[name] for name in sorted(self.members)],
                )
            ]
        )
        # A site's digest covers what it projects, so a changed route is a new generation.
        digest = hashlib.sha256(json.dumps(projection, sort_keys=True).encode()).hexdigest()
        return {"revision": 1, "digest": digest[:16], **projection}

    async def resource_pool_projection_version(self) -> dict[str, Any]:
        answer = self._projection()
        return {"revision": answer["revision"], "digest": answer["digest"]}

    async def resource_pool_projection(self) -> dict[str, Any]:
        return self._projection()

    async def capacity_bucket_projection_version(self) -> dict[str, Any]:
        self._projection()
        return {"revision": 1, "digest": "buckets"}

    async def capacity_bucket_projection(self) -> dict[str, Any]:
        self._projection()
        return {"revision": 1, "digest": "buckets", "capacity_buckets": []}

    def set_topology_error_handler(self, _handler: Any) -> None:
        return None

    async def snapshot(self) -> list[dict[str, Any]]:
        if self.error is not None:
            raise self.error
        return [
            {"resource_id": route_id, "available_units": units}
            for route_id, units in self.units.items()
        ]

    async def availability(self) -> dict[tuple[str, str], int]:
        return {(SITE, row["resource_id"]): row["available_units"] for row in await self.snapshot()}


class _Capacity:
    """The storefront's capacity runtime over the one doubled site."""

    def __init__(self, authority: Authority) -> None:
        self._authority = authority

    def runtime(self, _factory: Any) -> "_Capacity":
        return self

    def client(self, _factory: Any) -> "_Capacity":
        return self

    def site_client(self, site_id: str) -> Authority:
        assert site_id == SITE
        return self._authority

    def site(self, site_id: str) -> Authority:
        if site_id != SITE:
            raise KeyError(site_id)
        return self._authority


class Registry:
    """One registry recording what it was sent; it holds no listing of its own."""

    urls = (REGISTRY,)

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.published: dict[str, dict[str, Any]] = {}

    async def __aenter__(self) -> "Registry":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    async def publish_listing_per_registry(self, *, payloads: Mapping[str, Any]) -> list[dict]:
        request = payloads[REGISTRY]
        self.sent.append(("publish", request.listing_id))
        self.published[request.listing_id] = request.to_dict()
        return [{"registry_url": REGISTRY, "success": True, "response": {"ok": True}}]

    async def update_listing_per_registry(
        self, *, listing_id: str, payloads: Mapping[str, Any]
    ) -> list[dict]:
        self.sent.append((str(payloads[REGISTRY].to_dict()["status"]), listing_id))
        return [{"registry_url": REGISTRY, "success": True, "response": {"ok": True}}]

    async def list_publisher_listings_per_registry(self, _principal: Any) -> list[RegistryListings]:
        return [RegistryListings(REGISTRY, ())]


def option(price: int = 1) -> dict[str, Any]:
    return {"option_id": f"option-{price}", "price": price}


class Storefront:
    """A storefront: real persistence and publication, the authority and registry doubled.

    Under ``ROUTED`` it derives its listings; under ``PUBLISHED_FROM_QUOTA`` it
    holds only listings created over a quota resource.

    ``offers`` is the configuration's offers table, read at each cycle.
    ``terms`` are the settlement terms a candidate publishes, or the error its
    builder raises.
    """

    def __init__(
        self,
        db_path: Path,
        authority: Authority,
        *,
        offers: Any = None,
        registry: Registry | None = None,
        bundle: SellingContributions = ROUTED,
        derivation_log: SiteDerivationLog | None = None,
    ) -> None:
        self.bundle = bundle
        self.authority = authority
        self.registry = registry or Registry()
        self.offers = offers
        self.terms: PublicationPayload | Exception = PublicationPayload(
            settlement_options=(option(),)
        )
        self.db: StorefrontSQLiteClient = create_tables(db_path, bundle)
        self.projections = SiteProjectionState(
            AggregateCapacityClient({SITE: authority}), on_resource_pool_change=lambda: None
        )
        self.capacity = _Capacity(authority)
        self.publication = QuotaPublication(
            bundle,
            capacity=self.capacity,
            registry=lambda: RegistryPublication(
                enabled=True,
                registry_urls=Registry.urls,
                storefront_url=STOREFRONT_URL,
                client_factory=lambda: self.registry,
                publisher=lambda: CLAIMANT,
            ),
        )
        if bundle.route_publication is None:
            return
        self.derivation = ListingDerivation(
            ROUTED,
            domain=lambda: ROUTED_DOMAIN,
            publication=self.publication,
            projections=lambda: self.projections,
            site_ids=lambda: (SITE,),
            offers=lambda: read_offers(self.offers, ROUTED.route_publication),
            settlement_terms=self._settlement_terms,
            availability=authority.availability,
            seller_principal=lambda: CLAIMANT,
            storefront_url=lambda: STOREFRONT_URL,
            stage_event=MagicMock(),
            derivation_log=derivation_log,
        )

    async def _settlement_terms(self, _candidate: Mapping[str, Any]) -> PublicationPayload:
        if isinstance(self.terms, Exception):
            raise self.terms
        return self.terms

    async def cycle(self) -> dict[str, Any]:
        """One poll of the authority and one derivation cycle."""
        return await self.derivation.step(self.db)

    async def derived(self) -> dict[str, dict[str, Any]]:
        """Every listing derived from a route, by the service it names."""
        derived: dict[str, dict[str, Any]] = {}
        for row in await self.db.list_listings(limit=200):
            source = await listing_source(self.db, row["listing_id"])
            if source is not None and source.derived_from_route:
                derived[json.loads(row["listing_resource"])["product"]] = row
        return derived

    async def statuses(self) -> dict[str, tuple[str, str | None]]:
        """Each listing's status and who closed it, by listing id."""
        return {
            row["listing_id"]: (row["status"], row.get("closed_by"))
            for row in await self.db.list_listings(limit=200)
        }

    async def earlier_listing(
        self,
        listing_id: str,
        *,
        route_id: str,
        product: str,
        status: str = "open",
        closed_by: str | None = None,
        paused: bool = False,
        escrows_only: bool = False,
        site_id: str = SITE,
    ) -> None:
        """A listing as it was bound before routes: created over a quota resource, stating an address."""
        resource = {
            "product": product,
            "quota": route_id,
            "url": "https://api.provider.example",
            "offering_mode": "example",
        }
        await self.db.upsert_listing_with_binding(
            binding=prepare_listing_binding(
                self.bundle,
                listing_id=listing_id,
                site_id=site_id,
                listing_resource=resource,
                pool=QuotaPool("default", ResolvedPool(BACKED, frozenset({"example"}), True)),
                domain=ROUTED_DOMAIN,
            ),
            status=status,
            closed_by=closed_by,
            paused=paused,
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
            listing_resource=resource,
            accepted_escrows=[{"chain_name": "dev"}] if escrows_only else [],
            settlement_options=[] if escrows_only else [option()],
            demands=[],
            fulfillment_resource=None,
            max_duration_seconds=None,
            storefront_url=STOREFRONT_URL,
            seller_principal=CLAIMANT,
        )
