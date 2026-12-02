"""The site authority's route contracts, as the admission core reads them.

``kit/site`` ships the capacity routes; ``kit/site-client`` ships a client that
signs every request under ``kit/identity``'s version 3 profile and verifies every
answer. A service mounting the router authenticates its requests through
``kit/authenticated-requests``' admission core in the middleware form, handing it
a :class:`SiteRouteTable` over these contracts and its own: the core verifies,
reserves and signs, and every answer naming a request -- refusals, recorded
outcomes, an unmatched path and a route's failure included -- is signed.

Two things follow from where this sits in the package graph:

- **The contracts live beside the router that defines the paths**, keyed by the
  operation names the client already signs with. The client owns the same
  method, path and operation mapping, but a router depending on its own caller
  is the wrong direction, so the two tables are kept honest by a parity test
  rather than by one importing the other.
- **Each contract declares how an exact retry is resolved**, with no default: a
  route is ``rerun`` only where the ledger recognises a repeat as applied, so a
  re-run after any later write changes nothing; otherwise it is ``recorded``,
  and the core answers its exact retry with the outcome it kept.

Scoped by route table, not by mounting position: a composing service passes the
contracts covering its own paths, and the core refuses to start over a route
none of them declares, so adding a route without a contract fails loudly.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from market_authenticated_requests import ResourceUnbound, RouteBinding, RouteNotServed
from market_identity import ExactRetry, Identity

logger = logging.getLogger(__name__)

#: The operator's own role. Accepted on every contract rather than enumerated
#: route by route: `admin` exists for manual operation, debugging and
#: intervention, and a role that can read a site's whole ledger but not one
#: named route is a gate that only ever obstructs the person holding it.
#: Service components use their own role and do not hold this one.
ADMIN_ROLE = "admin"

#: The site's unauthenticated route: liveness. The OpenAPI pages are marked by
#: the core itself.
HEALTH_PATH = "/health"

_RERUN = ExactRetry.RERUN
_RECORDED = ExactRetry.RECORDED


@dataclass(frozen=True, slots=True)
class SiteRouteContract:
    """One authenticated route, its semantic operation, and who may call it.

    ``path_resource`` or ``body_resource`` names the object the operation acts
    on, which a request states as its resource and the signature covers: a
    signature over an operation without its resource would verify for the same
    operation against a different object. A route naming neither has no target,
    and its requests state no resource. ``exact_retry`` is required.
    """

    method: str
    pattern: re.Pattern[str]
    operation: str
    allowed_roles: frozenset[str]
    exact_retry: ExactRetry
    path_resource: str | None = None
    body_resource: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.exact_retry, ExactRetry):
            raise TypeError(
                f"route {self.operation} declares no exact-retry resolution: "
                f"exact_retry must be an ExactRetry, not {self.exact_retry!r}"
            )
        if self.path_resource is not None and self.body_resource is not None:
            raise ValueError(f"route {self.operation} binds its resource from the path or the body, not both")

    @property
    def has_target(self) -> bool:
        return self.path_resource is not None or self.body_resource is not None

    @property
    def roles(self) -> frozenset[str]:
        """Every role the route admits, the operator's among them."""

        return self.allowed_roles | {ADMIN_ROLE}

    def names_path(self, path: str) -> bool:
        return self.pattern.fullmatch(path) is not None

    def resource(self, path: str, body: Any) -> str | None:
        """The object a request to this route acts on, or ``None`` for an
        operation with no target.

        Raises :class:`market_authenticated_requests.ResourceUnbound` when the
        route binds its resource from a body that names none.
        """

        matched = self.pattern.fullmatch(path)
        if matched is None:
            raise ValueError(f"route {self.operation} does not serve {path}")
        if self.path_resource is not None:
            return matched.group(self.path_resource)
        if self.body_resource is not None:
            resource = body.get(self.body_resource) if isinstance(body, dict) else None
            if not isinstance(resource, str) or not resource:
                raise ResourceUnbound(f"{self.operation} requires body.{self.body_resource}")
            return resource
        return None

    def serves_template(self, method: str, path_template: str) -> bool:
        """Whether a route served at an OpenAPI ``path_template`` under
        ``method`` is this contract's.

        A site pattern is literal segments and ``[^/]+`` captures, so a
        template's ``{name}`` segment, which no literal segment matches, matches
        exactly the captures.
        """

        return method.upper() == self.method and self.pattern.fullmatch(path_template) is not None


def _seller(
    method: str,
    pattern: str,
    operation: str,
    exact_retry: ExactRetry,
    **kwargs: Any,
) -> SiteRouteContract:
    """A capacity route the storefront this site sells for may call.

    Every capacity route is `seller`-scoped because a site authority's caller
    is the storefront selling its inventory; `admin` is admitted everywhere.
    """
    return SiteRouteContract(
        method=method,
        pattern=re.compile(pattern),
        operation=operation,
        allowed_roles=frozenset({"seller"}),
        exact_retry=exact_retry,
        **kwargs,
    )


#: Method and path to operation, resource, roles and exact-retry resolution for
#: every capacity route. Order matters where patterns overlap: the collection
#: routes precede the identified ones they prefix, matching the client's own
#: ordering.
#:
#: A resource declaration replaces the whole declaration, so a delayed retry
#: would restore it over a later one: it is ``recorded``. A reserve is
#: recognised by its placement key and a release by the reservation it names,
#: each answering the reservation in its current state; commit, lease
#: activation and truncation act on the reservation they name and only move it
#: forward; the probe is a dry run and the rest are reads.
CAPACITY_ROUTE_CONTRACTS: tuple[SiteRouteContract, ...] = (
    _seller(
        "PUT",
        r"/api/v1/capacity/resources/(?P<resource_id>[^/]+)",
        "capacity_resource_put",
        _RECORDED,
        path_resource="resource_id",
    ),
    _seller("GET", r"/api/v1/capacity/resources", "capacity_resources_list", _RERUN),
    _seller(
        "GET",
        r"/api/v1/capacity/site-resource-pools/version",
        "capacity_resource_pools_version",
        _RERUN,
    ),
    _seller(
        "GET",
        r"/api/v1/capacity/site-resource-pools",
        "capacity_resource_pools_get",
        _RERUN,
    ),
    _seller(
        "GET",
        r"/api/v1/capacity/site-capacity-buckets/version",
        "capacity_buckets_version",
        _RERUN,
    ),
    _seller(
        "GET",
        r"/api/v1/capacity/site-capacity-buckets",
        "capacity_buckets_get",
        _RERUN,
    ),
    _seller("GET", r"/api/v1/capacity/snapshot", "capacity_snapshot", _RERUN),
    _seller("POST", r"/api/v1/capacity/probe", "capacity_probe", _RERUN),
    _seller("POST", r"/api/v1/capacity/reservations", "capacity_reserve", _RERUN),
    _seller(
        "POST",
        r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/commit",
        "capacity_commit",
        _RERUN,
        path_resource="reservation_id",
    ),
    _seller(
        "POST",
        r"/api/v1/capacity/releases",
        "capacity_release",
        _RERUN,
        body_resource="capacity_reservation_id",
    ),
    _seller(
        "POST",
        r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/truncate-lease",
        "capacity_truncate_lease",
        _RERUN,
        path_resource="reservation_id",
    ),
    _seller(
        "POST",
        r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/activate-lease",
        "capacity_activate_lease",
        _RERUN,
        path_resource="reservation_id",
    ),
    _seller(
        "GET",
        r"/api/v1/capacity/reservations",
        "capacity_reservations_list",
        _RERUN,
    ),
    _seller(
        "GET",
        r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)",
        "capacity_reservation_get",
        _RERUN,
        path_resource="reservation_id",
    ),
    _seller("GET", r"/api/v1/capacity/events", "capacity_events", _RERUN),
)


#: Capacity-definition import: operator administration of the declarations
#: themselves, so only ``admin`` reaches it. It upserts every declaration its
#: document names, so it is ``recorded``. A standalone site authority does not
#: mount it; a service hosting the site's ledger alongside its own routes
#: assembles it into the table its request authentication reads.
CAPACITY_DEFINITION_ROUTE_CONTRACTS: tuple[SiteRouteContract, ...] = (
    SiteRouteContract(
        method="POST",
        pattern=re.compile(r"/api/v1/capacity/definitions/import"),
        operation="provisioning_capacity_definitions_import",
        allowed_roles=frozenset(),
        exact_retry=_RECORDED,
    ),
)


def resolve_site_route(
    method: str,
    path: str,
    *,
    contracts: Sequence[SiteRouteContract] = CAPACITY_ROUTE_CONTRACTS,
) -> SiteRouteContract:
    """The contract serving a method and path.

    The first contract matching the method and path decides, in the order the
    table gives, so no request is claimed by two. Raises
    :class:`market_authenticated_requests.RouteNotServed` naming the methods
    served at a known path, or none for an unknown one.
    """

    allowed: set[str] = set()
    for contract in contracts:
        if contract.names_path(path):
            if contract.method == method.upper():
                return contract
            allowed.add(contract.method)
    raise RouteNotServed(allowed_methods=allowed)


class SiteRouteTable:
    """Site route contracts as the admission core's middleware-form table.

    A route binding its resource from the body reads it from the request's
    JSON body; any other body is left to the route's own validation.
    """

    def __init__(self, contracts: Sequence[SiteRouteContract]) -> None:
        self._contracts = tuple(contracts)

    @property
    def contracts(self) -> tuple[SiteRouteContract, ...]:
        return self._contracts

    def resolve(self, method: str, path: str, body: bytes) -> RouteBinding:
        contract = resolve_site_route(method, path, contracts=self._contracts)
        resource = contract.resource(path, _json_object(body) if contract.body_resource else None)
        return RouteBinding(
            operation=contract.operation,
            resource=resource,
            roles=contract.roles,
            exact_retry=contract.exact_retry,
        )

    def declares(self, method: str, path_template: str) -> bool:
        return any(contract.serves_template(method, path_template) for contract in self._contracts)


def _json_object(body: bytes) -> Any:
    try:
        return json.loads(body) if body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


class TrustsNoOne:
    """The trust of a role no principal is configured for: it admits nobody, and
    says so in the operator's log, since the refusal a caller receives names
    only an untrusted principal."""

    def __init__(self, role: str) -> None:
        self._role = role

    def allows(self, identity: Identity) -> bool:
        logger.warning("No trusted principals configured for role %r; refusing %s", self._role, identity)
        return False
