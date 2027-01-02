---
tags: [repository, diagrams]
---

# Diagrams

How this repository draws its diagrams, beside the shared rule on diagrams,
[`diagrams.md`](../engineering/diagrams.md).

## Drawn in draw.io

This repository's diagrams are drawn in draw.io: a diagram's `.drawio` source sits
beside its `.svg` export
([`diagrams.md`, "Source beside export"](../engineering/diagrams.md#source-beside-export)).

## The export is rendered from the source

A diagram's `.svg` export is rendered from its `.drawio` source by the renderer in
[`tools/drawio-svg/`](../../../tools/drawio-svg/README.md), and never drawn or edited
by hand: `make diagrams` renders every export, and `make check-diagrams` fails where
a committed export is missing or is not what its source renders. The renderer writes
the form the shared rule asks of an export
([`diagrams.md`, "An export draws shapes and text"](../engineering/diagrams.md#an-export-draws-shapes-and-text)),
with no copy of the source in it, and the same source renders to the same bytes on
any machine.

draw.io's own export is not used: it sets each label as HTML in a `foreignObject`,
which an image viewer does not render, and the shared rule rules that out.

## What a source may hold

A source holds what the renderer draws, and the renderer refuses anything else,
naming it, so nothing in a source is silently left out of its export
([`tools/drawio-svg/README.md`, "The source it draws"](../../../tools/drawio-svg/README.md#the-source-it-draws)):

- four kinds of cell, all on one layer: a rounded rectangle, a dot, a label and a
  connector;
- a label as a cell of its own, one line of plain text. A box's title and each line
  under it are separate labels placed over the box, and a shape or a connector
  carries no text;
- a connector with its own points, attached to no shape, with an arrowhead at its
  end, its start, both or neither;
- data on a cell, kept as draw.io keeps it, which changes nothing in the export:
  a label may say which box or connector it is a line of, and a connector which
  boxes it joins, and the renderer reads the graph they state;
- the page's name as the sentence that describes the drawing, which becomes the
  export's accessible description. The Markdown image that embeds the export
  carries the same sentence as its alternative text.

A diagram edited in draw.io is saved uncompressed and brought to this form before
its export is rendered. The diagrams inside an archived change are records: they
are not rendered again, and `make check-diagrams` does not read them, nor the
renderer's own test vectors, which its tests hold.
