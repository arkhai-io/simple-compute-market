"""Storefront FastAPI application.

Mirrors provisioning/compute/service/src/compute_provisioning_service/main.py:

* ``FastAPI(lifespan=lifespan)`` — resolves singletons, starts background tasks.
* ``app.include_router()`` for every controller router.
* Every signed route admits through the storefront's admission core
  (``market_storefront.admission``), which wraps the whole application.

Global pause state is read through the VM hook set injected into the shared
negotiation runtime.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from core_storefront.app_composition import default_storefront_app_config
from core_storefront.domain_registry import (
    StorefrontDomainBinding,
    StorefrontDomainRegistry,
)
from core_storefront.identity_authority import warn_inactive_configured
from core_storefront.service_peers import ServicePeerConfigs, ServicePeerTrust
from core_storefront.services.negotiation_service import NegotiationService
from core_storefront.stage_log import set_stage_event_db_path, stage_event
from market_capacity_publication import (
    ListingLocks,
    CapacityRuntime,
    SiteDerivationLog,
    SiteProjectionState,
)
from market_core import MarketDomainContract
from market_deal_servicing import create_lifecycle_router
from market_capability_admissibility import Declaration
from market_negotiation_runtime import NegotiationRuntime
from market_pool_overrides import PoolOverrideService, SQLitePoolOverrideStore
from market_alkahest import (
    ALKAHEST_CONFIG_KEY,
    AlkahestChainProbe,
    JsonRpcCall,
    ProbedChain,
    json_rpc_call,
)
import injected_time
from market_arkhai_payments import payments_livemode
from market_storefront_kit import (
    AlkahestChain,
    AlkahestClientPolicy,
    StorefrontComposition,
    StorefrontRouteHooks,
    StorefrontServiceHooks,
    StorefrontTimeRouteService,
    alkahest_client_constructor,
    announce_time_source,
    build_composed_storefront_app,
    install_time_source,
)

import market_storefront.container as _container
from market_storefront.contact_exchange import (
    build_vm_contact_exchange,
    build_vm_introduction_delivery,
)
from market_storefront.controllers.lease_reports import router as lease_reports_router
from market_storefront.deal_lifecycle import pool_bound_reader
from market_storefront.domain_runtime import validate_vm_storefront_domain
from market_storefront.admission import PUBLIC_PATHS
from market_storefront.admission import core as admission_core
from market_storefront.admission import initialize_administrator_identities
from market_storefront.negotiation_runtime import build_vm_negotiation_runtime
from market_storefront.services.publication_permissions import vm_acceptance_guard
from market_storefront.utils.config import (
    AGENT_ID,
    CHAINS,
    chain_address_books,
    configured_time_source,
    default_premature_stop_penalty_periods,
    get_evm_wallet_address,
    get_evm_wallet_private_key,
    get_service_peer_configs,
    negotiation_multiplier_floor,
    resolve_marketplace_signer,
    settings,
    settlement_config_mapping,
    storefront_domain_registry,
)
from market_storefront.utils.migrations import require_compatible_storefront_database
from market_storefront.utils.sqlite_client import get_sqlite_client

from market_storefront.services.capacity_client import site_pool_projection
from market_storefront.services.vm_pool_override_contribution import (
    VmPoolOverrideContribution,
)
from market_storefront.services.publication_loop import wake_publication_loop
from market_storefront.services.publication_service import _make_registry_client
from market_storefront.services.publication_terms import (
    compile_publication_clauses,
    parse_configured_admissibility_default,
)
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.settlement_composition import require_coherent_release_model
from market_storefront.settlement_registry import build_storefront_settlement_registry
from market_storefront.startup_refusal import (
    refuse_retired_address_book_keys,
    refuse_retired_signing_variable,
    require_publishable_storefront,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
def run_serve(
    host: str = "0.0.0.0",
    port: int | None = None,
) -> None:
    """Launch uvicorn. Called by ``market-storefront serve``."""
    import uvicorn

    resolved_port = port if port is not None else settings.port
    uvicorn.run(
        app, host=host, port=resolved_port, root_path=settings.gateway.root_path
    )


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


def _alkahest_client_policy() -> AlkahestClientPolicy | None:
    """What the storefront's Alkahest clients are built from; ``None`` when no
    Alkahest section asks for any."""
    alkahest = settlement_config_mapping().get("alkahest", {})
    if not isinstance(alkahest, dict) or not alkahest:
        return None
    if not bool(alkahest.get("enabled", False)) and not CHAINS:
        return None
    missing: list[str] = []
    if not get_evm_wallet_address():
        missing.append("wallet.address")
    private_key = get_evm_wallet_private_key()
    if not private_key:
        missing.append("wallet.private_key")
    books = chain_address_books()
    return AlkahestClientPolicy(
        private_key=private_key,
        chains=(
            ()
            if missing
            else tuple(
                AlkahestChain(
                    name=name,
                    rpc_url=chain.rpc_url,
                    address_book=books[name],
                )
                for name, chain in CHAINS.items()
            )
        ),
        missing_requirements=tuple(missing),
    )


AlkahestClientConstructor = Callable[
    [AlkahestClientPolicy], Callable[[str], Any] | None
]


def _build_alkahest_chain_probe(
    alkahest_clients: dict[str, Any],
    *,
    constructor: AlkahestClientConstructor,
    json_rpc: JsonRpcCall,
) -> AlkahestChainProbe | None:
    """The chain probe over every configured chain, owning ``alkahest_clients``.

    Composed whenever ``[Settlement.alkahest]`` is configured, enabled or not:
    a disabled section still services the obligations accepted under it, which
    need their chains' clients. The map starts empty and the probe's first
    step constructs each client, bounded, since a websocket client connects
    while it is built and startup must not wait on a chain. ``constructor`` and
    ``json_rpc`` are its two boundaries, the SDK and the chain's JSON-RPC
    endpoint.
    """
    section = (
        build_storefront_settlement_registry()
        .resolve(settlement_config_mapping(), role="seller")
        .mechanism_config(ALKAHEST_CONFIG_KEY)
    )
    if section is None:
        return None
    policy = _alkahest_client_policy()
    books = chain_address_books()
    return AlkahestChainProbe(
        [
            ProbedChain.from_config(name, chain, address_book=books[name])
            for name, chain in CHAINS.items()
        ],
        build_client=(constructor(policy) if policy is not None else None),
        clients=alkahest_clients,
        interval_seconds=section.probe_interval_seconds,
        rpc_timeout_seconds=section.rpc_timeout_seconds,
        json_rpc=json_rpc,
    )


def _build_listing_service(
    *,
    registry: StorefrontDomainRegistry,
    binding: StorefrontDomainBinding,
    domain: MarketDomainContract,
    capacity_runtime: CapacityRuntime,
    settlement_composition: Any,
    **kwargs: Any,
) -> Any:
    from market_storefront.services.listing_service import ListingService

    return ListingService(
        registry=registry,
        binding=binding,
        domain=domain,
        capacity_runtime=capacity_runtime,
        **kwargs,
        settlement_composition_provider=lambda: settlement_composition,
    )


def _build_negotiation_service(
    *, runtime: NegotiationRuntime, **kwargs: Any
) -> NegotiationService:
    return NegotiationService(
        **kwargs,
        continue_negotiation=runtime.continue_negotiation,
        stage_event=stage_event,
    )


def _build_system_service(**kwargs):
    from market_storefront.services.system_service import SystemService

    return SystemService(agent_id=AGENT_ID, **kwargs)


def build_pool_override_service(
    *,
    sqlite_client: Any,
    capacity_runtime: Any,
    site_projections: SiteProjectionState,
    admissibility_default: Declaration | None,
) -> Any:
    """Compose the pool-override kit's service over this storefront's effects.

    The VM market contributes the ``vm`` offering mode, judging each write's
    shapes against ``admissibility_default``, the configured default
    publication also resolves with. A write is checked
    against the named site through the capacity runtime's signed client,
    refreshes only that site's held projections, and wakes the publication
    loop; status is judged against the held resource-pool projection
    publication derives from. The lifespan and the publication test harness
    compose it identically.
    """
    contribution = VmPoolOverrideContribution(
        db_path=sqlite_client.db_path,
        shape_feasible=vm_shape_feasibility(),
        admissibility_default=admissibility_default,
    )
    return PoolOverrideService(
        store=SQLitePoolOverrideStore(sqlite_client.db_path),
        site_ids=lambda: capacity_runtime.site_ids if capacity_runtime is not None else (),
        site_client=lambda site_id: capacity_runtime.site_client(site_id),
        contributions={contribution.offering_mode: contribution},
        compile_clauses=compile_publication_clauses,
        projection_source=partial(site_pool_projection, site_projections),
        refresh_site=site_projections.refresh_site,
        wake_publication=wake_publication_loop,
    )


def _build_settlement_composition(
    *,
    domain: MarketDomainContract,
    sqlite_client,
    alkahest_clients,
    marketplace_signer,
    chain_probe=None,
    delivery_deadline_for_pool=None,
    pool_bound=None,
):
    from market_storefront.domain_runtime import build_settlement_runtime

    return build_settlement_runtime(
        domain=domain,
        sqlite_client=sqlite_client,
        alkahest_clients=alkahest_clients,
        marketplace_signer=marketplace_signer,
        chain_probe=chain_probe,
        delivery_deadline_for_pool=delivery_deadline_for_pool,
        pool_bound=pool_bound,
    )


@dataclass(frozen=True, slots=True)
class VmStorefrontServices:
    """Lifespan-owned VM services bound to one exact registry registration."""

    registry: StorefrontDomainRegistry
    binding: StorefrontDomainBinding
    domain: MarketDomainContract
    sqlite_client: Any
    marketplace_signer: Any
    alkahest_clients: dict[str, Any]
    alkahest_chain_probe: AlkahestChainProbe | None
    capacity_runtime: CapacityRuntime
    site_projections: SiteProjectionState
    site_derivation_log: SiteDerivationLog
    service_peer_trust: ServicePeerTrust
    listing_service: Any
    negotiation_runtime: NegotiationRuntime
    negotiation_service: Any
    system_service: Any
    pool_override_service: Any
    admissibility_default: Declaration | None
    settlement_composition: Any
    contact_exchange: Any
    introduction_delivery: Any
    listing_locks: ListingLocks = field(default_factory=ListingLocks)


@dataclass(frozen=True, slots=True)
class VmCompositionSeams:
    """What the composition root reads its service-peer trust, its startup
    refusal, and its Alkahest chains through.

    The defaults are production's: the configured service peers, the durable
    trust over the storefront's database, the refusal of a configuration that
    states a retired setting or could never publish, the SDK's per-chain client
    construction, and JSON-RPC over each chain's ``rpc_url``. A test of the
    root's wiring supplies compatible objects instead of patching the module.
    """

    service_peer_configs: Callable[[], ServicePeerConfigs] = get_service_peer_configs
    service_peer_trust: Callable[[str, ServicePeerConfigs], ServicePeerTrust] = (
        ServicePeerTrust
    )
    startup_refusal: Callable[[], None] = require_publishable_storefront
    alkahest_client_constructor: AlkahestClientConstructor = alkahest_client_constructor
    alkahest_json_rpc: JsonRpcCall = json_rpc_call


def _build_vm_services(
    *,
    registry: StorefrontDomainRegistry,
    binding: StorefrontDomainBinding,
    domain: MarketDomainContract,
    seams: VmCompositionSeams = VmCompositionSeams(),
) -> VmStorefrontServices:
    registration = registry.resolve_registration(binding)
    if registration.contract is not domain:
        raise RuntimeError(
            "VM service composition must use the exact registry-owned domain contract"
        )
    # First, before anything is read or constructed: an environment still
    # setting the retired signing variable would leave its operator believing it
    # chooses the storefront's key, which only `credential_file` does.
    refuse_retired_signing_variable()
    # Before anything is constructed: a configured default the storefront
    # cannot read, an unsupported Alkahest release model, or a configuration
    # under which it could never publish stops startup rather than running
    # without it. An Alkahest section that is coherent but cannot settle makes
    # Alkahest unready instead. A retired address-book key is refused before
    # the release model resolves the section, which would refuse it only as
    # an unknown key. A multiplier floor above the advertised rates is refused
    # here too, rather than at the first shape-priced negotiation, and so is a
    # default penalty multiple that is not a positive integer.
    admissibility_default = parse_configured_admissibility_default()
    negotiation_multiplier_floor()
    default_premature_stop_penalty_periods()
    refuse_retired_address_book_keys()
    require_coherent_release_model()
    seams.startup_refusal()
    # Before the database is opened: a credential file that is missing or holds
    # another key refuses startup with nothing opened.
    marketplace_signer = resolve_marketplace_signer()
    # Before anything opens the database: `market-storefront-migrate` builds
    # it, and nothing here issues DDL, so a database not exactly at the chain
    # is refused naming the command, and none is created.
    require_compatible_storefront_database(settings.db_path)
    sqlite_client = get_sqlite_client(registry=registry)
    set_stage_event_db_path(sqlite_client.db_path)
    # The probe owns the client map, empty until its first step: every
    # consumer below is handed this one dict, which the probe updates in place
    # as it builds clients.
    alkahest_clients: dict[str, Any] = {}
    alkahest_chain_probe = _build_alkahest_chain_probe(
        alkahest_clients,
        constructor=seams.alkahest_client_constructor,
        json_rpc=seams.alkahest_json_rpc,
    )
    from market_storefront.services.capacity_client import build_capacity_runtime_for

    # Each site's responses and callbacks are verified against its service
    # peer's principals, which this trust holds once the lifespan seeds it.
    service_peer_trust = seams.service_peer_trust(
        sqlite_client.db_path, seams.service_peer_configs()
    )
    site_projections: SiteProjectionState | None = None
    # Capacity reconciliation reads the state built just below, over this
    # runtime's own aggregate; the provider is read when a delta arrives.
    capacity_runtime = build_capacity_runtime_for(
        lambda: sqlite_client,
        signer=marketplace_signer,
        site_projections=lambda: site_projections,
        service_peer_trust=service_peer_trust,
    )
    # One state per process, over the runtime's own aggregate: every consumer
    # reads it, and a resource-pool change a poll observes wakes publication.
    site_projections = SiteProjectionState(
        capacity_runtime.client(),
        on_resource_pool_change=wake_publication_loop,
    )
    settlement_composition = _build_settlement_composition(
        domain=domain,
        sqlite_client=sqlite_client,
        alkahest_clients=alkahest_clients,
        marketplace_signer=marketplace_signer,
        chain_probe=alkahest_chain_probe,
        # Publication caps each compute option's delivery deadline at the one
        # its pool's site projects, as the projection state holds it.
        delivery_deadline_for_pool=lambda site_id, pool_id: site_projections.pool_delivery_deadline(
            site_id, pool_id,
        ),
        # A deal's unconfirmed-funding bound is its pool's, read from the same
        # held projection at registration and while it is unresolved.
        pool_bound=pool_bound_reader(site_projections),
    )
    negotiation_runtime = build_vm_negotiation_runtime(
        domain,
        registry=registry,
        binding=binding,
        capacity_runtime=capacity_runtime,
        site_projections=site_projections,
        accepted_obligation_dispatch=(
            settlement_composition.accepted_obligation_dispatch()
        ),
        arkhai_payments_stage=settlement_composition.arkhai_payments_stage,
        rate_servicing=settlement_composition.rate_servicing,
        rate_term_projections=settlement_composition.rate_term_projections,
        acceptance_guard=vm_acceptance_guard(
            composition=lambda: settlement_composition,
            site_projections=site_projections,
            admissibility_default=admissibility_default,
        ),
    )
    listing_service = _build_listing_service(
        registry=registry,
        binding=binding,
        domain=domain,
        capacity_runtime=capacity_runtime,
        site_projections=site_projections,
        sqlite_client=sqlite_client,
        alkahest_clients=alkahest_clients,
        marketplace_signer=marketplace_signer,
        settlement_composition=settlement_composition,
    )
    negotiation_service = _build_negotiation_service(
        runtime=negotiation_runtime,
        sqlite_client=sqlite_client,
    )
    system_service = _build_system_service(
        sqlite_client=sqlite_client,
        marketplace_signer=marketplace_signer,
        site_projections=site_projections,
    )
    pool_override_service = build_pool_override_service(
        sqlite_client=sqlite_client,
        capacity_runtime=capacity_runtime,
        site_projections=site_projections,
        admissibility_default=admissibility_default,
    )
    known_origins = capacity_runtime.site_ids
    introduction_delivery = build_vm_introduction_delivery(
        known_origins=known_origins,
        signer=marketplace_signer,
    )
    contact_exchange = build_vm_contact_exchange(
        sqlite_client=sqlite_client,
        settlement_composition=settlement_composition,
        known_origins=known_origins,
        delivery=introduction_delivery,
    )
    return VmStorefrontServices(
        registry=registry,
        binding=binding,
        domain=domain,
        sqlite_client=sqlite_client,
        marketplace_signer=marketplace_signer,
        alkahest_clients=alkahest_clients,
        alkahest_chain_probe=alkahest_chain_probe,
        capacity_runtime=capacity_runtime,
        site_projections=site_projections,
        site_derivation_log=SiteDerivationLog(),
        service_peer_trust=service_peer_trust,
        listing_service=listing_service,
        negotiation_runtime=negotiation_runtime,
        negotiation_service=negotiation_service,
        system_service=system_service,
        pool_override_service=pool_override_service,
        admissibility_default=admissibility_default,
        settlement_composition=settlement_composition,
        contact_exchange=contact_exchange,
        introduction_delivery=introduction_delivery,
    )

async def _start_vm_services(services: VmStorefrontServices) -> None:
    if (
        _container.resolved_domain_registry is not None
        and _container.resolved_domain_registry is not services.registry
    ):
        raise RuntimeError(
            "dependency container is already owned by a different "
            "storefront domain registry"
        )
    _container.resolved_domain_registry = services.registry
    try:
        _container.resolved_sqlite_client = services.sqlite_client
        _container.resolved_marketplace_signer = services.marketplace_signer
        inactive = initialize_administrator_identities(services.sqlite_client.db_path)
        inactive += services.service_peer_trust.seed()
        # A configured principal durable state does not hold as active grants
        # nothing and does not stop startup; the operator sees it here and on the
        # signed status read.
        warn_inactive_configured(inactive, logger)
        _container.resolved_service_peer_trust = services.service_peer_trust
        _container.resolved_alkahest_clients = services.alkahest_clients
        _container.resolved_alkahest_chain_probe = services.alkahest_chain_probe
        _container.resolved_capacity_runtime = services.capacity_runtime
        _container.resolved_listing_locks = services.listing_locks
        _container.resolved_site_projections = services.site_projections
        _container.resolved_site_derivation_log = services.site_derivation_log
        _container.resolved_listing_service = services.listing_service
        _container.resolved_negotiation_runtime = services.negotiation_runtime
        _container.resolved_negotiation_service = services.negotiation_service
        _container.resolved_system_service = services.system_service
        _container.resolved_pool_override_service = services.pool_override_service
        _container.resolved_admissibility_default = services.admissibility_default
        _container.resolved_settlement_composition = services.settlement_composition
        _container.resolved_contact_exchange = services.contact_exchange
        _container.resolved_introduction_delivery = services.introduction_delivery
        await services.settlement_composition.disputes.refresh(_make_registry_client)
        await _report_unserviceable_deals(services.settlement_composition)
        announce_time_source(
            injected_time.installed(),
            payments_livemode=payments_livemode(settlement_config_mapping()),
            logger=logger,
        )
        logger.info("[STARTUP] Singletons initialized")
        await _run_startup_tasks(
            registry=services.registry,
            domain=services.domain,
        )
        logger.info("[STARTUP] Background tasks started")
    except BaseException:
        _container.clear_lifespan_state(registry=services.registry)
        raise


async def _report_unserviceable_deals(composition: Any) -> None:
    """Log each open deal the configuration composes no adapter for.

    The storefront starts regardless, so one mechanism's missing configuration
    does not stop its other business; system status reports the same deals,
    each lists repair required, and its read names the configuration.
    """
    lifecycle = getattr(composition, "lifecycle", None)
    if lifecycle is None:
        return
    for negotiation_id, reason in await asyncio.to_thread(lifecycle.seller.unserviceable):
        logger.warning("[STARTUP] Deal %s cannot be serviced: %s", negotiation_id, reason)


async def _stop_vm_services(services: VmStorefrontServices) -> None:
    if getattr(services.settlement_composition, "lifecycle", None) is not None:
        await services.settlement_composition.lifecycle.close()
    if services.settlement_composition.payments_coordinator is not None:
        await services.settlement_composition.payments_coordinator.stop()
    if services.contact_exchange.custody is not None:
        services.contact_exchange.custody.dispose()
    _container.clear_lifespan_state(registry=services.registry)
    logger.info("[SHUTDOWN] Storefront shutting down")


async def _run_startup_tasks(
    *,
    registry: StorefrontDomainRegistry,
    domain: MarketDomainContract,
) -> None:
    from market_storefront.startup import _startup_tasks

    await _startup_tasks(registry=registry, domain=domain)





# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

# Controller imports after lifespan exists, before app construction.
from market_storefront.controllers.admin_controller import (  # noqa: E402
    pool_overrides_router,
    publication_approvals_router,
)
from market_storefront.controllers.admin_controller import (  # noqa: E402
    router as admin_router,
)
from market_storefront.controllers.admin_controller import (  # noqa: E402
    time_router,
)
from market_storefront.controllers.deals_controller import (  # noqa: E402
    router as deals_router,
)
from market_storefront.controllers.introductions_controller import (  # noqa: E402
    router as introductions_router,
)
from market_storefront.controllers.listings_controller import (  # noqa: E402
    admin_router as admin_listings_router,
)
from market_storefront.controllers.listings_controller import (  # noqa: E402
    router as listings_router,
)
from market_storefront.controllers.negotiate_controller import (  # noqa: E402
    router as negotiate_router,
)
from market_storefront.controllers.negotiations_controller import (  # noqa: E402
    router as negotiations_router,
)
from market_storefront.controllers.settle_controller import (  # noqa: E402
    admin_settle_router,
    settlements_router,
)
from market_storefront.controllers.settle_controller import (  # noqa: E402
    router as settle_router,
)
from market_storefront.controllers.system_controller import (  # noqa: E402
    router as system_router,
)

# Registers every loop's step, which the lifecycle routes run; startup registers
# each loop's timer over the same step and starts it.
import market_storefront.lifecycle_steps  # noqa: E402,F401


def build_vm_storefront_app(
    *,
    registry: StorefrontDomainRegistry,
    seams: VmCompositionSeams = VmCompositionSeams(),
):
    """Build the VM HTTP application from one explicit frozen registry.

    ``seams`` defaults to production's service-peer trust and startup refusal.
    The time-setting route is mounted only when the process's installed source
    is injected time.
    """

    registration = registry.resolve_mode("vm")
    selected_domain = validate_vm_storefront_domain(registration.contract)
    selected_binding = registration.binding

    def build_services(domain: MarketDomainContract) -> VmStorefrontServices:
        if domain is not selected_domain:
            raise RuntimeError(
                "storefront kit supplied a domain outside the selected VM registration"
            )
        return _build_vm_services(
            registry=registry,
            binding=selected_binding,
            domain=domain,
            seams=seams,
        )

    return build_composed_storefront_app(
        StorefrontComposition(
            registry=registry,
            binding=selected_binding,
            domain=selected_domain,
            app=default_storefront_app_config(
                root_path=settings.gateway.root_path,
            ),
            services=StorefrontServiceHooks(
                build=build_services,
                start=_start_vm_services,
                stop=_stop_vm_services,
            ),
            routes=StorefrontRouteHooks(
                routers=(
                    system_router,
                    admin_router,
                    pool_overrides_router,
                    publication_approvals_router,
                    listings_router,
                    admin_listings_router,
                    negotiations_router,
                    negotiate_router,
                    settle_router,
                    settlements_router,
                    deals_router,
                    admin_settle_router,
                    introductions_router,
                    lease_reports_router,
                    *((time_router,) if StorefrontTimeRouteService().mounted else ()),
                    create_lifecycle_router(
                        lambda: _container.resolved_settlement_composition.lifecycle.routes(),
                        core=admission_core,
                    ),
                ),
                admission=admission_core,
                unauthenticated=PUBLIC_PATHS,
            ),
        )
    )


# The process's time source is installed here, before the application is built
# and before anything reads the time: `[Time] source` decides whether the
# time-setting route is mounted, and a value other than "wall" or "injected"
# refuses startup naming it.
install_time_source(configured_time_source())
app = build_vm_storefront_app(registry=storefront_domain_registry())
