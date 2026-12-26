# drawio-svg

Renders a draw.io source to the SVG that is its export. The export draws the
source's shapes as shapes and its text as text, holds the drawing alone, and is a
function of the source's bytes: the same source renders to the same bytes on any
machine, so a check can hold a committed export to its source.

The component (distribution `arkhai-drawio-svg`, import `drawio_svg`) depends on the
standard library alone, Python 3.10 or later, and starts no process. This README is
its interface: the sources it draws, the export it writes, the graph a source's
data states, its commands and refusals, and the test vectors that hold a renderer
to all of them, in Python or in any other language.

## The source it draws

A source is a draw.io file saved uncompressed: an `mxfile` holding one `diagram`,
whose `mxGraphModel` states `pageWidth` and `pageHeight`. The page's `name` is the
sentence that describes the drawing to a reader who cannot see it. The model holds
one root cell and one layer, and every other cell sits on that layer: no group, no
second layer.

A cell is one of four kinds. Coordinates are the page's, in its units, from its top
left corner.

| Kind | Cell | Style it reads |
|---|---|---|
| Rectangle | A vertex whose style names no shape | `rounded=1`, `absoluteArcSize=1`, `arcSize` (twice the corner's radius), `fillColor`, `strokeColor`, `strokeWidth`; `dashed` |
| Dot | A vertex whose style begins `ellipse`, as wide as it is high | `fillColor`, `strokeColor=none` |
| Label | A vertex whose style begins `text` | `align` (`left`, `center` or `right`), `fontSize`, `fontColor`; `fontStyle` (`1` is bold), `html` |
| Connector | An edge | `endArrow` (`block` or `none`), `strokeColor`, `strokeWidth`; `startArrow` (`block` or `none`), `dashed` |

- A colour is `#` and six hex digits; a rectangle's fill and stroke may also be
  `none`.
- A shape and a connector carry no text. A label is a cell of its own: one line of
  plain text, with no line break. Where its style states `html=1`, its value is
  markup as draw.io keeps it: it holds no element, and its character entities are
  read once. Otherwise its value is the text as written, a `<` included.
- A connector states its own points, a source point, a target point and any
  waypoints between, and is attached to no shape. It may carry an arrowhead at
  its end, at its start, or at both; a segment that ends in a head is longer than
  the head, and a connector of one segment with a head at each end is longer than
  both.
- draw.io writes further keys the drawing does not depend on, and they are read and
  set aside: `whiteSpace`, `html`, `verticalAlign=middle`, `fontFamily`,
  `endFill=1` and `startFill=1`. A key outside both lists is refused, as is a value a key does not
  admit, so nothing a source states is silently left undrawn.

## Data, and the graph it states

A cell may carry data, as draw.io keeps it: the cell sits inside an `object` or
`UserObject` element that holds the cell's `id`, its text as `label`, and the data
as further attributes. The cell is drawn as any other, and its data changes nothing
in the export. Three attributes state a graph, each naming a cell by its `id`:

| On | Attribute | Says |
|---|---|---|
| A label | `of` | The label is a line of the text of that rectangle or connector; or, naming a label that begins a line, it continues that line |
| A connector | `from`, `to` | The connector joins those two rectangles; both are stated, or neither |

The graph a source states is its boxes and its edges. A box is a rectangle that a
label's `of` or a connector's `from` or `to` names, with its lines: the labels that
name it, from the top down and then from the left, each followed after a space by
the labels that continue it, so a line too long to draw on one is still one line. An
edge is a connector that
states `from` and `to`, with its lines, in the order of the source's cells. A
rectangle nothing names is drawing alone, as is a label or connector stating none
of the three. Any other attribute is the author's own and is not read.

Layout is no part of the graph, so a drawing is rearranged freely, and whoever
holds a drawing to a model compares the graph with what the model expects.

## The export it writes

One `svg` element, as wide and as high as the page, with `role="img"` and the page's
name as its `aria-label`, holding one element to a line, in the order of the
source's cells:

- a white `rect` the size of the page;
- for a rectangle, a `rect` whose `rx` is half its `arcSize`, with `stroke-dasharray`
  `6 3` where it is dashed;
- for a dot, a `circle`;
- for a label, a `text` anchored at the side its `align` names, its baseline placed
  so the line sits in the middle of the label's box, in one sans-serif font stack
  whatever family the source names, since no font is embedded;
- for a connector with no head, a `line`, or a `polyline` where it has waypoints;
- for a connector with a head, a `polyline` that stops where each head begins, then
  a filled `polygon` for each head, the end's before the start's. A head is 9 long
  and 10 wide and points along its segment, whatever the segment's direction.

Coordinates are written to one decimal place. The export embeds no image, no font,
no `foreignObject` and no copy of its source.

## Commands

```sh
python -m drawio_svg render <source>...   # write each source's export beside it
python -m drawio_svg check <source>...    # fail where an export is not what its source draws
python -m drawio_svg graph <source>       # print the graph the source's data states, as JSON
```

An export sits beside its source under the same name, with the suffix `.svg`.
Each command reads every source it is given before it reports. It exits 0 with one
line beginning `OK:` on stdout, or 1 with every problem on stderr, one to a line
beginning `REFUSED:` and naming the file, then the cell or part of the file, the
code and what is wrong. `render` writes nothing when any source is refused. `check`
writes nothing at all, and also reports an export that is `missing` or `differs`.

`graph` prints one object on stdout, `{"boxes": {<id>: [<line>, ...]}, "edges":
[{"from": <id>, "to": <id>, "lines": [<line>, ...]}]}`, and refuses a source as the
others do, printing nothing.

As a library, `render(source: bytes) -> str` returns the export and
`graph(source: bytes) -> Graph` the graph, a `Graph` of `boxes` and `edges`, each
`Edge` its `start`, `end` and `lines`. Either raises `Refused`, whose `refusals` hold
each problem's `code`, `where` and `detail`.

## Refusals

A code is stable; the words beside it are not.

| Code | The source |
|---|---|
| `not-xml` | Is not well-formed XML |
| `not-a-source` | Has a root other than `mxfile` |
| `pages` | Holds no page, or more than one |
| `compressed` | Holds its page compressed, with no `mxGraphModel` to read |
| `page-size` | States no `pageWidth` and `pageHeight` above zero |
| `no-name` | Has a page with no name |
| `layers` | Holds anything but one root cell and one layer |
| `parent` | Has a cell in a group or on another layer |
| `kind` | Has a cell that is none of the four kinds, or a data element wrapping no cell |
| `style` | Has a cell whose style lacks a key its kind reads, gives one a value it does not admit, or states a key it does not know |
| `geometry` | Has a shape with no position and size, a size not above zero, or an ellipse that is no circle |
| `value` | Has text in a shape or a connector, or a label with none |
| `markup` | Has a label holding a line break, or an element where its style states `html=1` |
| `connected` | Has a connector attached to a shape |
| `data` | Has `of` on a cell that is no label, or naming no rectangle, connector or label that begins a line, or `from` and `to` on a cell that is no connector, stated singly, or naming no rectangle |
| `points` | Has a connector with no source point and target point |
| `head` | Has a segment that ends in an arrowhead and is no longer than the head, or than both heads it carries |

## Test vectors

`drawio_svg/vectors/`, package data the built wheel ships, read through
`importlib.resources`. `manifest.json` names every case:

- `rendered`: a `source` and the `export` it renders to, byte for byte, and for a
  source that states one, the `graph` it states. Between them
  the cases draw every kind of cell, each alignment, arrows along each axis and
  aslant, with a head at either end or both, and the dashed and bold forms.
- `refused`: a `source` and its `refusals`, each a `code` and a `where`, in the
  order found. Every code has a case, and one case holds several problems at once.

A renderer in another language conforms when it renders every `rendered` source to
its export's bytes, reads each stated `graph`, and refuses every `refused` source
with the same codes and places.

## Development

```sh
make test     # the type check, the unit tests, and the external-process integration tests
make build    # the wheel, its vectors inside it, into dist/
```
