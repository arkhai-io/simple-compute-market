"""Cells that carry data, and the graph the data states."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from drawio_svg import Code, Edge, Refused, graph, render
from drawio_svg.cli import main
from tests.fixtures.sources import ARROW, LABEL, RECTANGLE, arrow, label, page, rectangle

PLAIN = LABEL.replace("html=1;", "")


def wrapped(cell: str, identifier: str, text: str = "", **data: str) -> str:
    """A cell inside the element that carries its id, its text and its data."""
    start = cell.index(" style=")
    stated = "".join(f' {key.rstrip("_")}="{value}"' for key, value in data.items())
    return f'<object label="{text}" id="{identifier}"{stated}><mxCell{cell[start:]}</object>'


def test_a_wrapped_cell_is_drawn_as_the_cell_it_wraps() -> None:
    bare = page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18),
                arrow(4, (140, 45), (200, 45)))
    carrying = page(wrapped(rectangle(2, 20, 20, 120, 50), "box", note="anything"),
                    wrapped(label(3, "", 50, 26, 60, 18), "title", "A box", of="box"),
                    wrapped(arrow(4, (140, 45), (200, 45)), "out"))

    assert render(carrying) == render(bare)


def test_a_boxs_lines_are_its_labels_from_the_top_down_then_from_the_left() -> None:
    stated = graph(page(
        rectangle(2, 20, 20, 200, 80),
        wrapped(label(5, "", 120, 60, 60, 18), "c", "third", of="2"),
        wrapped(label(3, "", 30, 30, 60, 18), "a", "first", of="2"),
        wrapped(label(4, "", 30, 60, 60, 18), "b", "second", of="2"),
        label(6, "unclaimed", 30, 110, 60, 18)))

    assert stated.boxes == {"2": ("first", "second", "third")}
    assert stated.edges == ()


def test_a_line_drawn_on_several_labels_is_one_line() -> None:
    stated = graph(page(
        rectangle(2, 20, 20, 200, 90),
        wrapped(label(3, "", 30, 30, 60, 18), "a", "title", of="2"),
        wrapped(label(4, "", 30, 50, 60, 18), "b", "entry: a review,", of="2"),
        wrapped(label(6, "", 30, 86, 60, 18), "d", "awaits triage", of="b"),
        wrapped(label(5, "", 30, 68, 60, 18), "c", "or a validation,", of="b"),
        wrapped(label(7, "", 30, 150, 60, 18), "e", "a caption"),
        wrapped(label(8, "", 30, 168, 60, 18), "f", "on two labels", of="e")))

    assert stated.boxes == {"2": ("title", "entry: a review, or a validation, awaits triage")}


def test_an_edge_joins_the_boxes_it_names_and_carries_its_labels() -> None:
    stated = graph(page(
        rectangle(2, 20, 20, 60, 40), rectangle(3, 200, 20, 60, 40), rectangle(4, 20, 120, 60, 40),
        wrapped(arrow(5, (80, 40), (200, 40)), "e1", from_="2", to="3"),
        wrapped(label(6, "", 100, 20, 60, 18, PLAIN), "l1", "on a &lt;verdict&gt;", of="e1"),
        wrapped(arrow(7, (50, 60), (50, 120)), "e2", from_="2", to="4"),
        arrow(8, (230, 60), (230, 100))))

    assert stated.boxes == {"2": (), "3": (), "4": ()}
    assert stated.edges == (Edge("2", "3", ("on a <verdict>",)), Edge("2", "4", ()))


def test_a_rectangle_no_data_names_is_no_box() -> None:
    assert graph(page(rectangle(2, 20, 20, 60, 40), label(3, "alone", 30, 30, 40, 18))).boxes == {}


@pytest.mark.parametrize("cells", [
    (rectangle(2, 20, 20, 60, 40), wrapped(label(3, "", 30, 30, 40, 18), "l", "x", of="9")),
    (rectangle(2, 20, 20, 60, 40), wrapped(label(3, "", 30, 30, 40, 18), "l", "x", of="l")),
    (rectangle(2, 20, 20, 60, 40), wrapped(label(3, "", 30, 30, 40, 18), "a", "x", of="2"),
     wrapped(label(4, "", 30, 50, 40, 18), "b", "y", of="a"),
     wrapped(label(5, "", 30, 70, 40, 18), "c", "z", of="b")),
    (rectangle(2, 20, 20, 60, 40), wrapped(arrow(3, (80, 40), (200, 40)), "e", from_="2")),
    (rectangle(2, 20, 20, 60, 40), wrapped(arrow(3, (80, 40), (200, 40)), "e", from_="2", to="9")),
    (rectangle(2, 20, 20, 60, 40), wrapped(rectangle(3, 20, 80, 60, 40), "r", of="2")),
    (rectangle(2, 20, 20, 60, 40), wrapped(label(3, "", 30, 30, 40, 18), "l", "x", to="2")),
], ids=["of no cell", "of itself", "of a label that continues another", "one end", "an end that is no cell", "of on a rectangle",
        "an end on a label"])
def test_data_naming_what_its_cell_cannot_is_refused_by_render_and_graph(
        cells: tuple[str, ...]) -> None:
    for read in (render, graph):
        with pytest.raises(Refused) as refused:
            read(page(*cells))
        assert {refusal.code for refusal in refused.value.refusals} == {Code.DATA}


def test_the_graph_command_prints_the_graph_as_json(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "graph.drawio"
    source.write_bytes(page(
        rectangle(2, 20, 20, 60, 40), rectangle(3, 200, 20, 60, 40),
        wrapped(label(4, "", 30, 30, 40, 18), "l", "début", of="2"),
        wrapped(arrow(5, (80, 40), (200, 40), style=ARROW), "e", from_="2", to="3")))

    assert main(["graph", str(source)]) == 0

    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "boxes": {"2": ["début"], "3": []},
        "edges": [{"from": "2", "to": "3", "lines": []}]}
    assert "début" in captured.out and captured.err == ""


def test_the_graph_command_refuses_as_the_others_do(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "graph.drawio"
    source.write_bytes(page(rectangle(2, 20, 20, 60, 40, "rhombus;html=1;")))

    assert main(["graph", str(source)]) == 1
    assert main(["graph", str(tmp_path / "absent.drawio")]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        f"REFUSED: {source}: cell 2: kind: `rhombus` is not a shape it draws",
        f"REFUSED: {tmp_path / 'absent.drawio'}: unreadable: No such file or directory"]
