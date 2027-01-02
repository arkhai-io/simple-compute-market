"""Whether a listing is one the registry would publish, and the handler of the dry run
that answers it.

A listing is judged by the JSON Schema of the filter specification the registry serves,
its ``listing_shape``, on the dry run and on a publication alike.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from pydantic import MISSING
from market_authenticated_requests import answer

from core_registry.api.api_key_auth import require_read_access
from core_registry.api.filter_spec import compute_etag, get_loaded_spec
from core_registry.generated.models import ListingCandidate, ListingValidation


@lru_cache(maxsize=1)
def _validator_for(etag: str) -> Draft202012Validator:
    """Cache only for the currently served schema identity."""
    return Draft202012Validator(get_loaded_spec().listing_shape)


def _validator() -> Draft202012Validator:
    return _validator_for(compute_etag(get_loaded_spec()))


def _reset_cache() -> None:
    """Drop the cached validator — for tests that hot-swap the spec."""
    _validator_for.cache_clear()


def reject_retired_listing_shape(body: Any) -> None:
    """Give configured retired names specific errors before general validation.

    The prohibitions, and the replacement each one's ``description`` names,
    come from the served schema, so another market's listing vocabulary needs
    no registry code change. A named replacement helps a publisher correct a
    name that would otherwise match no query.
    """
    if not isinstance(body, dict):
        return
    shape = get_loaded_spec().listing_shape
    retired: dict[str, str | None] = {
        key: replacement
        for key, replacement in _forbidden_properties(shape).items()
        if key in body
    }
    resource = body.get("listing_resource")
    nested = shape.get("properties", {}).get("listing_resource", {})
    if isinstance(resource, dict):
        retired.update(
            (f"listing_resource.{key}", replacement)
            for key, replacement in _forbidden_properties(nested).items()
            if key in resource
        )
    if retired:
        named = "; ".join(
            f"`{field}`: {replacement}"
            for field, replacement in sorted(retired.items())
            if replacement
        )
        raise HTTPException(
            status_code=422,
            detail={
                "error": "retired_listing_shape",
                "retired_fields": sorted(retired),
                "message": (
                    f"Retired names are refused ({named}). See GET /filter-spec."
                    if named
                    else "Retired names are refused. See GET /filter-spec."
                ),
            },
        )


#: Names a listing read lays over the seller's published document, so a
#: publication carrying one would be overwritten by registry metadata or
#: evidence on read: ``publication`` and ``updates`` are the seller evidence,
#: and a reader of a record a consumer retained takes ``publisher_publication``
#: and ``publisher_updates`` for that evidence too.
RESERVED_LISTING_FIELDS = frozenset({
    "publisher_id", "publisher_principals", "created_at", "updated_at",
    "publication", "updates", "publisher_publication", "publisher_updates",
})


def listing_validation_errors(candidate: dict[str, Any]) -> list[str]:
    """Use the complete candidate, including opaque terms, without model defaults."""
    errors = [
        f"{name}: reserved registry metadata"
        for name in sorted(RESERVED_LISTING_FIELDS.intersection(candidate))
    ]
    errors.extend(
        f"{_format_path(err)}: {err.message}"
        for err in sorted(_validator().iter_errors(candidate), key=lambda e: str(e.absolute_path))
    )
    return errors


def validate_listing_publication(candidate: dict[str, Any]) -> None:
    reject_retired_listing_shape(candidate)
    errors = listing_validation_errors(candidate)
    if errors:
        raise HTTPException(status_code=422, detail={"error": "invalid_listing", "errors": errors})


def _forbidden_properties(schema: dict[str, Any]) -> dict[str, str | None]:
    """Property names a schema's ``not`` clause forbids by requiring them,
    each with the replacement its clause's ``description`` names, if any.

    Only a clause requiring exactly one name forbids that name on its own; a
    clause requiring several forbids them together, which is general
    validation's to report.
    """

    prohibition = schema.get("not")
    if not isinstance(prohibition, dict):
        return {}
    clauses = prohibition.get("anyOf")
    if not isinstance(clauses, list):
        clauses = [prohibition]
    names: dict[str, str | None] = {}
    for clause in clauses:
        if not isinstance(clause, dict):
            continue
        required = clause.get("required")
        if isinstance(required, list) and len(required) == 1:
            description = clause.get("description")
            names[required[0]] = description if isinstance(description, str) else None
    return names


def _format_path(err: ValidationError) -> str:
    """Render a jsonschema error's absolute_path as a JSONPath-ish string."""
    if not err.absolute_path:
        return "<root>"
    parts: list[str] = []
    for p in err.absolute_path:
        if isinstance(p, int):
            parts.append(f"[{p}]")
        else:
            parts.append("." + p if parts else p)
    return "".join(parts)


async def validate_publish_listing(
    body: ListingCandidate, _access: None = Depends(require_read_access)
) -> JSONResponse:
    # The caller's document as it sent it: a member it left out is not judged as null.
    errors = listing_validation_errors(body.model_dump(exclude_unset=True))
    return answer(
        ListingValidation(
            valid=not errors,
            listing_id=body.listing_id,
            accepted_escrows_count=0 if body.accepted_escrows is MISSING else len(body.accepted_escrows),
            settlement_options_count=0 if body.settlement_options is MISSING else len(body.settlement_options),
            errors=errors,
        )
    )
