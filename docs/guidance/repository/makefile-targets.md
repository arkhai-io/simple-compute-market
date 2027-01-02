---
tags: [repository, packaging]
---

# Makefile targets

Where a target goes in the root `Makefile`, and where its name is declared.

## Targets are grouped by action

A target added to the root `Makefile` goes beside the targets that do the same thing, not
beside the others of the feature it serves: a `dist-*` target among the `dist-*` targets,
a `test-*` target among the `test-*` targets, a `check-*` target among the `check-*`
targets, and so with each other action. A feature that adds a wheel, a check and a test
adds one target to each of three groups. A variable a recipe reads goes beside the
target that reads it, or beside the first of several.

## A target that names no file is declared in the block of its action

The `.PHONY` declarations are one block at the top of the `Makefile`, one group for each
action, its names in alphabetical order. A new target's name joins its group there. The
one declaration outside the block is of the targets that exist only where the change
workflow is installed, beside them.
