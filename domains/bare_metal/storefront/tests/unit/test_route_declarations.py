"""Every route the bare-metal storefront serves is declared as the marketplace's
route table gives it, or marked unauthenticated.

Read from the composed application's own routes, so a route mounted without a
declaration, or declared otherwise than the table below, fails here before any
request reaches it.
"""

from __future__ import annotations

from typing import Any

from compute_provisioning_contracts.lease_ends import LEASE_ENDED_CALLBACK
from fastapi.routing import APIRoute
from market_authenticated_requests import ContractAdmission, RouteAdmission
from market_capacity_publication.approval_contract import (
    PUBLICATION_APPROVAL_ROUTES,
    PUBLICATION_APPROVALS_PATH,
)
from market_deal_lifecycle_contracts.routes import has_target
from market_deal_servicing import LIFECYCLE_OPERATIONS
from market_identity import ExactRetry
from market_pool_overrides import POOL_OVERRIDE_ROUTES, POOL_OVERRIDES_PATH

from arkhai_bare_metal_storefront.api import STOREFRONT_ROUTES, UNAUTHENTICATED_PATHS
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN
ADMIN, BUYER, SELLER, SERVICE = "admin", "buyer", "seller", "service"

#: Each declared route: its operation, the roles it admits, how an exact retry is
#: resolved, and whether its operation acts on one object.
DECLARED: dict[tuple[str, str], tuple[str, frozenset[str], ExactRetry, bool]] = {
    ("POST", "/api/v1/introductions"): ("introduction_start", frozenset({BUYER}), RERUN, True),
    ("GET", "/api/v1/introductions/{obligation_ref}"): ("introduction_read", frozenset({BUYER, SELLER}), RERUN, True),
    ("POST", "/api/v1/introductions/{obligation_ref}/end"): ("introduction_end", frozenset({BUYER, SELLER}), RERUN, True),
    ("DELETE", "/api/v1/admin/introductions/{obligation_ref}/payloads"): (
        "admin_delete_introduction_payloads", frozenset({ADMIN}), RECORDED, True,
    ),
    ("POST", "/api/v1/listings/{listing_id}/close"): ("close_listing", frozenset({SELLER}), RECORDED, True),
    ("POST", "/api/v1/listings/{listing_id}/pause"): ("admin_pause_listing", frozenset({ADMIN}), RECORDED, True),
    ("POST", "/api/v1/listings/{listing_id}/resume"): ("admin_resume_listing", frozenset({ADMIN}), RECORDED, True),
    ("POST", "/api/v1/negotiate/new"): ("negotiate_new", frozenset({BUYER}), RECORDED, True),
    ("POST", "/api/v1/negotiate/{negotiation_id}"): ("negotiate_continue", frozenset({BUYER}), RECORDED, True),
    ("POST", "/api/v1/admin/listings/{listing_id}/evaluate-negotiate"): (
        "admin_evaluate_negotiation", frozenset({ADMIN}), RERUN, True,
    ),
    ("POST", "/api/v1/listings/{listing_id}/negotiations/{negotiation_id}/force-accept"): (
        "admin_force_accept_negotiation", frozenset({ADMIN}), RECORDED, True,
    ),
    ("GET", "/api/v1/system/events"): ("admin_system_events", frozenset({ADMIN}), RERUN, False),
    ("GET", "/api/v1/listings/{listing_id}/negotiations"): ("admin_list_negotiations", frozenset({ADMIN}), RERUN, True),
    ("GET", "/api/v1/listings/{listing_id}/negotiations/{negotiation_id}"): (
        "admin_get_negotiation", frozenset({ADMIN}), RERUN, True,
    ),
    ("POST", "/api/v1/settle/{escrow_uid}"): ("settle_escrow", frozenset({BUYER}), RERUN, True),
    ("POST", "/api/v1/settlements/{negotiation_id}/refund"): ("refund_settlement", frozenset({SELLER}), RERUN, True),
    ("GET", "/api/v1/settle/{escrow_uid}/status"): ("settle_status", frozenset({BUYER}), RERUN, True),
    ("GET", "/api/v1/fulfillments/{negotiation_id}/status"): (
        "bare_metal_fulfillment_status", frozenset({BUYER}), RERUN, True,
    ),
    ("GET", "/api/v1/fulfillments/{negotiation_id}/access"): (
        "bare_metal_fulfillment_access", frozenset({BUYER}), RERUN, True,
    ),
    ("GET", "/api/v1/fulfillments/{negotiation_id}/result"): (
        "bare_metal_fulfillment_result", frozenset({BUYER}), RERUN, True,
    ),
    ("GET", "/api/v1/evidence/bare-metal/{evidence_digest}"): (
        "resolve_bare_metal_lease_ready_evidence", frozenset({BUYER, SELLER, ADMIN}), RERUN, True,
    ),
    ("GET", "/api/v1/system/status"): ("admin_system_status", frozenset({ADMIN, SERVICE}), RERUN, False),
    ("POST", "/api/v1/admin/settle/{escrow_uid}/verify"): ("admin_verify_settlement", frozenset({ADMIN}), RERUN, True),
    ("POST", "/api/v1/admin/settle/{escrow_uid}/evaluate"): (
        "admin_evaluate_settlement", frozenset({ADMIN}), RERUN, True,
    ),
    ("GET", "/api/v1/admin/settle/{escrow_uid}/wait"): ("admin_settle_wait", frozenset({ADMIN}), RERUN, True),
    ("POST", "/api/v1/admin/portfolio/reservations"): ("admin_reserve_capacity", frozenset({ADMIN}), RECORDED, False),
    ("POST", "/api/v1/admin/deals/{negotiation_id}/interrupt"): ("admin_interrupt_deal", frozenset({ADMIN}), RERUN, True),
    ("POST", "/api/v1/admin/fulfillment/events/capacity-released"): (
        "fulfillment_capacity_released", frozenset({SERVICE}), RERUN, True,
    ),
    (LEASE_ENDED_CALLBACK["method"], LEASE_ENDED_CALLBACK["path"]): ("lease_ended", frozenset({SERVICE}), RERUN, True),
    ("POST", "/api/v1/admin/identity/rotations"): ("admin_rotate_identity", frozenset({ADMIN}), RERUN, True),
    ("POST", "/api/v1/admin/identity/retirements"): ("admin_retire_identity", frozenset({ADMIN}), RERUN, True),
    ("GET", "/api/v1/admin/identity/status"): ("admin_identity_status", frozenset({ADMIN}), RERUN, False),
    ("POST", "/api/v1/admin/pause"): ("admin_pause", frozenset({ADMIN}), RECORDED, False),
    ("POST", "/api/v1/admin/resume"): ("admin_resume", frozenset({ADMIN}), RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/pause"): ("admin_pause_lifecycle_loops", frozenset({ADMIN}), RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/resume"): ("admin_resume_lifecycle_loops", frozenset({ADMIN}), RECORDED, False),
    ("POST", "/api/v1/admin/lifecycle/{loop}/run-cycle"): ("admin_run_lifecycle_cycle", frozenset({ADMIN}), RECORDED, True),
    ("POST", "/api/v1/admin/lifecycle/{loop}/dry-run"): (
        "admin_dry_run_lifecycle_cycle", frozenset({ADMIN}), RERUN, True,
    ),
    ("GET", "/api/v1/admin/lifecycle"): ("lifecycle_list", frozenset({ADMIN}), RERUN, False),
    ("POST", "/api/v1/admin/lifecycle/{negotiation_id}"): ("lifecycle_submit", frozenset({ADMIN}), RERUN, True),
    ("GET", "/api/v1/admin/lifecycle/{negotiation_id}"): ("lifecycle_seller_read", frozenset({ADMIN}), RERUN, True),
    ("POST", "/api/v1/negotiations/{negotiation_id}/lifecycle"): ("lifecycle_peer", frozenset({BUYER}), RERUN, True),
    ("GET", "/api/v1/negotiations/{negotiation_id}/lifecycle"): ("lifecycle_buyer_read", frozenset({BUYER}), RERUN, True),
}

#: The routes served without authentication: health, the OpenAPI pages, and the
#: public listing reads.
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

#: The pool-override routes, each serving the operations the kit's contract binds.
POOL_OVERRIDE_OPERATIONS = {
    "PUT": {"admin_put_pool_override": (RECORDED, True)},
    "GET": {"admin_get_pool_override": (RERUN, True), "admin_list_pool_overrides": (RERUN, False)},
    "DELETE": {"admin_delete_pool_override": (RECORDED, True)},
}


#: The publication approval routes, one path serving the operations the
#: capacity-publication kit's contract binds.
PUBLICATION_APPROVAL_OPERATIONS = {
    "POST": ("admin_approve_publication", RECORDED, True),
    "GET": ("admin_list_publication_approvals", RERUN, False),
}


def _app() -> Any:
    domain = get_market_domain_contract()
    return build_bare_metal_storefront_app(registry=build_bare_metal_storefront_registry(domain=domain))


def _admission(route: APIRoute) -> Any:
    found = [
        dependency.call
        for dependency in route.dependant.dependencies
        if isinstance(dependency.call, (RouteAdmission, ContractAdmission))
    ]
    return found[0] if found else None


def _routes() -> list[tuple[str, str, Any]]:
    return [
        (method, route.path, _admission(route) if isinstance(route, APIRoute) else None)
        for route in _app().routes
        for method in sorted(getattr(route, "methods", None) or {"*"})
        if method != "HEAD"
    ]


def _has_target(method: str, path: str, operation: str) -> bool:
    if operation in LIFECYCLE_OPERATIONS:
        return has_target(operation)
    (route,) = [route for route in STOREFRONT_ROUTES if (route.method, route.path) == (method, path)]
    return route.resource is not None


def test_every_declared_route_is_the_tables() -> None:
    declared = {
        (method, path): (
            admission.operation,
            admission.roles,
            admission.exact_retry,
            _has_target(method, path, admission.operation),
        )
        for method, path, admission in _routes()
        if isinstance(admission, RouteAdmission)
    }

    assert declared == DECLARED


def test_the_time_setting_route_is_declared_where_it_is_mounted() -> None:
    (route,) = [route for route in STOREFRONT_ROUTES if route.path == "/api/v1/admin/time"]

    assert (route.method, route.operation, route.roles, route.exact_retry, route.resource) == (
        "POST", "admin_time", frozenset({ADMIN}), RERUN, None,
    )
    assert route.mounted_with_time


def test_every_other_route_is_contract_bound_or_marked_unauthenticated() -> None:
    contract_bound = {
        (method, path) for method, path, admission in _routes() if isinstance(admission, ContractAdmission)
    }
    unmarked = {path for _, path, admission in _routes() if admission is None}

    assert contract_bound == {
        *((method, POOL_OVERRIDES_PATH) for method in POOL_OVERRIDE_OPERATIONS),
        *((method, PUBLICATION_APPROVALS_PATH) for method in PUBLICATION_APPROVAL_OPERATIONS),
    }
    assert unmarked == UNAUTHENTICATED
    assert set(UNAUTHENTICATED_PATHS) | {"/health"} == UNAUTHENTICATED - {
        "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc",
    }


def test_the_pool_override_operations_are_the_tables() -> None:
    bound: dict[str, dict[str, tuple[ExactRetry, bool]]] = {}
    for operation, route in POOL_OVERRIDE_ROUTES.items():
        assert route.roles == frozenset({ADMIN})
        bound.setdefault(route.method, {})[operation] = (route.exact_retry, route.has_target)

    assert bound == POOL_OVERRIDE_OPERATIONS


def test_the_publication_approval_operations_are_the_tables() -> None:
    bound = {
        route.method: (operation, route.exact_retry, route.has_target)
        for operation, route in PUBLICATION_APPROVAL_ROUTES.items()
        if route.roles == frozenset({ADMIN})
    }

    assert bound == PUBLICATION_APPROVAL_OPERATIONS


def test_the_loop_pause_and_resume_precede_the_lifecycle_submit_matching_them() -> None:
    order = [(method, path) for method, path, _ in _routes()]

    submit = order.index(("POST", "/api/v1/admin/lifecycle/{negotiation_id}"))
    assert order.index(("POST", "/api/v1/admin/lifecycle/pause")) < submit
    assert order.index(("POST", "/api/v1/admin/lifecycle/resume")) < submit
