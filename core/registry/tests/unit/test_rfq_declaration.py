"""The RFQ declaration derived from a listing filter specification.

Unit: the derivation over the packaged compute specification, the introductions
profile and constructed specifications; an RFQ body checked against the
declaration; and each projected filter read by the registry's own filter
evaluator over RFQ documents, so each search direction is shown on the filter
the declaration serves.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from core_registry.api.filter_eval import FilterParamError, build_criteria, evaluate_all
from core_registry.api.filter_spec import FilterSpec, compute_etag, load_filter_spec
from core_registry.db.models import RfqSearchValue
from core_registry.rfq_declaration import (
    MAX_REQUIREMENT_NAME_LENGTH,
    RfqDeclaration,
    RfqDeclarationError,
    derive_rfq_declaration,
)

_REGISTRY = Path(__file__).resolve().parents[2]
COMPUTE = _REGISTRY / "src" / "core_registry" / "filter-spec.yaml"
INTRODUCTIONS = _REGISTRY / "filter-spec.introductions.yaml"
# The registry image ships the API-credits market's specification beside its own.
API_CREDITS = _REGISTRY.parents[1] / "domains" / "apicredits" / "registry" / "filter-spec.yaml"


@pytest.fixture(scope="module")
def compute_spec() -> FilterSpec:
    return load_filter_spec(COMPUTE)


@pytest.fixture(scope="module")
def declaration(compute_spec: FilterSpec) -> RfqDeclaration:
    return derive_rfq_declaration(compute_spec)


def _requirements(declaration: RfqDeclaration) -> dict[str, Any]:
    return declaration.rfq_shape["properties"]["requirements"]["properties"]


def _filter(declaration: RfqDeclaration, name: str) -> dict[str, Any]:
    return next(item for item in declaration.body()["filters"] if item["name"] == name)


def _finds(declaration: RfqDeclaration, rfq: dict[str, Any], **query: str) -> bool:
    return evaluate_all(rfq, build_criteria(declaration.search_spec, query))


def _with_resource(spec: FilterSpec, **properties: Any) -> FilterSpec:
    shape = copy.deepcopy(spec.listing_shape)
    shape["properties"]["listing_resource"]["properties"].update(properties)
    return spec.model_copy(update={"listing_shape": shape})


# The derivation


def test_the_compute_specification_yields_its_typed_listing_fields_as_requirements(declaration) -> None:
    requirements = _requirements(declaration)

    assert requirements["gpu_count"] == {"type": "integer", "minimum": 0}
    assert requirements["sla"] == {"type": "number"}
    assert requirements["static_ip"] == {"type": "boolean"}
    assert "B300" in requirements["gpu_model"]["enum"]
    assert "cpu_type" not in requirements
    assert "region" not in requirements
    assert declaration.rfq_shape["properties"]["requirements"]["additionalProperties"] is False
    assert not any("listing" in key for key in declaration.rfq_shape["properties"])


def test_the_target_rate_is_the_listing_s_asking_rate_schema_unchanged(compute_spec, declaration) -> None:
    asking_rate = compute_spec.listing_shape["properties"]["pricing"]["properties"]["asking_rate"]

    assert declaration.rfq_shape["properties"]["target_rate"] == asking_rate


def test_the_declaration_names_the_listing_schema_it_was_derived_from(compute_spec, declaration) -> None:
    assert declaration.body()["derived_from"] == {
        "id": "compute.market",
        "version": compute_spec.version,
        "etag": compute_etag(compute_spec),
    }
    assert declaration.body()["rfq_shape"] == declaration.rfq_shape
    assert declaration.body()["etag"] == declaration.etag


def test_the_introductions_profile_yields_no_requirements_and_no_target_rate() -> None:
    declaration = derive_rfq_declaration(load_filter_spec(INTRODUCTIONS))

    assert _requirements(declaration) == {}
    assert "target_rate" not in declaration.rfq_shape["properties"]
    assert [item.name for item in declaration.filters] == [
        "node_count", "node_count_min", "term_seconds", "term_seconds_min", "region", "start_from",
    ]


def test_the_api_credits_specification_s_open_values_are_not_requirements() -> None:
    declaration = derive_rfq_declaration(load_filter_spec(API_CREDITS))

    assert declaration.derived_from["id"] == "api_credits"
    assert _requirements(declaration) == {}


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "#/$defs/gpu_count"},
        {"type": "integer", "anyOf": [{"minimum": 1}, {"maximum": 0}]},
        {"type": "string", "allOf": [{"enum": ["a", "b"]}]},
        {"type": ["integer", "null"]},
    ],
    ids=["ref", "any-of", "all-of", "type-list"],
)
def test_an_eligible_property_the_derivation_cannot_read_refuses_startup_naming_it(compute_spec, schema) -> None:
    with pytest.raises(RfqDeclarationError, match="'gpu_cores'"):
        derive_rfq_declaration(_with_resource(compute_spec, gpu_cores=schema))


def test_a_structured_or_open_property_is_not_a_requirement(compute_spec) -> None:
    declaration = derive_rfq_declaration(
        _with_resource(
            compute_spec,
            network={"type": "object", "properties": {"fabric": {"anyOf": [{"type": "string"}]}}},
            rack_label={"type": "string", "maxLength": 32},
            rack_notes={"type": ["string", "null"]},
        )
    )

    assert "network" not in _requirements(declaration)
    assert "rack_label" not in _requirements(declaration)
    assert "rack_notes" not in _requirements(declaration)


def test_a_requirement_that_would_name_a_listing_refuses_startup(compute_spec) -> None:
    with pytest.raises(RfqDeclarationError, match="'listing_tier'"):
        derive_rfq_declaration(_with_resource(compute_spec, listing_tier={"type": "integer"}))


def test_a_requirement_s_name_is_at_most_the_longest_a_filter_carries(compute_spec) -> None:
    longest = "c" * MAX_REQUIREMENT_NAME_LENGTH
    declaration = derive_rfq_declaration(_with_resource(compute_spec, **{longest: {"type": "integer"}}))
    assert longest in _requirements(declaration)

    with pytest.raises(RfqDeclarationError, match=f"'{longest}c' is longer than"):
        derive_rfq_declaration(_with_resource(compute_spec, **{longest + "c": {"type": "integer"}}))


def test_the_longest_requirement_s_paths_fit_the_search_values_path_column(compute_spec) -> None:
    longest = "c" * MAX_REQUIREMENT_NAME_LENGTH
    declaration = derive_rfq_declaration(_with_resource(compute_spec, **{longest: {"type": "integer"}}))
    column = RfqSearchValue.__table__.c.path.type.length

    assert all(len(item.path) <= column for item in declaration.filters)
    assert any(longest in item.path for item in declaration.filters)


def test_an_asking_rate_that_would_name_a_listing_refuses_startup(compute_spec) -> None:
    shape = copy.deepcopy(compute_spec.listing_shape)
    shape["properties"]["pricing"]["properties"]["asking_rate"]["properties"]["listing_currency"] = {"type": "string"}

    with pytest.raises(RfqDeclarationError, match="asking_rate"):
        derive_rfq_declaration(compute_spec.model_copy(update={"listing_shape": shape}))


def test_the_declaration_s_etag_follows_the_listing_specification_s(compute_spec, declaration) -> None:
    widened = _with_resource(compute_spec, gpu_memory_gb={"type": "integer", "minimum": 0})

    rederived = derive_rfq_declaration(widened)

    assert rederived.derived_from["etag"] == compute_etag(widened) != compute_etag(compute_spec)
    assert rederived.etag != declaration.etag
    assert derive_rfq_declaration(compute_spec).etag == declaration.etag


# An RFQ body


def test_an_empty_rfq_is_valid(declaration) -> None:
    assert declaration.problems({}) == []


def test_a_whole_rfq_is_valid(declaration) -> None:
    assert declaration.problems(
        {
            "requirements": {"gpu_model": "B300", "gpu_count": 8, "sla": 99.9},
            "node_count": 100,
            "regions": ["DE", "150", "eu-central-1", "Northern Virginia"],
            "start_window": {"earliest": "2027-01-15T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
            "term_seconds": 15_552_000,
            "target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"},
            "respond_by": "2026-12-20T00:00:00Z",
            "note": "30% deposit, balance monthly.\nPrefer settlement in USDC.",
        }
    ) == []


@pytest.mark.parametrize(
    ("rfq", "field", "says"),
    [
        ({"target_rate": {"amount": "20.00", "asset": "USD"}}, "target_rate", "'period' is a required property"),
        ({"start_window": {"earliest": "2027-02-01T00:00:00Z", "latest": "2027-01-15T00:00:00Z"}},
         "start_window", "earliest is after latest"),
        ({"term_seconds": 1800}, "term_seconds", "minimum of 3600"),
        ({"regions": []}, "regions", "non-empty"),
        ({"regions": ["DE", "999"]}, "regions[1]", '"999": a three-digit region is a known UN M49 area'),
        ({"note": "first\tsecond"}, "note", "has a control character other than a newline"),
        ({"requirements": {"cpu_type": "x86"}}, "requirements", "'cpu_type' was unexpected"),
        ({"node_count": None}, "node_count", "None is not of type 'integer'"),
        ({"listing_id": "abc"}, "<root>", "'listing_id' was unexpected"),
        ({"respond_by": "next tuesday"}, "respond_by", '"next tuesday" is not a UTC instant'),
        ({"start_window": {"latest": "2027-02-01T00:00:00+01:00"}}, "start_window.latest", "is not a UTC instant"),
        ({"regions": ["a" * 65]}, "regions[0]", "is too long"),
        ({"regions": [" DE"]}, "regions[0]", "no surrounding whitespace"),
        ({"node_count": 1_000_001}, "node_count", "maximum of 1000000"),
        ({"note": "n" * 1_001}, "note", "is too long"),
    ],
    ids=[
        "partial-target-rate", "inverted-window", "term-under-an-hour", "no-regions", "unknown-area",
        "tab-in-note", "open-string-requirement", "explicit-null", "unknown-field", "respond-by-not-an-instant",
        "latest-not-utc", "region-too-long", "region-untrimmed", "too-many-nodes", "note-too-long",
    ],
)
def test_an_rfq_is_refused_naming_its_field(declaration, rfq, field, says) -> None:
    problems = declaration.problems(rfq)

    assert len(problems) == 1
    assert problems[0].startswith(f"{field}: ")
    assert says in problems[0]


# The filters, searching in a seller's direction


def test_a_categorical_or_boolean_requirement_is_searched_by_membership(declaration) -> None:
    assert _filter(declaration, "gpu_model") == {
        "name": "gpu_model", "path": "$.requirements.gpu_model", "query_name": None, "query_aliases": [],
        "op": "in", "value_type": "string", "alias_kind": None, "on_missing": "fail", "indexed": False,
    }
    assert _filter(declaration, "static_ip")["value_type"] == "boolean"
    rfq = {"requirements": {"gpu_model": "B300", "static_ip": True}}
    assert _finds(declaration, rfq, gpu_model="B300", static_ip="true")
    assert not _finds(declaration, rfq, gpu_model="H100")


def test_a_numeric_requirement_s_bare_name_is_its_upper_bound_whatever_the_listing_s_op(declaration) -> None:
    sla = _filter(declaration, "sla")
    assert (sla["op"], sla["alias_kind"], sla["query_aliases"], sla["path"]) == (
        "range", "upper_bound", ["sla_max"], "$.requirements.sla",
    )
    sla_min = _filter(declaration, "sla_min")
    assert (sla_min["op"], sla_min["alias_kind"], sla_min["path"]) == ("range", "lower_bound", "$.requirements.sla")
    gpu_count = _filter(declaration, "gpu_count")
    assert (gpu_count["value_type"], gpu_count["alias_kind"], gpu_count["query_aliases"]) == (
        "integer", "upper_bound", ["gpu_count_max"],
    )
    rfq = {"requirements": {"sla": 99.9, "gpu_count": 8}}
    assert _finds(declaration, rfq, sla_min="90.0")
    assert not _finds(declaration, {"requirements": {"sla": 85.0}}, sla_min="90.0")
    # A seller with eight GPUs a node covers a request for eight, not one for sixteen.
    assert _finds(declaration, rfq, gpu_count="8")
    assert not _finds(declaration, {"requirements": {"gpu_count": 16}}, gpu_count="8")


def test_the_target_rate_is_a_seller_s_floor_co_requiring_its_asset_and_period(declaration) -> None:
    floor = _filter(declaration, "target_rate")
    assert (floor["path"], floor["alias_kind"], floor["value_type"], floor["requires"]) == (
        "$.target_rate.amount", "lower_bound", "decimal_text", ["target_rate_asset", "target_rate_period"],
    )
    ceiling = _filter(declaration, "target_rate_max")
    assert (ceiling["alias_kind"], ceiling["requires"]) == ("upper_bound", ["target_rate_asset", "target_rate_period"])
    rfq = {"target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"}}
    priced = {"target_rate_asset": "USD", "target_rate_period": "hour"}
    # A seller whose floor is 18.00 finds a buyer offering 20.00; one whose floor is 25.00 does not.
    assert _finds(declaration, rfq, target_rate="18.00", **priced)
    assert not _finds(declaration, rfq, target_rate="25.00", **priced)
    with pytest.raises(FilterParamError, match="target_rate_asset"):
        build_criteria(declaration.search_spec, {"target_rate": "18.00", "target_rate_period": "hour"})


def test_settlement_escrow_and_oracle_filters_are_not_projected(declaration) -> None:
    names = {item.name for item in declaration.filters}

    for listing_only in ("option_asset", "mechanism", "token", "token_exclude", "has_oracle", "asking_rate_max"):
        assert listing_only not in names


def test_the_registry_s_own_filters_search_its_demand_fields(declaration) -> None:
    assert (_filter(declaration, "node_count")["alias_kind"], _filter(declaration, "node_count")["path"]) == (
        "upper_bound", "$.node_count",
    )
    assert _filter(declaration, "term_seconds")["alias_kind"] == "upper_bound"
    region = _filter(declaration, "region")
    assert (region["path"], region["op"], region["value_type"], region["on_missing"]) == (
        "$.regions[*]", "in", "region", "fail",
    )
    start_from = _filter(declaration, "start_from")
    assert (start_from["path"], start_from["value_type"], start_from["alias_kind"], start_from["on_missing"]) == (
        "$.start_window.latest", "utc_instant", "lower_bound", "pass",
    )
    assert _finds(declaration, {"regions": ["150"]}, region="DE")
    assert _finds(declaration, {"start_window": {"latest": "2027-02-01T00:00:00Z"}}, start_from="2027-01-20T00:00:00Z")
    assert not _finds(declaration, {"start_window": {"latest": "2027-01-10T00:00:00Z"}}, start_from="2027-01-20T00:00:00Z")


def test_an_omitted_field_fails_every_filter_but_start_from(declaration) -> None:
    on_missing = {item.name: item.on_missing for item in declaration.filters}

    assert {name for name, value in on_missing.items() if value == "pass"} == {"start_from"}
    assert not _finds(declaration, {}, gpu_model="B300")
    assert _finds(declaration, {}, start_from="2027-01-20T00:00:00Z")
    assert not any("note" in item.path for item in declaration.filters)
