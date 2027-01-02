"""Sources built for one test each: a page around the cells a test states."""

from __future__ import annotations

RECTANGLE = ("rounded=1;absoluteArcSize=1;arcSize=6;whiteSpace=wrap;html=1;fillColor=#ffffff;"
             "strokeColor=#2f3350;strokeWidth=1.4;")
LABEL = ("text;html=1;align=center;verticalAlign=middle;whiteSpace=nowrap;fontSize=12;"
         "fontColor=#1f2340;fontStyle=0;fontFamily=Helvetica;")
ARROW = "endArrow=block;endFill=1;strokeColor=#2f3350;strokeWidth=1.6;html=1;"


def page(*cells: str, name: str = "A drawing") -> bytes:
    """A source of one page, 320 by 200, holding `cells` on its one layer."""
    return (f'<mxfile><diagram id="page" name="{name}">'
            '<mxGraphModel pageWidth="320" pageHeight="200"><root>'
            '<mxCell id="0"/><mxCell id="1" parent="0"/>'
            f'{"".join(cells)}</root></mxGraphModel></diagram></mxfile>').encode()


def rectangle(cell: int, x: float, y: float, width: float, height: float,
              style: str = RECTANGLE) -> str:
    return (f'<mxCell id="{cell}" value="" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry"/>'
            '</mxCell>')


def label(cell: int, text: str, x: float, y: float, width: float, height: float,
          style: str = LABEL) -> str:
    return (f'<mxCell id="{cell}" value="{text}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry"/>'
            '</mxCell>')


def arrow(cell: int, *points: tuple[float, float], style: str = ARROW) -> str:
    (from_x, from_y), (to_x, to_y) = points[0], points[-1]
    between = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points[1:-1])
    waypoints = f'<Array as="points">{between}</Array>' if between else ""
    return (f'<mxCell id="{cell}" value="" style="{style}" edge="1" parent="1">'
            '<mxGeometry relative="1" as="geometry">'
            f'<mxPoint x="{from_x}" y="{from_y}" as="sourcePoint"/>'
            f'<mxPoint x="{to_x}" y="{to_y}" as="targetPoint"/>{waypoints}'
            '</mxGeometry></mxCell>')
