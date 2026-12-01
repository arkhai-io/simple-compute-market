"""The delivery deadline a pool resolves from its tag and its provider's default.

A pool states a number of seconds, nothing, or ``none`` in its
``delivery_deadline_seconds`` tag. Each provider may declare a default as data
its adapter exports, and the composition that knows its providers merges those
declarations and supplies them here, as it supplies the host requirement, so
this module imports no provider.

The resolved value is all the site learns (``ResourcePoolFacts``) and all the
pool projection carries, so the ceiling a commit is judged against and the
value a storefront caps its published term at come from this one function and
cannot disagree. See openspec/specs/resource-pool-management/spec.md, "A pool
states its delivery deadline, nothing, or none".
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from market_resource_pools_contracts import (
    NO_DELIVERY_DEADLINE,
    stated_delivery_deadline,
)

#: Provider identity -> that provider's default delivery deadline, in seconds.
#: A provider the mapping does not name declares none.
ProviderDeliveryDeadlines = Mapping[str, int]


def resolve_delivery_deadline(
    policy_tags: Mapping[str, Any],
    provider: str,
    provider_defaults: ProviderDeliveryDeadlines | None,
) -> int | None:
    """The delivery deadline, in seconds, a pool resolves, or None for none.

    A stated number resolves that number, whatever the provider's default; a
    stated ``none`` resolves none; a pool stating nothing resolves its
    provider's declared default, and none where its provider declares none or
    no defaults are supplied.
    """
    stated = stated_delivery_deadline(policy_tags)
    if stated == NO_DELIVERY_DEADLINE:
        return None
    if isinstance(stated, int):
        return stated
    if provider_defaults is None:
        return None
    return provider_defaults.get(provider)
