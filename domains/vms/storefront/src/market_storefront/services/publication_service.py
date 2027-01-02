"""VM codecs and configuration composed onto kit-owned publication."""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import Any

from core_storefront import multi_registry_client
from core_storefront.registry_publication import listing_body, listing_update
from core_storefront.stage_log import stage_event
from market_identity import Identity, Signer
from arkhai_vms_listings.models import Listing
from arkhai_vms_listings.reconciler import (
    VM_OFFERING_MODE,
    ReconciliationScope,
    closed_available_listing_ids,
    stale_open_listing_ids,
)
from market_capacity_publication import (
    BoundListing,
    CapacityBindingError,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
    ReconciliationPlan,
)

import market_storefront.container as container
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.services.capacity_client import capacity_binding_for_listing
from market_storefront.utils.config import (
    BASE_URL_OVERRIDE,
    get_registry_authorities,
    settings,
)


class VmPublicationHooks:
    """VM candidate codec and durable derived-listing binding lookup."""

    def __init__(self, sqlite_client: Any) -> None:
        self._db = sqlite_client

    def validate_candidate(
        self, candidate: PublicationCandidate[dict[str, Any]]
    ) -> None:
        listing = Listing.model_validate(candidate.payload)
        mode = listing.listing_resource.offering_mode
        offering_mode = mode.value if hasattr(mode, "value") else str(mode or "")
        if offering_mode != candidate.binding.offering_mode:
            raise CapacityBindingError(
                "VM listing_resource offering_mode does not match its capacity binding"
            )

    async def binding_for_listing(
        self, listing_id: str
    ) -> PublicationBinding | None:
        try:
            return await capacity_binding_for_listing(self._db, listing_id)
        except RuntimeError:
            return None

    async def publication_candidate(
        self, listing: dict[str, Any]
    ) -> PublicationCandidate[dict[str, Any]]:
        return await _candidate(self._db, listing)

    def registry_publisher(self) -> Identity:
        signer = container.resolved_marketplace_signer
        if signer is None:
            raise RuntimeError("marketplace signer is not initialized")
        return signer.identity

    def served_offering_modes(self) -> Collection[str]:
        """The VM mode alone: the VM publication loop builds only the VM
        source, and a bare-metal registration this storefront composes is
        published by the bare-metal storefront, which may share its principal
        and whose listings this storefront must leave open."""
        return (VM_OFFERING_MODE,)


def _make_registry_client():
    signer = container.resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("marketplace signer is not initialized")
    return build_registry_client(signer)


def build_registry_client(signer: Signer) -> multi_registry_client.MultiRegistryClient:
    """A fan-out over every configured registry, opened per operation, whose
    requests ``signer`` signs as the seller."""
    return multi_registry_client.MultiRegistryClient(
        list(settings.registry.urls),
        timeout=settings.registry.discovery_timeout,
        auth=settings.registry.auth,
        signer=signer,
        caller_role="seller",
        expected_registries=get_registry_authorities(),
    )


def build_publication_runtime(
    sqlite_client: Any,
    *,
    registry_client_factory: Callable[[], Any],
) -> PublicationRuntime[dict[str, Any]]:
    """Compose VM schema/persistence hooks with the injected registry transport."""
    return PublicationRuntime(
        repository=sqlite_client,
        hooks=VmPublicationHooks(sqlite_client),
        # Always on: a storefront with no registry to publish to refuses to
        # start, so publication never runs without one.
        enabled=True,
        registry_urls=tuple(settings.registry.urls),
        registry_client_factory=registry_client_factory,
        listing_request_factory=listing_body,
        update_listing_request_factory=listing_update,
        storefront_url=BASE_URL_OVERRIDE,
        on_published=_record_listing_published_stage_event,
    )


async def _candidate(sqlite_client: Any, value: Listing | dict) -> PublicationCandidate[dict[str, Any]]:
    listing = Listing.model_validate(
        value.model_dump(mode="python") if isinstance(value, Listing) else value
    )
    binding = await capacity_binding_for_listing(sqlite_client, listing.listing_id)
    # The published backing is always the binding's, on every path that
    # publishes, so a listing never discloses a category its binding does not
    # record and no stored payload can be republished without one.
    listing.listing_resource.capacity_backing = binding.backing.label
    payload = listing.model_dump(mode="json")
    payload["listing_resource"] = listing.published_listing_resource()
    pricing = listing.published_pricing()
    # Carried opaquely by core publication as top-level terms beside the
    # common fields, so no registry or core code names a price or a bound.
    payload["publication_terms"] = {"pricing": pricing} if pricing is not None else {}
    if listing.available_until_utc is not None:
        payload["publication_terms"]["available_until_utc"] = listing.available_until_utc
    return PublicationCandidate(listing.listing_id, binding, payload)


async def publish_order_to_registry(
    order: Listing | dict,
    *,
    sqlite_client: Any,
) -> dict[str, Any]:
    """Publish a domain-validated, durably bound VM candidate."""
    return await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).publish(await _candidate(sqlite_client, order))


async def reopen_order(
    order: Listing | dict,
    *,
    sqlite_client: Any,
) -> dict[str, Any]:
    """Reopen a seller's own close locally and at every registry, clearing it."""
    return await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).reopen(await _candidate(sqlite_client, order), reopened_by="seller")


async def close_order(
    parameters: dict[str, Any] | None = None,
    *,
    sqlite_client: Any,
) -> dict[str, Any]:
    """Close a VM listing through the kit lifecycle using its exact binding."""
    listing_id = (parameters or {}).get("listing_id")
    if not isinstance(listing_id, str) or not listing_id.strip():
        return {"status": "error", "message": "Missing listing_id for close_listing"}
    binding = await capacity_binding_for_listing(sqlite_client, listing_id)
    return await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).close(BoundListing(listing_id, binding), closed_by="seller")


async def close_stale_compute_listings_after_capacity_change(
    db_path: str,
    *,
    sqlite_client: Any,
    configured_sites: Collection[str],
    member_availability: dict[tuple[str, str], int] | None = None,
    site_pool_projection: dict[str, list[dict]],
    site_capacity_buckets: dict[str, list[dict]] | None = None,
) -> list[str]:
    """Let VM semantics choose stale candidates; kit executes each close.

    Availability reconciliation: only listings whose backing availability
    bounds are considered.
    """
    ids = stale_open_listing_ids(
        db_path,
        configured_sites=configured_sites,
        member_availability=member_availability,
        site_pool_projection=site_pool_projection,
        site_capacity_buckets=site_capacity_buckets,
        scope=ReconciliationScope.AVAILABILITY,
        shape_feasible=vm_shape_feasibility(),
        admissibility_default=container.resolved_admissibility_default,
    )
    bound_items: list[BoundListing] = []
    for listing_id in ids:
        bound_items.append(
            BoundListing(
                listing_id,
                await capacity_binding_for_listing(sqlite_client, listing_id),
            )
        )
    bound = tuple(bound_items)
    result = await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).reconcile(ReconciliationPlan(close=bound))
    return list(result["closed"])


async def reopen_available_compute_listings_after_capacity_change(
    db_path: str,
    *,
    sqlite_client: Any,
    configured_sites: Collection[str],
    member_availability: dict[tuple[str, str], int] | None = None,
    site_pool_projection: dict[str, list[dict]],
    site_capacity_buckets: dict[str, list[dict]] | None = None,
) -> list[str]:
    """Let VM semantics choose available candidates; kit executes reopen/publish."""
    if member_availability is None:
        return []
    ids = closed_available_listing_ids(
        db_path,
        member_availability=member_availability,
        site_pool_projection=site_pool_projection,
        site_capacity_buckets=site_capacity_buckets,
        shape_feasible=vm_shape_feasibility(),
        configured_sites=configured_sites,
        admissibility_default=container.resolved_admissibility_default,
    )
    candidates: list[PublicationCandidate[dict[str, Any]]] = []
    for listing_id in ids:
        row = await sqlite_client.load_listing(listing_id=listing_id)
        if row is None:
            continue
        candidates.append(await _candidate(sqlite_client, row))
    result = await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).reconcile(ReconciliationPlan(reopen=tuple(candidates)))
    return list(result["reopened"])


def _record_listing_published_stage_event(
    *,
    listing_id: str,
    storefront_url: str,
    seller_principal: dict[str, Any],
    listing_resource: dict[str, Any],
    accepted_escrows: list[dict[str, Any]],
    settlement_options: list[dict[str, Any]],
    demands: list[dict[str, Any]],
    max_duration_seconds: int | None,
) -> None:
    stage_event(
        "discovery",
        "order_published",
        order_id=listing_id,
        agent_url=storefront_url,
        seller_principal=seller_principal,
        listing_resource=listing_resource,
        accepted_escrows=accepted_escrows,
        settlement_options=settlement_options,
        demands=demands,
        max_duration_seconds=max_duration_seconds,
    )
