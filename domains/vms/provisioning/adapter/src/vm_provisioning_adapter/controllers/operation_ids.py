"""The operation ID of the job a request submits."""

from __future__ import annotations

import hashlib

from fastapi import Request
from market_authenticated_requests.application import ADMITTED_KEY


def request_operation_id(
    request: Request,
    *,
    action: str,
    host: str,
    vm_name: str | None = None,
) -> str | None:
    """The operation ID of the job ``request`` submits, or None for a request the
    admission core did not admit.

    Derived from the admitted caller, its request ID, and the job's action and
    target, so a repeat of the request submits under the same ID and the job
    engine answers it with the job the first submitted.
    """
    admitted = getattr(request.state, ADMITTED_KEY, None)
    if admitted is None:
        return None
    principal = admitted.request.principal
    request_id = admitted.request.request_id
    material = "\0".join(
        (
            principal.scheme.value,
            principal.identifier,
            request_id,
            action,
            host,
            vm_name or "",
        )
    )
    return "market-request:" + hashlib.sha256(material.encode()).hexdigest()
