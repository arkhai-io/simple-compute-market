"""A specification of a few operations, for a test that serves them.

It states of each operation only what serving one needs: its path, how a request to it is
admitted, and that it answers 200. A service ships a specification of its own, which also
states every body, and its own tests hold its answers to it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from market_authenticated_requests.specification import (
    EXTENSION_VERSION,
    OPERATION_EXTENSION,
    REQUEST_PROFILE,
    RESPONSE_PROFILE,
    SERVICE_EXTENSION,
)

_BODIED = ("post", "put", "patch")


def signed(
    operation: str, *, roles: Iterable[str], recorded: bool = False, resource: str | None = None
) -> dict[str, Any]:
    """The declaration of a signed operation. ``resource`` is the template its resource is
    derived by, ``None`` where it acts on no object; an exact retry is answered from the
    record where ``recorded``, and runs again otherwise."""

    return {
        "access": "signed",
        "signed_operation": operation,
        "roles": sorted(roles),
        "resource": None if resource is None else {"value": resource},
        "exact_retry": "recorded" if recorded else "rerun",
    }


def small_specification(operations: Mapping[tuple[str, str], tuple[str, Mapping[str, Any]]]) -> dict[str, Any]:
    """The document stating ``operations``: each one's ``operationId`` and declaration, by
    its method and path."""

    paths: dict[str, dict[str, Any]] = {}
    for (method, path), (operation_id, declaration) in operations.items():
        paths.setdefault(path, {})[method] = {
            "operationId": operation_id,
            **({"requestBody": {}} if method in _BODIED else {}),
            "responses": {"200": {"description": "The answer."}},
            OPERATION_EXTENSION: dict(declaration),
        }
    return {
        "openapi": "3.1.0",
        "info": {"title": "A few operations", "version": "0.1.0"},
        SERVICE_EXTENSION: {
            "version": EXTENSION_VERSION,
            "request_profile": REQUEST_PROFILE,
            "response_profile": RESPONSE_PROFILE,
        },
        "paths": paths,
    }
