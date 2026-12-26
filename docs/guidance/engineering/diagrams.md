---
tags: [engineering, diagrams]
---

# Diagrams

What holds a diagram to what it draws, where its source and export live, the form its
export takes, and what a diagram draws and how it labels it.

## A diagram is held to code only when generated

A diagram is held to code only when it is generated deterministically from a
well-structured source. Otherwise it is documentation, maintained by review like the
prose around it: no check holds its boxes to the modules or files it draws, since
nothing derives one from the other.

## Source beside export

Keep a diagram's editable source beside its export, and embed the export in the
document that explains it. The export holds the drawing alone and carries no copy of
its source: a second copy can disagree with the first, and it repeats every change in
review.

## An export draws shapes and text

A diagram's export is an SVG that draws its shapes as shapes and its text as text. It
embeds no raster image, no font, and no markup that an image viewer does not render, so
it reads the same wherever its document is read, a search finds its labels, and a
changed label is a changed line in review.

An export is as large as what it draws. One many times the size of its source carries a
picture of the drawing in place of the drawing.

A screenshot or a photograph that a document shows is not a diagram, and this rule does
not reach it.

## A diagram draws what its subject depends on

A diagram of a system draws the system, what it calls, and what calls it, as the system
knows them. A party the system names in its code or configuration is drawn by name. A
caller it admits without naming, by a configured key or a role, is drawn as that role:
the diagram of a signing service shows an admitted caller, not the application that
calls it today. Naming that application states a coupling the system does not have, and
is wrong once a second caller arrives.

A diagram of several systems together draws each by name; this rule is about one
system's own diagram.

## A label says what is held and what crosses

A store is labelled with what it holds, and an arrow with what crosses it, in the terms
of the document the diagram sits in. The name of a module, a class or a table is a label
only where that document defines it. "Prepared writes and deadlines" tells a reader what
a database keeps; the name of the component that writes them does not.
