"""VM codecs and configuration composed onto kit-owned publication."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from core_storefront.sqlite_client import SellerClosedListingError
from core_storefront.stage_log import stage_event
from market_identity import Identity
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
    ListingLocks,
    PublicationApprovalMode,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
    ReconciliationPlan,
    SQLitePublicationAcceptances,
    SQLitePublicationApprovalStore,
    reopen_unless_marked,
)
from registry_client import ListingRequest, UpdateListingRequest

import market_storefront.container as container
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.services.capacity_client import capacity_binding_for_listing
from market_storefront.utils.config import (
    BASE_URL_OVERRIDE,
    publication_approval_mode,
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
    from core_storefront.multi_registry_client import MultiRegistryClient
    from market_storefront.utils.config import get_registry_authorities

    signer = container.resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("marketplace signer is not initialized")
    return MultiRegistryClient(
        list(settings.registry.urls),
        timeout=settings.registry.discovery_timeout,
        auth=settings.registry.auth,
        signer=signer,
        caller_role="seller",
        expected_registries=get_registry_authorities(),
    )


def operator_listing_locks() -> ListingLocks | None:
    """The process's listing locks in ``operator`` approval mode, else ``None``:
    ``automatic`` mode takes neither lock."""
    if publication_approval_mode() is not PublicationApprovalMode.OPERATOR:
        return None
    locks = container.resolved_listing_locks
    if locks is None:
        raise RuntimeError("listing locks are not composed")
    return locks


@asynccontextmanager
async def listing_state(listing_id: str) -> AsyncIterator[None]:
    """Hold a listing's state lock around one local write of its status or
    terms, so that in ``operator`` mode no send reads it half made and no
    withdrawal falls between a check and the write. Nothing is sent inside."""
    locks = operator_listing_locks()
    if locks is None:
        yield
        return
    async with locks.state(listing_id):
        yield


async def listing_withheld(sqlite_client: Any, listing: Mapping[str, Any]) -> bool:
    """Whether a listing is paused and no registry is recorded as having
    accepted it: its seller withheld it, so only its seller's resume publishes
    it."""
    if not listing.get("paused"):
        return False
    return not await SQLitePublicationAcceptances(
        sqlite_client.db_path
    ).accepted_by_a_registry(listing["listing_id"], sqlite_client)


async def reopen_outside_cycle(
    sqlite_client: Any,
    listing_id: str,
    write: Callable[[], Awaitable[Any]] | None = None,
) -> bool:
    """Reconciliation's local reopen for a path that asks no publication gate: a
    capacity event, the capacity-released route and a failed deal's release.
    Returns whether it reopened.

    In ``operator`` mode a listing whose key is marked closed for having no
    settlement option is left alone, for the publication cycle to reopen on a
    current approval. ``write`` defaults to the local status write.
    """
    write = write or partial(
        sqlite_client.update_listing,
        listing_id=listing_id,
        status="open",
        reopened_by="reconciliation",
    )
    locks = operator_listing_locks()
    if locks is None:
        await write()
        return True
    binding = await sqlite_client.load_listing_binding(listing_id=listing_id)
    if binding is None:
        raise CapacityBindingError(
            f"listing {listing_id!r} has no durable capacity binding"
        )
    return await reopen_unless_marked(
        SQLitePublicationApprovalStore(sqlite_client.db_path),
        locks,
        binding.derivation_key,
        listing_id=listing_id,
        write=write,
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
        listing_request_factory=ListingRequest,
        update_listing_request_factory=UpdateListingRequest,
        storefront_url=BASE_URL_OVERRIDE,
        on_published=_record_listing_published_stage_event,
        operator_sends=operator_listing_locks(),
        withheld=partial(listing_withheld, sqlite_client),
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
    open_status: bool = False,
) -> dict[str, Any]:
    """Publish a domain-validated, durably bound VM candidate, sending its open
    status as well where ``open_status`` asks."""
    return await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).publish(await _candidate(sqlite_client, order), open_status=open_status)


async def resume_open_order(
    listing: Listing,
    stored: Mapping[str, Any],
    *,
    sqlite_client: Any,
) -> dict[str, Any]:
    """Unpause an open listing and publish it, as its seller's resume does.

    A withheld listing is closed and reopened locally with nothing published, so
    a registry that took such a close still reads it closed until it is sent the
    open status. ``stored`` is the listing as read before it is unpaused.
    """
    listing_id = stored["listing_id"]
    open_status = await listing_withheld(sqlite_client, stored) and bool(
        await sqlite_client.load_publications(listing_id=listing_id)
    )
    await sqlite_client.set_listing_paused(listing_id=listing_id, paused=False)
    return await publish_order_to_registry(
        listing, sqlite_client=sqlite_client, open_status=open_status
    )


async def reopen_order(
    order: Listing | dict,
    *,
    sqlite_client: Any,
) -> dict[str, Any]:
    """Reopen a seller's own close locally and at every registry, clearing it
    and the listing's pause.

    In ``operator`` mode a listing whose key is marked closed is left closed and
    paused as it was, nothing is sent, and the status is ``withdrawn``: the mark
    is read in the same hold of the state lock that would reopen it, so a
    withdrawal committed since the seller's request was judged is honoured.
    """
    candidate = await _candidate(sqlite_client, order)

    async def unmarked() -> bool:
        if operator_listing_locks() is None:
            return True
        binding = await sqlite_client.load_listing_binding(
            listing_id=candidate.listing_id
        )
        store = SQLitePublicationApprovalStore(sqlite_client.db_path)
        return not (await store.withdrawal(binding.derivation_key)).closed

    return await build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    ).reopen(
        candidate,
        reopened_by="seller",
        admitted=unmarked,
        written=partial(
            sqlite_client.set_listing_paused,
            listing_id=candidate.listing_id,
            paused=False,
        ),
    )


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
    runtime = build_publication_runtime(
        sqlite_client,
        registry_client_factory=_make_registry_client,
    )
    operator = operator_listing_locks() is not None
    reopened: list[str] = []
    candidates: list[PublicationCandidate[dict[str, Any]]] = []
    for listing_id in ids:
        row = await sqlite_client.load_listing(listing_id=listing_id)
        if row is None:
            continue
        withheld = await listing_withheld(sqlite_client, row)
        if not (operator or withheld):
            candidates.append(await _candidate(sqlite_client, row))
            continue
        # The local reopen is made here, behind the mark, and the send follows
        # outside the state lock. A withheld listing is sent nothing.
        try:
            if not await reopen_outside_cycle(sqlite_client, listing_id):
                continue
        except SellerClosedListingError:
            continue
        reopened.append(listing_id)
        if not withheld:
            await runtime.publish(await _candidate(sqlite_client, row))
    result = await runtime.reconcile(ReconciliationPlan(reopen=tuple(candidates)))
    return [*reopened, *result["reopened"]]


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
