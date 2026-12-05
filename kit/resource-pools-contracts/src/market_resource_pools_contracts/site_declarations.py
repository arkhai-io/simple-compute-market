"""Read the advertisement, backing, and enablement a site declares for its pools.

A consumer of a site's resource-pool projection reads these declarations live
and never caches them. One site's projection generation is judged as a whole,
because whether an absent tag is a defect depends on whether its producer emits
the tags at all:

- A generation containing pools, none of which carries either the advertisement
  or the backing declaration, comes from a producer that predates them. Every
  pool in it reads with the backing such a producer's pools were written under
  (``legacy_producer_backing``), with its delivery declaration serving as
  advertisement authorization. That reproduces the contract that applied before
  the declarations existed; it is not a default applied to a pool that omitted
  something.
- A generation with no pools says nothing about its producer, so it is not read
  under that rule: there is nothing to read.
- In any other generation, a pool whose declarations are absent, malformed, or
  violate a cross-declaration rule is unresolvable. A consumer derives nothing
  new from it and holds what it already derived — neither withdrawing nor
  refreshing it — because an unknown declaration is not a withdrawn one.

Each pool resolves through :func:`resolve_pool_declarations`, the one reader of
these tags, so the site that writes a declaration and every consumer that reads
one agree on what a valid declaration is. Nothing here is specific to an
offering mode; a consumer asks :meth:`ResolvedPool.advertises` for its own.

A pool also carries the delivery deadline its site resolves for it, which
:func:`projected_delivery_deadline` reads: a positive whole number of seconds,
or nothing where the pool resolves none. A value present but unreadable is not
an omission, so it makes the pool unresolvable like any unreadable declaration,
rather than letting a consumer publish as though the site set no deadline.

A pool's unconfirmed-funding bound is read from its projected policy tags,
which a site projects verbatim, by :func:`projected_unconfirmed_funding`: a
positive whole number of seconds, or nothing where the pool states ``none`` or
nothing. A value present but unreadable raises, so a consumer can report the
bound as unavailable rather than read it as a pool bounding nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .backing import (
    CapacityBacking,
    legacy_producer_backing,
)
from .hints import (
    ADVERTISABLE_MODES_POLICY_TAG,
    CAPACITY_BACKING_POLICY_TAG,
    NO_UNCONFIRMED_FUNDING_BOUND,
    UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG,
    PoolDeclarationError,
    declared_deliverable_modes,
    resolve_pool_declarations,
)

# Problem codes this module adds to the pool resolver's own.
POOL_ENABLEMENT_UNDECLARED = "pool_enablement_undeclared"
POOL_DELIVERY_DEADLINE_UNREADABLE = "pool_delivery_deadline_unreadable"

#: The projected pool metadata field carrying the pool's resolved delivery
#: deadline, omitted where the pool resolves none.
DELIVERY_DEADLINE_FIELD = "delivery_deadline_seconds"


class UnreadableDeliveryDeadline(ValueError):
    """A projected pool carries a delivery deadline that is not a positive whole
    number of seconds."""


class UnreadableUnconfirmedFunding(ValueError):
    """A projected pool states an unconfirmed-funding bound that is neither a
    positive whole number of seconds nor ``none``."""


@dataclass(frozen=True)
class ResolvedPool:
    """A pool whose declarations resolved."""

    backing: CapacityBacking
    advertisable_modes: frozenset[str]
    enabled: bool

    def advertises(self, offering_mode: str) -> bool:
        return offering_mode in self.advertisable_modes


@dataclass(frozen=True)
class SiteDeclarations:
    """One site generation's reading: resolved and unresolvable pools."""

    compatibility_rule: bool
    resolved: Mapping[str, ResolvedPool] = field(default_factory=dict)
    unresolvable: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


def _pool_id(pool: Mapping[str, Any]) -> str:
    return str(pool.get("pool_id") or "").strip()


def _policy_tags(pool: Mapping[str, Any]) -> Mapping[str, Any]:
    metadata = pool.get("pool_metadata") or {}
    tags = metadata.get("policy_tags") if isinstance(metadata, Mapping) else None
    return tags if isinstance(tags, Mapping) else {}


def _declares_either(pool: Mapping[str, Any]) -> bool:
    tags = _policy_tags(pool)
    return (
        ADVERTISABLE_MODES_POLICY_TAG in tags or CAPACITY_BACKING_POLICY_TAG in tags
    )


def _enablement(
    pool: Mapping[str, Any], *, compatibility_rule: bool
) -> bool | None:
    """The pool's declared enablement, or ``None`` when it cannot be read.

    A producer predating the declarations may project no pool metadata at all,
    and enablement was not read under that contract, so absence there is not a
    disablement. A current producer always projects it.
    """
    metadata = pool.get("pool_metadata")
    enabled = metadata.get("enabled") if isinstance(metadata, Mapping) else None
    if isinstance(enabled, bool):
        return enabled
    return True if compatibility_rule else None


def projected_delivery_deadline(pool: Mapping[str, Any]) -> int | None:
    """The delivery deadline a projected pool carries, or ``None`` when absent.

    Raises :class:`UnreadableDeliveryDeadline` for a value present but not a
    positive whole number of seconds: zero, a negative, a fraction, a string, a
    boolean or any other kind.
    """
    metadata = pool.get("pool_metadata")
    if not isinstance(metadata, Mapping) or DELIVERY_DEADLINE_FIELD not in metadata:
        return None
    value = metadata[DELIVERY_DEADLINE_FIELD]
    if type(value) is not int or value <= 0:
        raise UnreadableDeliveryDeadline(
            f"{DELIVERY_DEADLINE_FIELD} must be a positive whole number of seconds, not {value!r}"
        )
    return value


def projected_unconfirmed_funding(pool: Mapping[str, Any]) -> int | None:
    """The unconfirmed-funding bound a projected pool states, or ``None``.

    ``None`` where the pool's policy tags state ``none`` or nothing, including a
    pool whose projection has no ``pool_metadata`` key or no ``policy_tags``
    key: no provider declares a default. Raises
    :class:`UnreadableUnconfirmedFunding` for any other value -- zero, a
    negative, a fraction, a boolean, a null or another string -- since a site
    that does not validate the tag projects whatever was written, and for
    metadata or policy tags present but not a mapping, a null included, whose
    statement cannot be read at all. The site omits a field it has no value
    for rather than projecting a null, so a null is malformed input, and
    reading it as none would freeze a deal's bound as none for its whole life.
    """
    if "pool_metadata" not in pool:
        return None
    metadata = pool["pool_metadata"]
    if not isinstance(metadata, Mapping):
        raise UnreadableUnconfirmedFunding(f"pool_metadata must be a mapping, not {metadata!r}")
    if "policy_tags" not in metadata:
        return None
    tags = metadata["policy_tags"]
    if not isinstance(tags, Mapping):
        raise UnreadableUnconfirmedFunding(f"policy_tags must be a mapping, not {tags!r}")
    if UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG not in tags:
        return None
    value = tags[UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG]
    if value == NO_UNCONFIRMED_FUNDING_BOUND:
        return None
    if type(value) is not int or value <= 0:
        raise UnreadableUnconfirmedFunding(
            f"{UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG} must be a positive whole "
            f"number of seconds or '{NO_UNCONFIRMED_FUNDING_BOUND}', not {value!r}"
        )
    return value


def read_site_declarations(pools: Sequence[Mapping[str, Any]]) -> SiteDeclarations:
    """Resolve every pool in one site's projection generation."""
    named = [pool for pool in pools if _pool_id(pool)]
    compatibility_rule = bool(named) and not any(_declares_either(p) for p in named)
    resolved: dict[str, ResolvedPool] = {}
    unresolvable: dict[str, tuple[str, ...]] = {}
    for pool in named:
        pool_id = _pool_id(pool)
        tags = _policy_tags(pool)
        enabled = _enablement(pool, compatibility_rule=compatibility_rule)
        if enabled is None:
            unresolvable[pool_id] = (POOL_ENABLEMENT_UNDECLARED,)
            continue
        try:
            projected_delivery_deadline(pool)
        except UnreadableDeliveryDeadline:
            unresolvable[pool_id] = (POOL_DELIVERY_DEADLINE_UNREADABLE,)
            continue
        if compatibility_rule:
            try:
                advertisable = declared_deliverable_modes(tags)
            except ValueError:
                unresolvable[pool_id] = ("invalid_deliverable_modes",)
                continue
            resolved[pool_id] = ResolvedPool(
                legacy_producer_backing(), advertisable, enabled,
            )
            continue
        try:
            declarations = resolve_pool_declarations(tags)
        except PoolDeclarationError as exc:
            unresolvable[pool_id] = tuple(problem.code for problem in exc.problems)
            continue
        resolved[pool_id] = ResolvedPool(
            declarations.backing,
            frozenset(declarations.advertisable_modes),
            enabled,
        )
    return SiteDeclarations(compatibility_rule, resolved, unresolvable)


__all__ = [
    "DELIVERY_DEADLINE_FIELD",
    "POOL_DELIVERY_DEADLINE_UNREADABLE",
    "POOL_ENABLEMENT_UNDECLARED",
    "ResolvedPool",
    "SiteDeclarations",
    "UnreadableDeliveryDeadline",
    "UnreadableUnconfirmedFunding",
    "projected_delivery_deadline",
    "projected_unconfirmed_funding",
    "read_site_declarations",
]
