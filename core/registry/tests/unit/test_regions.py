"""The packaged region table and its regeneration from the pinned CLDR release."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from core_registry.regions import region_table

_REGISTRY = Path(__file__).resolve().parents[2]


def _generator():
    spec = importlib.util.spec_from_file_location("generate_regions", _REGISTRY / "regions" / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_country_sits_in_every_area_holding_it() -> None:
    table = region_table()

    assert "DE" in table.countries
    assert {"155", "150", "001"} <= {area for area, members in table.members.items() if "DE" in members}


@pytest.mark.parametrize("code", ["999", "XX", "EU", "EZ", "UN", "QO"])
def test_codes_that_are_not_countries_or_areas_are_unknown(code) -> None:
    table = region_table()

    assert code not in table.countries and code not in table.members


def test_a_territory_held_through_a_grouping_keeps_its_area() -> None:
    """Oceania holds Antarctica through CLDR's Outlying Oceania, which is not a region."""
    assert "AQ" in region_table().members["009"]


def test_the_packaged_table_is_regenerated_byte_for_byte_from_its_release() -> None:
    generator = _generator()

    assert generator.render_release(generator.DEFAULT_RELEASE) == generator.PACKAGED.read_text(encoding="utf-8")


def test_containment_reaches_through_nested_areas() -> None:
    """Germany is in Western Europe, Europe and the World, so Europe holds Western
    Europe's members and the World holds Europe."""
    table = region_table()

    assert "DE" in table.members["150"] and "DE" in table.members["001"]
    assert "155" in table.members["001"]
    assert table.matches("DE", "001") and table.matches("001", "DE")
    assert not table.matches("eu-central-1", "DE")


@pytest.mark.parametrize("query", ["DE", "AQ", "155", "150", "009", "001", "eu-central-1"])
def test_the_regions_a_query_finds_are_those_it_matches(query) -> None:
    """Over every known region and an opaque token, ``matched_by`` answers exactly
    the document regions ``matches`` finds for the query."""
    table = region_table()
    known = table.countries | set(table.members) | {"eu-central-1", "us-east-1"}

    assert table.matched_by(query) == {document for document in known if table.matches(query, document)}


@pytest.mark.parametrize(
    ("value", "fragment"),
    [
        ("999", "M49 area"),
        ("XX", "country"),
        ("EU", "country"),
        ("de", "country"),
        ("eu\tcentral", "control character"),
        (" DE", "whitespace"),
        ("", "1 to 64"),
        ("x" * 65, "1 to 64"),
    ],
)
def test_a_value_that_is_not_a_region_is_refused(value, fragment) -> None:
    assert fragment in region_table().problem(value)


@pytest.mark.parametrize("value", ["DE", "150", "001", "eu-central-1", "Northern Virginia", "x" * 64])
def test_a_region_is_admitted(value) -> None:
    assert region_table().problem(value) is None
