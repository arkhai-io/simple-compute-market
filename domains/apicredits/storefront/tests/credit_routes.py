"""The credits service as the storefront's capacity runtime reaches it: its routes, pool, and quota.

The service projects each registered route as a member of its one pool,
carrying the API-credit route view (``api_credits.route.v1``) that names the
service it serves and that service's interface description, and answers each
route's available units. A test changes what it holds; the storefront reads
the change only when it polls, as it reads a deployed service. Built from the
site client's contract fixtures, so the projection keeps the shape a site
produces.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from arkhai_apicredits.routes import API_CREDITS_ROUTE_KIND
from core_storefront.aggregation import AggregateCapacityClient
from market_site_client.fixtures.resource_pools import (
    build_projected_resource,
    build_resource_pool_projection,
    build_resource_pool_row,
)

#: The offering mode an API-credit pool advertises.
API_CREDITS = "api_credits"
#: The capacity site the credits service is configured as in the test settings.
SITE = "tokens"
#: An interface description a route registers; a placeholder on a reserved domain.
OPENAPI_URL = "https://api.acme.example/openapi.json"


def route_member(
    resource_id: str,
    service: str,
    *,
    units: int = 100,
    enabled: bool = True,
    openapi_url: str | None = OPENAPI_URL,
    view: bool = True,
) -> dict[str, Any]:
    """One projected route; ``view=False`` is a quota declaration no route registered."""
    route_view: dict[str, Any] = {"kind": API_CREDITS_ROUTE_KIND, "service": service}
    if openapi_url is not None:
        route_view["openapi_url"] = openapi_url
    return build_projected_resource(
        resource_id,
        capacity={"units": 1000},
        available={"units": units},
        enabled=enabled,
        resource_type=API_CREDITS,
        publication_views={API_CREDITS_ROUTE_KIND: route_view} if view else None,
    )


def pool_projection(
    members: list[dict[str, Any]],
    *,
    pool_id: str = "default",
    backing: str = "backed",
    advertised: tuple[str, ...] = (API_CREDITS,),
    enabled: bool = True,
) -> dict[str, Any]:
    """The service's resource-pool projection: one pool holding ``members``."""
    return build_resource_pool_projection(
        [
            build_resource_pool_row(
                pool_id,
                capacity_backing=backing,
                advertisable_modes=advertised,
                enabled=enabled,
                resources=members,
            )
        ]
    )


class CreditsAuthority:
    """The credits service at one capacity site, standing in for the storefront's capacity runtime.

    ``error``, while set, fails every call, as a service that cannot be
    reached does. ``backing`` and ``pool_id`` are its one pool's.
    """

    def __init__(self, site_id: str = SITE, *, backing: str = "backed") -> None:
        self.site_id = site_id
        self.backing = backing
        self.pool_id = "default"
        self.members: dict[str, dict[str, Any]] = {}
        self.units: dict[str, int] = {}
        self.error: Exception | None = None

    def route(
        self,
        resource_id: str,
        service: str,
        *,
        units: int = 42,
        enabled: bool = True,
        openapi_url: str | None = OPENAPI_URL,
    ) -> None:
        """Register, or replace, a route serving ``service`` over the quota ``resource_id``."""
        self.units[resource_id] = units
        self.members[resource_id] = route_member(
            resource_id, service, units=units, enabled=enabled, openapi_url=openapi_url
        )

    def set_units(self, resource_id: str, units: int) -> None:
        self.units[resource_id] = units
        self.members[resource_id]["available"] = {"units": units}

    # -- the capacity runtime the storefront composes over -------------------

    def runtime(self, _sqlite_client_factory: Any) -> "CreditsAuthority":
        return self

    def client(self, *_factory: Any) -> AggregateCapacityClient:
        return AggregateCapacityClient({self.site_id: self})

    def site_client(self, site_id: str) -> "CreditsAuthority":
        assert site_id == self.site_id
        return self

    def site(self, site_id: str) -> "CreditsAuthority":
        if site_id != self.site_id:
            raise KeyError(site_id)
        return self

    async def availability(self) -> dict[tuple[str, str], int]:
        return {
            (self.site_id, row["resource_id"]): row["available_units"]
            for row in await self.snapshot()
        }

    # -- the site's answers ---------------------------------------------------

    def _projection(self) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        projection = pool_projection(
            [self.members[name] for name in sorted(self.members)],
            pool_id=self.pool_id,
            backing=self.backing,
        )
        # A site's digest covers what it projects, so a changed route is a new generation.
        digest = hashlib.sha256(json.dumps(projection, sort_keys=True).encode()).hexdigest()
        return {"revision": 1, "digest": digest[:16], **projection}

    async def resource_pool_projection_version(self) -> dict[str, Any]:
        answer = self._projection()
        return {"revision": answer["revision"], "digest": answer["digest"]}

    async def resource_pool_projection(self) -> dict[str, Any]:
        return self._projection()

    async def capacity_bucket_projection_version(self) -> dict[str, Any]:
        self._projection()
        return {"revision": 1, "digest": "buckets"}

    async def capacity_bucket_projection(self) -> dict[str, Any]:
        self._projection()
        return {"revision": 1, "digest": "buckets", "capacity_buckets": []}

    def set_topology_error_handler(self, _handler: Any) -> None:
        return None

    async def snapshot(self) -> list[dict[str, Any]]:
        if self.error is not None:
            raise self.error
        return [
            {
                "resource_id": resource_id,
                "resource_type": API_CREDITS,
                "available_units": units,
                "total_units": 1000,
                "state": "available",
            }
            for resource_id, units in self.units.items()
        ]
