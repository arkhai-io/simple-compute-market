"""The RFQ declaration: what an RFQ may state and how sellers search RFQs.

An RFQ states its need in the listing's own vocabulary, so supply and demand
evolve together, and no key of its body names it a listing. The registry derives
the declaration from the filter specification it serves, once at startup:

* ``requirements`` holds each property of ``listing_resource`` that a seller can
  compare against: an ``integer``, a ``number``, a ``boolean``, or a ``string``
  with an ``enum``, each with the listing's own schema. ``region`` is replaced by
  the RFQ's ``regions``; open strings and untyped properties are not
  requirements, and their substance goes in the note. A requirement's name is
  an identifier of at most :data:`MAX_REQUIREMENT_NAME_LENGTH` characters naming
  no listing; any other refuses startup naming it. An untyped or scalar
  property whose schema the derivation cannot read whole -- one using ``$ref``,
  ``$dynamicRef``, ``anyOf``, ``oneOf`` or ``allOf`` -- or a list of types
  admitting a requirement's type refuses startup naming it, since it may be a
  requirement and copying it out of the listing schema could change what it
  admits.
* ``target_rate`` is the listing's ``pricing.asking_rate`` schema unchanged,
  where the listing schema declares one.
* The registry's own terms: ``node_count``, ``regions``, ``start_window``,
  ``term_seconds``, ``respond_by`` and ``note``.

Every field is optional and the shape is closed: ``{}`` is an RFQ, an unknown
field or an explicit null is refused, and an object reused from the listing is
whole when present. What JSON Schema cannot state -- ``earliest`` not after
``latest``, instants that are UTC, region codes the packaged table knows -- is
:meth:`RfqDeclaration.problems`' own check beside the schema.

The filters search in a seller's direction (``filter-spec.yaml`` searches in a
buyer's): a numeric requirement's bare name is its upper bound, so a seller
finds the requests its capacity covers; ``target_rate``'s is its lower bound, so a
seller finds buyers paying at least its floor. An RFQ that omits a field fails
every filter reading it, but ``start_from``, which an RFQ stating no latest
start passes. The note is in no filter.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from market_core import MAX_REGION_LENGTH, parse_utc_instant

from core_registry.api.filter_spec import (
    FilterDecl,
    FilterSpec,
    check_filter_spec,
    compute_etag,
    dump_filter,
    get_loaded_spec,
)
from core_registry.regions import region_table

__all__ = [
    "DECLARATION_VERSION",
    "MAX_NOTE_LENGTH",
    "MAX_REGIONS",
    "MAX_REQUIREMENT_NAME_LENGTH",
    "NODE_COUNT_BOUNDS",
    "RfqDeclaration",
    "RfqDeclarationError",
    "TERM_SECONDS_BOUNDS",
    "current_rfq_declaration",
    "derive_rfq_declaration",
]

#: The declaration's own version: what an RFQ's registry-owned fields and the
#: derivation's rules are, apart from the listing schema it is derived from.
DECLARATION_VERSION = 1

#: How many alternative regions an RFQ may state.
MAX_REGIONS = 32
#: How many nodes an RFQ may ask for, inclusive.
NODE_COUNT_BOUNDS = (1, 1_000_000)
#: An RFQ's term, from an hour to ten years of 365 days, in seconds, inclusive.
TERM_SECONDS_BOUNDS = (3_600, 315_360_000)
#: The longest note, in characters.
MAX_NOTE_LENGTH = 1_000
#: The longest requirement name, in characters. A requirement's name is a filter
#: name and a member of the path its search values are stored under, so the bound
#: keeps every derived path within the search values' path column.
MAX_REQUIREMENT_NAME_LENGTH = 64

_SCALAR_TYPES = {"integer": "integer", "number": "number", "boolean": "boolean"}
# Constructs whose meaning depends on schema outside the property, or on
# combining several schemas, which the derivation does not evaluate.
_UNREADABLE = ("$ref", "$dynamicRef", "anyOf", "oneOf", "allOf")
# Keywords whose values are data, not schema, so they are not searched for
# constructs.
_DATA_KEYWORDS = ("enum", "const", "default", "examples")
# A requirement's name is a filter name and a JSONPath member name both.
_REQUIREMENT_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Control characters (Unicode category Cc): searched for, never anchored, so
# Python's ``re.search`` and ECMA-262 read the pattern alike.
_CONTROL = "[\\u0000-\\u001f\\u007f-\\u009f]"
_CONTROL_BUT_NEWLINE = "[\\u0000-\\u0009\\u000b-\\u001f\\u007f-\\u009f]"

_UTC_INSTANT = {
    "type": "string",
    "minLength": 1,
    "description": "A UTC instant: ISO 8601 with a zero offset, such as 2027-01-15T00:00:00Z.",
}


class RfqDeclarationError(ValueError):
    """The filter specification cannot yield an RFQ declaration; startup refuses it."""


class RfqDeclaration:
    """One derived declaration: its body as served, and the check of an RFQ body."""

    def __init__(
        self,
        *,
        derived_from: Mapping[str, Any],
        rfq_shape: dict[str, Any],
        filters: list[FilterDecl],
    ) -> None:
        self.version = DECLARATION_VERSION
        self.derived_from = dict(derived_from)
        self.rfq_shape = rfq_shape
        #: The filters as a specification the filter evaluator reads, over RFQ
        #: documents rather than listings.
        self.search_spec = FilterSpec(version=self.version, listing_shape=rfq_shape, filters=filters)
        self.etag = _etag(
            {
                "version": self.version,
                "derived_from": self.derived_from,
                "rfq_shape": rfq_shape,
                "filters": [dump_filter(declaration) for declaration in filters],
            }
        )
        self._validator = Draft202012Validator(rfq_shape)

    @property
    def filters(self) -> list[FilterDecl]:
        return self.search_spec.filters

    def body(self) -> dict[str, Any]:
        """The declaration as ``GET /rfqs/filter-spec`` serves it."""

        return {
            "version": self.version,
            "etag": self.etag,
            "derived_from": self.derived_from,
            "rfq_shape": self.rfq_shape,
            "filters": [dump_filter(declaration) for declaration in self.filters],
        }

    def problems(self, document: object) -> list[str]:
        """Why ``document`` is not an RFQ body, each naming its field; empty when it is one."""

        errors = sorted(self._validator.iter_errors(document), key=lambda e: str(e.absolute_path))
        found = [f"{_location(error.absolute_path)}: {_message(error)}" for error in errors]
        if isinstance(document, dict):
            # A value the schema already refused is not reported twice.
            refused = {_location(error.absolute_path) for error in errors}
            found.extend(problem for location, problem in _own_problems(document) if location not in refused)
        return found


def derive_rfq_declaration(spec: FilterSpec) -> RfqDeclaration:
    """The declaration ``spec`` yields, or :class:`RfqDeclarationError` naming why none."""

    if spec.schema_identity is None:
        raise RfqDeclarationError("an RFQ declaration derives from a filter specification naming its schema")
    properties = _properties(spec.listing_shape, "listing_shape")
    resource = _properties(
        properties.get("listing_resource"), "listing_shape.properties.listing_resource", optional=True
    )
    requirements = {
        name: (copy.deepcopy(schema), value_type)
        for name, schema in resource.items()
        if (value_type := _requirement_type(name, schema)) is not None
    }
    asking_rate = _properties(properties.get("pricing"), "listing_shape.properties.pricing", optional=True).get(
        "asking_rate"
    )
    if asking_rate is not None:
        if not isinstance(asking_rate, dict) or _unreadable(asking_rate):
            raise RfqDeclarationError(
                "listing_shape's pricing.asking_rate uses a construct the RFQ declaration cannot read"
            )
        if any("listing" in name.lower() for name in _property_names(asking_rate)):
            raise RfqDeclarationError("listing_shape's pricing.asking_rate would put a key naming a listing in an RFQ body")
        asking_rate = copy.deepcopy(asking_rate)

    shape = _rfq_shape({name: schema for name, (schema, _) in requirements.items()}, asking_rate)
    filters = _filters({name: value_type for name, (_, value_type) in requirements.items()}, asking_rate is not None)
    try:
        check_filter_spec(FilterSpec(version=DECLARATION_VERSION, listing_shape=shape, filters=filters))
    except ValueError as error:
        raise RfqDeclarationError(f"the RFQ declaration's filters cannot be served: {error}") from None
    return RfqDeclaration(
        derived_from={
            "id": spec.schema_identity.id,
            "version": spec.version,
            "etag": compute_etag(spec),
        },
        rfq_shape=shape,
        filters=filters,
    )


@lru_cache(maxsize=1)
def _declaration_for(etag: str) -> RfqDeclaration:
    return derive_rfq_declaration(get_loaded_spec())


def current_rfq_declaration() -> RfqDeclaration:
    """The declaration of the filter specification the registry serves, derived once per specification."""

    return _declaration_for(compute_etag(get_loaded_spec()))


def _properties(schema: object, where: str, *, optional: bool = False) -> dict[str, Any]:
    if schema is None and optional:
        return {}
    if not isinstance(schema, dict):
        raise RfqDeclarationError(f"{where} is not a schema the RFQ declaration can read")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise RfqDeclarationError(f"{where}.properties is not a mapping of property schemas")
    return properties


def _requirement_type(name: str, schema: object) -> str | None:
    """The filter value type of the requirement ``name``'s schema yields, or
    ``None`` when the property is not one a seller compares against."""

    if name == "region":
        return None
    where = f"listing_resource property {name!r}"
    if not isinstance(schema, dict):
        raise RfqDeclarationError(f"{where} is not a schema the RFQ declaration can read")
    declared = schema.get("type")
    if isinstance(declared, list):
        # A list of types admitting a requirement's type, such as a nullable
        # integer, admits values a requirement does not; one admitting none is
        # an open value, such as a nullable free-text string.
        if any(item in _SCALAR_TYPES for item in declared) or ("string" in declared and "enum" in schema):
            raise RfqDeclarationError(f"{where} declares a list of types the RFQ declaration cannot read")
        return None
    if declared in ("object", "array", "null"):
        return None
    # An untyped or scalar property using a construct the derivation cannot
    # read may be a requirement whose admitted values it cannot tell, so it is
    # refused rather than guessed at; one with no such construct and no
    # requirement's type is an open value.
    if _unreadable(schema):
        raise RfqDeclarationError(
            f"{where} uses a construct the RFQ declaration cannot read ({', '.join(_UNREADABLE)})"
        )
    if declared in _SCALAR_TYPES:
        value_type = _SCALAR_TYPES[declared]
    elif declared == "string" and "enum" in schema:
        value_type = "string"
    else:
        return None
    if "listing" in name.lower():
        raise RfqDeclarationError(f"{where} would put a key naming a listing in an RFQ body")
    if not _REQUIREMENT_NAME.fullmatch(name):
        raise RfqDeclarationError(f"{where} is not a name an RFQ filter can carry")
    if len(name) > MAX_REQUIREMENT_NAME_LENGTH:
        raise RfqDeclarationError(
            f"{where} is longer than the {MAX_REQUIREMENT_NAME_LENGTH} characters an RFQ filter's name can carry"
        )
    return value_type


def _unreadable(schema: object) -> bool:
    if isinstance(schema, dict):
        return any(
            key in _UNREADABLE or (key not in _DATA_KEYWORDS and _unreadable(value))
            for key, value in schema.items()
        )
    if isinstance(schema, list):
        return any(_unreadable(item) for item in schema)
    return False


def _property_names(schema: object) -> list[str]:
    """Every property name ``schema`` declares, at any depth."""

    if not isinstance(schema, dict):
        return []
    properties = schema.get("properties")
    names = list(properties) if isinstance(properties, dict) else []
    nested = properties.values() if isinstance(properties, dict) else ()
    return names + [name for child in nested for name in _property_names(child)]


def _rfq_shape(requirements: dict[str, Any], asking_rate: dict[str, Any] | None) -> dict[str, Any]:
    region = {
        "type": "string",
        "minLength": 1,
        "maxLength": MAX_REGION_LENGTH,
        "not": {"pattern": _CONTROL},
        "description": (
            "An ISO 3166-1 alpha-2 country, a UN M49 area of three digits, "
            "or any other trimmed text naming a region, which matches only itself."
        ),
    }
    properties: dict[str, Any] = {
        "requirements": {
            "type": "object",
            "additionalProperties": False,
            "properties": requirements,
            "description": "Per node: a quantity is a minimum, a categorical value one exact value.",
        },
        "node_count": {"type": "integer", "minimum": NODE_COUNT_BOUNDS[0], "maximum": NODE_COUNT_BOUNDS[1]},
        "regions": {"type": "array", "minItems": 1, "maxItems": MAX_REGIONS, "items": region},
        "start_window": {
            "type": "object",
            "additionalProperties": False,
            "properties": {"earliest": _UTC_INSTANT, "latest": _UTC_INSTANT},
        },
        "term_seconds": {"type": "integer", "minimum": TERM_SECONDS_BOUNDS[0], "maximum": TERM_SECONDS_BOUNDS[1]},
        "respond_by": _UTC_INSTANT,
        "note": {
            "type": "string",
            "maxLength": MAX_NOTE_LENGTH,
            "not": {"pattern": _CONTROL_BUT_NEWLINE},
            "description": "Plain text, shown only in the RFQ's detail.",
        },
    }
    if asking_rate is not None:
        properties["target_rate"] = asking_rate
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
    }


def _filters(requirements: dict[str, str], has_target_rate: bool) -> list[FilterDecl]:
    filters: list[FilterDecl] = []
    for name, value_type in requirements.items():
        path = f"$.requirements.{name}"
        if value_type in ("integer", "number"):
            filters.extend(_seller_range(name, path, value_type))
        else:
            filters.append(FilterDecl(name=name, path=path, op="in", value_type=value_type, on_missing="fail"))
    if has_target_rate:
        priced = ["target_rate_asset", "target_rate_period"]
        filters += [
            FilterDecl(
                name="target_rate", path="$.target_rate.amount", op="range", value_type="decimal_text",
                alias_kind="lower_bound", on_missing="fail", requires=priced,
            ),
            FilterDecl(
                name="target_rate_max", path="$.target_rate.amount", op="range", value_type="decimal_text",
                alias_kind="upper_bound", on_missing="fail", requires=priced,
            ),
            FilterDecl(name="target_rate_asset", path="$.target_rate.asset", op="in", value_type="string", on_missing="fail"),
            FilterDecl(name="target_rate_period", path="$.target_rate.period", op="in", value_type="string", on_missing="fail"),
        ]
    filters += _seller_range("node_count", "$.node_count", "integer")
    filters += _seller_range("term_seconds", "$.term_seconds", "integer")
    filters += [
        FilterDecl(name="region", path="$.regions[*]", op="in", value_type="region", on_missing="fail"),
        # An RFQ stating no latest start sets no limit on when a seller may start.
        FilterDecl(
            name="start_from", path="$.start_window.latest", op="range", value_type="utc_instant",
            alias_kind="lower_bound", on_missing="pass",
        ),
    ]
    return filters


def _seller_range(name: str, path: str, value_type: str) -> list[FilterDecl]:
    """A quantity searched from a seller's side: the bare name, and its ``_max``
    alias, bound it from above -- the requests a seller's capacity covers -- and
    ``<name>_min`` from below."""

    return [
        FilterDecl(
            name=name, query_aliases=[f"{name}_max"], path=path, op="range",
            value_type=value_type, alias_kind="upper_bound", on_missing="fail",
        ),
        FilterDecl(
            name=f"{name}_min", path=path, op="range",
            value_type=value_type, alias_kind="lower_bound", on_missing="fail",
        ),
    ]


def _own_problems(document: dict[str, Any]) -> list[tuple[str, str]]:
    """The checks JSON Schema cannot state, each as its location and its problem."""

    found: list[tuple[str, str]] = []

    def problem(location: str, text: str) -> None:
        found.append((location, f"{location}: {text}"))

    window = document.get("start_window")
    if isinstance(window, dict):
        bounds = {}
        for bound in ("earliest", "latest"):
            value = window.get(bound)
            if isinstance(value, str):
                bounds[bound] = parse_utc_instant(value)
                if bounds[bound] is None:
                    problem(f"start_window.{bound}", f"{json.dumps(value)} is not a UTC instant")
        if bounds.get("earliest") and bounds.get("latest") and bounds["earliest"] > bounds["latest"]:
            problem("start_window", "earliest is after latest")
    respond_by = document.get("respond_by")
    if isinstance(respond_by, str) and parse_utc_instant(respond_by) is None:
        problem("respond_by", f"{json.dumps(respond_by)} is not a UTC instant")
    regions = document.get("regions")
    if isinstance(regions, list):
        table = region_table()
        for index, region in enumerate(regions):
            if isinstance(region, str) and (refusal := table.problem(region)) is not None:
                problem(f"regions[{index}]", f"{json.dumps(region)}: {refusal}")
    return found


_CONTROL_REFUSALS = {
    _CONTROL: "has a control character",
    _CONTROL_BUT_NEWLINE: "has a control character other than a newline",
}


def _message(error: ValidationError) -> str:
    """The schema's refusal, in words where its own would only quote a pattern."""

    if error.validator == "not" and isinstance(error.validator_value, dict):
        refusal = _CONTROL_REFUSALS.get(error.validator_value.get("pattern"))
        if refusal is not None:
            return refusal
    return error.message


def _location(path: Any) -> str:
    parts: list[str] = []
    for part in path:
        if isinstance(part, int):
            parts.append(f"[{part}]")
        else:
            parts.append(f".{part}" if parts else str(part))
    return "".join(parts) or "<root>"


def _etag(body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
