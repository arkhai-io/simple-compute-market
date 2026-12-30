"""FastAPI composition root for the bare-metal storefront."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from importlib import import_module
from typing import Any

from core_storefront.app_composition import StorefrontAppConfig
from core_storefront.domain_registry import StorefrontDomainRegistry
from core_storefront.escrow_identity import backfill_escrow_obligation_records
from core_storefront.identity_authority import warn_inactive_configured
from core_storefront.stage_log import set_stage_event_db_path
from market_authenticated_requests import AdmissionCore, AuthenticatedRequestsSettings
from market_contact_exchange_storefront import retention_drain
from market_core import MarketDomainContract
from market_deal_servicing import create_lifecycle_router
import injected_time
from market_storefront_kit import (
    StorefrontComposition,
    StorefrontRouteHooks,
    StorefrontServiceHooks,
    StorefrontTimeRouteService,
    announce_time_source,
    build_composed_storefront_app,
    install_time_source,
)

from .admission import RuntimeSlot, bare_metal_admission_core
from .api import UNAUTHENTICATED_PATHS, build_storefront_routers, storefront_operations
from .config import (
    configured_authenticated_requests,
    configured_time_source,
    load_storefront_settings,
)
from .domain_runtime import get_market_domain_contract
from .lifecycle_steps import register_bare_metal_loops
from .runtime import (
    BareMetalStorefrontRuntime,
    build_runtime_from_configuration,
    seed_service_peer_trust,
)
from .storefront_registry import build_bare_metal_storefront_registry

DESCRIPTION = (
    "Seller-side storefront for the Arkhai bare-metal marketplace.\n\n"
    "Admin and buyer-facing endpoints use the shared scheme-tagged marketplace "
    "request and response signature version 3 profile."
)


logger = logging.getLogger(__name__)


async def _start_runtime(runtime: BareMetalStorefrontRuntime) -> None:
    """Start the storefront's loops over its composed runtime.

    Each site's service peer is seeded first, so the trust every site client
    verifies against holds the peer before anything calls a site. The first
    projection load runs before any timer, so neither the site-projection
    poller nor publication runs its first cycle over projections nothing has
    loaded, and the escrow backfill before servicing, which reads what it
    records. Custody's startup sweep runs before any loop or request reads an
    introduction, so what fell due while the storefront was down is deleted
    first. Every loop then runs on the controller's timer over its registered
    step.
    """
    if runtime.settlement_composition is not None and runtime.registry_configuration is not None:
        await runtime.settlement_composition.disputes.refresh(
            runtime.registry_configuration.client_factory(runtime.marketplace_signer)
        )
    announce_time_source(
        injected_time.installed(),
        payments_livemode=runtime.payments_livemode,
        logger=logger,
    )
    # A configured peer principal durable state does not hold as active grants
    # nothing and does not stop startup; the operator sees it here and on the
    # signed status read.
    warn_inactive_configured(seed_service_peer_trust(runtime), logger)
    set_stage_event_db_path(runtime.db.db_path)
    # The storefront starts regardless, so one mechanism's missing
    # configuration does not stop its other business; status reports the same
    # deals, each lists repair required, and its read names the configuration.
    for negotiation_id, reason in await asyncio.to_thread(runtime.lifecycle.seller.unserviceable):
        logger.warning("[STARTUP] Deal %s cannot be serviced: %s", negotiation_id, reason)
    if runtime.settlement_runtime is not None:
        await backfill_escrow_obligation_records(
            sqlite_client=runtime.db,
            settlement_runtime=runtime.settlement_runtime,
            local_principal=runtime.seller_principal,
        )
    if runtime.site_projections is not None:
        await runtime.site_projections.poll_once()
    sweep = runtime.introduction_retention_sweep()
    if sweep is not None:
        await retention_drain(sweep)
    intervals = register_bare_metal_loops(runtime)
    for name in runtime.loops.start_loops(task_logger=logger):
        logger.info("[STARTUP] %s started (interval=%ss)", name, intervals.get(name))


async def _stop_runtime(runtime: BareMetalStorefrontRuntime) -> None:
    """Cancel every loop and wait for each task to end, so none outlives the app.

    No cycle is left running against a runtime its app has uninstalled, and an
    app started again over the same runtime registers and starts its loops
    afresh. A publication cycle cancelled mid-run stops its worker thread
    through the kit's cycle driver; this waits for the loop's task only. The
    runtime's site clients stay open, since a closed one sends nothing for the
    app started again.
    """
    await runtime.loops.stop_loops()
    await runtime.lifecycle.close()
    if runtime.introduction_custody is not None:
        runtime.introduction_custody.dispose()


def build_bare_metal_storefront_app(
    *,
    registry: StorefrontDomainRegistry,
    runtime: BareMetalStorefrontRuntime | None = None,
    runtime_factory: Callable[[], BareMetalStorefrontRuntime] | None = None,
    routers: Callable[[AdmissionCore], Iterable[Any]] = lambda core: (),
    root_path: str = "",
    authenticated_requests: AuthenticatedRequestsSettings | None = None,
) -> Any:
    """Build the shared storefront shell around one bare-metal registration.

    The time-setting route is mounted only when the process's installed source
    is injected time. Every route admits its requests through one admission
    core, which reads the runtime once the lifespan has built it;
    ``authenticated_requests`` is its retention and sweep interval, their
    defaults when absent. ``routers`` builds any further routers over that
    core, each of their routes admitting through it.
    """

    registration = registry.resolve_mode("bare_metal")
    selected_domain = registration.contract
    slot = RuntimeSlot()

    def build_services(domain: MarketDomainContract) -> BareMetalStorefrontRuntime:
        if domain is not selected_domain:
            raise RuntimeError(
                "storefront kit supplied a domain outside the bare-metal registration"
            )
        if runtime_factory is not None:
            selected_runtime = runtime_factory()
        elif runtime is not None:
            selected_runtime = runtime
        else:
            selected_runtime = build_runtime_from_configuration(domain=domain)
        if selected_runtime.domain is not domain:
            raise RuntimeError(
                "bare-metal runtime must carry the exact registered domain contract"
            )
        slot.fill(selected_runtime)
        return selected_runtime

    def lifecycle_services() -> Any:
        return slot.runtime.lifecycle.routes()

    core = bare_metal_admission_core(
        slot,
        operations=storefront_operations(),
        lifecycle=lifecycle_services,
        settings=authenticated_requests or AuthenticatedRequestsSettings(),
    )

    service_hooks = StorefrontServiceHooks(
        build=build_services,
        start=_start_runtime,
        stop=_stop_runtime,
    )
    return build_composed_storefront_app(
        StorefrontComposition(
            registry=registry,
            binding=registration.binding,
            domain=selected_domain,
            app=StorefrontAppConfig(
                title="Arkhai Bare-Metal Storefront",
                description=DESCRIPTION,
                root_path=root_path,
                swagger_ui_parameters={"persistAuthorization": True},
            ),
            services=service_hooks,
            routes=StorefrontRouteHooks(
                routers=(
                    *build_storefront_routers(core, time_route=StorefrontTimeRouteService().mounted),
                    create_lifecycle_router(lifecycle_services, core=core),
                    *tuple(routers(core)),
                ),
                admission=core,
                unauthenticated=UNAUTHENTICATED_PATHS,
            ),
        )
    )


BARE_METAL_STOREFRONT_REGISTRY = build_bare_metal_storefront_registry(
    domain=get_market_domain_contract(),
)
# The process's time source is installed here, before the application is built
# and before anything reads the time: `[Time] source` decides whether the
# time-setting route is mounted, and a value other than "wall" or "injected"
# refuses startup naming it.
install_time_source(configured_time_source())
app = build_bare_metal_storefront_app(
    registry=BARE_METAL_STOREFRONT_REGISTRY,
    authenticated_requests=configured_authenticated_requests(),
)


def serving_port(port: int | None = None) -> int:
    """The port ``serve`` binds: ``port`` when given, else the configured ``port``."""
    return port if port is not None else load_storefront_settings().port


def run_serve(
    host: str = "0.0.0.0",
    port: int | None = None,
    root_path: str = "",
) -> None:
    """Run the composed application with uvicorn, on the configured port unless
    ``port`` overrides it."""
    uvicorn = import_module("uvicorn")
    uvicorn.run(app, host=host, port=serving_port(port), root_path=root_path)
