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
from fastapi import FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION, AdmissionCore, Unauthenticated, install, sqlite_replay_store,
)
from market_deal_lifecycle_client.seller import SellerLifecycleClient
from market_identity import Identity, RequestBinding, Signer, TrustedIdentitySet, verify_market_response
from storefront_client import StorefrontClient

from market_deal_servicing import LifecycleRouteServices, create_lifecycle_router, lifecycle_outcome_capture
from market_deal_servicing.evidence import transaction


class AnyVerifiedPrincipal:
    """The buyer role's trust: every verified principal, the route checking the Agreement."""

    def allows(self, identity: Identity) -> bool:
        return True


def lifecycle_app(
    path: Path, services: Callable[[], LifecycleRouteServices], *, seller: Signer, administrators: TrustedIdentitySet,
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
    app.include_router(create_lifecycle_router(services, core=core))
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
