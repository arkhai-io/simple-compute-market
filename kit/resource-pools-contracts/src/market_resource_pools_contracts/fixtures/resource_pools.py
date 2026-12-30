"""Contract fixtures for the resource-pool projection.

The shape of a site authority's ``resource_pool_projection`` answer: every Resource
Pool at a site with its metadata and projected members. A site authority produces
it, and a storefront derives listings from it. The pair keeps the two sides on one
shape:

- ``build_resource_pool_projection()`` and its row builders construct a canonical
  response for a consumer test to supply where a site would.
- ``validate_resource_pool_projection()`` asserts that a response real code
  produced has that shape. A producer test calls it on what the canonical client
  returned.

Only the fields a consumer depends on are checked: pool identity, enablement, the
advertisement, backing, and delivery declarations, the pool's delivery deadline
where one is projected, and each member's identity,
resource kind, enablement, capacity, availability, and attributes, and the form
of any view problems it carries. A storefront judges whether a member can serve
a listing's claim by its resource kind, so a member must state one. A current
producer projects metadata on every pool; a producer that predates the
declarations is a consumer concern, read under the older-producer rule, and is
not this contract.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from market_resource_pools_contracts.backing import (
    UnknownCapacityBackingError,
    capacity_backing as backing_for,
    capacity_backing_labels,
)


def build_projected_resource(
    physical_resource_id: str,
    *,
    capacity: Mapping[str, int] | None = None,
    available: Mapping[str, int] | None = None,
    attributes: Mapping[str, Any] | None = None,
    enabled: bool = True,
    resource_type: str = "compute.gpu",
    publication_views: Mapping[str, Mapping[str, Any]] | None = None,
    publication_view_problems: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """One projected pool member. ``available`` defaults to its capacity.

    ``resource_type`` defaults to the kind a site ledger records for a
    declaration that names none. ``publication_views`` maps a view name to the
    domain-owned view the site projects for the member; each view's own shape
    is that domain's contract, not this one. A member with no views projects
    none, as a site does. ``publication_view_problems`` maps a view name to why
    the site could not build that view for the member; a member with none
    projects no such field.
    """
    capacity = dict(capacity if capacity is not None else {"gpu_count": 1})
    resource: dict[str, Any] = {
        "physical_resource_id": physical_resource_id,
        "resource_type": resource_type,
        "resource_subtype": None,
        "capacity": capacity,
        "available": dict(available if available is not None else capacity),
        "attributes": dict(attributes or {}),
        "enabled": enabled,
    }
    if publication_views is not None:
        resource["publication_views"] = {
            str(name): dict(view) for name, view in publication_views.items()
        }
    if publication_view_problems is not None:
        resource["publication_view_problems"] = {
            str(name): list(problems)
            for name, problems in publication_view_problems.items()
        }
    return resource


def build_resource_pool_row(
    pool_id: str,
    *,
    capacity_backing: str = "backed",
    advertisable_modes: Sequence[str] = ("vm",),
    deliverable_modes: Sequence[str] | None = None,
    enabled: bool = True,
    policy_tags: Mapping[str, Any] | None = None,
    resources: Iterable[Mapping[str, Any]] | None = None,
    delivery_deadline_seconds: Any = None,
) -> dict[str, Any]:
    """One projected pool with both declarations.

    ``delivery_deadline_seconds`` is the delivery deadline the pool resolves,
    projected as given, and omitted when ``None``, as the site omits it for a
    pool resolving none.

    Unless told otherwise, a pool delivers what it advertises where its backing
    permits that declaration, and nothing where it does not -- so a backed pool
    delivers its advertised modes and an unbacked one delivers none, as the pool
    contract requires. A label no backing is registered for is projected as
    given, delivering nothing, so a consumer test can supply an unresolvable
    pool.
    """
    if deliverable_modes is None:
        advertised = frozenset(advertisable_modes)
        try:
            permitted = not backing_for(capacity_backing).declaration_problems(
                advertised, advertised
            )
        except UnknownCapacityBackingError:
            permitted = False
        deliverable_modes = advertisable_modes if permitted else ()
    metadata: dict[str, Any] = {
        "label": pool_id,
        "enabled": enabled,
        "mechanism": "ansible",
        "policy_tags": {
            "deliverable_modes": list(deliverable_modes),
            "advertisable_modes": list(advertisable_modes),
            "capacity_backing": capacity_backing,
            **dict(policy_tags or {}),
        },
        "pool_views": {},
    }
    if delivery_deadline_seconds is not None:
        metadata["delivery_deadline_seconds"] = delivery_deadline_seconds
    return {
        "pool_id": pool_id,
        "resources": [
            dict(resource)
            for resource in (
                resources
                if resources is not None
                else [build_projected_resource(f"{pool_id}-res")]
            )
        ],
        "pool_metadata": metadata,
    }


def build_resource_pool_projection(
    rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """A projection response carrying the given pool rows."""
    return {"resource_pools": [dict(row) for row in rows]}


def _modes(value: Any, field: str) -> None:
    assert isinstance(value, list), f"{field} must be a list, got {value!r}"
    assert all(isinstance(mode, str) and mode for mode in value), (
        f"{field} must name non-empty modes, got {value!r}"
    )


def _counts(value: Any, field: str) -> None:
    assert isinstance(value, Mapping), f"{field} must be a mapping, got {value!r}"
    assert all(
        isinstance(name, str) and isinstance(count, int) and not isinstance(count, bool)
        for name, count in value.items()
    ), f"{field} must map dimension names to integers, got {value!r}"


def _view_problems(value: Any, field: str) -> None:
    # Each entry names a view the member could not be given and why; what a
    # problem says is the view's domain's, so only its form is checked.
    assert isinstance(value, Mapping) and value, (
        f"{field} publication_view_problems must map a view to its problems, got {value!r}"
    )
    for name, problems in value.items():
        assert isinstance(name, str) and name, f"{field} names a view {name!r}"
        assert isinstance(problems, list) and problems and all(
            isinstance(problem, str) and problem for problem in problems
        ), f"{field} view {name} problems must be non-empty text, got {problems!r}"


def validate_resource_pool_projection(response: Mapping[str, Any]) -> None:
    """Assert a real projection response has the shape consumers derive from."""
    rows = response.get("resource_pools")
    assert isinstance(rows, list), "response must carry a resource_pools list"
    for row in rows:
        pool_id = row.get("pool_id")
        assert isinstance(pool_id, str) and pool_id, f"pool without an id: {row!r}"
        metadata = row.get("pool_metadata")
        assert isinstance(metadata, Mapping), f"pool {pool_id} projects no metadata"
        assert isinstance(metadata.get("enabled"), bool), (
            f"pool {pool_id} must project its enablement"
        )
        tags = metadata.get("policy_tags")
        assert isinstance(tags, Mapping), f"pool {pool_id} projects no policy tags"
        assert tags.get("capacity_backing") in capacity_backing_labels(), (
            f"pool {pool_id} backing {tags.get('capacity_backing')!r}"
        )
        _modes(tags.get("advertisable_modes"), f"pool {pool_id} advertisable_modes")
        _modes(tags.get("deliverable_modes"), f"pool {pool_id} deliverable_modes")
        if "delivery_deadline_seconds" in metadata:
            deadline = metadata["delivery_deadline_seconds"]
            assert (
                isinstance(deadline, int) and not isinstance(deadline, bool) and deadline > 0
            ), f"pool {pool_id} delivery_deadline_seconds must be positive seconds, got {deadline!r}"
        resources = row.get("resources")
        assert isinstance(resources, list), f"pool {pool_id} has no resource list"
        for resource in resources:
            resource_id = resource.get("physical_resource_id")
            assert isinstance(resource_id, str) and resource_id, (
                f"pool {pool_id} member without an id: {resource!r}"
            )
            resource_type = resource.get("resource_type")
            assert isinstance(resource_type, str) and resource_type.strip(), (
                f"member {resource_id} must project its resource_type"
            )
            assert isinstance(resource.get("enabled"), bool), (
                f"member {resource_id} must project its enablement"
            )
            _counts(resource.get("capacity"), f"member {resource_id} capacity")
            if "available" in resource:
                _counts(resource["available"], f"member {resource_id} available")
            assert isinstance(resource.get("attributes"), Mapping), (
                f"member {resource_id} must project its attributes"
            )
            if "publication_view_problems" in resource:
                _view_problems(
                    resource["publication_view_problems"], f"member {resource_id}"
                )


__all__ = [
    "build_projected_resource",
    "build_resource_pool_projection",
    "build_resource_pool_row",
    "validate_resource_pool_projection",
]
