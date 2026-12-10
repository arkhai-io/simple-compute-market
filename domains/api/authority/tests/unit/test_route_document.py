"""A route-definitions document written from routes parses back to them."""

from __future__ import annotations

import pytest
from arkhai_api_contracts.models import Route

from arkhai_api_authority.routes import dump_route_definitions, parse_route_definitions


def _route(route_id: str, service: str = "weather", **fields) -> Route:
    return Route(
        route_id=route_id,
        pool_id=fields.get("pool_id", "default"),
        capacity={"units": fields.get("units", 5)},
        enabled=fields.get("enabled", True),
        endpoint={"base_url": fields.get("base_url", "https://api.provider.example")},
        resource={"kind": "example.v1", "service": service, **fields.get("resource", {})},
    )


#: Values a document must quote or escape to carry: surrounding whitespace,
#: non-ASCII, line separators beyond ASCII, YAML's indicators, and words YAML
#: reads as another type.
AWKWARD = (" padded ", "天気", "a\u0085b", "a\u2028b", "a\u00a0b", "\U0001f600", "weather quota #1 (eu)? 100%",
           "yes", "off", "null", "007", "1.5", "- x: y", "'quoted'", '"double"', "a" * 255)


@pytest.mark.parametrize("value", AWKWARD)
def test_an_awkward_route_identity_survives_the_round_trip(value):
    routes = (_route(value),)

    assert parse_route_definitions(dump_route_definitions(routes)) == (routes, ())


@pytest.mark.parametrize("value", AWKWARD)
def test_an_awkward_service_identity_survives_the_round_trip(value):
    routes = (_route("weather", service=value),)

    assert parse_route_definitions(dump_route_definitions(routes)) == (routes, ())


def test_every_field_survives_and_the_document_is_ascii_with_no_folded_line():
    routes = (
        _route("a", enabled=False, pool_id="other", units=0, base_url="http://[::1]:8080/v1/",
               resource={"limits": {"rate": 1.5, "tags": ["x", "y"], "none": None, "deep": {"flag": True}}}),
        _route("b", service="b", resource={"description": "word " * 40}),
    )

    text = dump_route_definitions(routes)

    assert text.isascii()
    assert ("word " * 39) + "word" in text
    assert parse_route_definitions(text) == (routes, ())


def test_each_entry_names_its_route_id_first():
    text = dump_route_definitions((_route("a"), _route("b", service="b")))

    assert text.startswith("routes:\n- route_id: a\n  pool_id: default\n")
    assert "\n- route_id: b\n" in text


def test_no_route_is_an_empty_document():
    assert parse_route_definitions(dump_route_definitions(())) == ((), ())
