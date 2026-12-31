---
tags: [engineering, generated-code]
---

# Generated code

What is written and what is generated from it, when generated code is reused and when it
is made again, where a generator runs, and what may depend on one. The case these rules
serve most is a service's API, whose classes and clients are generated from its
specification ([Implementation, "A service's specification is its API contract"](implementation.md#a-services-specification-is-its-api-contract)).

## One source is written, and the rest is generated or tested against it

For each thing a system states, one form is written by hand: a service's API
specification, a message schema, a table of codes. Every other form is generated from it,
or is held to it by a test. What a generator cannot express is written beside the
generated code, in a file of its own that uses it, never in the generated file.

A form that is written by hand although it could be generated is listed where the
generator is configured, so the list says what is still stated twice.

## Generated code comes from the build and is never committed

The build produces generated code, and version control ignores it. Committed, it would
rewrite many lines in review for each line edited in its source, and a reviewer could not
tell an edit from a regeneration.

The artifact carries it: a package that is built holds its generated files, so whoever
installs the package needs no generator.

## Generated code is reused until an input changes

A folder of generated code records two digests:

- **of its inputs**: everything that determines the output, which is the source, the
  generator's exact version, the settings it is given, and the build's own files that
  drive it. The digest is computed from those files, never written by hand.
- **of its output**: the generated files themselves.

Whatever is about to use the code — a build, an environment's setup, a test run —
compares both first. Where both match, nothing runs. Where either differs, the folder is
replaced, from a cache under the same input digest or by generating it. An edit to the
source therefore reaches every test that depends on it, and a hand edit of a generated
file is replaced rather than kept.

## A generator is pinned

A generator is pinned to an exact version, by digest where it is downloaded, together
with whatever it needs to run. Its output is part of the artifact, so another version of
it is another input.

## A generator runs in the build and never ships

A generator runs where artifacts are built. No service generates code as it starts or
runs, and no image holds a generator or a runtime only a generator needs. Generation comes
before an image is built and is no step of it.

## Nothing depends on the generator

A service, a client or a library uses what a generator writes, and depends on neither the
generator nor the tool that drives it, its tests included. What they share is files: the
source the generator reads and the folder it writes. A service can then be built from
those files wherever they come from, and written in another language than the tool.

An orders service, for example, keeps `openapi.json` in its package. The build writes
`generated/` beside it, with the classes its handlers take, and writes a client into
another package. An edit to the specification changes the input digest, so the next test run
makes both folders again. The service's image is built from its package, and holds the
specification and the classes and no generator.
