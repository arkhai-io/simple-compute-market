"""Reading a client's request, and building its answer, as the service's specification
states them.

A test double of the service resolves each request with ``requested_operation``, and
builds what it answers with ``build_answer``, so a double and the service agree on what a
request signs and on which members an answer must hold.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import httpx
from market_identity import derive_resource
from market_signed_http.operations import Operations

from compute_provisioning_client.signed import specification


def requested_operation(request: httpx.Request) -> tuple[str, str | None]:
    """The signed operation ``request`` is for, and the resource it signs.

    Raises ``market_signed_http.UnknownOperation`` for a request the service serves
    nothing at, and ``market_identity.ResourceRefused`` for one that names no resource.
    """

    operation, path_values = _operations(str(request.url.join("/"))).of(request)
    if operation.signed_operation is None:
        raise ValueError(f"{operation.operation_id} is unsigned")
    if operation.resource is None:
        return operation.signed_operation, None
    return operation.signed_operation, derive_resource(
        operation.resource,
        path_params=path_values,
        query=request.url.query.decode("ascii"),
        body=request.read(),
    )


def build_answer(schema: str, **stated: Any) -> dict[str, Any]:
    """An object of the specification's ``schema``: what is ``stated``, and null for every
    other member it must hold and may hold null."""

    declared = specification()["components"]["schemas"][schema]
    unstated = [name for name in declared["required"] if name not in stated]
    missing = [name for name in unstated if not _may_be_null(declared["properties"][name])]
    if missing:
        raise ValueError(f"{schema} must also state {', '.join(missing)}")
    return {**dict.fromkeys(unstated), **stated}


@lru_cache
def _operations(base_url: str) -> Operations:
    return Operations(specification(), base_url)


def _may_be_null(member: dict[str, Any]) -> bool:
    kinds = member.get("type", ())
    return "null" in kinds or any(_may_be_null(either) for either in member.get("anyOf", member.get("oneOf", ())))
