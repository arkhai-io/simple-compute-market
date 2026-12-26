"""The renderer on sources built for one behaviour each: what an export holds, where a
label and an arrow's head sit, and that the drawing depends on the source alone."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from drawio_svg import Code, Refused, render
from tests.fixtures.sources import ARROW, LABEL, RECTANGLE, arrow, label, page, rectangle

SVG = "{http://www.w3.org/2000/svg}"


def _elements(source: bytes) -> list[ET.Element]:
    return list(ET.fromstring(render(source)))


def test_an_export_is_shapes_and_text_and_nothing_else() -> None:
    drawn = render(page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18),
                        arrow(4, (140, 45), (200, 45))))
    root = ET.fromstring(drawn)

    assert drawn.endswith("</svg>\n")
    assert {element.tag for element in root} == {
        f"{SVG}rect", f"{SVG}text", f"{SVG}polyline", f"{SVG}polygon"}
    assert set(root.attrib) == {"width", "height", "viewBox", "role", "aria-label"}


def test_an_export_carries_no_copy_of_its_source() -> None:
    drawn = render(page(rectangle(2, 20, 20, 120, 50)))

    assert "mxfile" not in drawn and "mxGraphModel" not in drawn and "content=" not in drawn


def test_the_page_is_the_drawing_and_its_name_describes_it() -> None:
    root = ET.fromstring(render(page(rectangle(2, 20, 20, 120, 50),
                                     name="Two parties &amp; what crosses")))

    assert (root.get("width"), root.get("height"), root.get("viewBox")) == (
        "320", "200", "0 0 320 200")
    assert root.get("role") == "img"
    assert root.get("aria-label") == "Two parties & what crosses"
    background = root[0]
    assert (background.get("width"), background.get("height"), background.get("fill")) == (
        "320", "200", "#ffffff")


def test_the_elements_follow_the_order_of_the_cells() -> None:
    first = _elements(page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18)))
    second = _elements(page(label(3, "A box", 50, 26, 60, 18), rectangle(2, 20, 20, 120, 50)))

    assert [element.tag for element in first[1:]] == [f"{SVG}rect", f"{SVG}text"]
    assert [element.tag for element in second[1:]] == [f"{SVG}text", f"{SVG}rect"]


@pytest.mark.parametrize(("align", "anchor", "at"), [
    ("left", "start", "50.0"), ("center", "middle", "80.0"), ("right", "end", "110.0")])
def test_a_label_is_anchored_at_the_side_it_is_aligned_to(
        align: str, anchor: str, at: str) -> None:
    (_, text) = _elements(page(label(2, "A box", 50, 26, 60, 18,
                                     LABEL.replace("align=center", f"align={align}"))))

    assert (text.get("text-anchor"), text.get("x")) == (anchor, at)


@pytest.mark.parametrize(("size", "height", "baseline"), [
    (12, 18, "38.0"), (11, 17, "37.0"), (12, 30, "44.0"), (15, 21, "41.0")])
def test_a_label_sits_in_the_middle_of_its_box(size: int, height: int, baseline: str) -> None:
    (_, text) = _elements(page(label(2, "A box", 50, 26, 60, height,
                                     LABEL.replace("fontSize=12", f"fontSize={size}"))))

    assert (text.get("y"), text.get("font-size")) == (baseline, str(size))


def test_a_label_is_bold_only_where_its_style_says_so() -> None:
    (_, plain, bold) = _elements(page(
        label(2, "plain", 50, 26, 60, 18),
        label(3, "bold", 50, 56, 60, 18, LABEL.replace("fontStyle=0", "fontStyle=1"))))

    assert plain.get("font-weight") is None
    assert bold.get("font-weight") == "bold"


def test_a_label_is_set_in_the_one_font_whatever_family_its_source_names() -> None:
    (_, helvetica) = _elements(page(label(2, "A box", 50, 26, 60, 18)))
    (_, courier) = _elements(page(label(2, "A box", 50, 26, 60, 18,
                                        LABEL.replace("Helvetica", "Courier New"))))

    assert helvetica.get("font-family") == courier.get("font-family")
    assert "sans-serif" in (helvetica.get("font-family") or "")


def test_a_plain_label_may_hold_an_angle_bracket_and_a_markup_label_may_not() -> None:
    plain = LABEL.replace("html=1;", "")
    (_, text) = _elements(page(label(2, "changes/&lt;change&gt;/", 50, 26, 60, 18, plain)))

    assert text.text == "changes/<change>/"
    with pytest.raises(Refused) as refused:
        render(page(label(2, "changes/&lt;change&gt;/", 50, 26, 60, 18)))
    assert [refusal.code for refusal in refused.value.refusals] == [Code.MARKUP]


def test_a_markup_labels_entities_are_read_once_and_a_plain_labels_are_kept() -> None:
    (_, marked, plain) = _elements(page(
        label(2, "a &amp;lt; b &amp;amp; c", 50, 26, 60, 18),
        label(3, "a &amp;lt; b", 50, 56, 60, 18, LABEL.replace("html=1;", ""))))

    assert marked.text == "a < b & c"
    assert plain.text == "a &lt; b"


@pytest.mark.parametrize(("points", "line", "head"), [
    (((140, 45), (200, 45)), "140.0,45.0 191.0,45.0", "200.0,45.0 191.0,50.0 191.0,40.0"),
    (((200, 45), (140, 45)), "200.0,45.0 149.0,45.0", "140.0,45.0 149.0,40.0 149.0,50.0"),
    (((80, 70), (80, 120)), "80.0,70.0 80.0,111.0", "80.0,120.0 75.0,111.0 85.0,111.0"),
    (((80, 120), (80, 70)), "80.0,120.0 80.0,79.0", "80.0,70.0 85.0,79.0 75.0,79.0"),
    (((20, 180), (300, 180), (300, 120)), "20.0,180.0 300.0,180.0 300.0,129.0",
     "300.0,120.0 305.0,129.0 295.0,129.0"),
], ids=["right", "left", "down", "up", "around a corner"])
def test_an_arrows_line_stops_where_its_head_begins(
        points: tuple[tuple[float, float], ...], line: str, head: str) -> None:
    (_, polyline, polygon) = _elements(page(arrow(2, *points)))

    assert polyline.get("points") == line
    assert polyline.get("fill") == "none"
    assert polygon.get("points") == head
    assert polygon.get("fill") == polyline.get("stroke") == "#2f3350"


@pytest.mark.parametrize(("points", "line", "head"), [
    (((20, 20), (50, 60)), "20.0,20.0 44.6,52.8", "50.0,60.0 40.6,55.8 48.6,49.8"),
    (((50, 60), (20, 20)), "50.0,60.0 25.4,27.2", "20.0,20.0 29.4,24.2 21.4,30.2"),
], ids=["down and right", "up and left"])
def test_an_arrowhead_points_along_a_slanted_segment(
        points: tuple[tuple[float, float], ...], line: str, head: str) -> None:
    (_, polyline, polygon) = _elements(page(arrow(2, *points)))

    assert polyline.get("points") == line
    assert polygon.get("points") == head


def test_a_connector_with_a_head_at_each_end_stops_short_of_both() -> None:
    (_, polyline, at_end, at_start) = _elements(page(
        arrow(2, (20, 120), (140, 120), style=ARROW + "startArrow=block;startFill=1;")))

    assert polyline.get("points") == "29.0,120.0 131.0,120.0"
    assert at_end.get("points") == "140.0,120.0 131.0,125.0 131.0,115.0"
    assert at_start.get("points") == "20.0,120.0 29.0,115.0 29.0,125.0"


def test_a_connector_may_carry_its_only_head_at_its_start() -> None:
    (_, polyline, at_start) = _elements(page(arrow(
        2, (20, 120), (140, 120),
        style="endArrow=none;startArrow=block;strokeColor=#2f3350;strokeWidth=1.6;")))

    assert polyline.get("points") == "29.0,120.0 140.0,120.0"
    assert at_start.get("points") == "20.0,120.0 29.0,115.0 29.0,125.0"


@pytest.mark.parametrize(("points", "style"), [
    (((10, 10), (19, 10)), ARROW),
    (((10, 10), (28, 10)), ARROW + "startArrow=block;"),
    (((10, 10), (19, 10), (19, 80)), ARROW + "startArrow=block;"),
    (((10, 10), (10, 80), (16, 86)), ARROW),
], ids=["one head", "two heads on one segment", "a short first segment", "a short last segment"])
def test_a_segment_no_longer_than_the_heads_it_carries_is_refused(
        points: tuple[tuple[float, float], ...], style: str) -> None:
    with pytest.raises(Refused) as refused:
        render(page(arrow(2, *points, style=style)))

    assert [refusal.code for refusal in refused.value.refusals] == [Code.HEAD]


def test_a_slanted_segment_is_drawn_before_an_arrows_last() -> None:
    (_, polyline, _) = _elements(page(arrow(2, (20, 20), (60, 80), (120, 80))))

    assert polyline.get("points") == "20.0,20.0 60.0,80.0 111.0,80.0"


def test_a_dashed_shape_and_a_dashed_connector_are_drawn_dashed() -> None:
    (_, solid, dashed, line) = _elements(page(
        rectangle(2, 20, 20, 120, 50, RECTANGLE + "dashed=0;"),
        rectangle(3, 20, 90, 120, 50, RECTANGLE + "dashed=1;"),
        arrow(4, (140, 45), (200, 45), style=ARROW + "dashed=1;")))[:4]

    assert solid.get("stroke-dasharray") is None
    assert dashed.get("stroke-dasharray") == line.get("stroke-dasharray") == "6 3"


@pytest.mark.parametrize(("arc", "radius"), [("6", "3"), ("8", "4"), ("0", "0"), ("5", "2.5")])
def test_a_rectangles_corner_radius_is_half_its_arc_size(arc: str, radius: str) -> None:
    (_, rect) = _elements(page(rectangle(2, 20, 20, 120, 50,
                                         RECTANGLE.replace("arcSize=6", f"arcSize={arc}"))))

    assert rect.get("rx") == radius


def test_the_drawing_depends_on_the_source_alone() -> None:
    source = page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18),
                  arrow(4, (140, 45), (200, 45)))

    assert render(source) == render(source)


def test_a_key_the_drawing_does_not_depend_on_changes_nothing() -> None:
    with_them = page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18))
    without = page(
        rectangle(2, 20, 20, 120, 50, RECTANGLE.replace("whiteSpace=wrap;html=1;", "")),
        label(3, "A box", 50, 26, 60, 18,
              LABEL.replace("verticalAlign=middle;whiteSpace=nowrap;", "")
              .replace("fontFamily=Helvetica;", "").replace("fontStyle=0;", "")))

    assert render(with_them) == render(without)


def test_a_refused_source_names_each_problem_by_its_code_its_cell_and_what_it_is() -> None:
    with pytest.raises(Refused) as refused:
        render(page(rectangle(7, 20, 20, 120, 50, RECTANGLE + "shadow=1;")))

    (refusal,) = refused.value.refusals
    assert (refusal.code, refusal.where) == (Code.STYLE, "cell 7")
    assert str(refusal) == "cell 7: style: `shadow` is not a style key it draws"
    assert str(refused.value) == str(refusal)


def test_a_source_with_one_bad_cell_draws_nothing() -> None:
    with pytest.raises(Refused):
        render(page(rectangle(2, 20, 20, 120, 50),
                    rectangle(3, 20, 90, 120, 50, "rhombus;html=1;")))
