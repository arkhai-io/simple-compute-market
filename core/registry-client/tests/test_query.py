from __future__ import annotations

import urllib.parse
from typing import Any

import httpx
import pytest
from market_core import QueryValidationError
from tests.support import Registry

from registry_client import (
    FilterVocabularyError,
    RefusalError,
    ResourceQueryCompilationError,
    compile_resource_query,
    resource_query_descriptors,
    schema_identity,
)
from registry_client.generated.models import FilterSpecification, RfqDeclaration


def _specification(stated: dict[str, Any]) -> FilterSpecification:
    read = FilterSpecification.from_dict(stated)
    assert read is not None
    return read


def _spec(*, etag: str = "spec-7") -> FilterSpecification:
    return _specification(
        {
            "version": 4,
            "etag": etag,
            "schema": {"id": "compute.market", "version": 3},
            "listing_shape": {"type": "object"},
            "filters": [
                {
                    "name": "gpu_model",
                    "path": "$.listing_resource.gpu_model",
                    "op": "in",
                    "value_type": "string",
                    "on_missing": "fail",
                },
                {
                    "name": "ram_gb_min",
                    "query_name": "ram_gb",
                    "query_aliases": ["ram_gb_min"],
                    "path": "$.listing_resource.ram_gb",
                    "op": "range",
                    "value_type": "integer",
                    "alias_kind": "lower_bound",
                    "on_missing": "fail",
                },
                {
                    "name": "utilization",
                    "path": "$.utilization",
                    "op": "range",
                    "value_type": "number",
                    "on_missing": "pass",
                },
                {
                    "name": "active",
                    "path": "$.active",
                    "op": "exists",
                    "value_type": "boolean",
                    "on_missing": "fail",
                },
                {
                    "name": "excluded",
                    "path": "$.class",
                    "op": "not_in",
                    "value_type": "string",
                    "on_missing": "fail",
                },
            ],
        }
    )


def test_compiles_heterogeneous_spec_to_canonical_registry_parameters() -> None:
    compiled = compile_resource_query(
        "gpu_model in [H200,A100] ram_gb>=64 utilization<0.75 "
        "active=true excluded!=retired",
        filter_spec=_spec(),
        registry_url="https://registry.example/",
    )

    assert compiled.registry_url == "https://registry.example"
    assert compiled.etag == "spec-7"
    assert compiled.schema_id == "compute.market"
    assert compiled.schema_version == 3
    assert compiled.canonical_query == (
        "gpu_modelin[H200,A100] ram_gb>=64 utilization<0.75 "
        "active=true excluded!=retired"
    )
    assert compiled.parameters == (
        ("gpu_model", "in:[H200,A100]"),
        ("ram_gb_min", "64"),
        ("utilization", "range:(,0.75)"),
        ("active", "exists:true"),
        ("excluded", "not_in:[retired]"),
    )
    assert compiled.as_params()["ram_gb_min"] == "64"


def _demand_spec() -> FilterSpecification:
    return _specification(
        {
            "version": 1,
            "etag": "rfq-1",
            "listing_shape": {"type": "object"},
            "filters": [
                {"name": "region", "path": "$.regions[*]", "op": "in", "value_type": "region", "on_missing": "fail"},
                {
                    "name": "start_from",
                    "path": "$.start_window.latest",
                    "op": "range",
                    "value_type": "utc_instant",
                    "alias_kind": "lower_bound",
                    "on_missing": "pass",
                },
            ],
        }
    )


@pytest.mark.parametrize(
    ("source", "parameter"),
    [
        ('region="Northern Virginia"', "Northern Virginia"),
        ('region="Frankfurt, DE"', "Frankfurt, DE"),
        ("region=001", "001"),
        ("region in [150,eu-central-1]", "in:[150,eu-central-1]"),
    ],
)
def test_a_region_is_sent_unchanged_as_an_in_value(source, parameter) -> None:
    """A single region travels as the ``in`` filter's single value, so a token
    holding a comma is sent; a list travels in the set form."""
    compiled = compile_resource_query(source, filter_spec=_demand_spec(), registry_url="https://registry.example")

    assert compiled.parameters == (("region", parameter),)


def test_a_region_with_a_control_character_is_refused_before_sending() -> None:
    with pytest.raises(QueryValidationError):
        compile_resource_query('region="eu\\tcentral"', filter_spec=_demand_spec(), registry_url="https://registry.example")


def test_a_utc_instant_bound_is_sent_as_a_utc_instant() -> None:
    compiled = compile_resource_query(
        "start_from>=2027-01-15T00:00:00+00:00", filter_spec=_demand_spec(), registry_url="https://registry.example"
    )

    assert compiled.parameters == (("start_from", "2027-01-15T00:00:00Z"),)


def test_a_bound_that_is_not_a_utc_instant_is_refused_before_sending() -> None:
    with pytest.raises(QueryValidationError):
        compile_resource_query('start_from>="next tuesday"', filter_spec=_demand_spec(), registry_url="https://registry.example")


def test_friendly_and_canonical_aliases_compile_to_same_parameter() -> None:
    friendly = compile_resource_query(
        "ram_gb>64", filter_spec=_spec(), registry_url="https://registry.example"
    )
    canonical_alias = compile_resource_query(
        "ram_gb_min>64",
        filter_spec=_spec(),
        registry_url="https://registry.example",
    )

    assert (
        friendly.parameters
        == canonical_alias.parameters
        == (("ram_gb_min", "range:(64,)"),)
    )
    assert canonical_alias.canonical_query == "ram_gb>64"


def test_descriptors_preserve_declared_type_operators_and_missing_rule() -> None:
    descriptors = {item.name: item for item in resource_query_descriptors(_spec())}

    assert descriptors["ram_gb"].aliases == ("ram_gb_min",)
    assert {operator.value for operator in descriptors["ram_gb"].operators} == {
        ">",
        ">=",
    }
    assert descriptors["utilization"].value_type.value == "decimal"
    assert descriptors["utilization"].on_missing.value == "pass"


def test_rejects_fields_and_operators_not_declared_by_this_registry() -> None:
    with pytest.raises(QueryValidationError) as caught:
        compile_resource_query(
            "region=us-east ram_gb<64",
            filter_spec=_spec(),
            registry_url="https://registry.example",
        )

    assert caught.value.code == "unknown_field"
    assert caught.value.field == "region"
    assert "us-east" not in str(caught.value)


def test_rejects_unrepresentable_set_values_without_echoing_them() -> None:
    secret = "private,value"
    with pytest.raises(ResourceQueryCompilationError) as caught:
        compile_resource_query(
            f'gpu_model in ["{secret}"]',
            filter_spec=_spec(),
            registry_url="https://registry.example",
        )

    assert secret not in str(caught.value)


@pytest.mark.parametrize(
    "literal",
    [
        "in:[A100]",
        "not_in:[A100]",
        "range:(1,2]",
        "exists:true",
    ],
)
def test_rejects_scalar_equality_values_that_collide_with_wire_set_form(
    literal: str,
) -> None:
    with pytest.raises(ResourceQueryCompilationError) as caught:
        compile_resource_query(
            f'gpu_model="{literal}"',
            filter_spec=_spec(),
            registry_url="https://registry.example",
        )

    assert literal not in str(caught.value)


def test_scalar_equality_without_set_form_shape_preserves_literal_value() -> None:
    compiled = compile_resource_query(
        'gpu_model="in:thing"',
        filter_spec=_spec(),
        registry_url="https://registry.example",
    )

    assert compiled.parameters == (("gpu_model", "in:thing"),)


@pytest.mark.parametrize(
    "filters",
    [
        [{"name": "x", "op": "in", "value_type": "opaque"}],
        [{"name": "x", "query_name": "bad name", "op": "in", "value_type": "string"}],
        [
            {"name": "one", "query_name": "same", "op": "in", "value_type": "string"},
            {"name": "two", "query_name": "same", "op": "in", "value_type": "string"},
        ],
    ],
)
def test_malformed_registry_vocabulary_fails_closed(filters: list[dict]) -> None:
    spec = _specification(
        {
            **_spec().to_dict(),
            "filters": [{"path": "$.listing_resource.x", "on_missing": "fail", **declared} for declared in filters],
        }
    )

    with pytest.raises((FilterVocabularyError, ValueError)):
        resource_query_descriptors(spec)


def test_missing_etag_fails_before_query_compilation() -> None:
    with pytest.raises(FilterVocabularyError, match="missing its etag"):
        compile_resource_query(
            "unknown=secret",
            filter_spec=_spec(etag=""),
            registry_url="https://registry.example",
        )


def _rotating_registry() -> Registry:
    """A registry whose filter specification changes once it has been read."""
    return Registry(
        [
            (200, {**_spec().to_dict(), "etag": "rotated-from-this"}),
            (412, {"detail": {"error": "filter-spec etag mismatch", "current_etag": "rotated-to-this"}}),
        ]
    )


def _assert_etag_query(request: httpx.Request) -> None:
    query = urllib.parse.parse_qs(request.url.query.decode())
    assert query["filter_spec_etag"] == ["rotated-from-this"]
    assert query["ram_gb_min"] == ["64"]
    assert "If-Match" not in request.headers


def test_a_compiled_query_is_sent_under_its_etag_and_a_stale_one_refused() -> None:
    registry = _rotating_registry()
    with registry.client() as client:
        spec = client.get_filter_spec_sync()
        compiled = compile_resource_query("ram_gb>=64", filter_spec=spec, registry_url="https://registry.example")
        with pytest.raises(RefusalError) as caught:
            client.list_listings_sync(filter_spec_etag=compiled.etag, filters=compiled.as_params())

    assert caught.value.status == 412
    _assert_etag_query(registry.sent[1])


def test_a_vocabulary_names_the_listing_schema_it_is_written_for() -> None:
    declaration = RfqDeclaration.from_dict(
        {
            "version": 1, "etag": "rfqs-1", "rfq_shape": {}, "filters": [],
            "derived_from": {"id": "compute.market", "version": 3, "etag": "spec-7"},
        }
    )
    assert declaration is not None

    assert schema_identity(_spec()) == ("compute.market", 3)
    assert schema_identity(declaration) == ("compute.market", 3)
    assert schema_identity(_rate_spec()) == (None, None)


def _rate_spec() -> FilterSpecification:
    co = ["asking_rate_asset", "asking_rate_period"]
    return _specification(
        {
            "version": 1,
            "etag": "rates-1",
            "listing_shape": {"type": "object"},
            "filters": [
                {
                    "name": "asking_rate_max",
                    "query_name": "asking_rate",
                    "path": "$.listing_resource.asking_rate.amount",
                    "op": "range",
                    "value_type": "decimal_text",
                    "alias_kind": "upper_bound",
                    "on_missing": "fail",
                    "requires": co,
                },
                {
                    "name": "asking_rate_min",
                    "path": "$.listing_resource.asking_rate.amount",
                    "op": "range",
                    "value_type": "decimal_text",
                    "alias_kind": "lower_bound",
                    "on_missing": "fail",
                    "requires": co,
                },
                {
                    "name": "asking_rate_asset",
                    "path": "$.listing_resource.asking_rate.asset",
                    "op": "in",
                    "value_type": "string",
                    "on_missing": "fail",
                },
                {
                    "name": "asking_rate_period",
                    "path": "$.listing_resource.asking_rate.period",
                    "op": "in",
                    "value_type": "string",
                    "on_missing": "fail",
                },
            ],
        }
    )


def test_decimal_text_compiles_exactly_to_its_filter_parameter() -> None:
    compiled = compile_resource_query(
        "asking_rate<=16.000000000000000001 asking_rate_asset=usd "
        "asking_rate_period=hour",
        filter_spec=_rate_spec(),
        registry_url="https://registry.example",
    )
    assert compiled.as_params() == {
        "asking_rate_max": "16.000000000000000001",
        "asking_rate_asset": "usd",
        "asking_rate_period": "hour",
    }


def test_requires_resolve_to_query_names_from_the_spec() -> None:
    descriptors = {d.name: d for d in resource_query_descriptors(_rate_spec())}
    assert descriptors["asking_rate"].requires == ("asking_rate_asset", "asking_rate_period")
    assert descriptors["asking_rate_min"].requires == (
        "asking_rate_asset",
        "asking_rate_period",
    )
    assert descriptors["asking_rate_asset"].requires == ()


def test_bound_without_its_co_requirements_is_refused_before_any_request() -> None:
    with pytest.raises(QueryValidationError) as caught:
        compile_resource_query(
            "asking_rate<=16 asking_rate_asset=usd",
            filter_spec=_rate_spec(),
            registry_url="https://registry.example",
        )
    assert caught.value.code == "missing_co_requirement"


def test_requires_naming_an_undeclared_filter_is_an_unusable_vocabulary() -> None:
    spec = _specification(
        {
            "version": 1,
            "etag": "bad-1",
            "listing_shape": {"type": "object"},
            "filters": [
                {
                    "name": "asking_rate_max",
                    "path": "$.listing_resource.asking_rate.amount",
                    "op": "range",
                    "value_type": "decimal_text",
                    "alias_kind": "upper_bound",
                    "on_missing": "fail",
                    "requires": ["asking_rate_asset"],
                }
            ],
        }
    )
    with pytest.raises(FilterVocabularyError, match="undeclared"):
        resource_query_descriptors(spec)
