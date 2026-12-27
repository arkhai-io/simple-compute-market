"""Every route the API-credit storefront serves is declared as the storefronts'
route table gives it -- each operation's roles, exact-retry resolution and
target -- or marked unauthenticated."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.routing import APIRoute
from market_authenticated_requests import RouteAdmission
from market_identity import ExactRetry

import apicredits_storefront.server as server
from apicredits_storefront.admission import ALL_UNAUTHENTICATED_PATHS, ROUTES
from tests.admission import admitted

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN

#: (method, path) -> (operation, roles, exact retry, has a target), from the
#: storefronts' rows of the route table, as the API-credit storefront serves them.
EXPECTED = {
    ("GET", "/api/v1/system/status"): ("admin_system_status", {"admin"}, RERUN, False),
    ("GET", "/api/v1/system/events"): ("admin_system_events", {"admin"}, RERUN, False),
    ("POST", "/api/v1/listings/{listing_id}/pause"): ("admin_pause_listing", {"admin"}, RECORDED, True),
    ("POST", "/api/v1/listings/{listing_id}/resume"): ("admin_resume_listing", {"admin"}, RECORDED, True),
    ("POST", "/api/v1/listings/publish-from-quota"): ("create_listing", {"seller"}, RECORDED, False),
    ("POST", "/api/v1/listings/{listing_id}/close"): ("close_listing", {"seller"}, RECORDED, True),
    ("POST", "/api/v1/negotiate/new"): ("negotiate_new", {"buyer"}, RECORDED, True),
    ("POST", "/api/v1/negotiate/{neg_id}"): ("negotiate_continue", {"buyer"}, RECORDED, True),
    ("GET", "/api/v1/listings/{listing_id}/negotiations"): ("admin_list_negotiations", {"admin"}, RERUN, True),
    ("GET", "/api/v1/listings/{listing_id}/negotiations/{neg_id}"): (
        "admin_get_negotiation", {"admin"}, RERUN, True,
    ),
    ("POST", "/api/v1/listings/{listing_id}/negotiations/{neg_id}/advance"): (
        "admin_advance_negotiation", {"admin"}, RECORDED, True,
    ),
    ("POST", "/api/v1/listings/{listing_id}/negotiations/{neg_id}/force-accept"): (
        "admin_force_accept_negotiation", {"admin"}, RECORDED, True,
    ),
    ("POST", "/api/v1/settle/{escrow_uid}"): ("settle_escrow", {"buyer"}, RERUN, True),
    ("GET", "/api/v1/settle/{escrow_uid}/status"): ("settle_status", {"buyer"}, RERUN, True),
    ("POST", "/api/v1/settlements/{negotiation_id}/refund"): ("refund_settlement", {"seller"}, RERUN, True),
    ("GET", "/api/v1/admin/settle/{escrow_uid}/wait"): ("admin_settle_wait", {"admin"}, RERUN, True),
    ("POST", "/api/v1/admin/pause"): ("admin_pause", {"admin"}, RECORDED, False),
    ("POST", "/api/v1/admin/resume"): ("admin_resume", {"admin"}, RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/pause"): ("admin_pause_lifecycle_loops", {"admin"}, RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/resume"): ("admin_resume_lifecycle_loops", {"admin"}, RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/{loop}/run-cycle"): ("admin_run_lifecycle_cycle", {"admin"}, RECORDED, True),
    ("POST", "/api/v1/admin/lifecycle/{loop}/dry-run"): ("admin_dry_run_lifecycle_cycle", {"admin"}, RERUN, True),
    ("POST", "/api/v1/admin/time"): ("admin_time", {"admin"}, RERUN, False),
}

#: Health, its versioned alias, the public listing reads and the OpenAPI pages.
UNAUTHENTICATED = {
    "/health",
    "/api/v1/system/health",
    "/api/v1/listings",
    "/api/v1/listings/{listing_id}",
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
}


def _every_route() -> FastAPI:
    """Every router the storefront can mount, the time route's included."""
    app = FastAPI()
    for router in (
        server.system_router,
        server.listings_router,
        server.negotiate_router,
        server.negotiations_router,
        server.settle_router,
        server.settlements_router,
        server.admin_settle_router,
        server.lifecycle_router,
        server.trading_pause_router,
        server.time_router,
    ):
        app.include_router(router)
    return app


def _admission(route: APIRoute) -> RouteAdmission | None:
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        if isinstance(dependant.call, RouteAdmission):
            return dependant.call
        pending.extend(dependant.dependencies)
    return None


def test_every_route_is_declared_as_the_route_table_gives_it_or_marked():
    app = _every_route()
    declared = {}
    marked = set()
    for route in app.routes:
        admission = _admission(route) if isinstance(route, APIRoute) else None
        for method in (getattr(route, "methods", None) or ()) - {"HEAD"}:
            if admission is None:
                marked.add(route.path)
                continue
            declared[(method, route.path)] = (
                admission.operation,
                set(admission.roles),
                admission.exact_retry,
                ROUTES[admission.operation].target is not None,
            )

    assert declared == EXPECTED
    assert marked == UNAUTHENTICATED
    assert set(ALL_UNAUTHENTICATED_PATHS) | {
        "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc",
    } == UNAUTHENTICATED


def test_the_core_installs_over_every_route_the_storefront_can_mount():
    # ``install`` refuses an application with a route neither declared nor
    # marked, so installing it is the proof.
    assert admitted(_every_route()).wrapped.routes
