"""Render a draw.io source to the SVG that is its export.

A source is read whole and every problem in it is found before any is reported, so
one run names everything to fix. The drawing is a function of the source's bytes
alone: no clock, no environment, no font metrics.
"""

from __future__ import annotations

import html
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum

FONT_FAMILY = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
"""The font every label is set in, whatever family the source names."""

BACKGROUND = "#ffffff"
DASH = "6 3"
HEAD_LENGTH = 9.0
HEAD_HALF_WIDTH = 5.0


class Code(str, Enum):
    """Why a source is refused. A code is stable; the words beside it are not."""

    NOT_XML = "not-xml"
    NOT_A_SOURCE = "not-a-source"
    PAGES = "pages"
    COMPRESSED = "compressed"
    PAGE_SIZE = "page-size"
    NO_NAME = "no-name"
    LAYERS = "layers"
    PARENT = "parent"
    KIND = "kind"
    STYLE = "style"
    GEOMETRY = "geometry"
    VALUE = "value"
    MARKUP = "markup"
    CONNECTED = "connected"
    POINTS = "points"
    HEAD = "head"


@dataclass(frozen=True)
class Refusal:
    """One problem: its code, the cell or part of the file it is in, and what it is."""

    code: Code
    where: str
    detail: str

    def __str__(self) -> str:
        return f"{self.where}: {self.code.value}: {self.detail}"


class Refused(Exception):
    """A source the renderer does not draw, with every problem found in it."""

    def __init__(self, refusals: tuple[Refusal, ...]) -> None:
        super().__init__("; ".join(str(refusal) for refusal in refusals))
        self.refusals = refusals


_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _is_colour(value: str) -> bool:
    return _COLOUR.fullmatch(value) is not None


def _is_paint(value: str) -> bool:
    return value == "none" or _is_colour(value)


def _is_width(value: str) -> bool:
    return _NUMBER.fullmatch(value) is not None and float(value) > 0


def _is_radius(value: str) -> bool:
    return _NUMBER.fullmatch(value) is not None and float(value) >= 0


def _is_font_size(value: str) -> bool:
    return value.isdecimal() and int(value) > 0


def _one_of(*admitted: str) -> Callable[[str], bool]:
    return lambda value: value in admitted


def _any(value: str) -> bool:
    return True


# Each kind's style: the keys it reads, each with the values it admits, then the keys
# draw.io writes that the drawing does not depend on. A key in neither is refused.
_RECTANGLE = {
    "rounded": _one_of("1"), "absoluteArcSize": _one_of("1"), "arcSize": _is_radius,
    "fillColor": _is_paint, "strokeColor": _is_paint, "strokeWidth": _is_width,
}
_RECTANGLE_OPTIONAL = {"dashed": _one_of("0", "1"), "whiteSpace": _one_of("wrap", "nowrap"),
                       "html": _one_of("1")}
_DOT = {"fillColor": _is_colour, "strokeColor": _one_of("none")}
_DOT_OPTIONAL = {"whiteSpace": _one_of("wrap", "nowrap"), "html": _one_of("1")}
_LABEL = {
    "align": _one_of("left", "center", "right"), "fontSize": _is_font_size,
    "fontColor": _is_colour,
}
_LABEL_OPTIONAL = {
    "fontStyle": _one_of("0", "1"), "verticalAlign": _one_of("middle"),
    "whiteSpace": _one_of("nowrap"), "html": _one_of("1"), "fontFamily": _any,
}
_CONNECTOR = {"endArrow": _one_of("block", "none"), "strokeColor": _is_colour,
              "strokeWidth": _is_width}
_CONNECTOR_OPTIONAL = {"endFill": _one_of("1"), "startArrow": _one_of("block", "none"),
                       "startFill": _one_of("1"), "dashed": _one_of("0", "1"),
                       "html": _one_of("1")}


def _number(value: float) -> str:
    written = f"{value:.1f}"
    return "0.0" if written == "-0.0" else written


def _compact(value: float) -> str:
    """A whole number without its fraction, as a page's size and a radius are written."""
    return str(int(value)) if value == int(value) else f"{value:g}"


def _style(cell: ET.Element) -> tuple[list[str], dict[str, str]]:
    """A style's bare words and its `key=value` pairs, in the order written."""
    words: list[str] = []
    pairs: dict[str, str] = {}
    for part in cell.get("style", "").split(";"):
        if not part:
            continue
        key, equals, value = part.partition("=")
        if equals:
            pairs[key] = value
        else:
            words.append(key)
    return words, pairs


class _Drawing:
    """One source's elements, in the order of its cells, and what is wrong with it."""

    def __init__(self) -> None:
        self.elements: list[str] = []
        self.refusals: list[Refusal] = []

    def refuse(self, code: Code, where: str, detail: str) -> None:
        self.refusals.append(Refusal(code, where, detail))

    def admitted(self, where: str, pairs: Mapping[str, str],
                 required: Mapping[str, Callable[[str], bool]],
                 optional: Mapping[str, Callable[[str], bool]]) -> bool:
        """Whether a style states every key its kind reads, each with a value it admits,
        and no key the kind does not know."""
        clean = True
        for key, admits in required.items():
            if key not in pairs:
                self.refuse(Code.STYLE, where, f"its style states no `{key}`")
                clean = False
            elif not admits(pairs[key]):
                self.refuse(Code.STYLE, where, f"`{key}={pairs[key]}` is not a value it draws")
                clean = False
        for key, value in pairs.items():
            if key in required:
                continue
            if key not in optional:
                self.refuse(Code.STYLE, where, f"`{key}` is not a style key it draws")
                clean = False
            elif not optional[key](value):
                self.refuse(Code.STYLE, where, f"`{key}={value}` is not a value it draws")
                clean = False
        return clean

    def box(self, where: str, cell: ET.Element) -> tuple[float, float, float, float] | None:
        """A vertex's `x`, `y`, `width` and `height`."""
        geometry = cell.find("mxGeometry")
        stated = None if geometry is None else [geometry.get(key) for key in
                                                ("x", "y", "width", "height")]
        if stated is None or any(value is None or _NUMBER.fullmatch(value) is None
                                 for value in stated):
            self.refuse(Code.GEOMETRY, where, "it states no `x`, `y`, `width` and `height` as numbers")
            return None
        x, y, width, height = (float(value) for value in stated if value is not None)
        if width <= 0 or height <= 0:
            self.refuse(Code.GEOMETRY, where, "its width and height are not above zero")
            return None
        return x, y, width, height

    def unlabelled(self, where: str, cell: ET.Element) -> bool:
        if cell.get("value"):
            self.refuse(Code.VALUE, where, "a shape carries no text: a label is a cell of its own")
            return False
        return True

    def rectangle(self, where: str, cell: ET.Element, pairs: Mapping[str, str]) -> None:
        admitted = self.admitted(where, pairs, _RECTANGLE, _RECTANGLE_OPTIONAL)
        box = self.box(where, cell)
        if not (self.unlabelled(where, cell) and admitted and box):
            return
        x, y, width, height = box
        dash = f' stroke-dasharray="{DASH}"' if pairs.get("dashed") == "1" else ""
        self.elements.append(
            f'<rect x="{_number(x)}" y="{_number(y)}" width="{_number(width)}" '
            f'height="{_number(height)}" rx="{_compact(float(pairs["arcSize"]) / 2)}" '
            f'fill="{pairs["fillColor"]}" stroke="{pairs["strokeColor"]}" '
            f'stroke-width="{pairs["strokeWidth"]}"{dash}/>')

    def dot(self, where: str, cell: ET.Element, pairs: Mapping[str, str]) -> None:
        admitted = self.admitted(where, pairs, _DOT, _DOT_OPTIONAL)
        box = self.box(where, cell)
        if not (self.unlabelled(where, cell) and admitted and box):
            return
        x, y, width, height = box
        if width != height:
            self.refuse(Code.GEOMETRY, where, "an ellipse is drawn only as a circle: its width and height differ")
            return
        self.elements.append(
            f'<circle cx="{_number(x + width / 2)}" cy="{_number(y + height / 2)}" '
            f'r="{_number(width / 2)}" fill="{pairs["fillColor"]}"/>')

    def label(self, where: str, cell: ET.Element, pairs: Mapping[str, str]) -> None:
        admitted = self.admitted(where, pairs, _LABEL, _LABEL_OPTIONAL)
        box = self.box(where, cell)
        value = cell.get("value", "")
        if not value.strip():
            self.refuse(Code.VALUE, where, "a label states no text")
            return
        marked_up = pairs.get("html") == "1"
        if "\n" in value or (marked_up and "<" in value):
            self.refuse(Code.MARKUP, where, "a label is one line of plain text, with no markup")
            return
        if not (admitted and box):
            return
        x, y, width, height = box
        size = int(pairs["fontSize"])
        anchor, at = {"left": ("start", x), "center": ("middle", x + width / 2),
                      "right": ("end", x + width)}[pairs["align"]]
        weight = ' font-weight="bold"' if pairs.get("fontStyle") == "1" else ""
        # The text sits in the middle of its box: its baseline is half its size below
        # the middle, less the three units a line's descent takes.
        baseline = y + height / 2 + size / 2 - 3
        text = html.unescape(value) if marked_up else value
        self.elements.append(
            f'<text x="{_number(at)}" y="{_number(baseline)}" font-size="{size}"{weight} '
            f'text-anchor="{anchor}" fill="{pairs["fontColor"]}" '
            f'font-family="{FONT_FAMILY}">{html.escape(text)}</text>')

    def connector(self, where: str, cell: ET.Element, pairs: Mapping[str, str]) -> None:
        admitted = self.admitted(where, pairs, _CONNECTOR, _CONNECTOR_OPTIONAL)
        if cell.get("value"):
            self.refuse(Code.VALUE, where, "a connector carries no text: a label is a cell of its own")
            admitted = False
        if cell.get("source") is not None or cell.get("target") is not None:
            self.refuse(Code.CONNECTED, where,
                        "it is attached to a shape: a connector states its own points")
            admitted = False
        points = self.points(where, cell)
        at_end = pairs.get("endArrow") == "block"
        at_start = pairs.get("startArrow") == "block"
        if points and not _room_for_heads(points, at_start, at_end):
            self.refuse(Code.HEAD, where, "a segment that ends in an arrowhead is longer than the "
                                          f"head, {_compact(HEAD_LENGTH)}, or than both it carries")
            admitted = False
        if not (admitted and points):
            return
        stroke, width = pairs["strokeColor"], pairs["strokeWidth"]
        dash = f' stroke-dasharray="{DASH}"' if pairs.get("dashed") == "1" else ""
        if not (at_end or at_start):
            if len(points) == 2:
                (x1, y1), (x2, y2) = points
                self.elements.append(
                    f'<line x1="{_number(x1)}" y1="{_number(y1)}" x2="{_number(x2)}" '
                    f'y2="{_number(y2)}" stroke="{stroke}" stroke-width="{width}"{dash}/>')
            else:
                self.elements.append(_polyline(points, stroke, width, dash))
            return
        line = list(points)
        heads = []
        if at_end:
            line[-1], head = _head(points[-2], points[-1])
            heads.append(head)
        if at_start:
            line[0], head = _head(points[1], points[0])
            heads.append(head)
        self.elements.append(_polyline(line, stroke, width, dash) + "".join(
            f'<polygon points="{_points(head)}" fill="{stroke}"/>' for head in heads))

    def points(self, where: str, cell: ET.Element) -> list[tuple[float, float]] | None:
        """A connector's points: its source point, its waypoints, its target point."""
        geometry = cell.find("mxGeometry")
        found: list[ET.Element | None] = []
        if geometry is not None:
            found.append(geometry.find("mxPoint[@as='sourcePoint']"))
            waypoints = geometry.find("Array[@as='points']")
            found.extend(waypoints.findall("mxPoint") if waypoints is not None else [])
            found.append(geometry.find("mxPoint[@as='targetPoint']"))
        points: list[tuple[float, float]] = []
        for point in found:
            x, y = (None, None) if point is None else (point.get("x"), point.get("y"))
            if x is None or y is None or not (_NUMBER.fullmatch(x) and _NUMBER.fullmatch(y)):
                self.refuse(Code.POINTS, where,
                            "it states no source point and target point, each with `x` and `y`")
                return None
            points.append((float(x), float(y)))
        return points


def _room_for_heads(points: list[tuple[float, float]], at_start: bool, at_end: bool) -> bool:
    """Whether each segment that ends in a head is longer than the heads it carries."""
    first = math.dist(points[0], points[1])
    last = math.dist(points[-2], points[-1])
    if len(points) == 2:
        return last > HEAD_LENGTH * (at_start + at_end)
    return (not at_start or first > HEAD_LENGTH) and (not at_end or last > HEAD_LENGTH)


def _head(before: tuple[float, float], tip: tuple[float, float],
          ) -> tuple[tuple[float, float], list[tuple[float, float]]]:
    """Where a line stops for the head at `tip`, pointing away from `before`, and the
    head's three corners."""
    length = math.dist(before, tip)
    along_x, along_y = (tip[0] - before[0]) / length, (tip[1] - before[1]) / length
    stop = (tip[0] - HEAD_LENGTH * along_x, tip[1] - HEAD_LENGTH * along_y)
    return stop, [tip,
                  (stop[0] - HEAD_HALF_WIDTH * along_y, stop[1] + HEAD_HALF_WIDTH * along_x),
                  (stop[0] + HEAD_HALF_WIDTH * along_y, stop[1] - HEAD_HALF_WIDTH * along_x)]


def _points(points: list[tuple[float, float]]) -> str:
    return " ".join(f"{_number(x)},{_number(y)}" for x, y in points)


def _polyline(points: list[tuple[float, float]], stroke: str, width: str, dash: str) -> str:
    return (f'<polyline points="{_points(points)}" fill="none" stroke="{stroke}" '
            f'stroke-width="{width}"{dash}/>')


def render(source: bytes) -> str:
    """The SVG a source draws, or `Refused` naming every problem in it."""
    drawing = _Drawing()
    try:
        root = ET.fromstring(source)
    except ET.ParseError as error:
        raise Refused((Refusal(Code.NOT_XML, "the file", str(error)),)) from None
    if root.tag != "mxfile":
        raise Refused((Refusal(Code.NOT_A_SOURCE, "the file",
                               f"its root is `{root.tag}`, not `mxfile`"),))
    pages = root.findall("diagram")
    if len(pages) != 1:
        raise Refused((Refusal(Code.PAGES, "the file",
                               f"it holds {len(pages)} pages, and one is drawn"),))
    page = pages[0]
    model = page.find("mxGraphModel")
    if model is None:
        raise Refused((Refusal(Code.COMPRESSED, "the page",
                               "it holds no `mxGraphModel`: save the file uncompressed"),))

    name = (page.get("name") or "").strip()
    if not name:
        drawing.refuse(Code.NO_NAME, "the page", "it has no name, which describes the drawing to a reader who cannot see it")
    size = [model.get("pageWidth"), model.get("pageHeight")]
    if any(value is None or _NUMBER.fullmatch(value) is None or float(value) <= 0
           for value in size):
        drawing.refuse(Code.PAGE_SIZE, "the page", "it states no `pageWidth` and `pageHeight` above zero")
        width = height = ""
    else:
        width, height = (_compact(float(value)) for value in size if value is not None)

    cells = [cell for cell in model.iter("mxCell")]
    roots = [cell for cell in cells if cell.get("parent") is None]
    layers = [cell for cell in cells if cell.get("parent") is not None
              and cell.get("parent") in {root_cell.get("id") for root_cell in roots}]
    if len(roots) != 1 or len(layers) != 1:
        drawing.refuse(Code.LAYERS, "the page", "it holds one root cell and one layer, and no other")
    layer = layers[0].get("id") if layers else None
    for cell in cells:
        if cell in roots or cell in layers:
            continue
        where = f"cell {cell.get('id')}"
        if cell.get("parent") != layer:
            drawing.refuse(Code.PARENT, where, "it sits in a group or another layer, and every cell sits on the one layer")
            continue
        words, pairs = _style(cell)
        if cell.get("edge") == "1":
            if words:
                drawing.refuse(Code.KIND, where, f"`{words[0]}` is not a connector it draws")
            else:
                drawing.connector(where, cell, pairs)
        elif cell.get("vertex") != "1":
            drawing.refuse(Code.KIND, where, "it is neither a shape nor a connector")
        elif words == ["text"]:
            drawing.label(where, cell, pairs)
        elif words == ["ellipse"]:
            drawing.dot(where, cell, pairs)
        elif not words:
            drawing.rectangle(where, cell, pairs)
        else:
            drawing.refuse(Code.KIND, where, f"`{';'.join(words)}` is not a shape it draws")

    if drawing.refusals:
        raise Refused(tuple(drawing.refusals))
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(name)}">',
        f'<rect width="{width}" height="{height}" fill="{BACKGROUND}"/>',
        *drawing.elements,
        "</svg>",
    ]
    return "\n".join(lines) + "\n"
