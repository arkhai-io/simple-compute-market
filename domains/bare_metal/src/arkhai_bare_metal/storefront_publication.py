"""Pure bare-metal publication decisions over one site's accepted generation.

Every Physical Resource carrying a bare-metal view, or reported with the
problems that kept the site from building one, falls into exactly one class,
and a storefront builds its reconciliation from those disjoint classes:

- **candidate** — its pool admits bare metal, its declaration is enabled, and,
  where its pool's backing says availability bounds it, its view says the
  whole machine is available: published, refreshed, or reopened;
- **unavailable** — as a candidate, but availability bounds it and the machine
  is not wholly available (leased, say): its listing closes for availability
  and reopens when free;
- **held** — its pool's declarations do not resolve, its pool states no
  region, its own declaration does not read as a shape, or the site could build
  no bare-metal view from it: its listing is neither closed nor refreshed,
  since an unknown declaration is not a withdrawn one;
- **withdrawn** — anything else, a disabled declaration or a pool that does
  not admit bare metal: its listing closes as a withdrawn source.

Enablement is read from the projected resource and never from the view,
whose ``available`` is the declaration's enablement and whole-resource
availability together; reading it would turn a withdrawn declaration into an
availability close. See openspec/specs/storefront-publication/spec.md,
"Source publication and capacity availability reconcile separately".

Nothing here reads or writes storefront state; the storefront owns that.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from arkhai_compute import COMPUTE_CAPABILITY_SCHEMA
from market_capability_shape import FieldKind, shape_digest
from market_resource_pools_contracts.backing import CapacityBacking

from .projections import TrustedBareMetalProjection, TrustedBareMetalResource
from .publication import available_bare_metal_listings
from .schema import BareMetalAskingRate
from .shapes import BareMetalShapeError, derive_bare_metal_shape

# How a storefront's reading of a pool's declarations admits bare metal.
POOL_ADMITTED = "admitted"
POOL_HELD = "held"
POOL_NOT_ADMITTED = "not_admitted"

CANDIDATE = "candidate"
UNAVAILABLE = "unavailable"
HELD = "held"
WITHDRAWN = "withdrawn"


@dataclass(frozen=True)
class ClassifiedBareMetalResource:
    """One Physical Resource's class, with the source identity it carries.

    ``shape_digest`` is ``None`` when the resource's declaration does not read
    as a shape, in which case ``problems`` names why and the resource is held.
    ``view_unbuildable`` marks a resource the site built no bare-metal view
    for, whose ``problems`` are the site's.
    """

    classification: str
    site_id: str
    pool_id: str
    physical_resource_id: str
    shape_digest: str | None = None
    problems: tuple[str, ...] = ()
    publication_capabilities_ignored: bool = False
    view_unbuildable: bool = False


@dataclass(frozen=True)
class BareMetalSiteClassification:
    """One site generation, every bare-metal resource in exactly one class."""

    site_id: str
    candidates: tuple[dict[str, Any], ...]
    resources: tuple[ClassifiedBareMetalResource, ...]

    def of(self, classification: str) -> tuple[ClassifiedBareMetalResource, ...]:
        return tuple(
            item for item in self.resources if item.classification == classification
        )


def bare_metal_source_identity(
    *, pool_id: str, physical_resource_id: str, shape_digest: str
) -> dict[str, str]:
    """The source identity a bare-metal listing's derivation key is built from.

    The Physical Resource anchors the listing and its declared shape completes
    it. The pool is included so a resource moved to another pool derives a new
    listing and its old one closes as a withdrawn source: advertisement is
    authorized by the pool a listing's binding records. The shape digest is
    included so a corrected declaration closes the listing and publishes a
    successor rather than leaving a listing that can never reopen under an
    unchanged key. See openspec/specs/storefront-publication/spec.md, "A
    bare-metal listing's derivation identity includes its shape".
    """
    return {
        "pool_id": pool_id,
        "physical_resource_id": physical_resource_id,
        "shape_digest": shape_digest,
    }


def _classify(
    resource: TrustedBareMetalResource,
    admission: str,
    shaped: bool,
    backing: CapacityBacking | None,
) -> str:
    """The resource's class: its declaration first, then, where its pool's
    backing says availability bounds it, the machine's availability."""

    def declared() -> str | None:
        if admission == POOL_HELD:
            return HELD
        if admission != POOL_ADMITTED or not resource.enabled:
            return WITHDRAWN
        if not shaped:
            return HELD
        return None

    def available() -> str | None:
        return None if resource.view.available else UNAVAILABLE

    if backing is None:
        # Only an admitted pool reaches availability, and an admitted pool's
        # declarations resolved, so its backing is known.
        return declared() or HELD
    return backing.judge(declared, available) or CANDIDATE


def classify_bare_metal_resources(
    generation: TrustedBareMetalProjection,
    *,
    pool_admission: Mapping[str, str],
    pool_backings: Mapping[str, CapacityBacking],
    pool_regions: Mapping[str, str | None],
    pool_asking_rates: Mapping[str, Mapping[str, Mapping[str, str]]] | None = None,
) -> BareMetalSiteClassification:
    """Classify every bare-metal resource in one accepted site generation.

    ``pool_admission`` maps each pool to :data:`POOL_ADMITTED`,
    :data:`POOL_HELD`, or :data:`POOL_NOT_ADMITTED`, as the caller read the
    pool's declarations; a pool it does not name admits nothing.
    ``pool_backings`` maps each pool whose declarations resolved to its backing
    delegate, which decides whether availability bounds its resources. A pool
    ``pool_regions`` gives no region is held: the compute schema requires a
    region and there is no other source for one. ``pool_asking_rates`` maps a
    pool to its published rates by shape digest; a candidate takes its own
    shape's rate, or publishes none.
    """
    candidates: list[dict[str, Any]] = []
    classified: list[ClassifiedBareMetalResource] = []
    for resource in generation.resources:
        admission = pool_admission.get(resource.pool_id, POOL_NOT_ADMITTED)
        region = pool_regions.get(resource.pool_id)
        if admission == POOL_ADMITTED and region is None:
            admission = POOL_HELD
        try:
            shape = derive_bare_metal_shape(
                resource.declared_capacity, resource.declared_attributes
            )
        except BareMetalShapeError as exc:
            shape, problems = None, exc.problems
        else:
            problems = ()
        backing = pool_backings.get(resource.pool_id)
        classification = _classify(resource, admission, shape is not None, backing)
        digest = shape_digest(shape) if shape is not None else None
        classified.append(
            ClassifiedBareMetalResource(
                classification=classification,
                site_id=generation.site_id,
                pool_id=resource.pool_id,
                physical_resource_id=resource.physical_resource_id,
                shape_digest=digest,
                problems=problems,
                publication_capabilities_ignored=bool(resource.view.capabilities),
            )
        )
        if classification != CANDIDATE:
            continue
        # Guaranteed by _classify: a candidate's pool is admitted, so it has a
        # region and a backing, and its declaration read as a shape.
        assert region is not None and digest is not None and backing is not None
        (listing,) = available_bare_metal_listings(
            [resource], backing=backing, region=region
        )
        rate = ((pool_asking_rates or {}).get(resource.pool_id) or {}).get(digest)
        if rate is not None:
            listing = listing.model_copy(update={"asking_rate": BareMetalAskingRate(**rate)})
        candidate: dict[str, Any] = {
            "site_id": generation.site_id,
            "pool_id": resource.pool_id,
            "physical_resource_id": resource.physical_resource_id,
            "shape_digest": digest,
            "projection_revision": generation.revision,
            "projection_digest": generation.digest,
            "listing_resource": listing.model_dump(mode="json", exclude_none=True),
            "listing": listing,
        }
        # Host identity is a delivery term the listing carries only where its
        # backing delegate passed it through; an unbacked candidate has none.
        for name in ("host_id", "physical_host_id"):
            value = getattr(listing, name)
            if value is not None:
                candidate[name] = value
        candidates.append(candidate)
    for unbuildable in generation.view_problems:
        # A declaration the site cannot build a view from is unreadable, not
        # withdrawn, so its listing is held; a disabled declaration or a pool
        # that no longer admits bare metal is still a withdrawal.
        admission = pool_admission.get(unbuildable.pool_id, POOL_NOT_ADMITTED)
        withdrawn = admission == POOL_NOT_ADMITTED or not unbuildable.enabled
        classified.append(
            ClassifiedBareMetalResource(
                classification=WITHDRAWN if withdrawn else HELD,
                site_id=generation.site_id,
                pool_id=unbuildable.pool_id,
                physical_resource_id=unbuildable.physical_resource_id,
                problems=unbuildable.problems,
                view_unbuildable=True,
            )
        )
    return BareMetalSiteClassification(
        site_id=generation.site_id,
        candidates=tuple(candidates),
        resources=tuple(classified),
    )


# A bare-metal listing's published identity is the machine it offers. Every
# other published field is a term of sale, refreshed in place.
IDENTITY_FIELDS = (
    "kind",
    "offering_mode",
    "host_id",
    "physical_host_id",
    "region",
    *COMPUTE_CAPABILITY_SCHEMA.flat_names(FieldKind.QUANTITY),
    *COMPUTE_CAPABILITY_SCHEMA.flat_names(FieldKind.ATTRIBUTE),
)
# Backing is neither: a listing's backing is fixed for the life of its binding,
# so a changed backing closes the listing rather than refreshing it.
TERM_RESOURCE_FIELDS = (
    "access_methods",
    "min_duration_seconds",
    # A price change refreshes the listing in place; the rate is outside the
    # shape digest, so it can never change a listing's identity.
    "asking_rate",
)
TERM_LISTING_FIELDS = (
    "accepted_escrows",
    "settlement_options",
    "demands",
    "max_duration_seconds",
    "available_until_utc",
)

UNCHANGED = "unchanged"
REFRESH = "refresh"
IDENTITY_CHANGED = "identity_changed"
BACKING_CHANGED = "backing_changed"


@dataclass(frozen=True)
class BareMetalListingComparison:
    outcome: str
    differing_fields: tuple[str, ...] = ()


def compare_bare_metal_listing(
    *,
    backing_changed: bool,
    stored_resource: Mapping[str, Any],
    stored_terms: Mapping[str, Any],
    fresh_resource: Mapping[str, Any],
    fresh_terms: Mapping[str, Any],
) -> BareMetalListingComparison:
    """Compare a stored listing with a fresh candidate bound under the same key.

    ``backing_changed`` is whether the candidate's pool now declares a backing
    other than the listing's binding records, which the caller asks the
    binding; it is decided first, because a pool re-created under the same
    identifier with the opposite backing yields a candidate under the same key.
    A changed identity field is refused rather than refreshed: the listing
    would silently start offering a different machine under an identity a
    buyer already saw. A field the stored listing does not publish is no
    commitment, so its first appearance is not an identity change.
    """
    if backing_changed:
        return BareMetalListingComparison(BACKING_CHANGED, ("capacity_backing",))
    diverged = tuple(
        name
        for name in IDENTITY_FIELDS
        if stored_resource.get(name) is not None
        and stored_resource.get(name) != fresh_resource.get(name)
    )
    if diverged:
        return BareMetalListingComparison(IDENTITY_CHANGED, diverged)
    changed = tuple(
        name
        for name in TERM_RESOURCE_FIELDS
        if stored_resource.get(name) != fresh_resource.get(name)
    ) + tuple(
        f"listing.{name}"
        for name in TERM_LISTING_FIELDS
        if _normalized(stored_terms.get(name), name)
        != _normalized(fresh_terms.get(name), name)
    )
    return BareMetalListingComparison(REFRESH if changed else UNCHANGED, changed)


def _normalized(value: Any, name: str) -> Any:
    # A list-valued term stored as absent and published as empty is one term.
    if name in ("accepted_escrows", "settlement_options", "demands", "access_methods") and value is None:
        return []
    return value


def listing_terms(record: Mapping[str, Any]) -> dict[str, Any]:
    """The term fields of a stored or fresh listing record."""
    return {name: record.get(name) for name in TERM_LISTING_FIELDS}


def terms_fields(
    resource: Mapping[str, Any], terms: Mapping[str, Any]
) -> dict[str, Any]:
    """The listing's identity and terms of sale as one flat mapping: exactly the
    fields :func:`compare_bare_metal_listing` compares, so what a publication
    approval binds and what a refresh calls a change are one set. Capacity
    backing and the principal publishing are in neither."""
    return {
        **{name: _normalized(resource.get(name), name)
           for name in (*IDENTITY_FIELDS, *TERM_RESOURCE_FIELDS)},
        **{name: _normalized(terms.get(name), name) for name in TERM_LISTING_FIELDS},
    }


def approval_resource(
    *, stored_resource: Mapping[str, Any], fresh_resource: Mapping[str, Any]
) -> dict[str, Any]:
    """The listing shape a refresh of a stored listing offers: the stored
    identity, so a field the listing never published is no new term, with the
    fresh derivation's term fields and its disclosure of the backing, which the
    binding fixes and a comparison has already matched against the source."""
    offered = {
        name: value
        for name, value in stored_resource.items()
        if name not in TERM_RESOURCE_FIELDS
    }
    for name in (*TERM_RESOURCE_FIELDS, "capacity_backing"):
        if name in fresh_resource:
            offered[name] = fresh_resource[name]
    return offered


def published_listing_resource(
    listing_resource: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A stored listing resource as a registry publication carries it.

    Returns the machine's description and the listing's ``pricing`` object,
    ``None`` when it states no price. The asking rate is stored beside the
    shape it prices, but published in ``pricing``: a price is a term of sale,
    not an attribute of the machine, and the compute schema's rate filters
    read it there.
    """
    resource = dict(listing_resource)
    rate = resource.pop("asking_rate", None)
    return resource, ({"asking_rate": dict(rate)} if rate is not None else None)
