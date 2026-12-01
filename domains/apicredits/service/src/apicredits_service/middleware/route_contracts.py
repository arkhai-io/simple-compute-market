"""Signed-route contracts for this service's own paths.

`kit/site` owns the capacity routes and their contracts, because it defines
those paths. These are the credits service's own: issuance, key administration,
the consume/verify pair the gated service calls, and the operator's status and
time-setting routes. They live here for the
same reason -- the table belongs beside the router that defines the paths.

Both tables are handed to the admission core as one `SiteRouteTable`, so every
route on this service but health, the version probe and the OpenAPI pages is
signed, and every answer naming a request is signed, refusals included.

Two caller roles, deliberately distinct:

- `seller` is the storefront this service is an internal dependency of. It
  issues credits against settled deals and administers keys.
- `service` is the gated application consuming and verifying credits. It is a
  narrower role on purpose: a compromised sample app should not be able to mint
  grants or revoke keys, which a single shared admin secret could not express
  at all.

`admin` is admitted everywhere (`SiteRouteContract.roles`) and is not
enumerated. It is for manual operation, debugging and intervention, and is
held by an operator and the e2e suite -- not by either service component.
"""

from __future__ import annotations

import re

from market_identity import ExactRetry
from market_site.auth import SiteRouteContract

_RERUN = ExactRetry.RERUN
_RECORDED = ExactRetry.RECORDED

_SELLER = frozenset({"seller"})
#: Issuance and the consume/verify pair. The storefront issues against a
#: settled deal; the gated service spends and checks. Both are legitimate
#: callers of the credit balance, from opposite ends.
_SELLER_OR_GATED = frozenset({"seller", "service"})
#: Consume and verify only. The gated service's whole job.
_GATED = frozenset({"service"})
#: The administrator alone: every contract admits `admin` whatever it names, so a
#: contract naming no role admits no one else.
_ADMIN_ONLY: frozenset[str] = frozenset()

#: The signed operations of the service's status and of its time-setting route.
#: The time-setting operation alone is verified without its request
#: timestamp's freshness, while the service's source is injected.
CREDITS_SYSTEM_STATUS_OPERATION = "credits_system_status"
CREDITS_TIME_OPERATION = "credits_system_time"


def _contract(
    method: str,
    pattern: str,
    operation: str,
    roles: frozenset[str],
    exact_retry: ExactRetry,
    **kwargs: object,
) -> SiteRouteContract:
    return SiteRouteContract(
        method=method,
        pattern=re.compile(pattern),
        operation=operation,
        allowed_roles=roles,
        exact_retry=exact_retry,
        **kwargs,  # type: ignore[arg-type]
    )


#: Each route declares how an exact retry is resolved. Adjust applies a relative
#: delta its domain cannot recognise as applied, so it is `recorded`. Consume and
#: consume-batch carry a required idempotency key, a recorded key answered as a
#: duplicate before the key's status; issuance is keyed by its fulfillment and
#: request digest, a re-run superseding an unused key's secret rather than
#: recording it; revoke only moves forward, as the time-set does; the rest are
#: reads. Each of those is `rerun`.
#:
#: Order matters where patterns prefix one another: `/keys/consume-batch`
#: precedes `/keys/{key_id}` so the batch route is not read as a key id, and
#: the collection `GET /keys` precedes `GET /keys/{key_id}`.
CREDITS_ROUTE_CONTRACTS: tuple[SiteRouteContract, ...] = (
    _contract(
        "POST",
        r"/api/v1/issuance",
        "credits_issue",
        _SELLER,
        _RERUN,
        body_resource="fulfillment_id",
    ),
    _contract(
        "GET",
        r"/api/v1/issuance/(?P<fulfillment_id>[^/]+)",
        "credits_issuance_get",
        _SELLER,
        _RERUN,
        path_resource="fulfillment_id",
    ),
    _contract(
        "POST",
        r"/api/v1/keys/consume-batch",
        "credits_key_consume_batch",
        _GATED,
        _RERUN,
    ),
    _contract(
        "POST",
        r"/api/v1/keys/(?P<key_id>[^/]+)/consume",
        "credits_key_consume",
        _GATED,
        _RERUN,
        path_resource="key_id",
    ),
    _contract(
        "POST",
        r"/api/v1/keys/(?P<key_id>[^/]+)/verify",
        "credits_key_verify",
        _SELLER_OR_GATED,
        _RERUN,
        path_resource="key_id",
    ),
    _contract(
        "POST",
        r"/api/v1/keys/(?P<key_id>[^/]+)/revoke",
        "credits_key_revoke",
        _SELLER,
        _RERUN,
        path_resource="key_id",
    ),
    _contract(
        "POST",
        r"/api/v1/keys/(?P<key_id>[^/]+)/adjust",
        "credits_key_adjust",
        _SELLER,
        _RECORDED,
        path_resource="key_id",
    ),
    _contract(
        "GET",
        r"/api/v1/keys/(?P<key_id>[^/]+)/grants",
        "credits_key_grants_list",
        _SELLER,
        _RERUN,
        path_resource="key_id",
    ),
    _contract(
        "GET",
        r"/api/v1/keys/(?P<key_id>[^/]+)/usage",
        "credits_key_usage_list",
        _SELLER,
        _RERUN,
        path_resource="key_id",
    ),
    _contract("GET", r"/api/v1/keys", "credits_keys_list", _SELLER, _RERUN),
    _contract(
        "GET",
        r"/api/v1/keys/(?P<key_id>[^/]+)",
        "credits_key_get",
        _SELLER,
        _RERUN,
        path_resource="key_id",
    ),
    _contract(
        "GET", r"/api/v1/system/status", CREDITS_SYSTEM_STATUS_OPERATION, _ADMIN_ONLY, _RERUN
    ),
    # Mounted only under injected time; a wall-time service serves no such route.
    _contract("POST", r"/api/v1/system/time", CREDITS_TIME_OPERATION, _ADMIN_ONLY, _RERUN),
)
