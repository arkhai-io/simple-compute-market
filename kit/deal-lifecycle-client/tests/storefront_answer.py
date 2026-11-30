"""A storefront's signed answer to a lifecycle request, for doubled transports."""

import httpx
from market_identity import Signer, canonical_json, sign_market_response, stated_request_binding


def signed_answer(request: httpx.Request, signer: Signer, payload: dict, *, created: int, status: int = 200) -> httpx.Response:
    """``payload`` answered with ``status``, signed by ``signer`` at ``created`` and
    bound to the request identity ``request`` states."""

    binding = stated_request_binding(method=request.method, headers=request.headers)
    assert binding is not None
    content = canonical_json(payload)
    signature = sign_market_response(signer=signer, status=status, body=content, request=binding, created=created)
    return httpx.Response(status, content=content, headers=signature.headers)
