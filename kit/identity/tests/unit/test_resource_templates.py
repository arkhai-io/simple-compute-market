from __future__ import annotations

import string
from typing import Any
from urllib.parse import quote

import pytest

from market_identity import ResourceRefused, ResourceTemplate, ResourceTemplateError, derive_resource
from market_identity.fixtures.resources import load_signed_resource_examples

EXAMPLES = load_signed_resource_examples()


@pytest.mark.parametrize("example", EXAMPLES, ids=[example["name"] for example in EXAMPLES])
def test_each_published_example_is_reproduced(example: dict[str, Any]) -> None:
    template = ResourceTemplate(**example["template"])
    request = example["request"]

    def derive() -> str:
        return derive_resource(
            template, path_params=request["path"], query=request["query"], body=request["body"].encode()
        )

    if "resource" in example:
        assert derive() == example["resource"]
        return
    with pytest.raises(ResourceRefused) as refused:
        derive()
    assert list(refused.value.fields) == example["refused"]


def test_percent_encoding_leaves_the_unreserved_characters_alone() -> None:
    # A pool's name may hold any printable character, and text outside ASCII.
    template = ResourceTemplate("{$request.path.pool_id}", percent_encode=True)
    unreserved = string.ascii_letters + string.digits + "-._~"

    for character in [*map(chr, range(0x20, 0x7F)), "\u00e9", "\u6771", "\U0001f600"]:
        expected = character
        if character not in unreserved:
            expected = "".join(f"%{byte:02X}" for byte in character.encode("utf-8"))
        assert expected == quote(character, safe="")
        assert derive_resource(template, path_params={"pool_id": character}, query="", body=b"") == expected


@pytest.mark.parametrize(
    ("value", "request_parts", "detail"),
    [
        ("{$request.path.pool_id}", ({"pool_id": ""}, "", b""), "the request path names no pool_id"),
        ("{$request.body#/deal_ref/id}", ({}, "", b"{}"), "the request body names no deal_ref.id"),
        ("{$request.query.pool_id}", ({}, "", b""), "the request query names no pool_id"),
        ("{$request.query.pool_id}", ({}, "pool_id=a&pool_id=b", b""), "the request query names pool_id more than once"),
        ("{$request.path.pool_id}", ({"pool_id": " a"}, "", b""), "the resource pool_id names is not printable ASCII"),
    ],
)
def test_a_refusal_names_the_field_to_a_person(
    value: str, request_parts: tuple[dict[str, str], str, bytes], detail: str
) -> None:
    path_params, query, body = request_parts

    with pytest.raises(ResourceRefused, match=detail):
        derive_resource(ResourceTemplate(value), path_params=path_params, query=query, body=body)


def test_text_with_no_utf8_bytes_is_refused_by_name() -> None:
    with pytest.raises(ResourceRefused, match="the request body's listing_id is not Unicode text"):
        derive_resource(
            ResourceTemplate("{$request.body#/listing_id}", percent_encode=True),
            path_params={}, query="", body=b'{"listing_id": "\\ud800"}',
        )


def test_a_body_nested_past_what_the_parser_reads_names_no_resource() -> None:
    with pytest.raises(ResourceRefused, match="names no listing_id"):
        derive_resource(
            ResourceTemplate("{$request.body#/listing_id}"), path_params={}, query="", body=b"[" * 200_000
        )


def test_a_template_gives_the_values_it_reads_in_order() -> None:
    template = ResourceTemplate("{$request.query.site_id}/{$request.path.id}:{$request.body#/a~1b/c}")

    assert [(value.source, value.name, value.label) for value in template.values] == [
        ("query", "site_id", "site_id"),
        ("path", "id", "id"),
        ("body", "/a~1b/c", "a/b.c"),
    ]


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        "a\u00e9",
        "a" * 1025,
        "{listing_id}",
        "{$request.header.x}",
        "{$response.body#/id}",
        "{$request.body}",
        "{$request.body#}",
        "{$request.body#/a~2b}",
        "{$request.path.}",
        "{$request.path.a",
        "a}",
    ],
)
def test_a_value_that_is_not_a_template_is_refused_as_it_is_made(value: str) -> None:
    with pytest.raises(ResourceTemplateError):
        ResourceTemplate(value)
