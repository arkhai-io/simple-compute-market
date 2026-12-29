"""Site-authority capacity API router.

All endpoints are under ``/capacity`` (mount with ``prefix="/api/v1"``), each served by
the handler :mod:`market_site.handlers` gives its operation.

Authentication is the mounting service's concern: it installs the admission
core over its application with a route table holding these routes' contracts
(``market_site.auth.CAPACITY_ROUTE_CONTRACTS`` through ``SiteRouteTable``), so
every request reaching this router was admitted and every answer is signed.

Router registration::

    app.include_router(
        make_capacity_router(lambda: resolved_ledger), prefix="/api/v1",
    )
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from fastapi import APIRouter

from .handlers import capacity_handlers
from .ledger import CapacityLedgerService

#: Each operation's method, path under ``/capacity``, and summary.
_ROUTES = (
    ("register_resource", "PUT", "/resources/{resource_id}", "Declare or update a capacity resource"),
    ("list_resources", "GET", "/resources", "List ledger resources with availability"),
    ("resource_pool_projection_version", "GET", "/site-resource-pools/version", None),
    ("resource_pool_projection", "GET", "/site-resource-pools", None),
    ("capacity_bucket_projection_version", "GET", "/site-capacity-buckets/version", None),
    ("capacity_bucket_projection", "GET", "/site-capacity-buckets", None),
    ("snapshot", "GET", "/snapshot", "Advisory availability snapshot"),
    ("probe", "POST", "/probe", "Dry-run claim match"),
    ("reserve", "POST", "/reservations", "Atomically check-and-reserve capacity"),
    ("commit", "POST", "/reservations/{capacity_reservation_id}/commit", "Confirm a reservation into an active lease"),
    ("release", "POST", "/releases", "Return held capacity to the pool"),
    ("truncate_lease", "POST", "/reservations/{capacity_reservation_id}/truncate-lease", "End a lease early"),
    (
        "activate_lease",
        "POST",
        "/reservations/{capacity_reservation_id}/activate-lease",
        "Record that a lease began running",
    ),
    ("list_reservations", "GET", "/reservations", "List ledger reservations"),
    ("get_reservation", "GET", "/reservations/{capacity_reservation_id}", "Get a ledger reservation"),
    ("events_after", "GET", "/events", "Versioned capacity-change feed"),
)


def make_capacity_router(
    get_ledger: Callable[[], CapacityLedgerService],
    *,
    get_resource_inventory: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
    get_pool_directory: Callable[[], Mapping[str, Mapping[str, Any]]] | None = None,
) -> APIRouter:
    """Build the ``/capacity`` router over what :func:`~market_site.handlers.capacity_handlers`
    takes."""
    router = APIRouter(prefix="/capacity", tags=["capacity"])
    handlers = capacity_handlers(
        get_ledger, get_resource_inventory=get_resource_inventory, get_pool_directory=get_pool_directory
    )
    for operation, method, path, summary in _ROUTES:
        router.add_api_route(path, handlers[operation], methods=[method], summary=summary)
    return router
