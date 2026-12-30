"""Raw version 3 requests to the storefront, for rejection-path tests.

The typed clients never send what these tests send -- a resource the route does
not bind, a stream request, a query altered after signing -- so each builds its
request here, signed under the version 3 profile, and checks the storefront's
signed answer against the binding it was signed over.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import injected_time
from market_identity import (
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    encode_query,
    sign_market_request,
    verify_market_response,
)
from market_signed_http.fixtures.answer_check import rejection_test


def signed_request(
    signer: Signer,
    *,
    role: str,
    method: str,
    operation: str,
    audience: Signer | TrustedIdentitySet,
    resource: str | None = None,
    body: Any = None,
    query: list[tuple[str, str]] | None = None,
    request_id: str | None = None,
    origin: int | None = None,
    created: int | None = None,
) -> tuple[dict[str, str], bytes, str, RequestBinding]:
    """The headers, body bytes and query suffix of one signed request, and the
    binding its answer is verified against."""

    content = b"" if body is None else json.dumps(body, separators=(",", ":")).encode()
    suffix = encode_query(query or [])
    now = injected_time.now()
    request = MarketRequest(
        method=method,
        role=role,
        operation=operation,
        resource=resource,
        request_id=request_id or uuid.uuid4().hex,
        origin=now if origin is None else origin,
    )
    authorities = (
        audience if isinstance(audience, TrustedIdentitySet) else TrustedIdentitySet(identities=(audience.identity,))
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content,
        created=now if created is None else created,
        query=suffix,
        audience=authorities,
    )
    headers = dict(signed.headers)
    if content:
        headers["Content-Type"] = "application/json"
    return headers, content, suffix, request.binding


def verifies(
    response: Any,
    binding: RequestBinding,
    authority: Signer,
    *,
    operation: str | None = None,
    resource: str | None = None,
) -> bool:
    """Whether ``response`` is ``authority``'s signed answer to ``binding``, bound
    over another operation and resource where the storefront refused it as the
    route it reached."""

    if operation is not None:
        binding = RequestBinding(
            method=binding.method, operation=operation, resource=resource, request_id=binding.request_id
        )
    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=binding,
        expected_principals=TrustedIdentitySet(identities=(authority.identity,)),
        now=injected_time.now(),
        max_skew=300,
    ).verified


async def send_signed(
    transport: httpx.AsyncBaseTransport,
    path: str,
    *,
    audience: Signer,
    refused: tuple[int, str | None] | None = None,
    base_url: str = "http://seller",
    **request: Any,
) -> httpx.Response:
    """Send the :func:`signed_request` of ``request`` to ``path``; its answer, held to be
    ``audience``'s. ``refused`` is the status and code a rejection path expects."""

    headers, content, suffix, binding = signed_request(audience=audience, **request)
    async with httpx.AsyncClient(transport=transport, base_url=base_url) as raw:
        response = await raw.request(
            request["method"],
            path + suffix,
            content=content or None,
            headers=headers,
            extensions=rejection_test(*refused) if refused else {},
        )
    assert verifies(response, binding, audience), response.text
    return response
