"""Storefront dependency container.

``resolved_*`` module-level variables are populated once during the
FastAPI lifespan in ``server.py``. Controllers retrieve services via
``Depends(lambda: _c.resolved_X)``.

For on-chain dispatch, callers go through
:func:`get_alkahest_client(chain_name)` so a missing chain produces a
single error path rather than scattered ``None`` checks.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from core_storefront.domain_registry import (
        StorefrontDomainBinding,
        StorefrontDomainRegistry,
    )
    from core_storefront.service_peers import ServicePeerTrust
    from core_storefront.services.negotiation_service import NegotiationService
    from market_alkahest import AlkahestChainProbe
    from market_capability_admissibility import Declaration
    from market_capacity_publication import (
        CapacityRuntime,
        ListingLocks,
        SiteDerivationLog,
        SiteProjectionState,
    )
    from market_contact_exchange_storefront import ContactExchangeComposition
    from market_delivery import SellerIntroductionDelivery
    from market_identity import Signer
    from market_negotiation_runtime import NegotiationRuntime
    from market_pool_overrides import PoolOverrideService

    from market_storefront.services.listing_service import ListingService
    from market_storefront.services.system_service import SystemService
    from market_storefront.settlement_composition import VmSettlementComposition
    from market_storefront.utils.sqlite_client import SQLiteClient

# ---------------------------------------------------------------------------
# Resolved service instances — populated during FastAPI lifespan startup.
# ---------------------------------------------------------------------------

resolved_domain_registry: StorefrontDomainRegistry | None = None
resolved_sqlite_client: SQLiteClient | None = None
resolved_marketplace_signer: Signer | None = None
resolved_negotiation_runtime: NegotiationRuntime | None = None
resolved_capacity_runtime: CapacityRuntime | None = None
# The process's one send turn and state lock per listing, shared by every
# publication runtime and local listing write of an ``operator``-approval
# storefront.
resolved_listing_locks: ListingLocks | None = None
# Both projection families of every configured site, built once over the
# capacity runtime's aggregate and read by every consumer in the process.
resolved_site_projections: SiteProjectionState | None = None
# Each configured site's latest publication derivation, which publication
# cycles record and system status reports.
resolved_site_derivation_log: SiteDerivationLog | None = None
# Each configured site's service-peer principals, held in memory: the site's
# responses and its callbacks are both verified against them.
resolved_service_peer_trust: ServicePeerTrust | None = None

# AlkahestClient instances keyed by chain name: the live map the chain probe
# updates in place, so a client it rebuilds reaches every reader. May be empty
# if no chains are configured or no client could be constructed yet.
resolved_alkahest_clients: dict[str, Any] = {}
# Each configured chain's last probe result, which Alkahest readiness reads;
# absent when no Alkahest section is configured.
resolved_alkahest_chain_probe: AlkahestChainProbe | None = None

resolved_listing_service: ListingService | None = None
resolved_negotiation_service: NegotiationService | None = None
resolved_system_service: SystemService | None = None
resolved_pool_override_service: PoolOverrideService | None = None
resolved_settlement_composition: VmSettlementComposition | None = None
resolved_contact_exchange: ContactExchangeComposition | None = None
resolved_introduction_delivery: SellerIntroductionDelivery | None = None

# The parsed ``[admissibility.defaults.vm]``, or None when the storefront
# configures none. Parsed once at composition, so publication, reconciliation,
# the inventory guard, and the override write check judge against one value.
resolved_admissibility_default: Declaration | None = None

resolved_storefront_service = None

def resolve_market_domain(binding: StorefrontDomainBinding):
    """Resolve only from the frozen startup registry and exact durable binding."""

    if resolved_domain_registry is None:
        raise RuntimeError("storefront domain registry is unavailable")
    return resolved_domain_registry.resolve(binding)


def clear_lifespan_state(*, registry: StorefrontDomainRegistry) -> None:
    """Clear state owned by the lifespan bound to ``registry``."""
    global resolved_domain_registry
    global resolved_sqlite_client
    global resolved_marketplace_signer
    global resolved_negotiation_runtime
    global resolved_capacity_runtime
    global resolved_listing_locks
    global resolved_site_projections
    global resolved_site_derivation_log
    global resolved_service_peer_trust
    global resolved_alkahest_clients
    global resolved_alkahest_chain_probe
    global resolved_listing_service
    global resolved_negotiation_service
    global resolved_system_service
    global resolved_pool_override_service
    global resolved_settlement_composition
    global resolved_contact_exchange
    global resolved_introduction_delivery
    global resolved_admissibility_default
    global resolved_storefront_service

    if (
        resolved_domain_registry is not None
        and resolved_domain_registry is not registry
    ):
        raise RuntimeError(
            "cannot clear a dependency container owned by a different "
            "storefront domain registry"
        )
    resolved_domain_registry = None
    resolved_sqlite_client = None
    resolved_marketplace_signer = None
    resolved_alkahest_clients = {}
    resolved_alkahest_chain_probe = None
    resolved_negotiation_runtime = None
    resolved_capacity_runtime = None
    resolved_listing_locks = None
    resolved_site_projections = None
    resolved_site_derivation_log = None
    resolved_service_peer_trust = None
    resolved_listing_service = None
    resolved_negotiation_service = None
    resolved_system_service = None
    resolved_pool_override_service = None
    resolved_settlement_composition = None
    resolved_contact_exchange = None
    resolved_introduction_delivery = None
    resolved_admissibility_default = None
    resolved_storefront_service = None



def site_projections() -> SiteProjectionState:
    """The process's site projection state; composition sets it before serving."""
    if resolved_site_projections is None:
        raise RuntimeError("site projection state is not composed")
    return resolved_site_projections


def get_alkahest_client(chain_name: str) -> Any | None:
    """Return the AlkahestClient for ``chain_name``, or ``None`` if absent."""
    return resolved_alkahest_clients.get(chain_name)


def configured_chain_names() -> list[str]:
    """Return the chains that have a live AlkahestClient available."""
    return list(resolved_alkahest_clients.keys())
