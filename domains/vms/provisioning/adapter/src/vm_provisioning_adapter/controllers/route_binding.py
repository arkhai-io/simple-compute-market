"""How VM's bindings answer a refusal and reach their collaborators."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from typing import TypeVar

from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from fastapi import HTTPException, Request
from market_authenticated_requests.application import ADMITTED_KEY

T = TypeVar("T")


def routed(call: Callable[[], T]) -> T:
    """Run a route service call, answering its refusal with its status and detail."""
    try:
        return call()
    except ProvisioningRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def routed_async(call: Awaitable[T]) -> T:
    """Await a route service call, answering its refusal with its status and detail."""
    try:
        return await call
    except ProvisioningRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def dependency(accessor: Callable[[], T | None], what: str) -> Callable[[], T]:
    """A route dependency resolving ``accessor`` per request, 503 while it is unset."""

    def resolve() -> T:
        return routed(lambda: require_composed(accessor, what))

    return resolve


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


__all__ = ["dependency", "request_operation_id", "routed", "routed_async"]
