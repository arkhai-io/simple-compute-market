"""Compile the shared resource-query DSL against one registry filter spec."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Iterable

from market_core import (
    ComparisonOperator,
    FieldDescriptor,
    MissingValueRule,
    QueryValueType,
    ValidatedComparison,
    compile_query,
    field_reference_json,
)

from registry_client.generated.models.filter_declaration import FilterDeclaration
from registry_client.generated.models.filter_specification import FilterSpecification
from registry_client.generated.models.rfq_declaration import RfqDeclaration

# The search's own query parameters: a filter declared under one could not be sent.
_RESERVED_PARAMETERS = frozenset(
    {"filter_spec_etag", "limit", "offset", "publisher_identifier", "publisher_scheme", "status"}
)

#: What a registry's filters are declared in: of its listings, or of its RFQs.
Vocabulary = FilterSpecification | RfqDeclaration


class FilterVocabularyError(ValueError):
    """The authenticated registry advertised an unusable filter vocabulary."""


class ResourceQueryCompilationError(ValueError):
    """A valid resource comparison cannot be represented by the advertised filter."""


@dataclass(frozen=True, slots=True)
class CompiledResourceQuery:
    """Immutable registry-bound query parameters and their source contract."""

    registry_url: str
    etag: str
    schema_id: str | None
    schema_version: int | None
    canonical_query: str
    parameters: tuple[tuple[str, str], ...]

    def as_params(self) -> dict[str, str]:
        return dict(self.parameters)


@dataclass(frozen=True, slots=True)
class _ResourceField:
    descriptor: FieldDescriptor
    parameter: str
    filter_op: str
    alias_kind: str | None
    #: Co-requirements as the registry declares them: filter ``name``s, which
    #: are wire parameters, not the query names a buyer writes.
    requires: tuple[str, ...] = ()


def schema_identity(vocabulary: Vocabulary) -> tuple[str | None, int | None]:
    """The id and version of the listing schema ``vocabulary`` is written for, or of the
    one an RFQ declaration derives from; ``None`` for each where it names no schema."""

    if isinstance(vocabulary, RfqDeclaration):
        return vocabulary.derived_from["id"], vocabulary.derived_from["version"]
    declared = vocabulary.var_schema
    return (None, None) if declared is None else (declared.id, declared.version)


def resource_query_descriptors(
    filter_spec: Vocabulary,
) -> tuple[FieldDescriptor, ...]:
    """Return the exact DSL vocabulary declared by one registry."""

    return tuple(field.descriptor for field in _resource_fields(filter_spec.filters))


def compile_resource_query(
    source: str,
    *,
    filter_spec: Vocabulary,
    registry_url: str,
) -> CompiledResourceQuery:
    """Validate and compile ``source`` for one URL+ETag-bound registry spec."""

    normalized_url = registry_url.rstrip("/")
    if not normalized_url:
        raise ValueError("registry_url must not be empty")
    if not filter_spec.etag:
        raise FilterVocabularyError("registry filter spec is missing its etag")

    fields = _resource_fields(filter_spec.filters)
    validated = compile_query(source, (field.descriptor for field in fields))
    by_name = {field.descriptor.name: field for field in fields}
    parameters = tuple(
        _compile_comparison(comparison, by_name[comparison.field])
        for comparison in validated.comparisons
    )
    schema_id, schema_version = schema_identity(filter_spec)
    return CompiledResourceQuery(
        registry_url=normalized_url,
        etag=filter_spec.etag,
        schema_id=schema_id,
        schema_version=schema_version,
        canonical_query=validated.render(),
        parameters=parameters,
    )


def _resource_fields(filters: Iterable[FilterDeclaration]) -> tuple[_ResourceField, ...]:
    fields: list[_ResourceField] = []
    for index, declared in enumerate(filters):
        if declared.name in _RESERVED_PARAMETERS:
            raise FilterVocabularyError(
                f"registry filter declaration {index} uses a reserved parameter"
            )
        if declared.alias_kind not in {None, "lower_bound", "upper_bound"}:
            raise FilterVocabularyError(
                f"registry filter declaration {index} has invalid alias_kind"
            )
        try:
            on_missing = MissingValueRule(declared.on_missing)
        except ValueError as exc:
            raise FilterVocabularyError(
                f"registry filter declaration {index} has invalid on_missing"
            ) from exc
        fields.append(
            _ResourceField(
                descriptor=FieldDescriptor(
                    name=declared.query_name or declared.name,
                    aliases=tuple(declared.query_aliases or ()),
                    value_type=_value_type(declared.value_type, index),
                    operators=_operators(declared.op, declared.alias_kind, index),
                    on_missing=on_missing,
                    description=f"registry filter parameter {declared.name}",
                ),
                parameter=declared.name,
                filter_op=declared.op,
                alias_kind=declared.alias_kind,
                requires=tuple(declared.requires or ()),
            )
        )

    fields = _resolve_requires(fields)

    # Shared validation performs the cross-declaration collision check.
    try:
        field_reference_json(field.descriptor for field in fields)
    except ValueError as exc:
        raise FilterVocabularyError(
            "registry filter query names are ambiguous"
        ) from exc
    return tuple(fields)


def _resolve_requires(fields: list[_ResourceField]) -> list[_ResourceField]:
    """Attach each field's co-requirements as buyer-facing query names.

    The registry declares ``requires`` by filter ``name``; a buyer writes
    query names. Only the full declaration set can map one to the other, so
    this runs after every declaration is read. A target the registry did not
    declare is an unusable vocabulary, not a buyer error.
    """
    query_name_by_parameter = {
        field.parameter: field.descriptor.name for field in fields
    }
    resolved: list[_ResourceField] = []
    for field in fields:
        if not field.requires:
            resolved.append(field)
            continue
        try:
            targets = tuple(query_name_by_parameter[target] for target in field.requires)
        except KeyError as exc:
            raise FilterVocabularyError(
                f"registry filter {field.parameter!r} requires an undeclared filter"
            ) from exc
        resolved.append(
            replace(field, descriptor=replace(field.descriptor, requires=targets))
        )
    return resolved


def _value_type(value: str, index: int) -> QueryValueType:
    mapping = {
        "string": QueryValueType.STRING,
        "address": QueryValueType.STRING,
        "integer": QueryValueType.INTEGER,
        "number": QueryValueType.DECIMAL,
        "decimal_text": QueryValueType.DECIMAL,
        "boolean": QueryValueType.BOOLEAN,
        "utc_instant": QueryValueType.UTC_INSTANT,
        "region": QueryValueType.REGION,
    }
    try:
        return mapping[value]
    except KeyError as exc:
        raise FilterVocabularyError(
            f"registry filter declaration {index} has invalid value_type"
        ) from exc


def _operators(
    filter_op: str, alias_kind: str | None, index: int
) -> frozenset[ComparisonOperator]:
    if filter_op == "in":
        return frozenset({ComparisonOperator.EQUAL, ComparisonOperator.IN})
    if filter_op == "not_in":
        return frozenset({ComparisonOperator.NOT_EQUAL, ComparisonOperator.NOT_IN})
    if filter_op == "exists":
        return frozenset({ComparisonOperator.EQUAL})
    if filter_op == "range":
        if alias_kind == "lower_bound":
            return frozenset(
                {
                    ComparisonOperator.GREATER_THAN,
                    ComparisonOperator.GREATER_THAN_OR_EQUAL,
                }
            )
        if alias_kind == "upper_bound":
            return frozenset(
                {ComparisonOperator.LESS_THAN, ComparisonOperator.LESS_THAN_OR_EQUAL}
            )
        return frozenset(
            {
                ComparisonOperator.LESS_THAN,
                ComparisonOperator.LESS_THAN_OR_EQUAL,
                ComparisonOperator.GREATER_THAN,
                ComparisonOperator.GREATER_THAN_OR_EQUAL,
            }
        )
    raise FilterVocabularyError(f"registry filter declaration {index} has invalid op")


def _compile_comparison(
    comparison: ValidatedComparison, field: _ResourceField
) -> tuple[str, str]:
    operator = comparison.operator
    value = comparison.value
    if field.filter_op == "in":
        if operator is ComparisonOperator.EQUAL:
            assert not isinstance(value, tuple)
            rendered = _scalar(value)
            if isinstance(value, str) and _wire_reinterprets_scalar(rendered):
                raise ResourceQueryCompilationError(
                    "registry wire cannot represent the supplied scalar equality value"
                )
            return field.parameter, rendered
        assert isinstance(value, tuple)
        return field.parameter, f"in:{_list(value)}"
    if field.filter_op == "not_in":
        values = value if isinstance(value, tuple) else (value,)
        return field.parameter, f"not_in:{_list(values)}"
    if field.filter_op == "exists":
        assert isinstance(value, bool)
        return field.parameter, f"exists:{_scalar(value)}"

    assert field.filter_op == "range"
    assert not isinstance(value, tuple)
    rendered = _scalar(value)
    if (
        operator is ComparisonOperator.GREATER_THAN_OR_EQUAL
        and field.alias_kind == "lower_bound"
    ) or (
        operator is ComparisonOperator.LESS_THAN_OR_EQUAL
        and field.alias_kind == "upper_bound"
    ):
        return field.parameter, rendered
    if operator is ComparisonOperator.GREATER_THAN:
        interval = f"({rendered},)"
    elif operator is ComparisonOperator.GREATER_THAN_OR_EQUAL:
        interval = f"[{rendered},)"
    elif operator is ComparisonOperator.LESS_THAN:
        interval = f"(,{rendered})"
    else:
        assert operator is ComparisonOperator.LESS_THAN_OR_EQUAL
        interval = f"(,{rendered}]"
    return field.parameter, f"range:{interval}"


def _wire_reinterprets_scalar(value: str) -> bool:
    for operator in ("not_in", "range", "exists", "in"):
        prefix = f"{operator}:"
        if not value.startswith(prefix):
            continue
        payload = value[len(prefix) :]
        if operator in ("in", "not_in"):
            return payload.startswith("[")
        if operator == "range":
            return payload.startswith(("[", "("))
        return payload.lower() in ("true", "false", "1", "0", "yes", "no")
    return False


def _list(values: tuple[Any, ...]) -> str:
    rendered: list[str] = []
    for value in values:
        item = _scalar(value)
        if item.strip() != item or any(delimiter in item for delimiter in ",[]"):
            raise ResourceQueryCompilationError(
                "registry set-form cannot represent one supplied list value"
            )
        rendered.append(item)
    return "[" + ",".join(rendered) + "]"


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        if value == 0:
            return "0"
        return format(value.normalize(), "f")
    return str(value)
