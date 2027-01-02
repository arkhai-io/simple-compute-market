"""A storefront serving the lifecycle operations alone, and each party's calls to it.

The storefront mounts the kit's handlers from a specification that states those operations,
as every storefront does, under the admission core one composes, reduced to what the
lifecycle needs: the storefront's signer, its administrators trusted under ``admin``, every
verified principal admitted under ``buyer`` (each handler checks the Agreement's buyer), a
replay store on the servicing database, and the handlers' signed-outcome capture. The replay
table is created as a storefront chain's migration creates it. A party signs and verifies
beneath an HTTP client as the generated clients do, and never imports one, which belongs to
the market whose storefront it calls. Three of the kit's examples and its route tests run
over this module.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION, AdmissionCore, ServiceRoutes, install_service, read_specification,
    sqlite_replay_store,
)
from market_deal_lifecycle_buyer import SignedExchanges, StorefrontPeer
from market_deal_lifecycle_contracts.routes import has_target, lifecycle_route
from market_identity import (
    EnvelopeCapture, Identity, RequestBinding, Signer, TrustedIdentitySet, verify_market_response,
)
from market_signed_http import SigningTransport, request_identity

from market_deal_servicing import LifecycleRouteServices, lifecycle_handlers, lifecycle_outcome_capture
from market_deal_servicing.evidence import transaction

BASE_URL = "http://fixture"

_ADMIN = "/api/v1/admin/lifecycle"
_DEAL = "/api/v1/negotiations/{negotiation_id}/lifecycle"
_PATHS = {
    _ADMIN: ("lifecycle_list",),
    _ADMIN + "/{negotiation_id}": ("lifecycle_seller_read", "lifecycle_submit"),
    _DEAL: ("lifecycle_buyer_read", "lifecycle_peer"),
    _DEAL + "/delivery": ("lifecycle_buyer_delivery_read",),
}


def _operation(operation: str) -> dict[str, Any]:
    route = lifecycle_route(operation)
    deal = {"name": "negotiation_id", "in": "path", "required": True, "schema": {"type": "string"}}
    return {
        "operationId": operation,
        "parameters": [deal] if has_target(operation) else [],
        "responses": {"200": {"description": "The operation's answer."}},
        "x-scm-operation": {
            "access": "signed",
            "signed_operation": operation,
            "roles": sorted(route["roles"]),
            "resource": {"value": "{$request.path.negotiation_id}"} if has_target(operation) else None,
            "exact_retry": route["exact_retry"].value,
        },
    }


#: The specification of a storefront that serves the lifecycle operations alone.
DOCUMENT: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Lifecycle operations", "version": "0.1.0"},
    "x-scm-service": {
        "version": "1",
        "request_profile": "arkhai.market-request-signature.v3",
        "response_profile": "arkhai.market-response-signature.v3",
    },
    "paths": {
        path: {lifecycle_route(operation)["method"].lower(): _operation(operation) for operation in operations}
        for path, operations in _PATHS.items()
    },
}


class AnyVerifiedPrincipal:
    """The buyer role's trust: every verified principal, the handler checking the Agreement."""

    def allows(self, identity: Identity) -> bool:
        return True


def lifecycle_app(
    path: Path, services: Callable[[], LifecycleRouteServices], *, seller: Signer, administrators: TrustedIdentitySet,
) -> Any:
    with transaction(path) as conn:
        SQLITE_REPLAY_TABLE_MIGRATION.apply(conn)
    core = AdmissionCore(
        signer=lambda: seller,
        trust=lambda role: administrators if role == "admin" else AnyVerifiedPrincipal(),
        store=sqlite_replay_store(lambda: sqlite3.connect(path)),
        on_signed_outcome=lifecycle_outcome_capture(services),
    )
    routes = ServiceRoutes(read_specification(DOCUMENT), lifecycle_handlers(services), conditions={})
    return install_service(FastAPI(), routes, admission=core)


class LifecycleParty:
    """One party's calls to the storefront ``app`` serves, signed as ``signer`` in ``role``.

    Each returns its answer's body as the storefront sent it. It raises
    ``market_signed_http.RefusalError`` where the storefront refuses, and where its answer is
    not one of ``trusted``'s. A buyer's are its ``LifecycleCalls``. An exact retry repeats the
    ``request_id`` of its first request, and so its origin, while time stands.
    """

    def __init__(
        self, app: Any, signer: Signer, role: str, *, trusted: TrustedIdentitySet, capture: EnvelopeCapture | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(base_url=BASE_URL, transport=SigningTransport(
            httpx.ASGITransport(app=app), document=DOCUMENT, base_url=BASE_URL, signer=signer, role=role,
            trusted=trusted, capture=capture,
        ))

    async def __aenter__(self) -> LifecycleParty:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._http.aclose()

    async def lifecycle_peer(self, negotiation_id: str, message: dict[str, Any], *, request_id: str) -> bytes:
        return await self._send("POST", _DEAL.format(negotiation_id=negotiation_id), message, request_id)

    async def lifecycle_read(self, negotiation_id: str) -> bytes:
        return await self._send("GET", _DEAL.format(negotiation_id=negotiation_id))

    async def lifecycle_delivery_read(self, negotiation_id: str) -> bytes:
        return await self._send("GET", _DEAL.format(negotiation_id=negotiation_id) + "/delivery")

    async def lifecycle_submit(
        self, negotiation_id: str, command: dict[str, Any], *, request_id: str | None = None,
    ) -> bytes:
        return await self._send("POST", f"{_ADMIN}/{negotiation_id}", command, request_id)

    async def lifecycle_seller_read(self, negotiation_id: str) -> bytes:
        return await self._send("GET", f"{_ADMIN}/{negotiation_id}")

    async def lifecycle_list(self, **query: Any) -> bytes:
        return await self._send("GET", _ADMIN, query=query)

    async def _send(
        self, method: str, path: str, body: dict[str, Any] | None = None, request_id: str | None = None,
        *, query: dict[str, Any] | None = None,
    ) -> bytes:
        answer = await self._http.request(
            method, path, params=query, headers=request_identity(request_id=request_id),
            content=None if body is None else json.dumps(body),
        )
        return answer.content


def buyer_peer(
    app: Any, buyer: Signer, *, trusted: TrustedIdentitySet, keep: EnvelopeCapture = lambda _: None,
) -> tuple[LifecycleParty, StorefrontPeer]:
    """The buyer's calls to ``app``, and the seller as its lifecycle peer over them; ``keep``
    is given each signed message."""

    exchanges = SignedExchanges(keep)
    party = LifecycleParty(app, buyer, "buyer", trusted=trusted, capture=exchanges)
    return party, StorefrontPeer(party, exchanges)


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
