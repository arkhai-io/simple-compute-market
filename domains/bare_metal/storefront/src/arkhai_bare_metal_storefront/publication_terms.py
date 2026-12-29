"""One reading of a site's held generation and of a listing's settlement clauses.

A publication cycle and the judgement of one stored listing both ask what the
storefront holds says about a machine's terms, so both read it here: the pool
declarations, the stored override, and the five clause tiers, resolved by the
resource-pool contracts package's one resolver. A cycle that proves a seller
removed every settlement choice and a judgement of the same held state then
agree. See openspec/specs/storefront-publication/spec.md, "Acceptance and resume
respect current permissions".
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from arkhai_bare_metal import (
    HELD,
    POOL_HELD,
    BareMetalSiteClassification,
    classify_bare_metal_resources,
    trusted_bare_metal_projection,
)
from arkhai_compute import COMPUTE_CAPABILITY_SCHEMA, GPU_MODEL_ATTRIBUTE
from core_storefront.site_projections import ProjectionCacheView
from market_capacity_publication import (
    RESOURCE_POOL,
    CapacityBindingError,
    SiteProjectionState,
)
from market_resource_pools_contracts import (
    CapacityBounds,
    ListingTerms,
    SettlementChoices,
    resolve_listing_terms,
    settlement_choices,
)

from .pool_overrides import BareMetalPoolOverride
from .site_reading import SitePoolReading, read_site_pools

#: The compute family whose model keys a listing's per-model terms -- the
#: family of the machine's GPU model, as the compute vocabulary defines it.
MODEL_FAMILY = next(
    field_.family
    for field_ in COMPUTE_CAPABILITY_SCHEMA.fields
    if field_.flat_name == GPU_MODEL_ATTRIBUTE
)


def policy_tags(pool: Mapping[str, Any]) -> Mapping[str, Any]:
    """The policy tags a projected pool declares, empty where it declares none."""
    return (pool.get("pool_metadata") or {}).get("policy_tags") or {}


@dataclass(frozen=True)
class ConfiguredTerms:
    """The storefront's configured tiers: the flat clauses and each model's, and
    the bounds a pool's own declarations replace."""

    default_clauses: tuple[Any, ...] | None = None
    clauses_by_model: Mapping[str, tuple[Any, ...]] = field(default_factory=dict)
    default_bounds: CapacityBounds = CapacityBounds()

    @classmethod
    def of(
        cls,
        *,
        default_clauses: Sequence[Any] | None = None,
        clauses_by_model: Mapping[str, Sequence[Any]] | None = None,
        max_duration_seconds: int | None = None,
        available_until_utc: str | None = None,
    ) -> ConfiguredTerms:
        """The configured tiers as a storefront states them. A configured bound
        that is absent or not positive bounds nothing: a pool relying on it
        publishes with no relative limit."""
        return cls(
            default_clauses=(
                tuple(default_clauses) if default_clauses is not None else None
            ),
            clauses_by_model={
                model: tuple(clauses)
                for model, clauses in (clauses_by_model or {}).items()
            },
            default_bounds=CapacityBounds(
                max_duration_seconds=max_duration_seconds,
                available_until_utc=available_until_utc,
            ),
        )

    def _tiers(
        self, override: BareMetalPoolOverride | None
    ) -> dict[str, Any]:
        return {
            "model_family": MODEL_FAMILY,
            "storefront_override": ListingTerms(
                settlements=override.clauses if override is not None else None
            ),
            "config_defaults_by_model": {
                model: ListingTerms(settlements=clauses)
                for model, clauses in self.clauses_by_model.items()
            },
            "flat_default": ListingTerms(settlements=self.default_clauses),
        }

    def resolve(
        self,
        tags: Mapping[str, Any],
        *,
        gpu_model: str | None,
        override: BareMetalPoolOverride | None,
    ) -> Any:
        """The clauses one machine's listing publishes, or ``None``."""
        return resolve_listing_terms(
            tags, model=gpu_model, **self._tiers(override)
        ).settlements

    def choices(
        self,
        tags: Mapping[str, Any],
        *,
        gpu_model: str | None,
        override: BareMetalPoolOverride | None,
    ) -> SettlementChoices:
        """What the same tiers state of the listing's settlement choices."""
        return settlement_choices(
            tags, model=gpu_model, **self._tiers(override)
        )


@dataclass(frozen=True)
class SiteReading:
    """One site's held generation as publication reads it."""

    pools: list[Mapping[str, Any]]
    reading: SitePoolReading
    overrides: Mapping[str, BareMetalPoolOverride]
    generation: Any
    classification: BareMetalSiteClassification


def site_overrides(
    overrides: Mapping[tuple[str, str], BareMetalPoolOverride], site_id: str
) -> dict[str, BareMetalPoolOverride]:
    return {
        pool_id: override
        for (override_site, pool_id), override in overrides.items()
        if override_site == site_id
    }


def read_site(
    site_id: str,
    view: ProjectionCacheView[Any],
    overrides: Mapping[tuple[str, str], BareMetalPoolOverride],
    default_bounds: CapacityBounds,
) -> SiteReading:
    """Read one held generation and classify its machines.

    ``view`` must hold a generation. A generation this domain refuses raises
    ``ValueError``.
    """
    response = {
        "revision": view.identity.revision,
        "digest": view.identity.digest,
        "resource_pools": list(view.value),
    }
    pools = response["resource_pools"]
    stored = site_overrides(overrides, site_id)
    # The pools are read first: which backing each view's delivery terms
    # answer to depends on the whole generation's declarations.
    reading = read_site_pools(
        pools,
        override_asking_rates={
            pool_id: override.asking_rates
            for pool_id, override in stored.items()
            if not override.problems and override.asking_rates is not None
        },
        override_bounds={
            pool_id: CapacityBounds(
                max_duration_seconds=override.max_duration_seconds,
                available_until_utc=override.available_until_utc,
            )
            for pool_id, override in stored.items()
            if not override.problems and not override.term_conflicts
        },
        default_bounds=default_bounds,
        minimum_durations={
            pool_id: override.min_duration_seconds
            for pool_id, override in stored.items()
            if override.min_duration_seconds is not None
        },
        override_problems={
            pool_id: override.problems or override.term_conflicts
            for pool_id, override in stored.items()
            if override.problems or override.term_conflicts
        },
    )
    generation = trusted_bare_metal_projection(
        site_id=site_id, projection=response, backings=reading.backings
    )
    classification = classify_bare_metal_resources(
        generation,
        pool_admission=reading.admission,
        pool_backings=reading.backings,
        pool_regions=reading.regions,
        pool_asking_rates=reading.published_asking_rates(),
    )
    return SiteReading(pools, reading, stored, generation, classification)


def held_pool_view(
    site_projections: SiteProjectionState | None, site_id: str
) -> ProjectionCacheView[Any] | None:
    """One site's held resource-pool generation, or ``None`` where the
    storefront holds none for it: no projection state, or a listing's site no
    longer configured."""
    if site_projections is None:
        return None
    try:
        return site_projections.view(site_id, RESOURCE_POOL)
    except CapacityBindingError:
        return None


def stored_listing_choices(
    *,
    site_id: str,
    pool_id: str,
    physical_resource_id: str,
    gpu_model: str | None,
    view: ProjectionCacheView[Any] | None,
    overrides: Mapping[tuple[str, str], BareMetalPoolOverride],
    configured: ConfiguredTerms,
) -> SettlementChoices:
    """What the sources of one stored listing state of its settlement choices.

    Reads the held generation, the stored override and configuration: no site,
    registry or availability. ``UNREADABLE`` wherever a cycle would derive no
    candidate to prove a removal with -- no generation, a generation this domain
    refuses, a pool the generation does not declare or that derivation holds, an
    override nobody can read, or a machine held for its own declaration.
    """
    if view is None or view.value is None or view.identity is None:
        return SettlementChoices.UNREADABLE
    try:
        site = read_site(site_id, view, overrides, configured.default_bounds)
    except ValueError:
        return SettlementChoices.UNREADABLE
    pool = next(
        (item for item in site.pools if item.get("pool_id") == pool_id), None
    )
    override = site.overrides.get(pool_id)
    if (
        pool is None
        or pool_id not in site.reading.admission
        or site.reading.admission[pool_id] == POOL_HELD
        or pool_id in site.reading.regionless
        or (override is not None and (override.problems or override.term_conflicts))
        or any(
            item.classification == HELD
            for item in site.classification.resources
            if item.pool_id == pool_id
            and item.physical_resource_id == physical_resource_id
        )
    ):
        return SettlementChoices.UNREADABLE
    return configured.choices(
        policy_tags(pool), gpu_model=gpu_model, override=override
    )


__all__ = [
    "MODEL_FAMILY",
    "ConfiguredTerms",
    "SiteReading",
    "policy_tags",
    "read_site",
    "site_overrides",
    "stored_listing_choices",
]
