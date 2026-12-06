from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import injected_time
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import apicredits_service.container as _container_module
from apicredits_service.admission import credits_core
from apicredits_service.config import authority_config, settings
from apicredits_service.controllers.keys_controller import make_keys_router
from apicredits_service.controllers.routes_controller import make_routes_router
from apicredits_service.controllers.system_controller import (
    make_health_router,
    make_system_router,
    make_time_router,
)
from apicredits_service.identity import signed_authentication_enabled
from arkhai_api_authority import load_pool_directory, route_resource_inventory, route_table
from market_authenticated_requests import Unauthenticated, install
from market_site.auth import HEALTH_PATH
from market_site.router import make_capacity_router
from apicredits_service.middleware.auth import AdminKeyAuthMiddleware


logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# The process's time source, installed before the application is built and
# before anything reads the time: `time.source`, "wall" unless set "injected";
# any other value refuses startup naming the setting and the value. The site
# ledger this service hosts reads it too.
injected_time.install(
    injected_time.source_for(
        injected_time.WALL
        if settings.configured_time_source is None
        else settings.configured_time_source,
        setting="time.source",
    )
)


def announce_time_source(source: injected_time.TimeSource) -> None:
    """Log an injected source at startup; a wall-time service logs nothing here."""
    if source.name == injected_time.INJECTED:
        logger.info(
            '[STARTUP] time.source is "injected": time is held at %s until set '
            "through POST /api/v1/system/time",
            source.now(),
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting API-credits service...")
    announce_time_source(injected_time.installed())
    _container_module.init()
    logger.info("Database initialised")
    if signed_authentication_enabled():
        async with credits_core.sweeping():
            yield
    else:
        yield
    logger.info("Shutdown complete")


# The FastAPI application; with signed authentication enabled, the admission core
# wraps it as ``app`` below, once every route is mounted.
api = FastAPI(
    title="API-Credits Service",
    version="0.1.0",
    description=(
        "Keys, prepaid credit grants, and consumption accounting for "
        "token-gated services sold on the marketplace, plus this site's "
        "quota ledger.\n\n"
        "## Authentication\n\n"
        "Every request but health, the version probe and the OpenAPI pages "
        "carries a marketplace signature under the version 3 request "
        "profile, and every answer naming a request is signed in return -- "
        "refusals included. Callers "
        "are authorised by role: `seller` for the storefront selling these "
        "credits, `service` for the gated application spending them, and "
        "`admin` for manual operation.\n\n"
        "A deployment with no identity provisioned falls back to the "
        "`X-Admin-Key` shared-secret gate.\n\n"
        "Callers are the seller's storefront (issuance, guard lookups, "
        "capacity) and the gated service's middlewares (consume/verify). "
        "`/health`, `/api/v1/system/health`, `/api/v1/system/version` and the "
        "OpenAPI pages bypass authentication."
    ),
    openapi_tags=[
        {
            "name": "keys",
            "description": (
                "Issuance (market-facing), consume/verify "
                "(middleware-facing), and key administration."
            ),
        },
        {
            "name": "capacity",
            "description": (
                "Site-authority quota ledger — snapshot, probe, "
                "reserve/commit/release, and the versioned event feed."
            ),
        },
        {
            "name": "routes",
            "description": "The routes this provider serves, registered by its operator.",
        },
        {"name": "system", "description": "Health, version, status, and time."},
    ],
    lifespan=lifespan,
)

# Paths served without a signature: liveness, and the versioned health and
# version pair, which exist so an orchestrator can probe this service without
# holding a marketplace credential. The core marks the OpenAPI pages itself.
UNAUTHENTICATED = Unauthenticated.of(
    HEALTH_PATH,
    "/api/v1/system/health",
    "/api/v1/system/version",
)

if not signed_authentication_enabled():
    # No identity provisioned. Keeping the shared-secret gate is the honest
    # fallback: the alternative is an open service, and half-enabling signed
    # authentication would verify callers and then answer them unsigned --
    # the one failure the kit's client cannot read at all.
    logger.warning(
        "No site signing credential or trusted principals configured; "
        "falling back to the X-Admin-Key gate. Marketplace-signed callers "
        "will be refused."
    )
    api.add_middleware(
        AdminKeyAuthMiddleware,
        admin_key=str(settings.storefront_admin_key or ""),
    )
api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
#
# URL hierarchy:
#   /health                          <- bare liveness probe (no prefix)
#   /api/v1/system/*                 <- versioned health + version, status, time
#   /api/v1/issuance                 <- deal fulfillment (storefront)
#   /api/v1/keys/*                   <- consume/verify, admin, guard lookup
#   /api/v1/routes/*                 <- the provider's routes (operator)
#   /api/v1/capacity/*               <- site quota ledger (market_site)
# ---------------------------------------------------------------------------
api.include_router(make_health_router())                                       # /health
api.include_router(                                                            # /api/v1/system/*
    make_system_router(lambda: _container_module.resolved_system_service),
    prefix="/api/v1",
)
api.include_router(                                                            # /api/v1/issuance, /api/v1/keys/*
    make_keys_router(lambda: _container_module.resolved_route_service),
    prefix="/api/v1",
)
api.include_router(                                                            # /api/v1/routes/*
    make_routes_router(lambda: _container_module.resolved_provider_route_service),
    prefix="/api/v1",
)
api.include_router(                                                            # /api/v1/capacity/*
    make_capacity_router(
        lambda: _container_module.resolved_capacity_ledger_service,
        # A route's served facts reach a storefront as its row's publication view.
        get_resource_inventory=lambda: route_resource_inventory(
            _container_module.resolved_session_factory,
            _container_module.resolved_capacity_ledger_service,
            authority_config.profile,
        ),
        # The resource-pool projection carries each pool's declarations, which
        # a storefront resolves to bind a listing with its pool's backing.
        get_pool_directory=lambda: load_pool_directory(
            _container_module.resolved_session_factory
        ),
    ),
    prefix="/api/v1",
)
# The time-setting route, mounted only while the source installed above is
# injected: a wall-time service serves no such route, and its time is changed
# only by reconfiguring and restarting it.
if injected_time.TimeRouteService(injected_time.installed()).settable:
    api.include_router(                                                        # /api/v1/system/time
        make_time_router(lambda: _container_module.resolved_system_service),
        prefix="/api/v1",
    )


# Both route tables under the admission core: the authority's contracts, adapted
# from the declarations its clients sign from, and the site's capacity
# contracts, which `kit/site` owns because it defines those paths. The core
# refuses to start over a route neither declares nor marks, so adding a route
# without a contract fails loudly.
if signed_authentication_enabled():
    app = install(api, credits_core, routes=route_table(), unauthenticated=UNAUTHENTICATED)
else:
    app = api


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
    )
