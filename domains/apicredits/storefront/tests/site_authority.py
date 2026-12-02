"""The capacity site's identity boundary, for doubles of the site the storefront
calls.

A double verifies each request as the site's admission core does under
``kit/identity``'s version 3 profile -- its signature over the exact query and
body bytes received, the operation and resource it binds, the audience naming the
site's authority, and its freshness at the installed instant -- and signs its
answer over that request with the authority's key.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import injected_time
from market_identity import (
    Signer,
    VerifiedRequest,
    sign_market_response,
    verify_market_request,
)

#: The skew the site's admission core admits.
MAX_SKEW = 300


def verified_site_request(
    request: httpx.Request, *, authority: Signer, operation: str, resource: str | None
) -> VerifiedRequest:
    """The request, verified as the site admits it for ``operation`` on ``resource``."""

    query = request.url.query.decode("ascii")
    verification = verify_market_request(
        method=request.method,
        headers=request.headers,
        body=request.read(),
        query=f"?{query}" if query else "",
    )
    assert verification.verified, verification.code
    verified = verification.request
    assert verified is not None
    assert (verified.operation, verified.resource) == (operation, resource)
    assert verified.addressed_to(authority.identity)
    assert verified.fresh(now=injected_time.now(), max_skew=MAX_SKEW)
    return verified


def signed_site_answer(
    verified: VerifiedRequest, *, authority: Signer, status: int, body: Any
) -> httpx.Response:
    """The site's answer to ``verified``: ``body`` as JSON, or as text when it is
    a string, signed by ``authority``."""

    if isinstance(body, str):
        content, content_type = body.encode(), "text/plain; charset=utf-8"
    else:
        content, content_type = json.dumps(body).encode(), "application/json"
    signed = sign_market_response(
        signer=authority,
        status=status,
        body=content,
        request=verified.binding,
        created=injected_time.now(),
    )
    return httpx.Response(
        status, content=content, headers={**signed.headers, "Content-Type": content_type}
    )
