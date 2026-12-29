from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import Any

import injected_time
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import apicredits_service.container as _container_module
from apicredits_service.admission import credits_core
from apicredits_service.config import settings
from apicredits_service.controllers import keys_controller, system_controller
from apicredits_service.db.database import load_pool_directory
from apicredits_service.identity import signed_authentication_enabled
from apicredits_service.middleware.auth import AdminKeyAuthMiddleware
from market_authenticated_requests import ServiceRoutes, handlers_named, install_service, load_specification
from market_site.handlers import capacity_handlers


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


SPECIFICATION = load_specification("apicredits_service")

#: The function that handles each operation of the service's specification, which says
#: everything else about its route: the service's own, by the operation's name, and the
#: site authority's for the quota ledger it hosts.
HANDLERS = handlers_named(SPECIFICATION, keys_controller, system_controller)
SITE_HANDLERS = capacity_handlers(
    lambda: _container_module.resolved_capacity_ledger_service,
    # The resource-pool projection carries each pool's declarations, which
    # a storefront resolves to bind a listing with its pool's backing.
    get_pool_directory=lambda: load_pool_directory(_container_module.resolved_session_factory),
)


def create_application(conditions: Mapping[str, bool]) -> Any:
    """The service's application, serving the operations whose condition of the
    specification holds, or none, as ``conditions`` says of each."""

    api = FastAPI(title=SPECIFICATION.document["info"]["title"], lifespan=lifespan)
    signed = signed_authentication_enabled()
    if not signed:
        # No identity provisioned. Keeping the shared-secret gate is the honest
        # fallback: the alternative is an open service, and half-enabling signed
        # authentication would verify callers and then answer them unsigned --
        # the one failure the kit's client cannot read at all.
        logger.warning(
            "No site signing credential or trusted principals configured; "
            "falling back to the X-Admin-Key gate. Marketplace-signed callers "
            "will be refused."
        )
        api.add_middleware(AdminKeyAuthMiddleware, admin_key=str(settings.storefront_admin_key or ""))
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    routes = ServiceRoutes(SPECIFICATION, HANDLERS, SITE_HANDLERS, conditions=conditions)
    return install_service(api, routes, admission=credits_core if signed else None)


app = create_application(
    # A wall-time service serves no time-setting operation: its time is changed only by
    # reconfiguring and restarting it.
    {"injected-time": injected_time.TimeRouteService(injected_time.installed()).settable}
)


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
    )
