"""A storefront that answers a client's requests as it is told to, signing each answer."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import injected_time
from market_identity import RequestBinding, Signer, TrustedIdentitySet
from market_identity.fixtures.messages import build_signed_response, development_authority, development_signer

from bare_metal_storefront_client import BareMetalStorefrontClient, signed_client

BASE_URL = "https://storefront.example"
AUTHORITY = development_authority("ed25519")


@dataclass
class Storefront:
    """Answers each request with ``status`` and ``body``; ``sent`` is every request that
    reached it. ``answered_request`` is the request ID its answers are signed for in place
    of the request's own, and ``altered`` changes an answer after it is signed."""

    body: Any
    status: int = 200
    signer: Signer = AUTHORITY
    answered_request: str | None = None
    altered: Callable[[httpx.Response], httpx.Response] = lambda answer: answer
    sent: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        signed = build_signed_response(
            signer=self.signer,
            request=RequestBinding(
                method=request.method,
                operation=request.headers["Market-Operation"],
                resource=request.headers.get("Market-Resource"),
                request_id=self.answered_request or request.headers["Market-Request-ID"],
            ),
            status=self.status,
            body=json.dumps(self.body).encode(),
            created=injected_time.now(),
        )
        return self.altered(httpx.Response(signed.status, headers=signed.headers, content=signed.body))

    def client(self, *, role: str = "buyer", **options: Any) -> BareMetalStorefrontClient:
        return signed_client(
            BASE_URL,
            signer=development_signer("ed25519"),
            role=role,
            trusted=TrustedIdentitySet(identities=(AUTHORITY.identity,)),
            transport=httpx.MockTransport(self),
            **options,
        )
