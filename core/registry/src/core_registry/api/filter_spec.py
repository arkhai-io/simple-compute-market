"""Filter-spec loader and `/filter-spec` endpoint.

The registry self-describes via a YAML file (``filter-spec.yaml`` by
default, another named by the ``registry_filter_spec_path`` setting, which a
profile env file or ``REGISTRY_FILTER_SPEC_PATH`` carries).  The spec
carries two things:

* ``listing_shape`` — JSON Schema (draft 2020-12) for a publishable
  listing.  Drives the structural check on ``POST /agents/{id}/listings``
  and ``POST /api/v1/listings/validate-publish``.
* ``filters`` — vocabulary the registry honours at ``GET /listings``
  query time. Each filter declares its canonical HTTP ``name`` and may
  expose a friendly ``query_name`` plus explicit ``query_aliases``.

The endpoint returns the spec verbatim plus an ``etag`` (sha256 over
canonical-JSON-encoded ``{version, listing_shape, filters}``).  Buyers
cache by URL+etag and send it as the ``filter_spec_etag`` query parameter of
every query, which the request's signature covers; a spec rotation surfaces as
412 instead of a silent shape change.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, RouteAdmission
from market_identity import ExactRetry
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from core_registry.api.admission import READ_ROLES, registry_core
from core_registry.api.api_key_auth import require_read_access
from core_registry.config import Settings
from core_registry.config import settings as process_settings
from core_registry.db.database import get_db

#: A search's query parameter naming the declaration ETag its filters were
#: compiled under, on the listing query and the RFQ search alike; the request's
#: signature covers it, as it covers the whole query.
FILTER_SPEC_ETAG_PARAM = "filter_spec_etag"


# ---------------------------------------------------------------------------
# Spec models
# ---------------------------------------------------------------------------

ValueType = Literal[
    "string", "integer", "number", "boolean", "address", "decimal_text", "utc_instant", "region"
]
Op = Literal["in", "range", "not_in", "exists"]
AliasKind = Literal["lower_bound", "upper_bound"]
OnMissing = Literal["fail", "pass"]

_QUERY_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")


class FilterDecl(BaseModel):
    """One filter declaration in the registry's filter spec."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    path: str = Field(
        min_length=1,
        description="JSONPath (RFC 9535) into the listing document.",
    )
    query_name: str | None = Field(
        default=None,
        min_length=1,
        description="Primary field name exposed by the buyer resource DSL.",
    )
    query_aliases: list[str] = Field(
        default_factory=list,
        description="Additional explicit buyer resource DSL field names.",
    )
    op: Op
    value_type: ValueType
    alias_kind: AliasKind | None = None
    on_missing: OnMissing = "fail"
    indexed: bool = False  # reserved for (a2); registry ignores today
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "Other declared filter names that must accompany this one in a "
            "query. One-directional: a co-requirement target may be supplied "
            "alone. Omitted from the served body and the etag input when "
            "empty, so declaring no co-requirement never changes a spec's "
            "serialization or etag."
        ),
    )


class SchemaIdentity(BaseModel):
    """Stable identity of the listing schema this registry serves.

    ``id`` is the stable listing-schema name that buyer-domain commands
    declare compatibility with (for example, ``"compute.market"``). With several
    registries configured, a domain queries only registries whose declared id
    matches. ``version`` is the schema-contract version; buyers match on id
    alone today, and the version remains advisory until a second schema
    version exists.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    version: int = Field(default=1, ge=1)


class FilterSpec(BaseModel):
    """Parsed filter spec ready to serve."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    version: int = Field(ge=1)
    #: Optional schema identity (YAML key ``schema``). Absent on legacy
    #: specs — buyers treat an undeclared registry as matching any
    #: plugin, so adding the header is opt-in per deployment.
    schema_identity: SchemaIdentity | None = Field(default=None, alias="schema")
    listing_shape: dict[str, Any]
    filters: list[FilterDecl]


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

# Packaged beside the code, so the default resolves the same way from a
# source checkout and from the installed wheel the image runs.
_DEFAULT_SPEC_PATH = Path(__file__).resolve().parents[1] / "filter-spec.yaml"


def resolve_spec_path(settings: Settings | None = None) -> Path:
    """The specification ``settings`` names, the process's settings by default."""
    configured = (settings or process_settings).registry_filter_spec_path
    return Path(configured) if configured else _DEFAULT_SPEC_PATH


def compute_etag(spec: FilterSpec) -> str:
    """sha256 hex over canonical-JSON encoding of the spec body.

    The schema identity participates only when declared, so etags of
    pre-identity specs are unchanged by this code knowing about it.
    """
    body: dict[str, Any] = {
        "version": spec.version,
        "listing_shape": spec.listing_shape,
        "filters": [dump_filter(f) for f in spec.filters],
    }
    if spec.schema_identity is not None:
        body["schema"] = spec.schema_identity.model_dump()
    payload = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_filter_spec(
    path: Path | None = None, *, settings: Settings | None = None,
) -> FilterSpec:
    """Load and validate the spec from ``path``, else the one ``settings`` names.

    Raises ``FileNotFoundError`` if the file is missing, ``yaml.YAMLError``
    on parse failure, ``pydantic.ValidationError`` on shape problems, and
    ``ValueError`` on filters :func:`check_filter_spec` refuses.
    """
    target = path or resolve_spec_path(settings)
    with open(target, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    spec = FilterSpec.model_validate(raw)
    check_filter_spec(spec)
    return spec


def check_filter_spec(spec: FilterSpec) -> None:
    """Refuse a specification whose filters cannot be served as declared.

    Raises ``ValueError`` on a duplicate filter or query name, a query name
    the URL grammar cannot carry, a region filter whose op is not ``in``, and
    a co-requirement on itself, on an undeclared filter, or in a cycle.
    """
    seen_filters: set[str] = set()
    seen_queries: set[str] = set()
    for declaration in spec.filters:
        if declaration.name in seen_filters:
            raise ValueError(f"duplicate filter name in spec: {declaration.name!r}")
        seen_filters.add(declaration.name)
        query_names = (
            declaration.query_name or declaration.name,
            *declaration.query_aliases,
        )
        if len(set(query_names)) != len(query_names):
            raise ValueError(
                f"duplicate query name on filter {declaration.name!r}"
            )
        for query_name in query_names:
            if not _QUERY_NAME_RE.fullmatch(query_name):
                raise ValueError(
                    f"invalid query name on filter {declaration.name!r}: "
                    f"{query_name!r}"
                )
            if query_name in seen_queries:
                raise ValueError(f"duplicate query name in spec: {query_name!r}")
            seen_queries.add(query_name)

    for declaration in spec.filters:
        # A region matches by containment, which only set membership states.
        if declaration.value_type == "region" and declaration.op != "in":
            raise ValueError(
                f"filter {declaration.name!r}: value_type 'region' admits only op 'in'"
            )

    by_name = {declaration.name: declaration for declaration in spec.filters}
    for declaration in spec.filters:
        for target in declaration.requires:
            if target == declaration.name:
                raise ValueError(
                    f"{declaration.name!r} declares requires on itself"
                )
            if target not in by_name:
                raise ValueError(
                    f"{declaration.name!r} requires undeclared filter {target!r}"
                )
    _check_requires_acyclic(by_name)


def _check_requires_acyclic(by_name: dict[str, "FilterDecl"]) -> None:
    """Raise if the ``requires`` graph over ``by_name`` contains a cycle."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = dict.fromkeys(by_name, WHITE)

    def visit(name: str, path: list[str]) -> None:
        color[name] = GRAY
        for target in by_name[name].requires:
            if color.get(target) == GRAY:
                cycle = " -> ".join([*path, name, target])
                raise ValueError(f"cycle in filter requires: {cycle}")
            if color.get(target) == WHITE:
                visit(target, [*path, name])
        color[name] = BLACK

    for name in by_name:
        if color[name] == WHITE:
            visit(name, [])


def dump_filter(declaration: FilterDecl) -> dict[str, Any]:
    """Serialize one filter, omitting ``requires`` entirely when empty.

    Every other field keeps ``exclude_none=False`` semantics so an absent
    optional field still serializes as ``null`` — unaffected by this.
    ``requires`` is the one field whose mere presence as a key would rotate
    the etag of every spec that never declares it, so it is dropped rather
    than dumped as ``[]``.
    """
    dumped = declaration.model_dump(exclude_none=False)
    if not dumped.get("requires"):
        dumped.pop("requires", None)
    return dumped


_served_settings: Settings | None = None


@lru_cache(maxsize=1)
def get_loaded_spec() -> FilterSpec:
    """Module-level cache of the served spec (one read per process)."""
    return load_filter_spec(settings=_served_settings)


def reset_cache(settings: Settings | None = None) -> None:
    """Drop the cached spec, so the next read loads the one ``settings`` names.

    With no ``settings`` the served spec is the one the process's settings name.
    Tests that serve another specification pass the settings naming it.
    """
    global _served_settings
    _served_settings = settings
    get_loaded_spec.cache_clear()


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

router = APIRouter(tags=["filter-spec"])


def _spec_body(spec: FilterSpec) -> dict[str, Any]:
    body: dict[str, Any] = {
        "version": spec.version,
        "etag": compute_etag(spec),
        "listing_shape": spec.listing_shape,
        "filters": [dump_filter(f) for f in spec.filters],
    }
    if spec.schema_identity is not None:
        body["schema"] = spec.schema_identity.model_dump()
    return body


@router.get(
    "/filter-spec",
    summary="Registry self-description: listing shape + filter vocabulary",
    description=(
        "Returns the JSON Schema for publishable listings and the filter set "
        "the registry honours at GET /listings.  The `etag` is a stable hash of "
        "{version, listing_shape, filters}; buyers should cache by URL+etag and "
        "send it as the `filter_spec_etag` query parameter of every /listings "
        "query, which the request's signature covers, so a spec rotation "
        "surfaces as 412 Precondition Failed instead of a silent shape change."
    ),
)
async def get_filter_spec(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(registry_core, operation="filter.get", roles=READ_ROLES, exact_retry=ExactRetry.RERUN)
    ),
    db: Session = Depends(get_db),
) -> Response:
    require_read_access(request, db)
    body = _spec_body(get_loaded_spec())
    return JSONResponse(content=body, headers={"ETag": f'"{body["etag"]}"'})
