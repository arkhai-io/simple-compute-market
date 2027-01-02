"""Filter specifications as a registry serves them, in the class its client reads them
into, which holds them to the registry's specification."""

from __future__ import annotations

from typing import Any

from registry_client.generated.models.filter_specification import FilterSpecification


def build_filter_specification(
    *filters: dict[str, Any], schema_id: str | None = None, schema_version: int = 1, etag: str = "filter-spec-1"
) -> FilterSpecification:
    """A specification declaring ``filters``, each stating its name and what differs from
    an exact match of the listing resource's string of that name; and the listing schema
    ``schema_id``, where one is given."""

    document: dict[str, Any] = {
        "version": 1,
        "etag": etag,
        "listing_shape": {"type": "object"},
        "filters": [
            {
                "path": f"$.listing_resource.{declared['name']}",
                "op": "in",
                "value_type": "string",
                "on_missing": "fail",
                **declared,
            }
            for declared in filters
        ],
    }
    if schema_id is not None:
        document["schema"] = {"id": schema_id, "version": schema_version}
    specification = FilterSpecification.from_dict(document)
    assert specification is not None
    return specification
