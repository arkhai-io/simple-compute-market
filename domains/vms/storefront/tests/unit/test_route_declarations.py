"""Every VM storefront route is declared to the admission core as the table
below gives it -- each operation's exact-retry resolution, admitted roles and
whether it acts on one object -- or marked unauthenticated.

Each route's declaration -- the operation it binds, the roles it admits, how an
exact retry is resolved, and whether its operation acts on one object -- is read
from the application's own route table, through the framework's dependency tree,
as the core's route inventory reads it.
"""

from __future__ import annotations

from typing import Any

import injected_time
import pytest
from fastapi.routing import APIRoute
from market_authenticated_requests import ContractAdmission, RouteAdmission
from market_authenticated_requests.application import served_routes
from market_identity import ExactRetry

import market_storefront.server as server
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)

R, D = ExactRetry.RECORDED, ExactRetry.RERUN
ADMIN, BUYER, SELLER, SERVICE = (
    frozenset({"admin"}),
    frozenset({"buyer"}),
    frozenset({"seller"}),
    frozenset({"service"}),
)

#: Each operation's declaration: its resolution, the roles it admits, and whether
#: it acts on one object.
DECLARED: dict[str, tuple[ExactRetry, frozenset[str], bool]] = {
    # Administrator writes whose outcome is recorded.
    "admin_pause": (R, ADMIN, False),
    "admin_resume": (R, ADMIN, False),
    "admin_pause_lifecycle_loops": (R, ADMIN, False),
    "admin_resume_lifecycle_loops": (R, ADMIN, False),
    "admin_run_lifecycle_cycle": (R, ADMIN, True),
    "admin_pause_listing": (R, ADMIN, True),
    "admin_resume_listing": (R, ADMIN, True),
    "admin_reserve_capacity": (R, ADMIN, False),
    "admin_release_reservations": (R, ADMIN, False),
    "admin_refresh_site_projections": (R, ADMIN, False),
    "admin_delete_introduction_payloads": (R, ADMIN, True),
    "admin_advance_negotiation": (R, ADMIN, True),
    "admin_force_accept_negotiation": (R, ADMIN, True),
    # The storefront's own seller writes and the buyer's reclaim and rounds.
    "create_listing": (R, SELLER, False),
    "close_listing": (R, SELLER, True),
    "refund_listing": (R, SELLER, True),
    "claim_listing": (R, SELLER, True),
    "arbitrate_listing": (R, SELLER, True),
    "reclaim_listing": (R, BUYER, True),
    "negotiate_new": (R, BUYER, True),
    "negotiate_continue": (R, BUYER, True),
    # Re-run: keyed, monotonic, credential- or contact-bearing, and reads.
    "settle_escrow": (D, BUYER, True),
    "settle_status": (D, BUYER, True),
    "refund_settlement": (D, SELLER, True),
    "deal_heartbeat": (D, BUYER, True),
    "introduction_start": (D, BUYER, True),
    "introduction_read": (D, frozenset({"buyer", "seller"}), True),
    "introduction_end": (D, frozenset({"buyer", "seller"}), True),
    "admin_interrupt_deal": (D, ADMIN, True),
    "admin_rotate_identity": (D, ADMIN, True),
    "admin_retire_identity": (D, ADMIN, True),
    "admin_time": (D, ADMIN, False),
    "fulfillment_capacity_released": (D, SERVICE, True),
    "lease_ended": (D, SERVICE, True),
    "lifecycle_submit": (D, ADMIN, True),
    "lifecycle_peer": (D, BUYER, True),
    "admin_evaluate_negotiation": (D, ADMIN, True),
    "admin_verify_settlement": (D, ADMIN, True),
    "admin_evaluate_settlement": (D, ADMIN, True),
    "admin_dry_run_lifecycle_cycle": (D, ADMIN, True),
    "admin_system_status": (D, frozenset({"admin", "service"}), False),
    "admin_system_events": (D, ADMIN, False),
    "admin_list_negotiations": (D, ADMIN, True),
    "admin_get_negotiation": (D, ADMIN, True),
    "admin_settle_wait": (D, ADMIN, True),
    "admin_identity_status": (D, ADMIN, False),
    "lifecycle_list": (D, ADMIN, False),
    "lifecycle_seller_read": (D, ADMIN, True),
    "lifecycle_buyer_read": (D, BUYER, True),
}

#: Served without authentication: health, its versioned alias, the storefront's
#: own listings, and the OpenAPI pages.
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

#: The routes a kit's contract binds request by request, whose declarations
#: that kit's suite proves: the pool-override kit's four operations on one path,
#: and the capacity-publication kit's publication approval operations.
CONTRACT_ADMITTED = {
    ("PUT", "/api/v1/admin/pool-overrides"),
    ("GET", "/api/v1/admin/pool-overrides"),
    ("DELETE", "/api/v1/admin/pool-overrides"),
    ("POST", "/api/v1/admin/publication-approvals"),
    ("GET", "/api/v1/admin/publication-approvals"),
}


def _admissions(dependant: Any) -> list[Any]:
    found = [dependant.call] if isinstance(dependant.call, (RouteAdmission, ContractAdmission)) else []
    for child in dependant.dependencies:
        found.extend(_admissions(child))
    return found


@pytest.fixture
def app() -> Any:
    # The time-setting route is mounted only under injected time.
    previous = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(1_800_000_000))
    try:
        yield server.build_vm_storefront_app(
            registry=build_vm_storefront_registry(build_vm_storefront_domain())
        )
    finally:
        injected_time.install(previous)


def _routes(app: Any) -> list[tuple[str, str, Any]]:
    routes = []
    for route in served_routes(app.wrapped):
        original = getattr(route, "original_route", route)
        for method in sorted(getattr(route, "methods", None) or ()):
            routes.append((method, route.path, original))
    return routes


def test_every_route_is_declared_as_the_route_table_gives_it(app: Any) -> None:
    declared: dict[str, tuple[ExactRetry, frozenset[str], bool]] = {}
    for method, path, route in _routes(app):
        if path in UNAUTHENTICATED:
            assert not (isinstance(route, APIRoute) and _admissions(route.dependant)), path
            continue
        assert isinstance(route, APIRoute), f"{method} {path}"
        admissions = _admissions(route.dependant)
        assert len(admissions) == 1, f"{method} {path} admits {len(admissions)} times"
        (admission,) = admissions
        if (method, path) in CONTRACT_ADMITTED:
            assert isinstance(admission, ContractAdmission), f"{method} {path}"
            continue
        assert isinstance(admission, RouteAdmission), f"{method} {path}"
        # Whether the route derives a resource is whether its operation has a target.
        declared[admission.operation] = (
            admission.exact_retry,
            admission.roles,
            admission._resource is not None,
        )

    assert declared == DECLARED


def test_the_lifecycle_loop_controls_precede_the_lifecycle_routes_they_match(app: Any) -> None:
    order = [(method, path) for method, path, _ in _routes(app)]

    lifecycle = order.index(("POST", "/api/v1/admin/lifecycle/{negotiation_id}"))
    assert order.index(("POST", "/api/v1/admin/lifecycle/pause")) < lifecycle
    assert order.index(("POST", "/api/v1/admin/lifecycle/resume")) < lifecycle
