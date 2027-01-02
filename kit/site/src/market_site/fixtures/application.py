"""A site authority's application, for a test that calls the site's real handlers.

Its specification states of each capacity operation only what serving one needs: its path,
how a request to it is admitted, and that it answers 200. A hosting service ships a
specification of its own, which also states every body, and holds its answers to it in its
own tests.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from fastapi import FastAPI
from market_authenticated_requests import AdmissionCore, ServiceRoutes, install_service, read_specification
from market_authenticated_requests.specification import (
    EXTENSION_VERSION,
    REQUEST_PROFILE,
    RESPONSE_PROFILE,
    SERVICE_EXTENSION,
)

from market_site.handlers import capacity_handlers
from market_site.ledger import CapacityLedgerService

_CAPACITY = "/api/v1/capacity"
_RESERVATION = f"{_CAPACITY}/reservations/{{capacity_reservation_id}}"
_BY_RESERVATION = "{$request.path.capacity_reservation_id}"

#: Each operation's method, path, signed operation, resource and exact-retry resolution.
_OPERATIONS = {
    "register_resource": (
        "put", f"{_CAPACITY}/resources/{{resource_id}}", "capacity_resource_put",
        "{$request.path.resource_id}", "recorded",
    ),
    "list_resources": ("get", f"{_CAPACITY}/resources", "capacity_resources_list", None, "rerun"),
    "resource_pool_projection_version": (
        "get", f"{_CAPACITY}/site-resource-pools/version", "capacity_resource_pools_version", None, "rerun",
    ),
    "resource_pool_projection": (
        "get", f"{_CAPACITY}/site-resource-pools", "capacity_resource_pools_get", None, "rerun",
    ),
    "capacity_bucket_projection_version": (
        "get", f"{_CAPACITY}/site-capacity-buckets/version", "capacity_buckets_version", None, "rerun",
    ),
    "capacity_bucket_projection": (
        "get", f"{_CAPACITY}/site-capacity-buckets", "capacity_buckets_get", None, "rerun",
    ),
    "snapshot": ("get", f"{_CAPACITY}/snapshot", "capacity_snapshot", None, "rerun"),
    "probe": ("post", f"{_CAPACITY}/probe", "capacity_probe", None, "rerun"),
    "reserve": ("post", f"{_CAPACITY}/reservations", "capacity_reserve", None, "rerun"),
    "commit": ("post", f"{_RESERVATION}/commit", "capacity_commit", _BY_RESERVATION, "rerun"),
    "release": (
        "post", f"{_CAPACITY}/releases", "capacity_release",
        "{$request.body#/capacity_reservation_id}", "rerun",
    ),
    "truncate_lease": (
        "post", f"{_RESERVATION}/truncate-lease", "capacity_truncate_lease", _BY_RESERVATION, "rerun",
    ),
    "activate_lease": (
        "post", f"{_RESERVATION}/activate-lease", "capacity_activate_lease", _BY_RESERVATION, "rerun",
    ),
    "list_reservations": ("get", f"{_CAPACITY}/reservations", "capacity_reservations_list", None, "rerun"),
    "get_reservation": ("get", _RESERVATION, "capacity_reservation_get", _BY_RESERVATION, "rerun"),
    "events_after": ("get", f"{_CAPACITY}/events", "capacity_events", None, "rerun"),
}


def stated_operation(operation_id: str, declaration: Mapping[str, Any]) -> dict[str, Any]:
    """An operation of a small specification: its name, how a request to it is admitted,
    and that it answers 200."""

    resource = declaration.get("resource") or {}
    return {
        "operationId": operation_id,
        **({"requestBody": {}} if "$request.body" in resource.get("value", "") else {}),
        "responses": {"200": {"description": "The answer."}},
        "x-scm-operation": dict(declaration),
    }


def site_document(more: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """The specification :func:`site_application` serves, for a client that calls it.
    ``more`` is a hosting service's own paths."""

    paths: dict[str, dict[str, Any]] = {}
    for operation_id, (method, path, signed, resource, retry) in _OPERATIONS.items():
        paths.setdefault(path, {})[method] = stated_operation(
            operation_id,
            {
                "access": "signed",
                "signed_operation": signed,
                "roles": ["seller", "admin"],
                "resource": None if resource is None else {"value": resource},
                "exact_retry": retry,
            },
        )
    return {
        "openapi": "3.1.0",
        "info": {"title": "A site authority", "version": "0.1.0"},
        SERVICE_EXTENSION: {
            "version": EXTENSION_VERSION,
            "request_profile": REQUEST_PROFILE,
            "response_profile": RESPONSE_PROFILE,
        },
        "paths": {**paths, **(more or {})},
    }


def site_application(
    get_ledger: Callable[[], CapacityLedgerService],
    admission: AdmissionCore,
    *,
    more_paths: Mapping[str, Mapping[str, Any]] | None = None,
    more_handlers: Mapping[str, Callable[..., Any]] | None = None,
    **options: Any,
) -> Any:
    """The site's capacity operations, served over a ledger through ``admission``.

    ``more_paths`` adds a hosting service's own to the specification's, each operation
    from :func:`stated_operation`, and ``more_handlers`` names their handlers. The other
    options are those of :func:`market_site.handlers.capacity_handlers`.
    """

    routes = ServiceRoutes(
        read_specification(site_document(more_paths)),
        capacity_handlers(get_ledger, **options),
        more_handlers or {},
        conditions={},
    )
    return install_service(FastAPI(), routes, admission=admission)
