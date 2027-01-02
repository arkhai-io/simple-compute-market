"""Every case of the component's vectors, run through the renderer as the manifest
states it, read through `importlib.resources` as an adopter of the built wheel reads
it."""

from __future__ import annotations

from typing import Any

import pytest

from drawio_svg import Code, Edge, Graph, Refused, graph, render
from tests.fixtures.vectors import VECTORS, codes_without_a_case, manifest, vector_files

MANIFEST = manifest()
RENDERED = MANIFEST["rendered"]
REFUSED = MANIFEST["refused"]


def _read(path: str) -> bytes:
    return (VECTORS / path).read_bytes()


@pytest.mark.parametrize("case", RENDERED, ids=[case["name"] for case in RENDERED])
def test_a_source_renders_to_its_export_byte_for_byte(case: dict[str, Any]) -> None:
    assert render(_read(case["source"])).encode("utf-8") == _read(case["export"])


STATED = [case for case in RENDERED if "graph" in case]


@pytest.mark.parametrize("case", STATED, ids=[case["name"] for case in STATED])
def test_a_source_states_the_graph_its_case_gives(case: dict[str, Any]) -> None:
    expected = Graph(
        {box: tuple(lines) for box, lines in case["graph"]["boxes"].items()},
        tuple(Edge(edge["from"], edge["to"], tuple(edge["lines"]))
              for edge in case["graph"]["edges"]))

    assert STATED
    assert graph(_read(case["source"])) == expected
    assert list(graph(_read(case["source"])).boxes) == list(case["graph"]["boxes"])


@pytest.mark.parametrize("case", REFUSED, ids=[case["name"] for case in REFUSED])
def test_a_refused_source_states_no_graph(case: dict[str, Any]) -> None:
    with pytest.raises(Refused):
        graph(_read(case["source"]))


@pytest.mark.parametrize("case", REFUSED, ids=[case["name"] for case in REFUSED])
def test_a_source_is_refused_with_every_problem_it_holds(case: dict[str, Any]) -> None:
    with pytest.raises(Refused) as refused:
        render(_read(case["source"]))

    assert [(refusal.code.value, refusal.where) for refusal in refused.value.refusals] == [
        (refusal["code"], refusal["where"]) for refusal in case["refusals"]]


def test_every_code_has_a_refused_case() -> None:
    assert codes_without_a_case([code.value for code in Code], REFUSED) == []


def test_a_code_with_no_case_is_found() -> None:
    cases = [{"refusals": [{"code": "pages", "where": "the file"}]}]

    assert codes_without_a_case(["pages", "kind"], cases) == ["kind"]


def test_the_manifest_names_every_vector_file_and_no_other() -> None:
    named = {"manifest.json", *(case["source"] for case in RENDERED + REFUSED),
             *(case["export"] for case in RENDERED)}

    assert set(vector_files(VECTORS)) == named


def test_the_rendered_cases_draw_every_kind_of_cell() -> None:
    drawn = b"".join(_read(case["export"]) for case in RENDERED)

    for element in (b"<rect x=", b"<text ", b"<circle ", b"<line ", b"<polyline ", b"<polygon ",
                    b"stroke-dasharray", b'font-weight="bold"', b'text-anchor="start"',
                    b'text-anchor="middle"', b'text-anchor="end"'):
        assert element in drawn, element
