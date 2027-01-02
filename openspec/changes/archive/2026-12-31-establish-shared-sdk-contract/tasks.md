# Tasks

## Readiness

Planned 2026-12-28 against D8 to D24, and amended 2026-12-29 against `design.md` (D8 to D32), as
design review 73's triage left it (`reviews/73-design.triage.md`). The change lands on `dev`.

- Sections 1–4 are round 1 of the earlier design (D1–D7); "What round 1 left" below says what
  became of their output. Sections 5–10 are the shared parts and the registry.
- The amendment added sections 10a–10c: the build tool, this repository's move onto it, and the
  registry's classes. The nine sections that were 10a–10i became 10d–10l.
- No change in `Depends on` gated implementation, and no task writes a protected path.
- No task prescribes the open questions: the class cases as data, an `operationId` in another
  case, the TypeScript code written for a service, and where specifications and packages other
  than the tool are published. New packages join the release declaration as every internal
  package does, and nothing is published.

## What round 1 left

Round 1's triage (reviews 06 to 09) returned the change to design, which replaced D1 to D7.
Of what sections 1 to 4 record as done:

- **Already deleted at that triage**: section 1's captured baseline, its capture script and
  their tests.
- **Deleted by task 8.5**: the contract bundle, its manifest and its READMEs, the templates,
  the validator with its Make targets, the coverage inventory, and the committed test
  bindings.
- **Kept**: the pinned generator, its installer and the shared download code
  (`openapi-generator-pins.toml`, `install_openapi_generator.py`, `pinned_artifacts.py`), in
  `scripts/` until section 10b, whose build tool has them; and the refusal tests, which move
  onto the generated client (task 10.3).
- **Kept until the last service had switched**: the route reader, extended into the
  comparison of D14 (tasks 8.3 and 10l.4).

From the baseline's deletion until section 9, no test held a successful answer of the registry
to a schema. The answer check does from section 9 on (D16).

## 1. The release baseline and the operations' identities

Correction, 2026-12-28: this section's output was deleted at round 1's triage, and no later
task uses it ("What round 1 left" above). It captured the released registry's identities and wire
answers for the four discovery reads (D2, D5).

- [x] 1.1 Find the newest marketplace release, and record its tag and commit in the baseline's
  `README.md` (D5).

  Done: `marketplace-v0.5.0`, commit `9f5eb034f55d53782dc4fa7c9458027690ca85fc`.
- [x] 1.2 Write `capture_discovery_baseline.py` in `scripts/` (D5). In a worktree of the release
  it builds the released registry in process, and records each read's method, path, signed
  operation and served `operationId`, and raw exchanges covering the descriptor, the filter
  specification, searches and details. It signs with test signers and refuses to write over an
  existing capture.

  Done, with `--check` to compare a new capture with the written one. It signed with the
  release's `market_identity` directly, since the release's suite signs only through pytest
  fixtures.
- [x] 1.3 Run the capture, and commit `operations.json` and `exchanges.json` with the README's
  provenance (D5). A second run reproduces them, but for the values the README names as varying.

  Done: `--check` over the same release passed. All four routes were in the served document, so
  each has a released `operationId`. Only `Market-Request-ID` and `Signature` varied.
- [x] 1.4 Verification: `make test-release-tooling` over `test_capture_discovery_baseline.py`, and
  `change-workflow run pre-commit`.

  End-to-end: none exercises the capture, and none is owed. It reads a released tag in
  process.

  Done: both pass. Production modules are unchanged. End-to-end: none,
  confirmed. Owed by validation: nothing.

## 2. The discovery bundle and its checks

Correction, 2026-12-28: D10 to D17 replace this section's bundle and checks. Task 8.5
deletes them, and section 9 writes the registry's whole specification. The section delivered an
OpenAPI 3.1 bundle of the four reads, with its declarations, manifest and validator (D1, D2, D4).

- [x] 2.1 Author `openapi.json` for the four reads in their released HTTP forms (D1, D2): the
  released `operationId`s, the search's parameters with filters named at runtime, `listing_id` as
  one path segment, response schemas strict about required fields and open to domain fields, and
  the released refusals.

  Done. The runtime filters are one free-form query parameter, `filters`, so the document names
  none. Outside the plan's files: `test_discovery_contract_refusals.py`, application integration
  over the unchanged registry with raw signed requests, on SQLite and PostgreSQL. It covered
  every declared status but 500 and 503, and not the 401 for an account certificate or the 409
  for a request still running.
- [x] 2.2 Declare each operation's `x-scm-operation` as D4 settles it: the descriptor public;
  the other three signed, admitting the read roles, re-running an exact retry and naming the
  credential policy `registry.read-key`; and `listing.get` alone binding a resource,
  `listing_id`.

  Done: unit tests asserted every field, and each identity against the capture.
- [x] 2.3 Write `manifest.json` (D1, D2): the versions, the identity profiles, the Python method
  names, and each file's sha256 with the bundle's digest.

  Done, with `make refresh-sdk-contract` to rewrite the digests after an edit.
- [x] 2.4 Write the bundle's README for an independent client implementer (D1–D4): the layout,
  every `x-scm-operation` field, the read-key policy, the evaluation order, the method names,
  runtime filters, what identifies a publication across marketplaces, and the versioning rule.

  Done. It also stated what the plan's list omits and the registry does: the request-ID check
  between the role and the read key, `strict.<filter>`, and a filter's `requires`.
- [x] 2.5 Write the validator, `sdk_contract.py validate` (D1, D2, D4). It checks the OpenAPI 3.1
  structure with an established library, and refuses, naming the operation and the field, an
  incomplete, contradictory or unknown declaration, a duplicate or colliding name, and a manifest
  that disagrees with the files.

  Done: a unit test for each refusal. A field given twice in one object is refused too.
- [x] 2.6 Add `make check-sdk-contract`, which runs the validator over the committed bundle.

  Done: it passes, and exits 1 naming the operation over a copy with a declaration removed.
- [x] 2.7 Verification: `make test-release-tooling` over `test_sdk_contract.py`,
  `make test-deployment-packaging`, `make check-sdk-contract` and
  `change-workflow run pre-commit`.

  End-to-end: none exercises the bundle's checks, and none is owed. They read
  committed files.

  Done: all pass, `test_sdk_contract.py` with 71 unit tests, and
  `test_discovery_contract_refusals.py` on both databases. Production modules are unchanged.
  End-to-end: none, confirmed. Owed by validation: nothing.

  The released registry answers 422 for `limit` or `offset` out of range, which no task names;
  the document declared it.

## 3. The coverage inventory

Correction, 2026-12-28: there is no coverage inventory in the reviewed design. Task 8.5
deletes it, and task 8.3 keeps its route reader. The section classified every route the market's
applications serve, checked against what each mounts (D6).

- [x] 3.1 Write `coverage.json` (D6): one row per method and path of each application that serves
  HTTP, with its signed operation, optional configuration, consumers and status for each binding.
  Only an internal route is `excluded`; the four discovery reads are `supported` for Python, and
  every other public route is `pending`.

  Done: 344 rows over six applications: 4 `supported`, 297 `pending`, 43 `excluded`. Internal was
  read as a documentation page, or a route mounted only for tests and local stacks; admin, health
  and service-to-service routes counted as public. The lane doubles and the API-credit sample
  application are not deployed market services, and had no rows.
- [x] 3.2 Write the route enumeration in `sdk_coverage.py` (D6): each application's mounted
  methods and paths in each optional configuration, read in its own project environment.

  Done. An external-process test covered the registry alone, with RFQs on and off; the check
  itself read the other applications. The API-credit service's operations were read from its
  route contracts, not its admission, since it signs nothing without its site configuration.
- [x] 3.3 Write the check (D6). It fails, naming the application, method and path, on an
  unclassified route, a row naming no route, a public route marked `excluded`, and a bundle that
  disagrees with a row's status.

  Done, with a unit test for each refusal. It also refused a route with two rows, a misstated or
  malformed row, and a `supported` row no contract describes.
- [x] 3.4 Add `make check-sdk-coverage` to `check-sdk-contract`.

  Done: it passes over the committed inventory and the real applications.
- [x] 3.5 Verification: `make test-release-tooling` over `test_sdk_coverage.py`,
  `make check-sdk-contract` and `change-workflow run pre-commit`.

  End-to-end: none exercises the inventory, and none is owed. It reads the
  applications in process.

  Done: all pass, `test_sdk_coverage.py` with 26 unit tests and the external-process test.
  End-to-end: none, confirmed. Owed by validation: nothing.

## 4. The pinned generator and reproducible bindings

Correction, 2026-12-28: the pins and the installer stay. Generated code is no longer
committed and templates are stock (D12, D13), so section 6 replaces the rest and task 8.5
deletes it. The section delivered a pinned OpenAPI Generator, run offline to produce the FastAPI
and Python bindings from the bundle alone (D1, D3, D7).

- [x] 4.1 Pin OpenAPI Generator 7.29.0's CLI artifact and a Java runtime it supports in
  `openapi-generator-pins.toml` (D3), each by URL and a sha256 taken from a download.
  `install_openapi_generator.py` verifies each artifact before it unpacks or runs anything,
  installs under the user's cache, and does nothing when a verified install is present.

  Done: the generator's jar, and a Temurin 21.0.13.1+2 runtime for Linux and macOS on x64 and
  arm64, one artifact per platform. The unpacked runtime is verified against a recorded digest on
  each use, so an altered install is refused. `platform_name` and the verified download moved out
  of `install_gitleaks.py` into `pinned_artifacts.py`, which both installers use. `install` was
  run against the real artifacts on Linux x64 alone.
- [x] 4.2 Write the local templates and configurations (D3): a client whose operations build
  request descriptors for a native transport; models that keep unknown fields, exact integers,
  and absent apart from null; server route, admission and handler declarations; and each tree's
  provenance.

  Done. The models did not check a field's `pattern`, a list's uniqueness, or a rule relating one
  field to another. Outside the plan's files: `test_discovery_bindings.py` exercised the generated
  operations and routes over stand-ins.
- [x] 4.3 Write `sdk_contract.py generate` (D3, D1): validate first, generate twice offline into
  an empty tree, require byte-identical trees, and only then replace the committed ones.
  `check-bindings` regenerates and names each file that differs, is missing or is extra.

  Done: `make check-sdk-bindings` passes with the real generator, once with no network.
- [x] 4.4 Generate and commit both trees, declaring and locking in `core/registry`'s dev group
  each distribution they import that the group lacks.

  Done: they import `pydantic` and `fastapi` alone, so the dev group and lock are unchanged.
- [x] 4.5 Show that generation reads no handler (D2): the generator's inputs are the bundle, the
  templates and the configurations alone.

  Done: a unit test holds the generator's directory and command to those inputs.
- [x] 4.6 Add `check-sdk-bindings` to `check-sdk-contract`. Verification:
  `make test-release-tooling` over `test_install_openapi_generator.py` and `test_sdk_contract.py`,
  `make check-sdk-contract` and `change-workflow run pre-commit`.

  End-to-end: none exercises generation, and none is owed.

  Done: all pass, and `make lock` leaves the tree clean: `test_install_openapi_generator.py` 15
  unit tests, `test_sdk_contract.py` 82, `test_discovery_bindings.py` 17.
  End-to-end: none, confirmed. Owed by validation: nothing.

## 5. Admission and routes read from a specification

Replanned against the reviewed design. Delivers the reader of a service's specification,
the routes and the one route table built from it, and the signed resource derived from a
template: D9, D11, D22 and D24, and D20's first three rows.

- [x] 5.1 Derive a signed resource from its template with one function in `kit/identity`
  (D11): the three runtime expressions, `percent_encode`, and the rules for body, path and
  query values and for the finished resource. A refusal names the field. Record the rules
  as `signed_resources.json`, one case for each boundary, shipped in the package, since other
  packages' tests and another language's client replay it. Hold the function to
  `quote(value, safe="")` over the characters pool names may hold.

  Done: `resource_templates.py` and `signed_resources.json`, read through
  `market_identity.fixtures.resources`. Beyond the plan's boundaries the examples settle that a
  body pointer is RFC 6901's, a list's index included, that a query's `+` is a space, and that
  half a surrogate pair is refused.
- [x] 5.2 Read a specification (D9, D11, D22): `x-scm-service`, with its version, profiles
  and conditions; each `x-scm-operation`; each operation's security; each path. Refuse,
  naming the operation and the field, a missing, unknown or contradictory declaration, an
  unknown extension version, an undeclared condition, a condition no operation names, a
  conditional operation with no 404, a path segment that is neither literal nor one
  parameter, and a trailing slash. The reader uses no generator and no OpenAPI library.

  Done: `specification.py`, with a unit test for each refusal. The reader also refuses a
  template reading a path, query or body value the operation does not take, an `operationId`
  given twice, and a key no security scheme declares. A handler's return is answered with the
  lowest success status the specification declares.
- [x] 5.3 Build a service's routes from the specification, its `HANDLERS` and its
  `conditions` (D9, D22). Refuse startup, naming the operation, the condition or both paths,
  for each mismatch the requirement lists. A handler is required whether or not its
  operation's condition holds, and two contributions naming a handler for one operation are
  refused. A literal segment decides before a parameter. An operation whose condition does
  not hold is in neither the routes nor the table.

  Done: `ServiceRoutes` in `service_routes.py`, with a unit test for each refusal and both
  declaration orders of overlapping paths. Startup also refuses two things the requirement does
  not list: an application route the specification does not declare; and a conditional path whose
  requests a less literal one would answer while the condition does not hold, unless one
  condition governs both.
- [x] 5.4 Admit by the route the application matched (D9): one match decides the route and
  its declaration, under a root path too, and unsigned routes are named by method and path.
  Public operations, answers to unserved requests and the 400 naming a body field stay as
  `marketplace-identity` requires. Let a service state that its admission is not installed,
  for D23's one use, with the routes unchanged. A service not yet converted keeps its form.

  Done: `install_service`, whose `admission` is an admission core or `None`, stated outright.
  Library integration in `tests/integration/test_specified_service.py`, over the shelf service of
  `market_authenticated_requests.fixtures` and a real SQLite replay store, holds:
  - a signed request under a root path answered as with none, the path given by the server, by
    the application behind a gateway that strips it, and behind one that does not;
  - an unsigned `POST` refused on a path whose `GET` is open, by the unsigned 400
    `unsupported_protocol`, since it states no identity;
  - an operation whose condition does not hold answered the signed 404, or the framework's own
    where the request states no identity;
  - an exact retry, a recorded answer and an account certificate, under the server's root path.

  The wrapper now judges whether a route serves a request by the application's own root path
  where it states one, as the framework dispatches; `test_admission.py` holds it.
- [x] 5.5 Answer `/openapi.json` with the whole packaged document, adding `servers` from the
  request's root path alone (D24). The documentation pages stay, outside the operations.
  Verify with and without a root path, under the FastAPI versions the services lock.

  Done: the kit's own route answers it in place of the framework's. Library integration, with
  admission and without, with no root path and under one given each of 5.4's three ways. The kit's
  integration suite and route tests, 378 tests, passed once under each pair of FastAPI and
  Starlette the six services locked (0.115.14 with 0.46.2, 0.123.5 with 0.50.0, 0.136.3 with
  1.3.0, 0.139.2 with 1.3.1). No target keeps that run: a list of releases would be a copy of the
  services' locks, and `make test` must run from its own lock offline.
- [x] 5.6 Verification. Unit and library integration: `make -C kit test-identity`,
  `make -C kit test-authenticated-requests`, and the suites of every service still in its old
  form, unchanged, through `change-workflow run pre-commit establish-shared-sdk-contract`.

  Done: all pass, `test-identity` 790 and `test-authenticated-requests` 484, the second as run
  after the round's review. Outside the plan, 30 packages took a patch version and moved their
  exact pins of `kit/identity`, and every lock naming either kit was rewritten.

  End-to-end: none exercises the reader until a service uses it, and none is owed. Every
  lane still exercises the forms this section leaves in place.

Handoff:

- Each converted service's suite should ask for `/openapi.json` with and without a root path:
  that is what keeps 5.5 true under the framework release the service locks.
- `mount` turns off the framework's redirect to a path without its trailing slash.

After the round's review:

- 54 O3: `handlers_named(specification, *modules)` gives each operation the function of its
  name that a module defines, and refuses one two modules define. A module's import of a
  function is not its handler, and an operation no module defines is left for `ServiceRoutes`
  to refuse. A kit whose factory builds its handlers still gives a map. Unit:
  `test_service_routes.py`.

## 6. Generated classes and clients from the build

Generation of a service's classes and Python client, reuse by digest, the wheels that carry them,
the build's refusal of a faulty specification, and the TypeScript compile: D8, D10, D12, D13 and
D15.

- [x] 6.1 List the services once, in `api_specifications.py`: each specification, its class mapping
  `api-classes.toml`, the service package and the client package. A specification no entry names
  fails.
  Done, unit-tested.
- [x] 6.2 Check a specification with `make check-api-specifications` (D9, D11, D22, D24): its
  OpenAPI 3.1 structure; everything 5.2's reader refuses; `servers` stated; an `operationId` not in
  snake case, or two that collide once converted; a mapping row that names no schema or no
  importable class.
  Done, unit-tested. A mapped class is looked for in this repository's source, so the check imports
  no service. Also refused: an `operationId` that is a Python keyword, or that takes the name of
  another operation's other forms, such as `list_items_sync`. `scripts/architecture.py` counts each
  mapping row as an import of the class's package.
- [x] 6.3 Generate a service's classes with a pinned `datamodel-code-generator` into its package's
  `generated/` folder (D8), importing a schema in `[classes]` from the path its row names. Provide
  the agreement check a service's tests run over its mapping.
  Done, unit and external-process. Generated classes convert nothing: a number sent as text is
  refused, and a time is given back as it was written. The check, in
  `market_authenticated_requests.fixtures`, tries instances made from the schema and varied one
  value at a time, not every instance; a schema with a pattern needs an `examples` entry.
- [x] 6.4 Generate a Python client from the stock templates of the pinned OpenAPI Generator, in both
  forms, into the client package's `generated/` folder, with a copy of the specification beside it
  (D12, D20). Unknown fields and an integer above 2^53 survive; no template is this repository's.
  Done, external-process: one class, `DefaultApi`, whatever tags the operations carry.
- [x] 6.5 Stamp and reuse (D13): `inputs` and `output` digests, a per-user cache, and no
  half-written folder left by an interrupted or a parallel run.
  Done, unit, with a stand-in generator. A run stopped between its two renames leaves no folder,
  which the next run fills. Two builds are tested as threads of one process; a killed process is not
  tested.
- [x] 6.6 Run it where wheels and environments are made (D13): `make generate-api-code`, before the
  wheels, a project's `reinit` and validation, a load's snapshot build among them. The generator is
  installed only when something must be generated. Ignore `generated/` in Git, and let a wheel
  target carry one `artifacts` entry, for that folder alone. The checks that read `src/` answer the
  same with the folders present and absent.
  Done, unit and external-process; no load was run. `check-project-layout` also refuses a listed
  package without the entry. Which Make targets generate was narrowed after the review, below.
- [x] 6.7 Compile a TypeScript client of every listed specification under `--strict`, with
  `make check-typescript-clients`, naming the specification that fails (D15).
  Done, unit and external-process: TypeScript 5.9.3, pinned by sha256; Node is the machine's own.
- [x] 6.8 Hold that no image carries a generator (D9, D13): a test refuses a service whose locked
  runtime dependencies hold either generator, and a Dockerfile naming one or a Java runtime.
  Done: `scripts/tests/test_images_hold_no_generator.py`, over every lock and every tracked
  Dockerfile. `kit/arkhai-payments` and `kit/arkhai-mediation` hold datamodel-code-generator among
  their development tools alone, for their committed models.
- [x] 6.9 Verification. Script tests, unit and external-process: `make test-release-tooling`,
  `make check-typescript-clients`, `make check-packaging`, a second `make dist` that starts no
  generator, and the pre-commit run.

  Done: `make test-release-tooling` 2124 passed, `make -C kit test-authenticated-requests` 481
  passed, and the checks and the pre-commit run passed. The list of services was still empty, so the
  tests over the synthetic service are the evidence, `test_a_second_run_starts_neither_generator`
  among them.

  End-to-end: none exercises generation, and none is owed. Every lane's images are built
  from the wheels once section 9 puts generated code in one.

Facts for a later reader:

- A client's wheel changes when its service's specification does, though no tracked file of the
  client's moved. Nothing asks for the client's version then but `make check-release-versions`, at a
  load.
- The tests that run a pinned generator or Node skip where the machine has not got it, except under
  `API_GENERATORS_REQUIRED=1`, which `tests.yml` sets.

Handoff to task 11.9, whose promotion also corrects what these say of the build:

- `docs/guidance/engineering/packaging-python.md` ("Nothing remaps the package");
- `docs/guidance/repository/project-environments.md` and
  `openspec/specs/deployment-state/architecture.md` (what `reinit` does);
- `docs/guidance/repository/packaging-checks.md` (what a build fetches, and what the time and
  environment checks read);
- `docs/guidance/repository/package-layers.md`, "Layers" (what the architecture check reads);
- `openspec/specs/market-change-workflow/README.md`, "The closing checks" (that comment hygiene
  exempts nothing);
- `docs/guidance/repository/static-configuration-tests.md` (the variables CI requires tools with).

After the round's review:

- 52 F2: the generator's test compares the whole signature of each `_sync` form with its
  asynchronous twin's. External-process.
- 54 O2: `generate-api-code` is a prerequisite only of the targets that build a wheel carrying
  generated code, held by `test_generated_code_precedes_wheels.py`.
- **The change returned to design here** (54 O4): the owner decided that these scripts become a
  generic tool before the second round, and that the generator then writes the closed and
  non-nullable classes section 9 maps by hand.

## 7. The signing transport and the answer check

`kit/signed-http`, through which every Python client signs, verifies and reports refusals, and the
one check that holds an answer to its specification: D12, D16's answers, and D20.

- [x] 7.1 Create the distribution `arkhai-kit-signed-http`, depending on `kit/identity`, the time
  component and `httpx`, and add it to the client allowlist (D20).
  Done: version 0.1.0. `make check-architecture` and `test_publish_matrix.py` pass.
- [x] 7.2 Write the transport, asynchronous and synchronous (D12, D20): it finds the operation in
  the specification, refuses what 5.1's function refuses before signing, signs, sends, and verifies
  status, headers and body before returning them. Trusted principals are a set or a function; a
  request ID and origin come from per-call headers; the signed request and verified answer go to a
  capture.
  Done, unit, in both forms and under both schemes: `SigningTransport`. Beyond the plan it takes
  `account`, a function giving the certificate a signed request carries.
- [x] 7.3 Raise one refusal error (D20): status, verified body and code, or, for an answer it cannot
  verify, the status and whether the answer was unauthenticated or its proof failed, with no body,
  header value or credential. Carry over the cases `core/buyer`'s `test_identity_http.py` holds.
  Done, unit: `RefusalError`, raised for every answer that is not a verified success; an unsigned
  operation's refusal is one, its body not verified. An answer lacking part of its authentication
  counts as a failed proof. Prose in a refusal's `detail` is no code. The settlement retry was not
  carried over: it tests `core_buyer`'s own loop.
- [x] 7.4 Write the answer check (D16) as a wrapper of an `httpx` transport: the status is declared,
  each required header present, the body valid under its schema. Ship it in the package's
  `fixtures/`, its schema library behind an extra. A request declared as a rejection test asserts
  status and code alone.
  Done, unit: `AnswerCheck`, behind the extra `answer-check`. It does not assert a schema's
  `format`.
- [x] 7.5 Prove the transport against the real admission core, over the test service of 5.4 with a
  generated client (D20): a signed request is admitted; one repeated under its caller's request ID
  and origin is an exact retry, with one dispatch where it is recorded; a tampered answer builds no
  class; a changed trusted principal takes effect on the next request.
  Done, library integration, in both client forms:
  `kit/signed-http/tests/integration/test_shelf_client.py`. The generated `_sync` methods run the
  asynchronous client, so the transport's synchronous form is proven by the unit tests alone.
- [x] 7.6 Verification. Unit and library integration: `make -C kit test-signed-http`,
  `make check-packaging` and the pre-commit run.

  Done: the kit's suite passed, 281, then 293 after the review, and `make check-packaging`. The
  pre-commit run passed all but the wording of a comment, reworded since; section 8's run covers the
  whole.

  End-to-end: none exercises the transport until section 10, and none is owed here.
  Owed by validation (ci tests.yml): job `test · test-kits` — `kit/signed-http`'s suite runs and passes among the kits'.

After the round's review: `market_v3.json` moved beside `signed_resources.json`, in
`market_identity.fixtures`, with a loader both suites use. `make -C kit test-identity` 790 passed.

## 8. The comparisons, their CI job, and the end of the earlier contract

The comparison of a specification across versions, the comparison of a service's routes with its
specification, the CI job running the new checks, and the removal of what the earlier design left:
D14's second step, D16 and D18.

- [x] 8.1 Choose the comparison's tool (D16). Try existing OpenAPI comparison tools on pairs of
  OpenAPI 3.1 documents: a required answer field removed, a request field made required, a nullable
  type written the 3.1 way, an operation removed, a status removed, an added optional field. Record
  what each reports, and pin the one that judges them rightly, by version and digest. Verify: the
  trial's table is in this task's note.

  Done: oasdiff 1.46.0 judges this task's six pairs rightly but for a refusal's status, and is
  pinned for four platforms, each digest computed from a download. Three tools were run, without a
  network, over the shelf's specification and 37 edits of it; pb33f's openapi-changes 0.6.0 and
  OpenAPITools' openapi-diff 2.1.8 are the others. Optic was not run: its newest release is of
  August 2025. The last two columns say what each tool's exit status said; oasdiff's says the level
  it gives.

  | Edit | Is a break | oasdiff | openapi-changes | openapi-diff |
  |---|---|---|---|---|
  | A required answer field removed | yes | error | breaks | breaks |
  | A request field made required | yes | error | breaks | breaks |
  | An answer's `integer` made `["integer", "null"]` | yes | error | breaks | **no** |
  | An answer's `$ref` made `anyOf` it and null | yes | error | **no** | **no** |
  | An answer's `anyOf` with null made the `$ref` alone | no | information | **breaks** | no |
  | A request's `["string", "null"]` made `string` | yes | error | breaks | **no** |
  | An operation removed | yes | error | breaks | breaks |
  | A success status removed | yes | error | breaks | breaks |
  | A refusal's status removed | yes | **information** | breaks | breaks |
  | A query parameter made required | yes | error | **no** | breaks |
  | A field's type changed | yes | error | breaks | **no** |
  | An `operationId` renamed | yes | **information** | breaks | **no** |
  | A query parameter's default changed | yes | **information** | breaks | **no** |
  | An optional field added, in an answer or a request | no | information | no | no |
  | A role added in `x-scm-operation` | yes | nothing | no | no |

  The table holds 15 of the edits, those that tell the tools apart or that the task names.

  oasdiff names each change by an identifier, so the comparison corrects its level by a short list
  with reasons: a refusal's status or an optional field or header of an answer removed, a default
  changed in a request, and a union put on a request or taken from an answer where that narrows or
  widens it. Its warnings count as breaks too, such as a query parameter removed. It has 815 kinds
  of change and only reports 416.

  Some 80 edits more, most of them ones a FastAPI service's models make, found breaks it is silent
  on. It excuses the removal of whatever was marked deprecated once its sunset is past, and every
  change to an operation marked `alpha`, so those marks are taken out before it compares. It
  compares no limit inside a parameter's union, which is how FastAPI writes every optional
  parameter, so a value that may be null is written as one schema first. It does not compare how a
  query's list is written, nor a path parameter's name, so code here does.

  Known to be refused, though compatible: a request's model, or a list's items, given a union it is
  a branch of; one literal made an enum holding it; any object in an answer made a union of models;
  a required request field made optional with a default. The two breaks first known to pass, a limit
  tightened on the items of a query parameter's list and an answer header's enum widened, are
  refused since the review, below.
- [x] 8.2 Write `make compare-api-specifications CHANGE_BASE=<branch>` (D16): each listed
  specification against itself on the landing branch and at the newest release tag holding one, read
  from Git, through 8.1's tool, with code of ours for the two extensions and security alone. Any
  change of access, signed name, roles, resource, security, retry rule or condition is incompatible,
  whether it admits more callers or fewer. Before 1.0.0 an incompatible difference needs a minor
  version. Where no release holds the specification, it says so and compares with the branch alone.
  Done, external-process and unit, over the requirement's four scenarios. The landing branch is read
  at the merge base. The earlier specification is found by its path, so one whose package moves is
  new to the comparison, which says that none is there.
- [x] 8.3 Extend the route reader into `make compare-service-routes SERVICE=<name>` (D14, D22):
  import the application in each configuration that changes its routes, and compare with the
  specification every operation's access, signed name, roles, resource and retry rule, and its
  condition.
  Done, unit and external-process. By hand, it read a declaration for every route of all six
  applications in every configuration: 14 operations more under the registry's RFQs, 13 under
  provisioning's mock profile and 1 in each service under injected time, as D22 counts them. It
  compares no `security`, since no route's declaration names a key: a service's tests hold it.
- [x] 8.4 Add the job `check · api specifications` to the Tests workflow (D15, D16, D18):
  `make check-api-specifications`, `make compare-api-specifications` against `dev`, and
  `make check-typescript-clients`. In every workflow that builds wheels, cache the generators and
  the generated code by their pins and inputs.
  Done. The cache is one composite action, `.github/actions/api-code-cache/`, held by a test.
- [x] 8.5 Delete the earlier contract, with its Make targets and tooling dependencies (D18): `sdk/`;
  in `scripts/`, `sdk_contract.py` and `sdk_coverage.py` with their tests; and in
  `core/registry/tests/`, `contract_bindings/` and `test_discovery_bindings.py`.
  `test_discovery_contract_refusals.py` stays. Respell a completed section's citation of a deleted
  path so that none breaks.
  Done: `make test-registry` and `make test-release-tooling` pass, and outside this change's
  documents a search finds no reference to a deleted path or target.
- [x] 8.6 Verification. Script tests, unit and external-process: `make test-deployment-packaging`,
  the three commands of 8.4 and the pre-commit run.

  Done: all pass, the scripts' tests 2139, the three commands over no specification, since none was
  listed until section 9. The first run failed in the stand-in packing image's three tests, on a
  `docker push` to the registry container the test starts; they passed in the second. The cause is
  not known; `test_pack_chart.py` now says what Docker answered.

  End-to-end: none exercises the comparisons, and none is owed.
  Owed by validation (ci tests.yml): job `check · api specifications` — it checks, compares with `dev` and compiles in TypeScript the registry's specification, saying that no release holds one.
  Owed by validation (ci tests.yml): job `test · test-deployment-packaging` — the tooling's tests pass on a clean runner, the generator installed from its pins.

After the round's review:

- 52 F1: the two breaks 8.1 knew to pass are refused, with others found beside them: a list
  parameter's `minLength`, `pattern` and `uniqueItems`, a list named through a union with null or an
  `allOf`, a list made one value, and an answer header's enum taken away. oasdiff compares these in
  a body, so it is given both documents with each list parameter and each header stated as a member
  of one. `test_compare_api_specifications.py`, 96 tests.
  Found by hand, over about 130 pairs, and left, beside what 8.1 lists as refused:
  - passed, though a break: any change of a header or parameter stated through `content`; a header's
    `explode`; a limit inside a parameter's union of two types or inside one that is an object; and
    a list with no `items` given limited ones;
  - refused, though compatible: a list parameter's items made text from a number, its `$ref` put in
    an `allOf`, a literal of its items or of a header made an enum holding it, and an optional
    parameter that may no longer be null.
- 54 O1: the Makefile's targets sit with the others of their action, as does the `.PHONY` block. The
  rule is new in `docs/guidance/repository/makefile-targets.md`.
- Outside the plan: `docs/guidance/engineering/documentation.md`, "Citations resolve", says that an
  open change's documents keep their citations resolving, as 8.5 did, and that a finished record is
  left as written.

## 9. The registry builds its routes from its specification

The registry's specification of its 44 operations, and the registry serving from it: D8 to D11, D14,
D16's key-issuance contract, D17, D22 and D24.

- [x] 9.1 Write the specification from the application as it stands (D10, D11, D14, D17, D22),
  version `0.1.0`: the three keys and the account certificate as security schemes, with `{}` where a
  gate may be off; conditions `rfqs` and `injected-time`; `operationId` from today's client's method
  names; each operation's rules, the order of the registry's checks, and example bodies; the
  key-issuance operations, and the filter specification's `ETag` header.
  Done: `make check-api-specifications` passes over 44 operations. The six today's client has no
  method for are named here: `check_health`, `list_api_keys`, `create_api_key`, `revoke_api_key`,
  `issue_api_key` and `withdraw_api_key_issuance`. An `If-Match` header on a search is no parameter,
  since the registry only refuses it: the description says so.
- [x] 9.2 Compare it with the running application before any route changes (D14):
  `make compare-service-routes SERVICE=registry` in the default configuration, with RFQs, and under
  injected time; then the registry's suites with the answer check beneath their test connection.
  Every difference is settled in the specification, or, where the application is wrong, named in the
  note. Verify: the comparison reports none, and `make test-registry` and
  `make test-registry-postgres` pass with the check in place. Record both.
  Done, before any route changed. `make compare-service-routes SERVICE=registry` answered `OK:
  registry's specification says what its application serves, in every configuration.` over the
  default, `injected-time` and `rfqs` configurations; a role, a retry rule and a condition
  altered in a copy were each reported by name. The suites passed with the check beneath every
  connection to the in-process registry: `test-unit` 445; application integration 500 on SQLite
  and 475 on PostgreSQL, none skipped there. No answer disagreed, so no error of the application
  is named. Three tests failed first for asking what is no operation, a misspelt path twice and
  another method once, and are now labelled rejection tests; a fourth reads `/openapi.json`,
  which is none either, and reads it without the check.
- [x] 9.3 Switch every route in one commit (D9, D14, D22, D24): name the handlers and conditions,
  generate the classes with the shared ones mapped, and run the agreement check. The registry's code
  enforces its account certificates and key gates, in the released order (D17). Delete its per-route
  admission, route statements, assembled OpenAPI document and `servers` code. Verify, on SQLite and
  PostgreSQL: the read gate off and on, with no key, a read key and a write key; a required account
  certificate missing, refused and admitted; `POST /rfqs` with RFQs off answered the signed 404; an
  operation without a handler refusing startup; and `/openapi.json` under a root path.

  Done, all 44 operations in one commit, every case passing in application integration on both
  databases with the answer check beneath all but the reads of `/openapi.json`. The test that sends
  every operation each kind of key shows which keys an operation takes, not that it then does its
  work. A write admitted by an account certificate is shown on three of the eight that take one:
  creating, answering and closing an RFQ.

  What differs from the plan:
  - `ListingRecord` is no class of this repository, so a listing is generated. Mapped are
    `RegistryPrincipal`, the registry's own closed request bodies, `ListingCandidate` and
    `ListingUpdate`. `RegistryDescriptor` cannot be mapped, because it writes a null
    `rfqs.retention` it refuses to read; the generated class is filled from its `to_wire()`.
  - No test holds two bodies to their schema: `RotationRequest`, which checks an identifier against
    its scheme, as no schema can state, and is answered 400 once the publisher is found; and
    `TimeSet`, read by the shared time service.
  - The key gates and `system_stats` run on the event loop. The administrator's `create_api_key`,
    `list_api_keys`, `take_down_rfq` and `read_rfq` still run on threads; `db/database.py` states
    what that risks on SQLite.

  What a caller can see change:
  - a request wrong in its key and its inputs is answered for the key, as D17 orders; it was
    answered 422;
  - a listing update whose `status` is no string, null included, is answered 422, where it was 400;
    one whose `oracle_address` is neither a string nor null is answered 422, where it was accepted.
    Either is answered before the listing or its owner is looked for;
  - a dry run of a publish whose `max_duration_seconds` is `"3600"`, `true` or `3600.0` is answered
    422, where it was read as a whole number;
  - a path with a slash added is answered 404, where it was redirected (D9).
- [x] 9.4 Fold the key-issuance contract in (D16): delete `api-key-issuance.v1.openapi.json` and
  `api-key-issuance.served.json`, and replay every cases file the package carries, on both
  databases, held to the specification; a case naming an undeclared operation fails.
  Done, both held by tests. The documents that cited the two files are corrected; the requirement
  itself changes with the archive.
- [x] 9.5 Show that today's `RegistryClient`, unchanged, works against the converted registry (D14).
  Done: its 173 tests, the registry's suites and the buyer's test of its RFQ commands pass through
  it. Its package gained `pydantic`, `python-dateutil` and `typing-extensions`, which the generated
  client imports, and its `make typecheck` leaves the generated folder out, whose stock output does
  not pass it.
- [x] 9.6 Verification. Unit and application integration: `make test-registry`,
  `make test-registry-postgres`, `make test-registry-client`, `make check-api-specifications`,
  `make check-typescript-clients` and the pre-commit run.

  Done: each passes. No scenario ran: those below are validation's to run.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq` and `e2e_account_login`, and every
  scenario that publishes or discovers a listing, `e2e_bare_metal_publication` and
  `e2e_credits_deal` among them.
  Owed by validation (ci tests.yml): job `test · test-registry-postgres` — the converted registry's suite passes on PostgreSQL with none skipped.

Facts for a later reader:

- A handler's parameter that names no path value, query or dependency becomes a query parameter
  silently.
- A key gate written as a dependency is judged before a body or a parameter, except that a body that
  is not JSON is answered 422 first.
- `make check-locks` cannot compare a post-release version, so the VM storefront's `python-dateutil`
  moved from `2.9.0.post0` to the `4.0.0` every other lock holds.

After the round's review:

- 54 O3: eight functions took their operation's name, and `HANDLERS` is `handlers_named` over the
  nine modules.
- The owner accepted a generator setting for the two rules the generator loses, a closed schema's
  and a member's that may be left out and is never null. It is made with the tool section 6's note
  names.

## 10. The registry's client and its callers

The generated registry client, every caller on it, and discovery's recorded examples: D12, D14's
fourth step, D16 and D17.

- [x] 10.1 Generate the client into `core/registry-client`, with `signed_client(...)`, in both
  forms, keeping the query compiler (D12). It states no route, name, role or resource itself. What
  else uses its methods extends the generated class or moves to the package that owns its subject.
  Verify: unit tests of what is hand-written, and that the package installs no service, persistence
  or web framework.
  Done: `core/registry-client` 0.17.0, whose hand-written parts are `signed.py`, `certificates.py`,
  `bootstrap.py` and `publishers.py`. `RegistryClient` adds one method, `read_descriptor`.
  `request_identity`, `NetworkTransport` and `require_path_segments` name no registry and went to
  `kit/signed-http`. A client of public operations alone needs no signer. A path value that is not
  one segment, and a publisher's scheme or identifier alone, are refused before anything is signed.
- [x] 10.2 Move every caller (D12, D14), and delete the hand-written client. A page's total is read
  from `total_after_filter`. Verify: a buyer test reads 17 for a page of ten.
  Done: `core/storefront`, `kit/capacity-publication`, `core/buyer`, the three storefronts and the
  bare-metal buyer call the generated client, and their suites pass, that test among them (unit).

  What a caller can see change:
  - `market` bare-metal `list` prints `count` and `total` beside its page, and no `limit` or
    `offset`;
  - `market rfq` says that a registry's answer could not be read, naming the fields, where the
    failure was not told;
  - a bare-metal storefront reports a registry whose answer it could not verify as
    `unverified: http_<status>`, where it said `http_502` for any.
- [x] 10.3 Call the registry through its generated client in its own suites (D16). Delete
  `test_client_parity.py`. A request the client cannot build stays raw, labelled a rejection test.
  Done, on both databases. Also raw are the recorded issuance cases, the tests that send every
  operation, and the read of `/openapi.json`. The refusal of `If-Match` is still held to naming it,
  and the descriptor's refusals to their signature and `Allow` header.
  Dropped for being held in `kit/authenticated-requests`: which values a mismatched request stated
  and was bound to, and which refusals are signed. Dropped with nothing in its place: the text of
  the refusal of a string that is no Unicode text.
- [x] 10.4 Write the registry's `examples.json` with every case the requirement lists, each the
  exact request and the verified answer or refusal (D17), and replay them through the client:
  against one registry, two of different authorities, and one at two addresses. A changed total or a
  missing publication in a copy fails the replay. A publisher scheme alone, and a listing ID that is
  not one path segment, sign and send nothing.
  Done, application integration on both databases: `core_registry/examples.json`, ten cases,
  replayed by `test_discovery_examples.py`. A version of the filter specification is no recorded
  value: a step reads it and later steps name it. The two registries are one process serving each
  database and signer in turn, the two addresses two base URLs of one in-process registry.
- [x] 10.5 Put the answer check beneath the end-to-end harness's registry calls and move them onto
  the client (D16).
  Done: `e2e-tests/tests/helpers/registry.py` is the one place the harness builds a registry client.
  `make test-e2e-unit` passes: 1780 unit and 10 integration. No scenario ran.
- [x] 10.6 Verification. Unit and application integration: `make test-registry-client`,
  `make test-registry`, `make test-registry-postgres`, `make test-core`, `make test-kits`,
  `make test-domains`, `make test-e2e-unit`, `make check-packaging` and the pre-commit run.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq`, `e2e_account_login`,
  `e2e_buy`, `e2e_bare_metal_publication` and `e2e_credits_deal`, each reaching the registry
  through the generated client with the answer check beneath it. None is owed beyond them.
  Confirmed by reading, none having run, with one correction: `multi_registry` stages 05a and
  05b search through the buyer's own discovery code, which the answer check is not beneath;
  its other registry calls have it. The buyers and storefronts in every scenario are deployed
  processes, so the check is beneath the harness's calls alone.

  Done: each passes, the pre-commit run with every suite of the repository in it. The latest totals
  are at the end of this section.

Outside the plan:

- Two rows of the change index's unowned work are closed and removed: the registry's route contract
  stated twice, and its client's missing methods for the administrator's key routes.
- Documents that were wrong or cited what is gone are corrected, and the local Helm values lose the
  registry's `authority_id_setting`, which nothing reads.

Facts for a later reader:

- A generated client class's constructor drops a field it does not know, silently, and sends only
  what is set, while `from_dict` sends a nullable member it was not given as null. A listing's
  published fields are in `additional_properties`. Inputs are held to the specification before a
  request exists, as pydantic's `ValidationError`, so a test of the service's own refusal sends its
  request raw.
- `RefusalError` carries no headers, so a caller cannot read the `Retry-After` of a 503
  `issuance_busy`; no caller here does.
- A suite never replaces `httpx.AsyncClient.request` for the process: the generated client uses it.
- The specification's example `ListingPublication` states no settlement and no region, so the
  packaged filter specification refuses it; `examples.json` states terms that it accepts.
- The client's fixtures are builders with no validator beside them. `contract-fixtures.md` asks for
  the pair, and its rewrite at closeout (D21) says which holds for generated clients.

After the round's review:

- 52 F2: a new `core/registry/tests/unit/test_client_parity.py` compares the two pairs the client
  writes by hand, the bootstrap and the descriptor's read, and fails for a method the client adds in
  one form alone. The generated methods are compared by the generator's test (section 6).

Checks of the fixes made after the round's review, of every section:

- `change-workflow run pre-commit establish-shared-sdk-contract` passed on the finished code, with
  `make check-packaging` and every suite of the repository in it. The registry's: 447 unit, 750
  application integration on SQLite and 725 on PostgreSQL. The kits': `kit/identity` 790,
  `kit/authenticated-requests` 484 and `kit/signed-http` 293. The scripts': 2167.
- Declined: removing three `review-wheelhouse*` names no rule makes, which a row of the change
  index's unowned work holds; and matching a wheel to its generated folder more finely than by
  directory.
- No end-to-end scenario ran on these fixes. The next validation owes them.

## 10a. The build tool, on its own

Delivers `tools/openapi-build`, a standalone component that builds from any repository's
specifications: D25, D29, D30, D31 and D32. Implements `openapi-build` but for "A generated class
keeps its schema's closed and null rules", which is 10c's. The classes and clients it writes do not
change here (D28).

- [x] 10a.1 Make the project, `arkhai-openapi-build` 0.1.0, and its settings reader (D25, D29, D31).
  The reader needs the standard library alone and refuses an unknown key or output by name.
  Done, unit. `[compare]` and its two keys are required. A test client takes `python-client` alone and
  must state it. A service that states no specification is refused by the reader; one whose file is
  missing, by `check` and `generate`.
- [x] 10a.2 Move `generate` and `install` (D13, D25, D30, D31), with the pins, the generators'
  settings and the class generator's lock as package data, and downloads and generated folders kept
  in `~/.cache/openapi-build` by digest. A folder is replaced whole, two runs at once wait for each
  other, and `--within` limits a run to one path.
  Done, unit over stand-ins, and external-process with the real generators, where every method of the
  client's two forms is compared by its whole signature (D21).
- [x] 10a.3 Move the general checks into `check`, and load the rules module by name, refusing one that
  is missing or lacks `problems` or `differences` (D25, D29).
  Done, unit and external-process.
- [x] 10a.4 Move the comparison into `compare` (D16, D25), finding the branch locally and on every
  remote, and releases by the settings' pattern.
  Done, unit, and external-process with the pinned oasdiff and real Git.
- [x] 10a.5 Move the TypeScript compile into `compile-typescript` (D25, D30). A test client is not
  compiled, and nothing is left in the tree.
  Done, external-process with Node and the pinned compiler.
- [x] 10a.6 Hold the boundary (D31) by a structure test over the source and the built wheel: no
  internal package, no market concept, and the standard library alone in what `generate` and
  `install` load. Run the five commands from the wheel, beside a sample rules package and with no path
  to this checkout.
  Done, unit and external-process.
- [x] 10a.7 Write the tool's `README.md` (D25, D29 to D31), with a test that loads its settings
  examples.
  Done, unit; the two examples state every key between them.
- [x] 10a.8 Add `make test-openapi-build` to `make test` and the Tests workflow's matrix (D32), with
  `API_GENERATORS_REQUIRED` set there, so an absent generator fails and does not skip.
  Done: `test_tests_workflow.py` passes.
- [x] 10a.9 Verification. Unit and external-process integration, of tooling: `make
  test-openapi-build`, `make test-release-tooling`, `make check-packaging` and the pre-commit run.
  Done. `make test-openapi-build` passes, 295 after the round's review, none skipped, and `make
  check-packaging` passes. In the pre-commit run `make test` stopped at three tests of
  `test_pack_chart.py`, as this machine's Docker credential helper did not answer; that file and each
  target not reached passed when run by themselves.

  End-to-end: none, and none is owed, since nothing deployed uses the tool.
  Owed by validation (ci tests.yml): job `test · test-openapi-build` — the tool's tests pass on a clean runner, its generators installed from their pins and none skipped.

Outside the plan:

- The class generator is given the Python its own project declares, whatever `UV_PYTHON` says, and
  no longer takes formatter settings from the folders above the one it writes.
- `check` also refuses a reference that leads nowhere, a mapping that cannot be read, and an
  operation whose name is the raw form or the request of another's in TypeScript.
- The client generator silently writes no operation of a path given by reference, so it is given each
  in place. A path's own extension that holds an object is no operation.
- One service that cannot be read, or on which the rules module fails, leaves the others judged.
- What the branch or a release holds that is no specification `check` accepts is said, and not
  compared with: a repository that starts to use the tool could not mend it.
- `compare` has oasdiff judge every parameter as a member of a body, since it is silent on a plain
  parameter's constant and on what an object holds.
- The project declares Python 3.11.4, the first 3.11 whose `tarfile` takes an extraction filter.
- The settings refuse an output's folder that holds a file they name, or another output.
- An edit to `generate.py` alone does not regenerate; one to a setting given to a generator, in
  `writers.py` or `openapi_generator.py`, does.
- After the round's review, 80 F1: a test client that states no `python-client` is refused, naming
  both. End-to-end: none, as for the section.

## 10b. This repository builds through the tool

Delivers the Make targets, the checks and CI running the tool, and `scripts/` without what moved
into it: D20, D25, D26, D28's first step, D31 and D32. Implements, in `service-api-contracts`, "No
service image holds a code generator", the build's refusals, and "A specification's version says
when it breaks" for the extensions.

- [x] 10b.1 Record the SHA-256 of every file in the registry's classes, its client and the shelf
  test client, as they are before this section (D28). One digest
  for each folder, and how it was computed.
  Done, before anything here changed. In each folder, over every file but `stamp.json` and
  `__pycache__`:
  `find . -type f ! -path ./stamp.json ! -path '*/__pycache__/*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum`.
  - the registry's classes, 2 files:
    `3ea748edf602cccf3547a81d47f45e609dfff5752f67aba003ea5607a7f1ead3`;
  - the registry's client, 116 files:
    `119136e07249ef1a04a6aea89473d82f2cb344f2100e42060f58f8432a08a2a3`;
  - the shelf test client, 20 files:
    `45ddf6796df11c7502414bb4e8ecf0e0187e9652a8ed47120e42b10dfdc8441d`.
- [x] 10b.2 Write the rules module in `kit/authenticated-requests` (D20, D25): `problems`, what the
  services' own reader refuses and any `servers`; `differences`, each change of an admission field.
  The kit imports nothing of the tool.
  Done: `make -C kit test-authenticated-requests` passes.
- [x] 10b.3 Write `openapi-build.toml` and run the tool from the Make targets, which keep their names
  (D25, D31, D32): `generate-api-code`, `install-openapi-generator` and `check-typescript-clients`
  from source under plain `python3`; `check-api-specifications` and `compare-api-specifications` in
  the tool's locked environment, with the rules module's wheels from `.dist`. `uv_project.py` still
  runs in an image build, where only that script is copied.
  Done: the tool generated all three folders again, and each digest is 10b.1's. A second `make dist`
  generates none.
- [x] 10b.4 Read the services from the settings, through the tool's reader, in every script that
  skips generated folders or lists the services (D25, D32). `make check-api-specifications` also
  refuses an `openapi.json` missing from the settings, and a mapped class that does not exist.
  Done, by unit tests. `check_project_layout.py` now holds a wheel's `artifacts` to exactly the
  folders the settings put in that project's source.
- [x] 10b.5 Delete from `scripts/` what moved (D32), take `install_gitleaks.py`'s verified download
  from the tool's source, keep `~/.cache/openapi-build` in the CI cache action, and correct this
  change's citations of deleted files.
  Done: only this change's documents name a deleted file. The gitleaks install was run by its script
  into an empty folder, since its target does nothing where the pinned release is on `PATH`.
- [x] 10b.6 Refuse a project that depends on the tool (D26): any but the tool that declares
  `arkhai-openapi-build` in any group or imports `openapi_build`, and an image that names it.
  Done, by unit tests in `test_check_project_layout.py` and `test_images_hold_no_generator.py`.
- [x] 10b.7 Verification. Unit and external-process integration, of tooling and of one kit: the
  tool's, the kit's and the release tooling's suites, `make check-api-specifications`, `make
  compare-api-specifications CHANGE_BASE=dev`, `make check-typescript-clients`, `make
  check-packaging` and the pre-commit run pass; and an altered copy of the registry's specification
  is refused for `servers` and for a role added under a patch version.
  Done, each as listed: the kit 512 tests, `make test-release-tooling` 2043. Neither `dev` nor a
  release holds the specification, so the refusals were tried in a repository of its own, whose `dev`
  does, by the same command. Unaltered, it passes. With `servers`, `check` refuses it, naming
  `servers`. With `admin` added to `get_health` at 0.1.1, `compare` refuses it, naming the operation,
  the role and 0.2.0 as the version it takes.

  End-to-end: none, and none is owed, since the generated code is byte for byte what it was.
  Owed by validation (ci tests.yml): job `check · api specifications` — the registry's specification is checked, compared with `dev` and compiled through the tool.
  Owed by validation (ci tests.yml): job `test · test-deployment-packaging` — the scripts' tests pass on a clean runner without the code that moved.

Outside the plan: the services' reader took any member of `paths` for a path. It and the rules now
pass over an extension there, as OpenAPI admits one.

Handoff, open until this change lands: the specification is not on `dev` yet, so `make
compare-api-specifications CHANGE_BASE=dev` compares nothing.

## 10c. Generated classes keep closed and null rules, and the registry takes them

Delivers generated classes that refuse what their schemas refuse, and the registry on pydantic
2.14 without eight of its hand-written classes: D8, D27 and D28's second step. Implements, in
`openapi-build`, "A generated class keeps its schema's closed and null rules", and, in
`service-api-contracts`, "A service's classes agree with its specification" for this service.

- [x] 10c.1 Mark each open schema open in the tool's own copy of the specification, in place of
  `--extra-fields allow`, and run the class generator with `--use-missing-sentinel` (D27). Review
  `--strict-nullable`. The generated clients do not change.
  Done, unit and external-process; the clients' digests are unchanged.
  - `--strict-nullable` stays. Without it a member with a default admits null: `n: StrictInt = 3`
    became `n: StrictInt | None = 3`.
  - The generator is also told `--target-pydantic-version 2.14`, or it imports the sentinel from
    where pydantic 2.12 had it.
  - A schema stating `unevaluatedProperties: false` is closed too.
- [x] 10c.2 Move the registry to pydantic 2.14 and read its handlers for `MISSING` (D27): the close of
  an RFQ, the dry run of a publish, a listing's update and the issuance of a key. A buyer's
  requirements do not change.
  Done: pydantic 2.14.4. The close and the dry run needed an edit. Application integration, on SQLite
  and PostgreSQL: each member left out; an `oracle_address` with no `status` changes the address
  alone; `"status": null` is refused 422 naming it; and an unknown field of a closed schema is
  refused, naming it.
- [x] 10c.3 Delete the eight classes D27 lists, recording the agreement helper's result over each
  generated class first (D8). `Principal`, `ApiKeyIssuanceRequest`, `RfqResponseSubmission` and
  `RfqSelection` stay mapped.
  Done. The kit's `class_disagreements`, over each class generated with its row out of the mapping
  and before its hand-written one was deleted, found none for any of the eight.
- [x] 10c.4 Verification. Unit, library integration and application integration: the tool's, the
  registry's, its client's and core's suites, `make test-registry-postgres` with none skipped, `make
  check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev`, `make
  check-packaging` and the pre-commit run pass; and name what a caller of the registry can see change.
  Done, each as listed: `make test-openapi-build` 293, `make test-registry` 1202 on SQLite, `make
  test-registry-postgres` 847 on PostgreSQL 16, none skipped, `make test-registry-client` 54, `make
  test-core` 996.

  A caller of the registry can see nothing change. Its specification is untouched, and so is its
  client. The eight hand-written classes on the pydantic 2.12.5 locked before, and the generated
  ones on 2.14.4, were given the same 954 bodies, the variations the agreement helper makes: each
  body was admitted by both, reading and writing the same, or refused by both with the same
  location, type and message.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq`, `e2e_account_login`, `e2e_buy`,
  `e2e_bare_metal_publication` and `e2e_credits_deal`, which publish to, search and close at the
  registry.
  Owed by validation (ci tests.yml): job `test · test-registry-postgres` — the registry passes on PostgreSQL with the sentinel's classes, none skipped.

For an editor of a mapping: a class it names may nest a generated one only while the generated module
does not import the mapped class. A member with a default never is `MISSING`.

After the round's review, and the validation of its fixes, record 87:

- Validation 81 is no evidence for `registry`, which this section and sections 9 and 10 name: it is
  the registry's Helm smoke test, which nothing selected. Helm validation now runs the registry's,
  the storefront's and the provisioning service's `-smoke-test` pods (`scripts/validate_slice.py`).
- The registry's pod passed on Helm at `a1631b350`: three cases, none skipped. They read its health
  and its publishers alone; publishing, search and closing rest on this section's other scenarios.
- 87 V1: the provisioning smoke test's unsigned read expected 401 or 403. It now expects 400
  `unsupported_protocol`, as the service has answered since version 3 admission (`54c42b687`, before
  this change), and `docs/development/TESTING.md` is corrected with it. The case passed against the
  application on a local port. No scenario in a specification names a request with no signature at all.
- Checks: `make check-packaging` and `make test` passed on the code as committed. That
  `pre-commit-functional` run is recorded as failed, since this note was edited while the suites ran.

## 10d. The API-credit service, its client, and its mode without an identity

Delivers the API-credit service's 32 operations served from its specification, its generated
client, the middlewares' clients held to the specification, and the shared-key mode kept
beside it: D8 to D12, D14, D16, D22, D23 and D27. Implements, in `api-credits`, "The credits
service without an identity admits by its shared key", "The credits service's site authority
admits the administrator on every route" and "Credits service time is configured and set by
its administrator"; and, for this host, the three requirements of `site-capacity`.

- [x] 10d.1 Write the specification, version `0.1.0`, with the condition `injected-time`, the site
  authority's and the pools' schemas mapped to their hand-written classes, and the shared-key mode in
  its introduction (D10, D11, D17, D22, D23).
  Done: 32 operations; `make check-api-specifications` passes. Eight schemas are mapped: the
  principal, the key target and the six request bodies of `kit/site`'s routes.
  - Differs from the plan: the site's answers are not mapped to `kit/site`'s classes, which say
    only that each is an object. Their schemas state every member, and the answer check holds them.
    No pool contract is mapped, since the service serves no pool administration and that package
    has no class for a projection.
- [x] 10d.2 Compare before any route changes, as 9.2 does, with `SERVICE=api-credits-service`,
  and run the service's suite with the answer check (D14). Verify: the comparison reports no
  difference. Record it.
  Done, before any route changed. `make compare-service-routes SERVICE=api-credits-service`
  answered `OK: api-credits-service's specification says what its application serves, in every
  configuration.` Then, the routes still as they were, the suite as it was found, with the answer
  check beneath its clients: 151 passed, and the two tests of a known path under another method
  failed only for naming no rejection. Rewritten over the generated client, with a test calling
  each of the 32 operations, it passed whole: 160.
- [x] 10d.3 Offer `kit/site`'s handlers by operation (D9, D10), its hand-written classes kept and its
  router left for the provisioning service until 10f.
  Done: `capacity_handlers` gives the 16 handlers; `make -C kit test-site` passes, 489.
  - Outside the plan's words, needed by the agreement: the six request bodies are read strictly, and
    `resource_type` admits no empty text. The provisioning service shares the classes, so it refuses
    such bodies too.
- [x] 10d.4 Switch every route in one commit (D9, D14), with the mapping's agreement check. Require
  pydantic 2.14, read the handlers for members a caller may leave out (D27), and delete the per-route
  code. Every signed operation admits `admin`, and status and time admit it alone.
  Done. Two handlers read such a member, the issuance and the adjustment. The derived fulfillment ID
  and the digest are no part of a schema, so the service checks them after the class.
  - Unit: the agreement of all eight mapped classes, and each signed operation's roles and retry.
    Application integration: an unknown path 404, another method 405, an omitted body resource 400,
    every optional member left out.
  - The callers' clients of the time, unchanged, against the converted service: 59 tests passed and
    two failed, both for reading `main.api`, which is gone. The files over the deleted contracts, and
    the migrations', were not run so.
  - `make compare-service-routes` still finds no difference; its entry for this service now gives
    it a development identity, without which it would admit nothing signed.
- [x] 10d.5 Keep the mode without an identity (D23): the same routes and conditions, no admission
  core, today's key check, and the log line at startup.
  Done, by application integration, `test_shared_key_mode.py`: the Python middleware's shared-key
  client held to the specification; a verification and `/api/v1/system/version` refused 401 without
  the key, and `/health` answered; an open gate with no key configured; and the shared key refused by
  a service with an identity. A service given a credential alone, or principals alone, is in this mode.
- [x] 10d.6 Hold the three middlewares' clients to the specification, their paths, bodies and the
  answers they read (D12). The TypeScript and Rust ones send no signature, so theirs is not checked.
  Done. Each port makes the nine calls of `conformance/calls.json`, and an altered copy of the
  specification fails in each. `make -C domains/apicredits test-middleware` passes, 73.
  - TypeScript validates with `ajv`, a new development dependency. Rust has a small reader of the
    keywords these operations use, which refuses any other, since a crate could not be fetched.
- [x] 10d.7 Generate `domains/apicredits/service-client`, both forms, and call the service through it
  in its own suites (D12, D16). Delete the route parity and route-contract coverage tests.
  Done. `make -C domains/apicredits test-service` passes, 150, and `test-service-client`, 9.
  `test_callers_own_clients.py` calls every operation of the middleware's client and the
  storefront's over the composed service, in place of a suite that had stand-in handlers.
- [x] 10d.8 Verification. Unit, library integration and application integration: `make -C kit
  test-site`, `make domains-test-apicredits`, `make check-packaging`, `make
  check-typescript-clients` and the pre-commit run pass.
  Done, each as listed, on the section's code.

  End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal`, whose sample application
  gates on the service.
  Owed by validation (ci tests.yml): job `test · domains-test-apicredits` — the TypeScript and Rust middlewares' tests against the specification run and pass on the workflow's toolchains.

What a caller of the service can see change:

- A number, a truth value or a text of another JSON type is refused 422 where it was converted.
  `kit/site`'s request classes do the same on the provisioning service.
- A path with a slash more is answered 404 where it was redirected.
- An issuance whose ID or digest is not its own is still 422, its `detail` a sentence and no list.
- `/openapi.json` answers the specification itself, version `0.1.0`.

Declined:

- Asserting nothing of a 400's `detail`: `site-capacity` requires it to name the field.
- Splitting the new client's tests by level and lowering its pin of `kit/identity`: it follows
  `core/registry-client` in the first, and 25 other projects in the second.
- The deleted table's name in `repair-storefront-alkahest-configuration`'s finished tasks, which
  record what they did.

Handoff, open:

- `sign-multi-language-credits-middleware` changes the Rust client next, and should replace the
  reader in `rust/tests/specification.rs` with a JSON Schema crate where cargo can fetch one.
- The agreement check tries no declared dimension, so it does not see that
  `ResourceRegisterRequest` would write an amount as text. Nothing serializes that class.

## 10e. The API-credit storefront, its client, and the credits buyer

Delivers the API-credit storefront's 27 operations served from its specification, its
client, the storefront signing every call to its credits service, and the credits buyer
reaching its storefront only through that client: D8 to D12, D14, D15, D19, D22 and D27.
Implements, in `api-credits`, "The API-credit storefront signs every request to its credits
service"; and, for this buyer, "A production buyer reaches a storefront only through its
client" and "The typed client settles Agreement deals apart from EVM deals".

- [x] 10e.1 Write the storefront's specification, compare it before any route changes and run
  its suite with the answer check, as 9.1 and 9.2 do (D10, D11, D14). `chain_name` stays,
  stated here (D15). Verify: `make compare-service-routes SERVICE=api-credits-storefront`
  reports no difference. Record it.
  Done, before any route changed. `make check-api-specifications` passed over three
  specifications, and `make compare-service-routes SERVICE=api-credits-storefront` answered "OK:
  api-credits-storefront's specification says what its application serves, in every
  configuration." The suite as found, with the answer check beneath its in-process clients: 321
  passed and 2 failed of 323. Both failures are one parametrized test of
  `test_trading_pause_api.py`, whose own stand-in for the time operation answered without
  `source`. Tests that reach a loopback server were not held by the check.
- [x] 10e.2 Switch every route in one commit (D9, D14, D22). Require pydantic 2.14, and read the
  handlers for members a caller may leave out (D27). The route kits in `kit/storefront` gain handlers
  by operation, and keep their routers for the two compute storefronts.
  Done. `kit/storefront` also gains `StorefrontOperations`, the form of a composition whose routes
  come from its specification. Application integration: an operator's write admitted and another
  principal's refused 403, a request beneath a gateway's prefix, and the optional members left out.
  Unit: every mapped class, each signed operation's roles and retry, and the routes refusing to be
  built with a condition unstated, which the plan had as application integration. `make
  compare-service-routes` finds no difference still.
- [x] 10e.3 Generate `domains/apicredits/storefront-client` with `settle_agreement` and `settle_evm`
  over the one settle operation (D12). Move the operator commands and the storefront's suites onto
  it, and `arkhai-core-storefront-client`'s helpers that call no route to their owners.
  Done. `make -C domains/apicredits test-storefront-client` passes, 12, unit, the Agreement settle's
  body among them. The operator commands' tests have no answer check beneath them, since they reach a
  loopback server or a stand-in transport. No helper moved: those that call no route are private to
  that package's methods, or fixtures of other storefronts' tests.
- [x] 10e.4 Call the credits service through its client (D12). `credits_client.py` keeps its models
  and digests. `credits.admin_key` and `credits.admin_key_file` retire, ignored where stated. The
  storefront refuses to start without `credits.expected_authorities`, naming it.
  Done, unit and application integration, over a stand-in credits service in memory: the refusal at
  startup, an unsigned answer to an issuance refused as unauthenticated, and an issuance whose answer
  was lost sent again by the buyer's next settle and granted once.
  - Differs from the plan: that second issuance is one by its fulfillment ID and digest, not an exact
    retry of the first request, since each call signs with an ID of its own, as before.
  - The real service is held to the same client in its own suites (10d.7); no test runs the two
    applications together below the lane.
- [x] 10e.5 State the capacity calls `kit/capacity-publication` makes as a Protocol (D19), and supply
  them here from the credits service's client, and in the compute storefronts from the present site
  client until 10g.
  Done: `SiteCapacityCalls`. The kit no longer depends on `arkhai-kit-site-client`, and bare metal
  composes no `CapacityRuntime`. `make -C kit test-capacity-publication` passes. Unit: this
  storefront's client answers every stated call with its stated parameters.
- [x] 10e.6 State `StorefrontCalls` in `core_buyer` and give the shared loop its four calls (D19),
  supplied by the credits buyer from its storefront's client and by the compute buyers over the
  present transport until 10i and 10k. An opening carries `settlement_selection` beside the proposal,
  and a policy's rejection sends `exit` with its reason (D15).
  Done. The reason is `buyer_reject` where the policy gives none. Unit: the loop over a stand-in, and
  the credits buyer's calls fitting the Protocol. Application integration, that buyer against its
  storefront in one process: an accepted counter, a rejected one ending the thread as `failure`, and
  a settle whose answer was lost repeated under its first ID and origin with one issuance made.
  - Differs from the plan: a selection with no amount is admitted by the specification and refused
    409 `missing_amount`, since this storefront prices every option per credit.
  - The credits commands stored no signed evidence and pass no capture; the calls accept one.
- [x] 10e.7 Rewrite the vLLM seller cookbook for a credits service with an identity, naming the
  capacity site its storefront requires and no shared key (D23).
  Done. Application integration: a storefront starts with the configuration read from the cookbook.
  Its credits-service profile, compose fragments and gateway settings were checked against the code
  by reading, and no test loads them.
- [x] 10e.8 Move the credits lane's helpers onto both clients with the answer check beneath (D16), and
  verify. Unit, library integration and application integration: `make domains-test-apicredits`,
  `make test-core`, `make test-kits`, `make test-e2e-unit`, `make check-packaging`, `make
  check-typescript-clients` and the pre-commit run pass.

  End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal`; `e2e_buy` and
  `e2e_bare_metal_payment_deal` for the shared loop over the compute buyers' present calls.
  Done, each as listed. The credits storefront is a lane-time party of its own kind,
  `credits-storefront`. Totals: the credits storefront 357, its client 12, the credits buyer 44, the
  service 148; `core/buyer` 368; `kit/storefront` 157; the end-to-end harness 1796, 1 skipped.

  End-to-end, confirmed by reading: `e2e_credits_deal` and `e2e_credits_payment_deal` cover the
  storefront, its client, its calls to its credits service and the credits buyer; `e2e_buy` and
  `e2e_bare_metal_payment_deal` the shared loop over the compute buyers' present calls. The answer
  check is beneath the harness's own calls alone: the buyers and storefronts are deployed
  processes. None is owed by a push.

What a caller of the storefront can see change:

- A path with a slash more is answered 404 where it was redirected.
- An opening carries `settlement_selection` beside the proposal, and a policy's rejection sends
  `exit` with its reason, from every buyer.
- `/openapi.json` answers the specification itself.
- The storefront does not start without `credits.expected_authorities`.

Outside the plan:

- `issuance_evidence_controller.py` is deleted: nothing mounted, called or tested its router.
- `answer`, which two services held, is `kit/authenticated-requests`' (`answers.py`); what the
  three generated clients shared is `kit/signed-http`'s (`clients.py`).
- `core_storefront`'s failure ranking reads a refusal's `status` as it reads `status_code`.

Declined:

- Splitting the new client's tests by level, as 10d declined.
- A seam in place of the patched `fetch_listing_dict` in `core/buyer`'s loop tests: three tests
  there patch it, and the hook takes no such dependency.
- Signing through `kit/identity`'s message fixtures where a test signs by hand: those build one
  fixed request, and these state an operation, a body or an instant of their own.

Handoff, open:

- The calls `SiteProjectionState` in `kit/capacity-publication` makes for its projection are not
  stated as a Protocol: D19's table does not name them.
- `core/buyer`'s resume reads a run log that holds a selection inside its proposal, a compatibility
  read that belongs in the release handbook's "Compatibility to retire".
- `hold-the-api-credit-lane-timers`: the shared hold and step helpers (`compute_deal.py`) call the
  canonical client's methods, whose `_sync` forms this lane's client has.
- A test project whose target does not refresh its environment runs a stale internal wheel after
  its version moves; run `make reinit` in it.

## 10f. The provisioning service

Delivers the provisioning service's 110 operations served from one specification, whoever
contributes their handlers, with its paths in one form: D8 to D11, D14, D16, D22 and D27.
Implements, in `physical-provisioning`, "Every provisioning route admits the administrator",
"Host import belongs to the execution implementation that reads its format", "The
provisioning service answers an unroutable request by what failed to match" and "Domain
routes are bound through accessors"; and `site-capacity`'s two requirements on a site
authority's routes, for this host.

- [x] 10f.1 Write the specification (D10, D11, D17, D22), with the conditions `injected-time`
  and one for the mock profile over its 13 operations under `/test`, the 9 slash operations
  declared without their slash, and the family's, the pools' and the site's schemas mapped to
  their contracts' classes. Verify: `make check-api-specifications` passes.
  Done: 110 operations over 98 paths, and the check passes. Not mapped are the pools' three
  writes, the fulfillment body and the principal rotation: their operations take the generated
  class, and `controllers/bodies.py` reads the contract's from it. The classes of the first four
  disagreed with the specification on some bodies. The mapped request classes became strict.
- [x] 10f.2 Compare it before any route changes, in the default configuration, under injected
  time and with the mock profile, and run the service's suites with the answer check (D14).
  The nine paths are the only difference allowed. Verify: the comparison names those and no
  other. Record it.
  Done, before any route changed. `make compare-service-routes SERVICE=compute-provisioning`, in
  the three configurations, reported 18 lines: the nine slash operations, each as a path the
  specification does not state and as one the application does not serve. They are the list and
  the create of hosts, VMs, relays and pools, and the list of jobs.
  The suites as found, with the answer check beneath each in-process request, recording rather
  than failing: 762 unit and 721 integration passed. The check found two mistakes in the
  specification, a reservation's GPU count and the refusal of a relay key, corrected then; what
  it named after that was five requests that are deliberately unroutable.
- [x] 10f.3 Give each contribution's handlers by operation, from factories taking accessors
  for collaborators not yet composed (D9). Host import stays the Ansible implementation's.
  Two contributions naming one operation refuse composition. Verify: unit tests in each
  contributing package, and a handler whose collaborator is not composed answering 503.
  Done, with those unit tests. `vm_handlers`, `bare_metal_handlers`, `host_import_handlers` and
  `kit/site`'s `capacity_handlers` each map operations to handlers. The other handlers are the
  service's own modules, so `kit/resource-pools` is unchanged.
- [x] 10f.4 Switch every route in one commit (D9, D14), and with it every old client, script
  and document that sends a slash form. Delete the composed route table, its overlap check
  and the routers. The service refuses to start over a signed operation that omits `admin`.
  Require pydantic 2.14, and read the handlers for members a caller may leave out (D27).
  Tests state the mock condition in place of mounting its router. Verify, by application
  integration: `/api/v1/pools/` answered as a path no operation serves, and `/api/v1/pools`
  answered; 404, 405 with `Allow`, and 400 naming the field; each condition true and false, and one
  unstated refusing startup; a request leaving out each optional member a handler reads; and each
  present client's suite passing against the converted service.
  Done; `make compare-service-routes` finds no difference now. Two cases differ from the ask. No
  test leaves out the host key capture's `replace` or a lease oversight's `contract_version`, whose
  defaults are their contract classes'. That the 400 names the field is shown by
  `kit/authenticated-requests`' suite. The converted suite corrected one more mistake in the
  specification: a pool's `capacity_backing` named a value nothing accepts.
- [x] 10f.5 Delete `kit/site`'s router and the parity and declaration tests bound to it, now
  that both its hosts name handlers (D9, D15). Its tests that need an application build one
  from a small specification of their own. Verify: `make -C kit test-site` passes, with every
  ledger, replay and time case kept.
  Done, 431 tests, no ledger, replay or time test removed. The application is
  `market_site.fixtures.application`, which compute delivery's suite and the two compute
  storefronts' use too.
- [x] 10f.6 Verification. Unit, library integration and application integration: the suites of
  the service, the family, its Ansible package, client and contracts, both adapters, the kits
  and the harness's units; `make check-packaging`; `make check-typescript-clients`; and
  `change-workflow run pre-commit establish-shared-sdk-contract`.

  End-to-end: `provisioning`, `provisioning_readonly` and `provisioning_security`;
  `e2e_deal`, `e2e_pool_declared_modes`, `e2e_compute_dynamic_listings` and
  `e2e_vm_payment_deal`; `e2e_bare_metal_mock_deal` and `e2e_bare_metal_payment_deal`.
  Helm validation runs the first three's pod with no administrator credential, so every
  `provisioning_readonly` case skips there and is no evidence for this section.
  Done. All pass. The service: 314 unit and 744 integration. The end-to-end list was confirmed by
  reading; none is owed by a push.

What a caller of the service can see change:

- The nine paths that were served with a slash are served without it, and a path with a slash
  more is answered 404.
- A member of another JSON type is refused 422 where it was converted, as `"yes"` for true.
- Rotating a role other than `admin` or `seller` is refused 422 where it was 404.
- A caller past the rate limit is answered 429 with when to return, where the refusal was a
  server error.
- An operation reached before its collaborator is composed is answered 503 throughout.
- A pool whose creation the relays' rules refuse is answered 409, as a replacement is. No test
  creates one.
- `/openapi.json` answers the specification itself.

Outside the plan: `compute_provisioning.app`, the family's application builder, is deleted with its
tests, since the service was its one caller.

Declined:

- moving the four uncountable claims of `test_capacity_projections.py` to a unit test: the refusal is
  the ledger's;
- moving the VM storefront's `kit/site` dependency to its development group: its own code uses it;
- holding `market_site.fixtures.application` to a host's specification: each host's suite holds its
  own.

Handoff to closeout, beside the documents 11.9 names: `site-capacity`'s `testing.md` and the
architectures of `compute-delivery` and `api-credits` name `kit/site`'s router.

## 10g. The provisioning client and the storefront code that calls it

Delivers one generated client over all the provisioning service's operations, and every
caller of the four clients it replaces: D12, D14, D16 and D19. Implements "Compute-owned
caller contract", "The pool wire contract and client are thin distributions" and
"Capacity-definition import has a thin typed client".

- [x] 10g.1 Generate the client into `provisioning/compute/client`, both forms, offering the
  family's, the pools', the site's, the VM operator's and the mock rules' operations (D12).
  The VM operator's request models move to the package that owns VM actions. Verify: a test
  that its environment holds no service, persistence or web-framework package, and unit
  tests of what is hand-written.
  Done, 64 unit tests. `ComputeProvisioningClient` has a method for each operation and a `_sync`
  form of each. `ProvisioningSite`, over one, makes the calls the compute storefronts' shared code
  states. `HostDiagnostics` parses a diagnostics job's result, which the specification leaves
  untyped. The VM request models are in `domains/vms/provisioning/adapter`
  (0.23.0), under `models/`.
- [x] 10g.2 Move its callers (D12, D19). Both compute storefronts supply
  `kit/capacity-publication`'s calls from it. `kit/pool-overrides` and
  `domains/compute/delivery` take the shared refusal error, and reach a client only through
  the objects they are given. Verify: the suites of the three pass, a refused and an
  unauthenticated answer each told apart; and a unit test in each compute storefront holds
  its client to the Protocol, as 10e.5's does.
  Done. In compute delivery an unverified 404 or 409 is repeated, where a verified one ends the
  deal. `kit/capacity-publication` needed no change.
- [x] 10g.3 Call the service through it in its own suites (D16), and delete the hand-written
  client, `test_provisioning_client_endpoint_coverage.py`, the client contract test, and the
  route rows in the contracts packages that nothing reads any more. Verify: `make
  test-provisioning` passes.
  Done. The answer check is beneath each client but `test_credential_file_startup.py`'s. Some
  refused requests, and a time setting signed outside the skew, are still sent raw. Also deleted:
  `compute_provisioning_contracts.routes`, the Ansible package's host-import client, and
  `arkhai_bare_metal`'s `provisioning_routes`.
- [x] 10g.4 Move the harness's provisioning calls onto it, with the answer check beneath (D16).
  Verify: `make test-e2e-unit` passes.
  Done, in `e2e-tests/tests/helpers/provisioning.py`. No lane was run. The scenarios' use of the
  answers was type-checked once, by hand; a value that reached one untyped was not checked.
- [x] 10g.5 Verification. Unit, library integration and application integration: the suites of
  the client, its contracts, the service, the kits, the domains and the harness's units;
  `make check-packaging`; and `change-workflow run pre-commit establish-shared-sdk-contract`.

  End-to-end: those of 10f, and `e2e_vm_payment_purchase`, `e2e_vm_rate_servicing`,
  `e2e_bare_metal_publication` and `e2e_bare_metal_rate_servicing`, whose storefronts
  reserve, deliver and release through this client.
  Done. All pass. The service: 281 unit and 736 integration; the harness: 1779 unit, 1 skipped,
  and 20 integration. `e2e_vm_activation_lapse` is added to the list: its lease reads changed here.
  Every other compute scenario uses this client too. None is owed by a push.

What a caller of the packages can see change:

- `arkhai-compute-provisioning-client` 0.15.0 is another client: a method for each operation,
  named by it, whose answers are the specification's classes. Timestamps and enumerated values
  in them are plain text. A refusal, and an answer that is not verified, is `RefusalError`,
  told apart by its `unverified`; its `reason` is the service's own words where it states any.
- A degraded status is a refusal with 503, whose body states it.
- `arkhai-compute-provisioning-contracts` 0.20.0 has no route table, the Ansible package 0.11.0
  no host-import client, `arkhai-bare-metal` 0.17.0 no provisioning routes, and
  `arkhai-kit-site-client` 0.15.0 no fixture: the resource-pool fixture is
  `market_resource_pools_contracts.fixtures`.
- `kit/pool-overrides` and `domains/compute/delivery` catch `RefusalError` from the client they
  are given. `compute_delivery` gives what a failed site call raises as `SITE_ERRORS`, and its
  reason as `site_reason`.
- `ProvisioningSite` raises unreadable trust in a site as an unanswered call, and sends nothing.
- The stage events `capacity_hold_placed` and `capacity_reserved_by_admin` no longer carry a
  `resource_id`, which was always null.

Outside the plan: a release after a failed fulfillment and an administrator's fulfillment event read
a reservation's `settlement_resource_id` and `state`, the members the site states, where the VM
storefront read `resource_id` and `resource_state`.

Declined:

- dropping the harness's checks that a truncation answered a reservation: the site answers null where
  the reservation is unknown or no longer held;
- declaring an exception for the time setting `test_admission.py` signs by hand: a client in the
  service's process signs at the service's instant, so none can send it;
- sending that file's seller-signed and wrong-role refusals through a client: they are rejection
  paths;
- handling a verified success whose body is null or not JSON, which raises neither error the callers
  name: the service signs each answer it builds from its specification;
- moving the parse of host diagnostics out of the family's client: `physical-provisioning` requires
  it of VM's operator client, which D12 makes this one;
- rendering a refusal's object `detail` other than as its text, as before;
- a validator beside `build_answer`: `kit/signed-http`'s answer check does that.

For whoever uses the client: `PolicyTags.from_dict` must be given each of its three tags that may not
be null, and an exact retry repeats the origin time with the ID, so build `request_identity` once and
give it to both.

Handoff to closeout, beside the documents 11.9 names: `site-capacity`'s `testing.md` and `spec.md`,
and the architectures of `resource-pool-management`, `api-credits` and `compute-delivery`, describe
the old clients. `resource-pool-management/testing.md` says malformed hints are refused through the
typed client, where they are sent raw. The attachments under `docs/attachments/` that call the old
client are records and stay.

## 10h. The VM storefront and its client

Delivers the VM storefront's operations, 57 with the pool-override read split, served from
its specification, with its client and its operator's commands on it: D8 to D12, D14, D16,
D22, D24 and D27. Implements, for this storefront, "One pool override is read by an operation of
its own", "Storefront clients verify signed authority responses" and "Compute operator
preemption delegates through the typed lifecycle client".

- [x] 10h.1 Write the specification, with `GET /api/v1/admin/pool-overrides/entry` in place of
  the read told apart by its query, compare it before any route changes, and run the suites
  with the answer check, as 9.1 and 9.2 do (D10, D11, D14). That read is the only difference
  allowed. Verify: `make compare-service-routes SERVICE=vm-storefront` names it and no other.
  Record it.
  Done, before any route changed. `make check-api-specifications` passed over five
  specifications, and `make compare-service-routes SERVICE=vm-storefront` answered one line,
  "operation get_pool_override: the application serves no GET
  /api/v1/admin/pool-overrides/entry". The suites as found passed with the answer check recording
  beneath every `httpx` client, those over a loopback server included: 1184 unit, 1 skipped, and
  774 integration. A run recording every disagreement, the members no schema named and the
  admitted bodies the specification would refuse corrected the specification in five places. Two
  disagreements were left: the single override answered by the list's path, and a test's own
  stand-in for the time operation, which answers without `source`. `get_system_health`,
  `admin_resume_lifecycle_loops` and `get_pool_override` were answered by no test.
- [x] 10h.2 Give the shared route kits' handlers by operation, their routers kept for the
  bare-metal storefront until 10j (D9). Verify: the suites of `kit/storefront`,
  `kit/deal-servicing`, `kit/contact-exchange` and `kit/pool-overrides` pass.
  Done, and they pass. `kit/deal-servicing` (0.7.0) gains `lifecycle_handlers`,
  `kit/pool-overrides` (0.5.0) `pool_override_handlers`, and `kit/contact-exchange-storefront`
  (0.2.0) `introduction_handlers`, there because `kit/contact-exchange` stays free of a web
  framework. The last two take `fastapi` as a dependency.
- [x] 10h.3 Switch every route in one commit (D9, D14, D22, D24). Delete the per-route
  admission and the tests holding routes to declarations. Require pydantic 2.14, and read the
  handlers for members a caller may leave out (D27). Verify, by application integration:
  - a publication, a pause and a pool-override write admitted for the administrator and
    refused to another role;
  - an override's entry read under its three identifiers, 404 for none, and the list given
    those identifiers not answered as an entry;
  - a pool named with a `/` and one with a space;
  - a request leaving out each optional member a handler reads;
  - a signed request and `/openapi.json` under the root path `/storefront`.

  Done. The publication is admitted for the seller, whose operation it is, and not for the
  administrator the task names. The omitted members of a settlement trial and a capacity-released
  report are shown by no test of their own. Four classes are mapped: the principal and the three
  request bodies the kits' handlers take. Four bodies are read raw, judged by their contract's class
  and held to no schema by a test: a lease's end, the lifecycle's command and message, and the time.
- [x] 10h.4 Generate `domains/vms/storefront-client`, both forms, `settle_evm` and
  `settle_agreement` kept, with the lifecycle's commit, hint, end, read and notice (D12). Move
  this storefront's operator commands and its suites onto it, `deals preempt` keeping its
  operation key and `at`. Delete its client parity tests. Verify: a unit test that an answer
  from another authority, a changed body and another request's ID each fail, and the preempt
  command displaying the authority's status.
  Done, with those unit tests. `VmStorefrontClient`'s two settles and its lifecycle commit, hint,
  end and notice are written by hand over the generated operations. Some of the suite's requests,
  most of them refused, are still sent raw or signed by hand. `examples/payment_smoke.py` uses the
  client, and was run once.
- [x] 10h.5 Move the VM lane's storefront calls onto it, with the answer check beneath (D16).
  Verify: `make test-e2e-unit` passes.
  Done, in `e2e-tests/tests/helpers/storefront.py`. No lane was run. The scenarios were
  type-checked once, by hand, and every literal body held to its class, which found two misuses
  the unit fakes hid. A value that reached a scenario untyped was not checked.
- [x] 10h.6 Verification. Unit, library integration and application integration: the suites of
  the VM storefront, the new client, the kits, bare metal and the harness's units;
  `make check-packaging`; `make check-typescript-clients`; and
  `change-workflow run pre-commit establish-shared-sdk-contract`.

  End-to-end: `storefront`, `e2e_deal`, `e2e_listing_shapes`, `e2e_compute_dynamic_listings`,
  `e2e_vm_payment_deal`, `e2e_vm_rate_servicing`, `e2e_vm_activation_lapse` and
  `e2e_vm_introduction`.
  Done. All pass. The VM storefront: 1178 unit, 1 skipped, and 785 integration; its client 17; the
  harness: 1781 unit, 1 skipped, and 30 integration. The stages both compute lanes share changed
  too, so their other deal scenarios cover part of this section. None is owed by a push.

What a caller of the storefront can see change:

- A path with a slash more is answered 404 where it was redirected.
- One pool override is read at `/api/v1/admin/pool-overrides/entry`; the list given an
  `offering_mode` is answered as a list.
- `/openapi.json` answers the specification itself, with its title and version.
- The health and status answers no longer carry the members that were always null, and a forced
  acceptance takes its amount as decimal digits in text alone.
- A negotiation operation reached before its runtime is composed is answered 503, where it was a
  server error.

What an operator can see change:

- `escrow claim` and `escrow refund` report an unreachable storefront, where they ended in a
  traceback.
- A pause or a resume of the timer loops is logged for every storefront, by the kit's loop
  controller.
- An override stating nothing is refused by the storefront, with 422 as before, where
  `pool-override set` refused it before sending it.

Outside the plan:

- 10e's `RoundProposal` named no members, so the generated client dropped a credits buyer's counter
  amount. Both specifications name them now, and `test_buyer_storefront_calls.py`, which fails
  without the fix, counters with an amount. The credits specification's
  `NegotiationSummary.negotiated_scalar` admits the integer the storefront answers.
- `body_as` moved from the provisioning service to `kit/authenticated-requests` (0.3.0), for the
  two services that use it.
- `PoolOverrideRecord` no longer refuses a record stating nothing, which no schema states simply;
  `PoolOverrideService` refuses the write, before it asks the site, for both compute storefronts.

Declined:

- holding the four bodies read raw to their schemas by the agreement test: their handlers need the
  bytes, and an encoded or signed member has no instance the helper can make;
- grouping the client's tests by level, as 10d and 10e declined for theirs;
- a real listing service beneath the refund and arbitration cases: both act on the chain.

Facts for later work:

- The generated client drops, silently, a member of a dictionary body that its class does not name,
  and refuses a required member left out.
- An answer's `to_dict()` states null for each nullable member absent from it, which the lifecycle
  contracts refuse. Parse such an answer from its raw body, as `lifecycle_read` in
  `e2e-tests/tests/helpers/storefront.py` does.

Handoff, still open:

- The lifecycle command's `reason` is taken from the body before its class reads it, so its type is
  checked by nothing.
- The signing principal wrapped in the status answer is generated as `Any`.
- Closeout, beside the documents 11.9 names: these describe the old clients or this storefront's old
  routes: `deterministic-tests.md`, on the `StorefrontClient` methods every storefront shares;
  `VALIDATION_RUNBOOK.md`'s storefront client commands; and the architectures of
  `storefront-publication`, `deal-lifecycle` and `injected-time`.

## 10i. The VM buyer

Delivers the VM buyer reaching its storefront only through the generated client, and the
shared introduction and lifecycle code stating the calls it makes: D15 and D19. Implements
"The mechanism owns the buyer's introduction commands" and, for this buyer, "A production
buyer reaches a storefront only through its client" and "Compute buyers end delivery through
the canonical lifecycle client".

- [x] 10i.1 State the introduction calls of `kit/contact-exchange` and the lifecycle calls of
  `kit/deal-lifecycle-buyer` as Protocols (D19), a request still validated by its operation's
  model before anything is signed. Verify: unit tests in both kits of what is refused with
  nothing sent, and a unit test in the VM buyer holding its client to each Protocol it supplies.
  Done. The kits state `BuyerIntroductionCalls`, `SellerIntroductionCalls`,
  `OperatorIntroductionCalls` and `LifecycleCalls`; the VM buyer supplies its three kinds of call
  in `storefront_calls.py`, each compared with its Protocol by signature. Differs from the plan:
  neither storefront's commands make an introduction call, since `contact redeliver` reads the
  storefront's own database. So nothing supplies the seller's or the operator's Protocol, and the
  kit's tests prove both over a stand-in. D19's table names the storefront commands there; the
  design is not edited.
- [x] 10i.2 Move opening, continuing, settling and settle status onto the client (D15, D19),
  a repeat's request ID and origin kept and the evidence captured as today, and rewrite the tests
  bound to `core_buyer`'s transport. Verify, against the in-process storefront: an opening with a
  selection and no amount; a rejected counter sending `exit`; a settle whose answer was lost,
  resolved as an exact retry.
  Done, each case by application integration. A run log holds the storefront's own JSON, with no
  nulls for the members it did not send. The lost settle proves the client's repeat and the
  storefront's, not a command's: the buyer's commands retry a settle only where the seller's node
  has not read the escrow, and commit a payments deal through the lifecycle.
- [x] 10i.3 Move the end, watchdog and introduction commands onto it (D19), their options and
  results unchanged. Verify: a delivery-only end sends no payment stop; an unreachable
  storefront reports an accepted stop and an unacknowledged hint apart; a site's report is
  kept byte for byte; and a run log written before this change resumes.
  Done. The resumed runs are written event by event in the earlier form; none was written by an
  earlier release's own command.
- [x] 10i.4 Verification. Unit, library integration and application integration:
  the VM buyer's, both compute storefronts', the kits' and `core`'s suites, `make check-packaging`
  and the pre-commit run pass.

  End-to-end: `e2e_deal_buyer_cli`, `e2e_buy`, `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_vm_rate_watchdog`, `e2e_vm_rate_dispute`,
  `e2e_vm_dispute_ruled_end` and `e2e_vm_introduction`.
  Done, all passing. The VM buyer 388, the VM storefront 1178 unit and 788 integration, `core/buyer`
  370, `kit/contact-exchange` 226, `kit/deal-lifecycle-buyer` 78, the bare-metal storefront 811 and
  buyer 90, the credits buyer 44.

  End-to-end, by reading, with none run here: `e2e_vm_dispute_ruled_end` uses the storefront's client
  through the harness, so it is 10h's evidence and not this section's. `e2e_vm_rate_servicing` and
  `e2e_listing_shapes` buy with `market buy`, and are added. So do the VM qualification and live
  modules, which need a real host or real payments. None is owed by a push.

What a buyer can see change:

- A refusal is reported by its operation, status and the storefront's detail, where it was the
  request's URL and the raw body.
- An introduction command, `request-introduction`, and a resumed settle whose status read or
  payments commit the storefront refuses, say so in one line and exit 1, where they ended in a
  traceback with the same code. The last two also end their run's log. The introduction commands are
  the bare-metal buyer's too. A resumed settle whose submission is refused exits 5, as before.
- The negotiation and settlement commands report a storefront that cannot be reached in the
  transport's words, without the request's URL. The exit codes are as they were.

Outside the plan:

- `market service` signed its heartbeats by hand; the generated client sends them.
- `core_buyer`'s `STOREFRONT_FAILURES` now holds what a generated client raises for a verified answer
  outside its class, which had ended the credits and VM buyers' commands in a traceback.
  `failure_text` names the faulty members and none of their values.

Declined, or left as it was:

- An introduction command against a storefront that does not answer, or answers outside its class,
  still ends in a traceback: the kit's commands know the shared refusal alone.
- A lifecycle answer outside its model is raised as pydantic's error, not `LifecycleCallError`.
- `test_introduction_cli.py` replaces the identity function `introduction_cli` imports: that module
  offers no factory of its own, the gap in `ROADMAP.md` that `test-placement.md` cites.

## 10j. The bare-metal storefront and its client

Delivers the bare-metal storefront's operations, 52 with the pool-override read split, as
10h does the VM's: D8 to D12, D14, D16, D22, D24 and D27. Implements the same requirements for
this storefront.

- [x] 10j.1 Write the specification from this storefront as it answers, whatever the VM's
  says, compare it before any route changes, and run the suites with the answer check (D10,
  D14). The pool-override read is the only difference allowed. Verify: `make
  compare-service-routes SERVICE=bare-metal-storefront` names it and no other. Record it.
  Done, before any route changed: 52 operations. `make check-api-specifications` passed over six
  specifications, and `make compare-service-routes SERVICE=bare-metal-storefront` answered one
  line, "operation get_pool_override: the application serves no GET
  /api/v1/admin/pool-overrides/entry". The suite as found passed, 811 tests, with every answer it
  was given recorded, and each was then held to the specification. One disagreement was left, the
  single override answered by the list's path. That corrected one member: a lease report's
  `status` is also `recorded`. The members no schema named were the health answer's always-null
  ones, FastAPI's own detail of a refused body, and the terms of the loops' reports.
  `get_pool_override` and `get_system_health` were answered by no test then.
- [x] 10j.2 Switch every route in one commit (D9, D14, D22, D24), deleting the per-route
  admission and its declaration tests. Require pydantic 2.14, and read the handlers for members a
  caller may leave out (D27). Verify: 10h.3's application integration cases, for
  this storefront.
  Done. The seller's close stands for the publication operation, which this storefront does not have.
  Not shown by a test of its own: a member left out of a settlement trial or a capacity-released
  report. Four bodies are read raw and held to no schema by a test, as in 10h: a lease's end, the
  lifecycle's command and message, and the time.
- [x] 10j.3 Generate `domains/bare_metal/storefront-client`, and move this storefront's
  operator commands, its suites, its examples and those of `kit/deal-servicing` onto it (D12,
  D16). Delete the hand-written pool-override client and the introduction clients of
  `kit/contact-exchange` that nothing calls any more. Verify: `deals preempt` and the
  introduction and pool-override commands pass their command tests, and the examples run.
  Done, but for the examples of `kit/deal-servicing`. The storefront's one introduction command,
  `redeliver-introduction`, calls no storefront. `examples/lifecycle_first_use.py` ran in each of
  its three modes.

  Deviation: `kit/deal-servicing` is market-neutral, and an example over the bare-metal client
  would make it depend on a domain. Its route examples and tests run over the kit's handlers,
  mounted from a specification of the five lifecycle operations in `examples/lifecycle_app.py` and
  called through `kit/deal-lifecycle-buyer`'s `StorefrontPeer`. All ten examples ran.

  Deleted beside those the task names: the lease-ready evidence's clients and route contract in
  `domains/bare_metal`, whose check of an answer stays as `signed_lease_ready_evidence`; the kit's
  lifecycle router; and the routers form of `kit/storefront`'s composition.
- [x] 10j.4 Move the bare-metal lane's storefront calls onto it, with the answer check beneath
  (D16). Verify: `make test-e2e-unit` passes.
  Done. `tests/helpers/storefront.py` builds both compute storefronts' clients. `make
  test-e2e-unit` passes: 1779 unit and 34 integration. No lane ran. The
  scenarios were type-checked once, by hand; a value that reached a scenario untyped was not
  checked.
- [x] 10j.5 Verification. Unit, library integration and application integration:
  both compute storefronts', the kits' and the lane's own suites, `make check-packaging`, `make
  check-typescript-clients` and the pre-commit run pass.

  End-to-end: `e2e_bare_metal_publication`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`, `e2e_bare_metal_rate_servicing`,
  `e2e_bare_metal_introduction` and `e2e_bare_metal_unbacked_introduction`.
  Done, all passing, with `make test-core`, `make test-release-tooling` and the credits storefront's
  suite. The bare-metal storefront 817, the VM storefront 1178 unit and 788 integration, the new
  client 17, `domains/bare_metal` 224.

  End-to-end, by reading: the plan's scenarios exercise the deployed storefront through this
  client, and so do `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute` and
  `e2e_bare_metal_rate_watchdog`: every default scenario of the bare-metal lane. The real-host
  modules use it too and are in no lane. Lane time's kinds and the refund's retry are shared, so a
  VM lane run also covers those. None is owed by a push.

What a caller of the storefront can see change:

- A path with a slash more is answered 404 where it was redirected.
- One pool override is read at `/api/v1/admin/pool-overrides/entry`; the list given an
  `offering_mode` is answered as a list.
- `/openapi.json` answers the specification itself, with its title, description and version.
- The health and status answers no longer carry the members that were always null, among them the
  health's `provisioning_contract_version`; a service's status leaves out
  `settlement_manual_required`, which was null to it.
- A forced acceptance takes its amount as decimal digits in text alone.
- A request to set the time, where time is not injected, is answered 404 as an operation the
  storefront does not serve.

What an operator can see change:

- A command reports a refusal as "HTTP <status>: <reason>".
- `pool-override set` refuses a document that is not a record, one with a misspelt field for
  instance, before sending it, where the storefront refused it.

Outside the plan:

- This storefront refuses an operator's deletion of an introduction with 404 while contact exchange is
  disabled, though it still serves the deals revealed before. For it,
  `kit/contact-exchange-storefront`'s `introduction_handlers` takes the composition a deletion goes
  through apart from the one that serves introductions.
- The designs of `kit-owned-storefront-shell` and `own-settlement-evidence-in-kit` say what is so now
  where they cited what this section deleted; their decisions and questions are untouched.

Declined:

- Sharing the hand-written half of this client with the VM's, which it matches but for its names:
  D12 has each package subclass its own generated classes, and the shared part of signing is in
  `kit/signed-http`.
- Moving `signed_lease_ready_evidence` out of `domains/bare_metal`: only tests and the lane call it,
  but it is the rule by which a caller checks that the evidence matches its digest.

Handoff:

- This storefront's path parameter is `negotiation_id` wherever the VM's is `neg_id` or
  `escrow_uid`; a call by keyword does not fit both.
- Closeout: `production-code.md`'s reference instance; `kit/pool-overrides`, which has neither a
  contract nor a client now; and the "signed-resource contract" that `storefront-publication`'s
  requirement on bare metal's pool overrides still names.
- Closeout, with 11.6: `kit-owned-storefront-shell`'s decisions and questions still weigh the
  admission core's per-route and table forms and a mounted lifecycle router, which no storefront
  has now. Its design session must reread them.

## 10k. The bare-metal buyer, and provisioning's calls to storefronts

Delivers the last two callers of the old storefront client: the bare-metal buyer, as 10i
does the VM's, and the provisioning service's four calls (D15, D19). Implements, for this
buyer, the requirements of 10i, and "The provisioning service's storefront calls fit both
compute storefronts".

- [x] 10k.1 Move the bare-metal buyer's openings, settles, ends, watchdog and introductions
  onto its storefront's client (D15, D19), and rewrite the tests bound to `core_buyer`'s
  transport. `market bare-metal teardown` stays the deprecated alias its requirement states.
  Verify: 10i.2's and 10i.3's cases for this buyer, a unit test holding its client to each
  Protocol it supplies, and the alias printing its notice and the end's progress alone.
  Done, by tests at the three levels. `fulfillment.py`, the hand-built transport, and
  `kit/contact-exchange`'s `DirectIntroductionCalls` are deleted. No run log written by an earlier
  release's own command is among those recovered. The lost settle proves the calls and the
  storefront, not a command: this buyer's commands bargain no amount, and commit through the
  lifecycle rather than settle. That a site's report keeps its bytes is proved in 10i.3, over the
  VM's client and not here.
- [x] 10k.2 Make provisioning's four storefront calls through the VM storefront's client, with
  no setting naming the storefront's kind (D19). Verify: a test holds each request, and the
  parts of each answer the service reads, to both compute storefronts' specifications, and
  fails naming the storefront and the operation over an altered copy of the bare-metal one.
  Done, by the service's `test_storefront_calls.py`; `test_lease_end_route.py` holds the provisioning
  contracts' `LEASE_ENDED_CALLBACK` to both. The service reads a lease-ended report's `status` from
  the storefront's own JSON: the VM's class admits `no_deal` alone, and the bare-metal storefront
  also answers `recorded`. Neither specification declares the `unsupported` status, nor a 405 or 501
  answer: only an older storefront gives them, and the service still parks on each.
- [x] 10k.3 Verify that delivery behaves as it did: the outbox's retries, a report repeated
  under its identity, and a storefront that is down (D19). Verify: the service's
  `test_capacity_released_callbacks.py`, `test_lease_end_reports.py` and
  `test_operator_events_api.py` pass over the new client.
  Done. The three pass, with `test_paused_site_sends.py` and `test_storefront_outbox_migration.py`.
  One thing changed, by intent: a lease-ended report states as its origin the instant its event was
  recorded, as the capacity callback already did, where it stated the time of the send. So a report
  repeated after the service restarts is an exact retry, where it was a changed reuse of its
  request ID. At 0d1183861 `test_lease_end_reports.py` fails in that one test of 16. The client
  sends a report's members in another order than the service stored them; the signed payload within
  is the same string.
- [x] 10k.4 Verification. Unit, library integration and application integration:
  the bare-metal, provisioning, `core` and kit suites, `make check-packaging` and the pre-commit run
  pass.

  End-to-end: `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute`,
  `e2e_bare_metal_rate_watchdog` and `e2e_bare_metal_introduction` for the buyer;
  `e2e_compute_dynamic_listings`, `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`
  for provisioning's calls to each storefront.
  Done, all passing. The bare-metal buyer 114, the bare-metal storefront 819, the provisioning service
  298 unit and 736 integration, `kit/contact-exchange` 150, `core/buyer` 370, the lane's own 1780
  unit and 34 integration. `make -C provisioning/compute/service first-use-lease-end` runs.

  End-to-end, by reading, with none run here: the plan's scenarios for the buyer run its commands,
  and so do `e2e_bare_metal_payment_deal` and `e2e_bare_metal_rate_servicing`;
  `e2e_bare_metal_unbacked_introduction` and `e2e_bare_metal_mock_deal` read a delivery or end
  through the client the lane builds for its buyer. For provisioning, `e2e_vm_rate_servicing` and
  `e2e_bare_metal_rate_servicing` send a capacity callback and a lease-ended report to each
  storefront, and so do `e2e_deal` and `e2e_bare_metal_mock_deal`; `e2e_deal` also reads the
  service's status of its storefront. `e2e_compute_dynamic_listings`, which the plan names, posts
  its release itself and exercises none of these calls. None is owed by a push.

What a buyer can see change:

- `buy` and `request-introduction` report a negotiation the storefront refuses, or does not answer,
  in one line with its reason, end the run's log and exit 1, where they ended in a traceback with
  the same code and an open run. `result`, `access`, and a watched `buy` whose delivery read fails
  report it the same way, the last leaving the deal unmonitored as before.
- A refusal is reported by its operation, status and the storefront's detail, as 10i has it.

What an operator can see change:

- An abandoned capacity callback's recorded error gives the storefront's reason alone after its
  status.
- The provisioning service's status gives the client's words for a storefront it cannot reach.

Outside the plan:

- The designs of `buyers-use-the-storefront-client` and `kit-owned-storefront-shell` name what is
  there now where they cited the deleted transport. The first's table still describes the VM and
  credits buyers' requests as they were before 10e and 10i; its design says it is owed a
  reverification.

Declined:

- Splitting the buyer's flat `tests/` by level: its place predates this section. It has a row in the
  changes index, as the VM buyer's has.

For later callers: `RefusalError` has a status also when the answer could not be verified. Code that
reads a 404 as absence must look at `unverified` first, as the lane's `fulfillment_or_none` does.

## 10l. What nothing uses any more

Delivers the retirements that end the second round: the old shared clients, `core_buyer`'s
transport, the per-route admission form and the conversion's own tooling (D9, D12, D15, D18
and D20). Implements what remains of "Each service has one generated client" and "A
production buyer reaches a storefront only through its client".

- [x] 10l.1 Delete the five client packages (D12), once a search finds no importer: their
  release entries, table rows, Make targets, locks' references and the citations of them. Any helper
  still used is in the package owning its subject, and the shared test fixtures are with their
  producers. Verify: `make check-packaging` and `make test-release-tooling` pass.
  Done. Deleted: `arkhai-core-storefront-client`, `arkhai-kit-site-client`,
  `arkhai-kit-resource-pools-client`, `arkhai-kit-deal-lifecycle-client` and
  `arkhai-vms-provisioning-operator-client`. No import, dependency, lock or Make target names any of
  them. Their fixtures had no other user and went too. `kit/site`'s suite calls its authority
  through a signed caller of its own (`kit/site/tests/integration/site_authority.py`). Both targets
  pass, the second with 2006 tests.
- [x] 10l.2 Delete `core_buyer`'s transport, its request signing and answer verification, and
  the tests of 7.3's cases that repeat `kit/signed-http`'s (D15, D20). Verify: `make
  test-core` passes, and a test in each buyer's package holds that no production module there
  or in `core_buyer` names a storefront route or signs a storefront request.
  Done. The test, in each buyer's `test_storefront_calls.py`, is
  `test_every_request_to_a_storefront_is_its_client_s`, a compliance check with no test level. It
  reads the source for a string holding a path of the storefront's specification, up to its first
  parameter, or for a name that signs a request. So it does not find a help text saying `/settle`
  alone, nor a path built from pieces. Its reader is `kit/signed-http`'s shipped fixture
  `hand_made_calls`. At bd534ecc5 its case over `core_buyer` fails in each buyer's suite, and its
  case over the buyer's own package passes.
- [x] 10l.3 Delete the per-route admission form, the unmatched-request fallback, the startup
  inventory, the path-pattern route table, the routers the route kits still carry and
  `core/storefront`'s OpenAPI assembly (D9). Verify: `make -C kit test-authenticated-requests`
  passes, and every service starts.
  Done. `kit/authenticated-requests` keeps one form: `ServiceRoutes` and `install_service`. Its suite
  passes, 347. That every service starts is shown in process, by the six services' application
  integration suites; none was started as a process of its own here. Two things stay:
  `served_routes` still walks a router the framework includes lazily, since `ServiceRoutes` refuses
  an undeclared route found there; and `LIFECYCLE_ROUTES` in `kit/deal-lifecycle-contracts`, whose
  operation names `kit/deal-lifecycle` and `kit/deal-servicing` read, though only tests read its
  paths and roles.
- [x] 10l.4 Delete `compare_service_routes.py`, its target and its tests, since every service's
  routes now come from its specification and the comparison would be circular (D14, D18).
  Verify: `make test-release-tooling` passes.
  Done.
- [x] 10l.5 Verification. All levels below system:
  - `make test` and `make check-packaging` pass;
  - `make check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev` and
    `make check-typescript-clients` pass over six specifications;
  - `make check-architecture-change CHANGE=establish-shared-sdk-contract` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: every default scenario of the three lanes, since each now runs with none of
  the deleted code installed.
  Owed by validation (ci tests.yml): job `check · api specifications` — six specifications are checked, compared with `dev`, and compiled in TypeScript.
  Done. All of these pass. `dev` and the newest release hold none of the specifications, so the
  comparison has nothing to compare any with yet. No scenario was run here.

What a buyer can see change:

- Two errors of a negotiation that opens badly no longer name the route: "Unexpected seller action
  on opening a negotiation", and "The seller countered an opening and named no negotiation_id".

What an operator or a caller can see change:

- Nothing in what the services answer. `make compare-service-routes` is gone.

Outside the plan:

- The designs of `kit-owned-storefront-shell` and
  `buyers-use-the-storefront-client` still weigh the deleted admission form and transport as they
  stood: each opens by saying it is owed a reverification against this change.
- `site-capacity`'s architecture, "Typed site clients", is already corrected, which 11.9 had left to
  closeout.
- Three examples under `docs/attachments/` import the deleted clients. They are dated records and
  stay as they are.

Handoff:

- `make compare-api-specifications` takes the branch without its remote, `CHANGE_BASE=dev`; it
  refuses `origin/dev`.

Fixed at round 3's triage (`reviews/104-implementation-owner.triage.md`):

- O4, of 10j.3: three examples of `kit/deal-servicing` ran only with the kit's integration tests on
  `PYTHONPATH`, where `lifecycle_app.py` was. It is in `examples/`, and the kit's pytest settings
  name that folder. `make -C kit/deal-servicing test`: 242 pass; its `first-use` runs all ten
  examples with no prefix.
- O2, of the six client packages: no file calls the package generated any more, and `__init__.py` says
  that `generated/` alone is.
- O3, outside the plan: `make dist-registry`, an alias nothing called, is deleted.
- Declined: moving `verified_by`, which a route test alone calls, out of `lifecycle_app.py`, since it
  goes with the module's other calls. The bare-metal storefront's own example still runs with its
  tests on `PYTHONPATH`; it predates the change, and the owner was told that it stays.
- `make check-packaging`, `make test` and the pre-commit run pass.

Fixed at the triage of the pre-closeout review of `dev`'s merge
(`reviews/119-pre-closeout.triage.md`):

- F1, of 7, 10e, 10g, 10h and 10j: four operations hold a request until something happens or a wait
  ends, and the generated clients gave up on them after 30 seconds, which can be before the service
  answers. They are the storefronts' `get_events` (`wait_seconds`) and `wait_for_settlement`
  (`timeout`), and provisioning's `drain_jobs` and `wait_for_job` (`timeout`). An answer is now
  waited for until the client's own timeout past the hold, by the value the call gives or the
  specification's default. Reaching the service still takes the client's timeout alone, and a time
  the call gives itself is kept. `CheckedRequests.held_by` in `kit/signed-http` does it, and each of
  the four clients names its parameters there. No specification changes. The review found the first
  operation, and the owner accepted the wider fix.
- The end-to-end harness's own three allowances for the same calls are gone.
- Checks. Unit: `kit/signed-http` 311, the VM storefront's client 21, the bare-metal storefront's 21,
  the API-credit storefront's 15, provisioning's 65, the registry's 54, the API-credit service's 9,
  and the harness's 2014. No scenario ran. At d9b4416ab the new cases that hold a request fail in
  each of the four client suites, on the timeout sent. The pre-commit run passes.
- Declined: renaming `held_by`.

Handoff to 11.9: the companion's "Clients and signing" says how long a client waits for an operation
that holds its request, and that a new one's parameter is named in its client by hand.

## 11. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only, and a part that needs a code edit
returns the change to implementation.

- [x] 11.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`,
  `change-workflow check change-names establish-shared-sdk-contract` and
  `change-workflow check task-references establish-shared-sdk-contract`. Read what sections
  5 to 10l added for wording that narrates the conversion or names a review, a decision or a
  task: the build tool, the scripts, both kits, the handlers, the client packages, the tests, and the
  descriptions inside the six specifications. Anything to rewrite returns the change to
  implementation.
  Done. The three checks pass. The comments and docstrings the sections added, and the six
  specifications' descriptions, were read: they describe the system as it is and name no change,
  review or decision. Nothing returns to implementation.
- [x] 11.2 **Import placement — confirm.** Check the imports the change added: the build tool, the scripts,
  the kits, each service's handler table and its contributions, and the hand-written parts of
  the clients. One that should move returns the change to implementation.
  Done. Three added imports are local, each with its reason: `tomllib` or `tomli` by version in
  `class_agreement.py`, a `Protocol` under `TYPE_CHECKING` in `kit/signed-http`'s `clients.py`, and
  the one `openapi_build/cli.py` states. None should move.
- [x] 11.3 **Documentation compliance.** Re-check D8 to D32 against the workflow's placement
  rules and `openspec/README.md`, "Documentation placement". Confirm the documents 11.9
  writes describe the current state, with no wording relative to the change.
  Done. Each of D8 to D32 is placed by the record in `design.md`, whose paths, anchors and headings
  were checked to exist or to be in a delta. The added lines of every permanent document were
  searched for wording relative to a change, and none holds any. No permanent document names this
  change.
- [x] 11.4 **Narrative compression.** Shorten the completed tasks' notes, those of sections 1
  to 4 included, to final behaviour, material evidence, deferred work and destinations. The
  comparisons D14 asks for keep their results. Rationale moves into `design.md` first.
  Done. Sections 1 to 10l went from about 3,790 lines to about 1,890, with every task, its number,
  each `End-to-end:` and `Owed by validation:` passage, 8.1's trial table and the comparisons of
  9.2, 10d.2, 10e.1, 10f.2, 10h.1 and 10j.1 kept whole. Rationale the design did not hold is its
  "What the implementation found". One cell of D19's table was wrong and is corrected: no storefront
  command supplies an introduction call (10i.1). Gaps the notes left with no owner are in the change
  index, "Unowned work from `establish-shared-sdk-contract`".
- [x] 11.5 **Roadmap currency.** The change sits under the change index's lesser goal
  "Package and release readiness" and serves no roadmap goal. Confirm that
  `docs/development/ROADMAP.md` names no gap this change closes and that 10l corrected its
  citations of the deleted clients, and record that disposition in the promotion record.
  Done. No goal is affected and no gap is closed. No citation of a deleted client remains. Two
  sentences of a completed goal's current state are corrected: the provisioning service refuses two
  paths one request could match alike, and the mock mechanism's calls are in its generated client.
- [x] 11.6 **Campaign index currency.** Update the change's row in
  `openspec/changes/README.md`, and the rows that say what this change took or left:
  `buyers-use-the-storefront-client`, `kit-owned-storefront-shell`,
  `complete-service-identity-lifecycle`, `generate-typescript-clients`,
  `sign-multi-language-credits-middleware`, `move-settle-out-of-core`,
  `unify-vm-and-bare-metal-storefronts`, `align-package-paths-with-layers` and
  `discover-open-ended-compute-listings`. Leave each `Depends on` for archive cleanup. Run
  `make check-change-index`.
  Done; `make check-change-index` passes. The change's row, and those of the nine changes, say what
  was taken or left; each `Depends on` stays. `kit-owned-storefront-shell`'s row says its design
  still weighs what is deleted. The proposal and design of it and the design of
  `buyers-use-the-storefront-client` cite the renamed guidance sections. Two unowned items are added
  beneath the package campaign.
- [x] 11.7 **Packaging.** Run `make check-packaging` and resolve every failure, then
  `make check-architecture-change CHANGE=establish-shared-sdk-contract`. The change owns no
  architecture row. Run `make check-agent-skills`, since the change edits
  `.agents/evidence/helm.md`.
  Done, through `change-workflow run pre-archive`: `make check-packaging` and
  `make check-architecture-change` pass, the change owning no architecture row, as does
  `make check-agent-skills`.
- [x] 11.8 **End-to-end pipeline.** Record the pipeline run the latest passing validation
  gathered, its result, and the scenarios sections 9 to 10l name, from that validation's
  record.
  Done, from validation 126 (`reviews/126-validation.md`), of d79a6fc28, the commit closeout starts
  from: closeout changes no code, nothing was waived, and the run is later than the last code fix.
  `e2e.yml` run 52925226007 concluded `success` with the VM, bare-metal and API-credit lanes and the
  native Ansible gate, which hold every scenario sections 9 to 10l name. The validation did not read
  the scenarios one by one. In the log it gathered, 320 test results are shown, all passed: the four
  of the API-credit lane whole, and the first part of the other two lanes, whose output the log cuts
  short. For the rest the evidence is the jobs' conclusion, which a failed test would have changed
  and a skipped one would not.
  Owed observations: `tests.yml` run 52929985016, `success`, 42 jobs and none failed, meets the owed
  lines of sections 7, 8, 9, 10a, 10b, 10c, 10d and 10l. Local and Helm evidence passed.
- [x] 11.9 **Promotion.** Write the permanent documents and complete the design promotion
  record. The archive writes every `spec.md`; the rest is written here:
  - **The capability.** Its companion, `architecture.md` in
    `openspec/specs/service-api-contracts/`, with these sections: "One specification for each
    service" (D10, D24: complete, its own, and why it names no address); "The two extensions"
    (D11, D22: the fields, why a resource is text alone, and why a service declares its own
    conditions); "From specification to routes" (D9, D23's exception); "Classes" (D8: the
    mapping and what it lists); "Clients and signing" (D12, D20); "The order in which a
    request is checked", "Versions and breaks" and "What identifies a publication" (D16,
    D17). Its row, "Service API contracts", in `openspec/specs/README.md`, "Capabilities",
    after "Review artifacts". And the tool's row, "OpenAPI build (`openapi-build`)", beside "Build
    inventory", with its specification and, like it, no companion.
  - **D8** to the archive's merge of "A service's classes agree with its specification", and
    the companion.
  - **D9** to the merge of "A service serves exactly the operations its specification
    declares"; and `openspec/specs/marketplace-identity/architecture.md`, "The admission
    core", which describes one form. What still describes the registry's routes as mounted or
    declared one by one: `openspec/specs/registry-discovery/architecture.md`, "Write
    admission"; `openspec/specs/buyer-compute-rfqs/architecture.md`, where RFQs are switched
    off and "Current limits"; and `openspec/specs/buyer-compute-rfqs/testing.md`, on
    `rfqs_offered`. And `openspec/specs/physical-provisioning/architecture.md`, "Canonical
    requests, durable replay, and signed responses", which describes admission as a middleware
    over one assembled route table, with route errors, client errors and path patterns that are
    gone.
  - **D10** to the merge of "Each service has one complete API specification";
    `docs/development/ARCHITECTURE.md`, a new subsection "Service API specifications" under
    "Package and dependency layers", after "Registry self-description"; and
    `docs/guidance/repository/production-code.md`, "Route contracts and their HTTP binding".
  - **D11** to the merge of "A specification declares how each operation is admitted", "A
    signed operation states its resource as a template" and `storefront-publication`'s "One
    pool override is read by an operation of its own", with
    `openspec/specs/storefront-publication/architecture.md`, "Storefront pool overrides".
  - **D12** to the merge of "Each service has one generated client";
    `docs/development/ARCHITECTURE.md`, "Family kits" and "Kit areas"; and
    `openspec/specs/site-capacity/architecture.md`, "Typed site clients".
  - **D13** to `generated-code.md`, new in `docs/guidance/engineering/`;
    `docs/guidance/engineering/packaging-hatchling.md`, "The wheel target names the one
    package"; `docs/guidance/repository/project-layout.md`, "Project layout", and
    `docs/guidance/repository/packaging-checks.md`, "Checks", which state the `artifacts`
    entry; the documents section 6's handoff lists; the merge of `openapi-build`'s "Generated
    folders are made current by digest"; and the merge of "Generated code is
    built, never committed, and reused by digest" and "No service image holds a code
    generator".
  - **D14**, **D18** and **D28** have no permanent destination.
  - **D15** to the merge of `buyer-orchestration`'s "A production buyer reaches a storefront
    only through its client", and `openspec/specs/buyer-orchestration/architecture.md`,
    "Identity-first execution". The rest is in the change index (11.6).
  - **D16** to the merge of `openapi-build`'s "An incompatible difference without its version is
    refused", of "A specification's version says when it breaks", "Answers are
    held to the specification" and `registry-discovery`'s key-issuance requirement;
    `docs/guidance/repository/package-versions.md`, "Versioning policy";
    `docs/development/TESTING.md`, "2. Integration Tests"; the commands in
    `docs/development/VALIDATION_RUNBOOK.md`, "4. Code-Level Tests"; and
    `openspec/specs/registry-discovery/architecture.md`, "The recorded contract".
  - **D17** to the companion, and the merge of `registry-discovery`'s "Discovery's behaviour
    is recorded in examples".
  - **D19** to the merges of `physical-provisioning`'s "The provisioning service's storefront
    calls fit both compute storefronts" and `contact-exchange-settlement`'s "The mechanism
    owns the buyer's introduction commands"; `docs/guidance/repository/production-code.md`, a
    new section "Shared code states the calls it needs"; and
    `openspec/specs/physical-provisioning/architecture.md`, "Scheme, credential, and package
    boundaries".
  - **D20** to the merge of "Generated clients sign and verify through one transport" and "A
    client reports a refusal in one form"; `docs/guidance/repository/package-layers.md`,
    "Kind", beside the allowlist section 7 changed; and `docs/development/ARCHITECTURE.md`,
    "Kit areas", with its diagram, `docs/development/diagrams/kit-areas.drawio`. Its table goes to
    the companion.
  - **D21** to `docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP
    binding", with `docs/guidance/engineering/route-contract-pattern.drawio` redrawn and
    exported by `make diagrams`; the same new `generated-code.md`, with a `generated-code` row
    in `docs/guidance/engineering/README.md`, "Tags";
    `docs/guidance/engineering/integration-tests.md`, "No raw calls: the typed client is the
    contract" and "Sync and async client parity";
    `docs/guidance/engineering/contract-fixtures.md`; and, beside the repository files named
    above, `docs/guidance/repository/test-placement.md`, "Contract fixtures", and
    `docs/guidance/repository/contract-conformance.md`, "Cross-language contract
    conformance", for the signed resource's shared examples; and
    `docs/guidance/repository/python-version.md`, a new section "A build may assume Python".
  - **D22** to the merge of the two requirements D9 and D11 name, and the companion.
  - **D23** to the merges in `api-credits` and of the three exceptions in this capability;
    and `openspec/specs/api-credits/configuration.md`, "The shared admin key". The cookbook is
    10e's.
  - **D24** to the merge of "Each service has one complete API specification", and the
    companion.

  - **D25** to the merge of `openapi-build`'s "A settings file supplies the services" and "A
    repository's own rules are a module it names"; the tool's `README.md`, written in 10a and
    confirmed here; `docs/development/ARCHITECTURE.md`, "Service API specifications", that the
    build's half is a tool of its own; and the companion, "Versions and breaks", for what this
    repository's rules module judges.
  - **D26** to the same new `generated-code.md`; the merge of "No service image holds a code
    generator"; and `docs/guidance/repository/packaging-checks.md`, "Checks", for the refusal of a
    project that depends on the tool.
  - **D27** to the merge of `openapi-build`'s "A generated class keeps its schema's closed and
    null rules" and of "A service's classes agree with its specification"; and the companion,
    "Classes", for how a handler reads an omitted member.
  - **D29** and **D30** to the merge of `openapi-build`'s "The tool's commands report in one
    form", "A specification no client can be made from is refused", "A specification's TypeScript
    client compiles" and "The programs the tool runs are pinned with it"; and the tool's
    `README.md`.
  - **D31** to the merge of `openapi-build`'s "The build tool stands alone"; the tool's
    `README.md`; `tools/README.md`, "Standalone infrastructure components", a new entry; and
    `docs/guidance/repository/package-layers.md`, "Kind", its list of standalone components.
  - **D32** to `docs/guidance/repository/package-layers.md`, "Layers", which names the one module
    loaded by name; `docs/development/TESTING.md`, "2. Integration Tests", where the tool's tests
    run; and `tools/README.md`, the same entry.

  Run `make check-spec-index CHANGE=establish-shared-sdk-contract`,
  `make check-capability-index` and `make check-diagrams`.
  Done. The record is `design.md`, "Design promotion record", and every document it names is written
  but the `spec.md` files, which the archive writes. Beside the list above: the companions of
  `api-credits`, `compute-delivery`, `deployment-state`, `injected-time`, `resource-pool-management`
  and `site-capacity`'s `testing.md`, which described the deleted clients or route tables;
  `market-change-workflow`'s README, on what comment hygiene skips; and a row of the release
  handbook's "Compatibility to retire". `test-placement.md`, `site-capacity`'s "Typed site clients",
  `registry-discovery`'s "The recorded contract" and `storefront-publication`'s "Storefront pool
  overrides" were read and already hold. "No raw calls: the typed client is the contract" keeps its
  title, which two tests' docstrings cite. `make check-spec-index` and `make check-diagrams` pass.
  The capability index's two new rows are added once the archive has created the `spec.md` files they
  link, since `make check-capability-index` refuses a row before its file.
- [x] 11.10 **Guidance placement.** Read each guidance section the change added, moved or
  rewrote against the layer test: D21's first four principles with a neutral example in the
  engineering layer, the last two in the repository's. Run `make check-guidance`.
  Done; `make check-guidance` passes. D21's first four principles are in the engineering layer with
  an orders service as their example, naming nothing of this repository; that shared code states its
  calls, and that a build may assume Python, are repository rules. No placement is left for a
  decision.
- [x] 11.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=establish-shared-sdk-contract` and `make check-citations
  CHANGE=establish-shared-sdk-contract`, and resolve every match, then `change-workflow
  openspec validate establish-shared-sdk-contract --strict`.
  Done: both checks and the strict validation pass, and `change-workflow run pre-commit
  establish-shared-sdk-contract` reports nothing failing.
- [x] 11.12 **Archival.** Run `change-workflow openspec archive
  establish-shared-sdk-contract -y`. It creates `service-api-contracts` and `openapi-build`
  and merges the other nine deltas: `api-credits`, `buyer-orchestration`, `contact-exchange-settlement`,
  `deal-lifecycle`, `physical-provisioning`, `registry-discovery`,
  `resource-pool-management`, `site-capacity` and `storefront-publication`. Correct any link
  it reports. Then read each merged `spec.md` against the code shipped, and fix there any
  text it trails.
  Done. The archive reported no link to correct. A script compared each `spec.md` with its delta and
  with the specification before: all 48 requirements are there once, as their deltas state them, and
  no other requirement, nor its order, changed. The two new specifications have a Purpose, and the
  capability index its two rows. Read against the code, these are corrected in the permanent
  specifications:
  - `service-api-contracts`: startup's refusal of an operation given two handlers, of a conditional
    path a less literal one would answer, and of a route the specification does not declare (5.3);
    and a client's wait past the hold of a held request (119 F1), which no requirement stated.
  - `openapi-build`: `unevaluatedProperties`, a member with a default, and a file that is no valid
    specification where a comparison looks.
  - `marketplace-identity`: a route's retry rule is declared in its service's specification, and the
    registry no longer authenticates in its routes.
  - `storefront-publication`: the evidence's digest is compared by `signed_lease_ready_evidence`, the
    clients that did it being deleted (10j.3); and "signed-resource contract".
  - `buyer-orchestration`, `physical-provisioning`, `resource-pool-management`, `site-capacity`,
    `compute-delivery`, `market-composition`, `api-credits` and `test-compatibility`: mentions of a
    route contract, a route table, or one storefront client for every market.
