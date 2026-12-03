"""The route contract for the override routes.

The four operations share one path and are told apart by method and query. A
write, a delete and a single read act on one override, whose address is their
signed resource; the list read acts on no one override, so it states no
resource, and its site and pool filters travel as the query, which the request's
signature covers like every query. Site, pool, and offering-mode identifiers are
operator-chosen strings with no character restriction, so they travel in the
body or query and each is percent-encoded with no safe characters before joining,
which makes every address resource injective. The storefront's binding and the
client both bind requests here, so the two cannot disagree byte for byte.

Each operation declares how an exact retry is resolved: the write and the
delete are an absolute replace and a delete by address, which a delayed retry
would re-assert over a later write, so their outcome is recorded; the reads
re-run.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any
from urllib.parse import quote

from market_identity import EMPTY_BODY, ExactRetry

POOL_OVERRIDES_PATH = "/api/v1/admin/pool-overrides"

PUT_OPERATION = "admin_put_pool_override"
GET_OPERATION = "admin_get_pool_override"
LIST_OPERATION = "admin_list_pool_overrides"
DELETE_OPERATION = "admin_delete_pool_override"

_ADDRESS = ("site_id", "pool_id", "offering_mode")

#: The role every override operation admits.
ADMIN_ROLE = "admin"


@dataclass(frozen=True)
class PoolOverrideRoute:
    """One override operation's declaration, which a storefront's binding admits
    its requests under: its method on :data:`POOL_OVERRIDES_PATH`, the roles it
    admits, how an exact retry is resolved, and whether it acts on one override,
    whose address is then its resource."""

    operation: str
    method: str
    roles: frozenset[str]
    exact_retry: ExactRetry
    has_target: bool


#: Every override operation's declaration, by operation.
POOL_OVERRIDE_ROUTES: Mapping[str, PoolOverrideRoute] = MappingProxyType({
    route.operation: route
    for route in (
        PoolOverrideRoute(PUT_OPERATION, "PUT", frozenset({ADMIN_ROLE}), ExactRetry.RECORDED, True),
        PoolOverrideRoute(DELETE_OPERATION, "DELETE", frozenset({ADMIN_ROLE}), ExactRetry.RECORDED, True),
        PoolOverrideRoute(GET_OPERATION, "GET", frozenset({ADMIN_ROLE}), ExactRetry.RERUN, True),
        PoolOverrideRoute(LIST_OPERATION, "GET", frozenset({ADMIN_ROLE}), ExactRetry.RERUN, False),
    )
})


class PoolOverrideContractError(ValueError):
    """A request that cannot be bound to one operation and resource."""


@dataclass(frozen=True)
class PoolOverrideContract:
    """A request bound to its operation and resource: ``resource`` is the
    override's address, or ``None`` for the list read, which has no target."""

    operation: str
    resource: str | None
    body: Any

    @property
    def route(self) -> PoolOverrideRoute:
        return POOL_OVERRIDE_ROUTES[self.operation]


def address_resource(site_id: Any, pool_id: Any, offering_mode: Any) -> str:
    """The resource a write or delete signs: the three address components."""
    components = (site_id, pool_id, offering_mode)
    if not all(isinstance(value, str) and value for value in components):
        raise PoolOverrideContractError(
            "a pool override requires a non-empty site_id, pool_id, and offering_mode"
        )
    return "/".join(quote(value, safe="") for value in components)


def read_query(items: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Validate a read's or delete's query: only address keys, each at most once,
    each narrowing the one before it, so the query names one set of overrides."""
    query: dict[str, str] = {}
    for name, value in items:
        if name not in _ADDRESS or name in query:
            raise PoolOverrideContractError(
                "a pool override query names site_id, pool_id and offering_mode, each at most once"
            )
        query[name] = value
    if "pool_id" in query and "site_id" not in query:
        raise PoolOverrideContractError("pool_id requires site_id")
    if "offering_mode" in query and "pool_id" not in query:
        raise PoolOverrideContractError("offering_mode requires pool_id")
    return query


def pool_override_contract(
    method: str, query_items: Iterable[tuple[str, str]], body: Any
) -> PoolOverrideContract:
    """Bind one request to its operation, resource, and signed body."""
    method = method.upper()
    if method == "PUT":
        if not isinstance(body, dict):
            raise PoolOverrideContractError("pool override body must be an object")
        return PoolOverrideContract(
            PUT_OPERATION,
            address_resource(*(body.get(name) for name in _ADDRESS)),
            body,
        )
    query = read_query(query_items)
    if method == "DELETE":
        return PoolOverrideContract(
            DELETE_OPERATION,
            address_resource(*(query.get(name) for name in _ADDRESS)),
            EMPTY_BODY,
        )
    if method == "GET":
        if "offering_mode" in query:
            return PoolOverrideContract(
                GET_OPERATION,
                address_resource(*(query.get(name) for name in _ADDRESS)),
                EMPTY_BODY,
            )
        return PoolOverrideContract(LIST_OPERATION, None, EMPTY_BODY)
    raise PoolOverrideContractError(f"unsupported pool override method {method}")


__all__ = [
    "ADMIN_ROLE",
    "DELETE_OPERATION",
    "GET_OPERATION",
    "LIST_OPERATION",
    "POOL_OVERRIDES_PATH",
    "POOL_OVERRIDE_ROUTES",
    "PUT_OPERATION",
    "PoolOverrideContract",
    "PoolOverrideContractError",
    "PoolOverrideRoute",
    "address_resource",
    "pool_override_contract",
    "read_query",
]
