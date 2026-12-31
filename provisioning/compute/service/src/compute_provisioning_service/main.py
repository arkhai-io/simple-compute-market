from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import Any

import injected_time
import uvicorn
from compute_provisioning.route_errors import ProvisioningRouteError
from compute_provisioning.startup import (
    start_compute_provisioning_runtime,
    stop_compute_provisioning_runtime,
)
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from market_authenticated_requests import install_service

from compute_provisioning_service import app_runtime
from compute_provisioning_service.admission import provisioning_core
from compute_provisioning_service.config import settings
from compute_provisioning_service.container import container, mock_profile_active
from compute_provisioning_service.middleware.rate_limit import AgentRateLimitMiddleware
from compute_provisioning_service.routes import SPECIFICATION, provisioning_routes

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# The process's time source, installed before the application is built and
# before anything reads the time: `time.source`, "wall" unless set "injected";
# any other value refuses startup naming the setting and the value.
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
    logger.info("Starting provisioning service...")
    announce_time_source(injected_time.installed())

    runtime = await start_compute_provisioning_runtime(
        startup_steps=app_runtime.startup_steps(),
        background_tasks=app_runtime.background_tasks,
        logger=logger,
    )

    try:
        async with provisioning_core.sweeping():
            yield
    finally:
        logger.info("Shutdown initiated...")
        await stop_compute_provisioning_runtime(
            runtime,
            shutdown_steps=app_runtime.shutdown_steps(),
            logger=logger,
        )
        logger.info("Shutdown complete")


async def _answer_refusal(_: Request, refusal: Exception) -> JSONResponse:
    """Answer a route service's refusal, whichever component's, with its status and detail."""
    assert isinstance(refusal, ProvisioningRouteError)
    return JSONResponse({"detail": refusal.detail}, status_code=refusal.status_code)


def create_application(conditions: Mapping[str, bool]) -> Any:
    """The service's application, serving the operations whose condition of the
    specification holds, or none, as ``conditions`` says of each."""

    api = FastAPI(title=SPECIFICATION.document["info"]["title"], lifespan=lifespan)
    # The admission core wraps the whole application, so each middleware runs only
    # for a request it admitted, or for one it passes on unauthenticated.
    api.add_middleware(
        AgentRateLimitMiddleware,
        enabled=settings.enable_rate_limiting,
        max_requests=settings.rate_limit_requests_per_minute,
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    api.add_exception_handler(ProvisioningRouteError, _answer_refusal)
    # Expose the container on the application for integration test overrides.
    api.container = container  # type: ignore[attr-defined]
    return install_service(api, provisioning_routes(conditions), admission=provisioning_core)


app = create_application(
    {
        # A wall-time service serves no time-setting operation: its time is changed only
        # by reconfiguring and restarting it.
        "injected-time": injected_time.TimeRouteService(injected_time.installed()).settable,
        "mock-profile": mock_profile_active(),
    }
)


def run() -> None:
    """Run the supported compute provisioning API command."""
    uvicorn.run(
        "compute_provisioning_service.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    run()
