"""A stand-in for the seller's storefront, beneath the buyer's own client."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any
from unittest.mock import patch

import httpx
import injected_time
from arkhai_bare_metal_buyer import storefront_calls
from market_identity import Ed25519Signer, Signer, TrustedIdentitySet, sign_market_response, verify_market_request

# Deterministic development keys for these tests only; never used on any network.
BUYER_SIGNER = Ed25519Signer(bytes([1]) * 32)
SELLER_SIGNER = Ed25519Signer(bytes([2]) * 32)
SELLER_TRUST = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))

#: What a seller answers a request with: a body, or a status and a body.
Answer = Callable[[httpx.Request], "dict[str, Any] | tuple[int, dict[str, Any]]"]


class Seller(httpx.AsyncBaseTransport):
    """Gives each request ``answer``'s body, or its status and body, signed by the seller.

    A request is first verified as the storefront verifies it: signed by the buyer, and
    addressed to the seller. Whether it names its route's operation is not checked.
    """

    def __init__(self, answer: Answer, signer: Signer = SELLER_SIGNER) -> None:
        self._answer = answer
        self._signer = signer
        self.received: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=await request.aread(), query="",
        )
        assert verified.verified and verified.request is not None, verified.code
        assert verified.request.principal == BUYER_SIGNER.identity
        assert verified.request.addressed_to(self._signer.identity)
        self.received.append(request)
        answered = self._answer(request)
        status, body = answered if isinstance(answered, tuple) else (200, answered)
        content = json.dumps(body).encode("utf-8")
        signed = sign_market_response(
            signer=self._signer, status=status, body=content, request=verified.request.binding,
            created=injected_time.now(),
        )
        return httpx.Response(
            status, content=content, headers={**signed.headers, "Content-Type": "application/json"},
        )


@contextmanager
def reaching(answer: Answer, signer: Signer = SELLER_SIGNER) -> Iterator[Seller]:
    """Every client the buyer builds reaches a :class:`Seller` giving ``answer``."""

    seller = Seller(answer, signer)
    built = partial(storefront_calls.storefront_client, transport=seller)
    with patch.object(storefront_calls, "storefront_client", built):
        yield seller
