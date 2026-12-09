"""Write a credit listing with its durable binding, as the derivation records it."""

from __future__ import annotations

from typing import Any

from arkhai_api_selling.quota_listing import (
    QuotaPool,
    prepare_listing_binding,
    prepare_route_listing_binding,
)
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED, CapacityBacking

from apicredits_storefront.container import SELLING_CONTRIBUTIONS
from apicredits_storefront.domain_runtime import get_market_domain_contract


async def upsert_bound_listing(
    db: Any,
    *,
    listing_id: str,
    pool_id: str = "default",
    backing: CapacityBacking = BACKED,
    **listing: Any,
) -> None:
    """``db.upsert_listing``'s arguments, stored with the binding creation records.

    The binding names the route the listing is derived from: its site, its
    quota resource, and the service it serves, in a pool declaring ``backing``
    that advertises API credits.
    """
    resource = listing["listing_resource"]
    binding = prepare_route_listing_binding(
        SELLING_CONTRIBUTIONS,
        listing_id=listing_id,
        site_id=str(resource["capacity_site_id"]),
        pool=QuotaPool(pool_id, ResolvedPool(backing, frozenset({"api_credits"}), True)),
        resource_id=str(resource["resource_id"]),
        service_identity=str(resource["service_name"]),
        domain=get_market_domain_contract(),
    )
    await db.upsert_listing_with_binding(binding=binding, **listing)


async def upsert_earlier_listing(
    db: Any,
    *,
    listing_id: str,
    pool_id: str = "default",
    backing: CapacityBacking = BACKED,
    **listing: Any,
) -> None:
    """``db.upsert_listing``'s arguments, stored with a binding under the earlier
    listing source envelope, whose derivation identity is the listing itself."""
    resource = listing["listing_resource"]
    binding = prepare_listing_binding(
        SELLING_CONTRIBUTIONS,
        listing_id=listing_id,
        site_id=str(resource["capacity_site_id"]),
        listing_resource=resource,
        pool=QuotaPool(pool_id, ResolvedPool(backing, frozenset({"api_credits"}), True)),
        domain=get_market_domain_contract(),
    )
    await db.upsert_listing_with_binding(binding=binding, **listing)
