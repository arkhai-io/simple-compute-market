"""A specification of one operation of each kind, and an authority that answers it."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from market_identity import CapturedEnvelope, RequestBinding, Signer, TrustedIdentitySet
from market_identity.fixtures.messages import (
    CREATED,
    build_signed_response,
    development_authority,
    development_signer,
)

from market_signed_http import SigningTransport

BASE_URL = "https://market.invalid/storefront"


def operation(operation_id: str, access: str = "signed", **declared: Any) -> dict[str, Any]:
    return {"operationId": operation_id, "x-scm-operation": {"access": access, **declared}, "responses": {}}


DOCUMENT: dict[str, Any] = {
    "paths": {
        "/listings": {
            "get": operation("list_listings", signed_operation="listing.list", resource=None),
            "post": operation("publish_listing", signed_operation="listing.publish", resource=None),
        },
        "/listings/{listing_id}": {
            "get": operation(
                "read_listing", signed_operation="listing.read", resource={"value": "{$request.path.listing_id}"}
            ),
        },
        "/listings/search": {"get": operation("describe_search", "public", signed_operation="search.describe")},
        "/negotiations": {
            "post": operation(
                "negotiate_new", signed_operation="negotiate_new", resource={"value": "{$request.body#/listing_id}"}
            ),
        },
        "/pools/{pool}/reservations": {
            "post": operation(
                "reserve", signed_operation="capacity_reserve", resource={"value": "{$request.path.pool}"}
            ),
        },
        "/health": {"get": operation("read_health", "unsigned")},
    }
}


def trust(*signers: Signer) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=tuple(signer.identity for signer in signers))


def binding(request: httpx.Request) -> RequestBinding:
    """What an answer to ``request`` binds, as the request states it."""

    return RequestBinding(
        method=request.method,
        operation=request.headers["Market-Operation"],
        resource=request.headers.get("Market-Resource"),
        request_id=request.headers["Market-Request-ID"],
    )


def signed_answer(
    request: httpx.Request, body: Any, *, status: int = 200, signer: Signer, created: int = CREATED
) -> httpx.Response:
    content = json.dumps(body).encode()
    signed = build_signed_response(
        signer=signer, request=binding(request), status=status, body=content, created=created
    )
    return httpx.Response(status, headers=signed.headers, content=content)


@dataclass
class Exchange:
    """A caller and the authority it calls, under one scheme, in one form of the client.

    ``answer`` is what the authority answers with; ``sent`` is every request that
    reached it, and ``captured`` what the transport handed over.
    """

    form: str
    scheme: str = "ed25519"
    answer: Callable[[httpx.Request], httpx.Response] | None = None
    document: dict[str, Any] = field(default_factory=lambda: DOCUMENT)
    options: dict[str, Any] = field(default_factory=dict)
    sent: list[httpx.Request] = field(default_factory=list)
    captured: list[CapturedEnvelope] = field(default_factory=list)

    @property
    def caller(self) -> Signer:
        return development_signer(self.scheme)

    @property
    def authority(self) -> Signer:
        return development_authority(self.scheme)

    def send(self, method: str, path: str, *, headers: dict[str, str] | None = None, **request: Any) -> httpx.Response:
        def reached(arrived: httpx.Request) -> httpx.Response:
            self.sent.append(arrived)
            if self.answer is not None:
                return self.answer(arrived)
            return signed_answer(arrived, {"status": "ready"}, signer=self.authority)

        transport = SigningTransport(
            httpx.MockTransport(reached),
            **{
                "document": self.document, "base_url": BASE_URL, "signer": self.caller, "role": "buyer",
                "trusted": trust(self.authority), "capture": self.captured.append, **self.options,
            },
        )
        url = BASE_URL + path

        async def asynchronous() -> httpx.Response:
            async with httpx.AsyncClient(transport=transport) as client:
                return await client.request(method, url, headers=headers, **request)

        if self.form == "asynchronous":
            return asyncio.run(asynchronous())
        with httpx.Client(transport=transport) as client:
            return client.request(method, url, headers=headers, **request)
