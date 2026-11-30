"""A storefront's side of the version 3 profile, for transports that double one.

A double verifies each request it receives as the storefront's admission core
does -- its signature over the raw query it arrived with, its stated operation and
resource -- and answers signed by a publisher, bound to that request.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import injected_time
from market_identity import (
    EMPTY_BODY,
    RequestBinding,
    Signer,
    VerifiedRequest,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)


def raw_query(request: httpx.Request) -> str:
    """The query suffix a request arrived with, as the storefront verifies it."""

    query = request.url.query.decode("ascii")
    return "?" + query if query else ""


def verify(request: httpx.Request) -> VerifiedRequest:
    """The request, verified as the storefront verifies it; a test fails otherwise."""

    result = verify_market_request(
        method=request.method,
        headers=request.headers,
        body=request.content,
        query=raw_query(request),
    )
    assert result.verified and result.request is not None, result.code
    return result.request


def request_body(request: httpx.Request) -> Any:
    return json.loads(request.content) if request.content else EMPTY_BODY


def signed_response(
    request: httpx.Request,
    signer: Signer,
    *,
    status: int = 200,
    body: Any = None,
    binding: RequestBinding | None = None,
    created: int | None = None,
) -> httpx.Response:
    """An answer to ``request`` signed by ``signer``, bound to the request identity
    it states, or to ``binding``."""

    bound = binding or stated_request_binding(method=request.method, headers=request.headers)
    assert bound is not None
    content = json.dumps({} if body is None else body).encode()
    signature = sign_market_response(
        signer=signer,
        status=status,
        body=content,
        request=bound,
        created=injected_time.now() if created is None else created,
    )
    return httpx.Response(
        status,
        content=content,
        headers={"Content-Type": "application/json", **signature.headers},
        request=request,
    )


#: The headers the profile adds to a request.
SIGNED_HEADERS = (
    "Market-Role",
    "Market-Operation",
    "Market-Resource",
    "Market-Audience",
    "Market-Request-ID",
    "Market-Request-Origin",
    "Content-Digest",
    "Signature-Input",
    "Signature",
)


class AsyncStorefront(httpx.AsyncBaseTransport):
    """An in-process storefront answering every request it verifies with ``answer``."""

    def __init__(self, signer: Signer, answer: Any = None) -> None:
        self.signer = signer
        self.answer = {} if answer is None else answer
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        verify(request)
        return signed_response(request, self.signer, body=self.answer)


class SyncStorefront(httpx.BaseTransport):
    """The synchronous :class:`AsyncStorefront`."""

    def __init__(self, signer: Signer, answer: Any = None) -> None:
        self.signer = signer
        self.answer = {} if answer is None else answer
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        verify(request)
        return signed_response(request, self.signer, body=self.answer)
