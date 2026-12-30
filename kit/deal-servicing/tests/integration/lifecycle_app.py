"""The lifecycle routes as a storefront mounts them: under its admission core.

The core is the one a storefront composes, reduced to what the lifecycle routes
need: the storefront's signer, its administrators trusted under ``admin``, every
verified principal admitted under ``buyer`` (each route checks the Agreement's
buyer), a replay store on the servicing database, and the routes' signed-outcome
capture. The replay table is created as a storefront chain's migration creates it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION, AdmissionCore, RouteAdmission, Unauthenticated, install, path_resource,
    sqlite_replay_store,
)
from market_deal_lifecycle_client.seller import SellerLifecycleClient
from market_deal_lifecycle_contracts.routes import has_target, lifecycle_route
from market_identity import Identity, RequestBinding, Signer, TrustedIdentitySet, verify_market_response
from storefront_client import StorefrontClient

from market_deal_servicing import (
    LifecycleRouteServices, create_lifecycle_router, lifecycle_handlers, lifecycle_outcome_capture,
)
from market_deal_servicing.evidence import transaction


_ADMIN = "/api/v1/admin/lifecycle"
_DEAL = "/api/v1/negotiations/{negotiation_id}/lifecycle"
_PATHS = {
    "lifecycle_list": _ADMIN, "lifecycle_submit": _ADMIN + "/{negotiation_id}",
    "lifecycle_seller_read": _ADMIN + "/{negotiation_id}", "lifecycle_peer": _DEAL, "lifecycle_buyer_read": _DEAL,
}


class AnyVerifiedPrincipal:
    """The buyer role's trust: every verified principal, the route checking the Agreement."""

    def allows(self, identity: Identity) -> bool:
        return True


def handlers_router(services: Callable[[], LifecycleRouteServices], *, core: AdmissionCore) -> APIRouter:
    """The kit's handlers on the paths a storefront's specification gives their operations."""

    router = APIRouter()
    for operation, handler in lifecycle_handlers(services).items():
        route = lifecycle_route(operation)
        admission = RouteAdmission(
            core, operation=operation, roles=route["roles"], exact_retry=route["exact_retry"],
            resource=path_resource(route["path_resource"]) if has_target(operation) else None,
        )
        router.add_api_route(_PATHS[operation], handler, methods=[route["method"]], dependencies=[Depends(admission)])
    return router


def lifecycle_app(
    path: Path, services: Callable[[], LifecycleRouteServices], *, seller: Signer, administrators: TrustedIdentitySet,
    router: Callable[..., APIRouter] = create_lifecycle_router,
) -> tuple[Any, AdmissionCore]:
    with transaction(path) as conn:
        SQLITE_REPLAY_TABLE_MIGRATION.apply(conn)
    core = AdmissionCore(
        signer=lambda: seller,
        trust=lambda role: administrators if role == "admin" else AnyVerifiedPrincipal(),
        store=sqlite_replay_store(lambda: sqlite3.connect(path)),
        on_signed_outcome=lifecycle_outcome_capture(services),
    )
    app = FastAPI()
    app.include_router(router(services, core=core))
    return install(app, core, unauthenticated=Unauthenticated.of()), core


def administrator_client(
    transport: httpx.AsyncBaseTransport, administrator: Signer, publishers: TrustedIdentitySet,
) -> tuple[StorefrontClient, SellerLifecycleClient]:
    storefront = StorefrontClient(
        "http://fixture", administrator, caller_role="admin", expected_publishers=publishers, transport=transport,
    )
    return storefront, SellerLifecycleClient(storefront)


def verified_by(
    response: httpx.Response, *, publishers: TrustedIdentitySet, method: str, operation: str,
    resource: str | None, request_id: str, now: int,
) -> bool:
    """Whether a raw request's answer is signed by the storefront over that request."""

    return verify_market_response(
        status=response.status_code, headers=response.headers, body=response.content,
        request=RequestBinding(method=method, operation=operation, resource=resource, request_id=request_id),
        expected_principals=publishers, now=now, max_skew=300,
    ).verified
