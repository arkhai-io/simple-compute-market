"""Storefront pool overrides as a market-neutral capability.

A storefront's own statement of terms and listing shapes for one pool at one
site, in one offering mode: a durable store, a write checked against the site's
live projection, the one state each stored override is in, the route
contract with each operation's declaration, and typed client methods. Each market supplies its vocabulary through
a ``PoolOverrideContribution`` for its offering mode.
"""

from market_pool_overrides.client import (
    PoolOverrideClient,
    SyncPoolOverrideClient,
    pool_override_statuses,
)
from market_pool_overrides.contract import (
    POOL_OVERRIDE_ROUTES,
    POOL_OVERRIDES_PATH,
    PoolOverrideContract,
    PoolOverrideContractError,
    PoolOverrideRoute,
    pool_override_contract,
)
from market_pool_overrides.contribution import PoolOverrideContribution
from market_pool_overrides.records import (
    PoolOverride,
    PoolOverrideAddress,
    PoolOverrideDeleteResponse,
    PoolOverrideListResponse,
    PoolOverrideRecord,
    PoolOverrideResponse,
    PoolOverrideWriteResponse,
    ProjectionGeneration,
    ShapeFeasibility,
)
from market_pool_overrides.route_service import (
    PoolOverrideRouteError,
    PoolOverrideRouteService,
)
from market_pool_overrides.service import (
    OVERRIDE_APPLIED,
    OVERRIDE_ORPHANED,
    OVERRIDE_SITE_UNCONFIGURED,
    OVERRIDE_UNKNOWN,
    PoolOverrideRefused,
    PoolOverrideService,
    override_state,
)
from market_pool_overrides.store import (
    POOL_OVERRIDES_TABLE,
    SQLitePoolOverrideStore,
    StoredPoolOverride,
    read_pool_overrides,
)

__all__ = [
    "PoolOverrideRouteError",
    "PoolOverrideRouteService",
    "OVERRIDE_APPLIED",
    "OVERRIDE_ORPHANED",
    "OVERRIDE_SITE_UNCONFIGURED",
    "OVERRIDE_UNKNOWN",
    "POOL_OVERRIDES_PATH",
    "POOL_OVERRIDES_TABLE",
    "POOL_OVERRIDE_ROUTES",
    "PoolOverride",
    "PoolOverrideAddress",
    "PoolOverrideClient",
    "PoolOverrideContract",
    "PoolOverrideContractError",
    "PoolOverrideContribution",
    "PoolOverrideDeleteResponse",
    "PoolOverrideListResponse",
    "PoolOverrideRecord",
    "PoolOverrideRefused",
    "PoolOverrideResponse",
    "PoolOverrideRoute",
    "PoolOverrideService",
    "PoolOverrideWriteResponse",
    "ProjectionGeneration",
    "SQLitePoolOverrideStore",
    "ShapeFeasibility",
    "StoredPoolOverride",
    "SyncPoolOverrideClient",
    "override_state",
    "pool_override_contract",
    "pool_override_statuses",
    "read_pool_overrides",
]
