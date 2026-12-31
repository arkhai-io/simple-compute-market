# Tasks

## Readiness

Planned 2026-12-28 against D8 to D24, and amended 2026-12-29 against `design.md` (D8 to D32), as
design review 73's triage left it (`reviews/73-design.triage.md`). The change lands on `dev`.

- **What stands.** Sections 1–4 are round 1 of the earlier design (D1–D7) and stay as they were
  recorded; "What round 1 left" below says what became of their output. Sections 5–10, the shared
  parts and the registry, are built and reviewed.
- **What the amendment changes.** Sections 10a–10c are new: the build tool, this repository's
  move onto it, and the registry's classes. The nine sections that were 10a–10i are now 10d–10l,
  none of them started, and every mention of them follows. Each gained what D25 and D27 ask of a
  service.
- **Order.** 10a, 10b and 10c are built in that order and reviewed before any service starts
  (D18, D28). 10d–10k then convert the other five services one at a time, and 10l deletes what
  nothing uses any more. A service's sections finish, with its suites passing, before the next
  service's begin.
- **Each service follows D14's four steps**: its specification is written from the application as
  it stands; the two are compared, and its tests run with the answer check, before any route
  changes; every route switches in one commit; its client is generated, its callers move, and
  what it replaces is deleted. The comparison's output is recorded in the task's note, since it
  cannot be repeated once the routes come from the specification.
- **Each service joins the build in the section that writes its specification** (D25): an entry
  in `openapi-build.toml`, with its classes' folder and, when its client is generated, its
  client's; and `generate-api-code` as a prerequisite of the target that builds each wheel
  carrying generated code.
- **Each service requires pydantic 2.14 from the commit that switches its routes** (D14, D27).
  Its handlers are read for every member a caller may leave out: one that is left out reads as
  `MISSING`, which is true in a condition and has no length. Each such handler has a test that
  leaves the member out.
- **Two forms meet in the shared packages for a while.** `kit/authenticated-requests` keeps the
  per-route form, and each route kit its present routers, until the last service using them
  switches. `core_buyer`'s transport and the old client packages stay until the last caller
  leaves them. Section 10l removes them all. No service runs in two forms, and no switch chooses
  between them (D14).
- **A path a section changes** — provisioning's trailing slashes, the pool-override read — is
  corrected in the same commit in every old client and script that still sends it (D14).
- **A citation is kept resolving as it breaks.** A section that deletes or moves a file a
  permanent document cites corrects that citation in the same section, and nothing else of the
  document. The rest of the promotion waits for closeout.
- **A new distribution** joins the repository in the section that creates it: its `Makefile` with
  `build`, `reinit` and `test`; its `dist-*` target in the release set and in `dist-ci`; its
  entry in `manifests/release-components.json` and row in
  `docs/guidance/repository/published-packages.md`; its lock, by `make lock`; its suite in the
  aggregate target of its directory, so that `make test` and the Tests workflow run it; and its
  `allowed-dependencies`. The build tool is the exception: it is a standalone component, in no
  release and built into no wheelhouse (D31). One version bump is taken for each package that
  changes.
- **Dependencies.** No change in `Depends on` gates implementation. `dev` is merged into this
  branch between the rounds. A route `dev` added to a service already converted joins that
  service's specification at the merge.
- **External inputs.** A machine that builds wheels downloads the pinned OpenAPI Generator and
  Java runtime once; the comparison and the TypeScript compile download theirs. A session that
  cannot reach a download stops and names it, and substitutes nothing unpinned.
- **Protected paths.** No task writes one.
- **The open questions** are prescribed by no task: the class cases as data, an `operationId` in
  another case, the TypeScript code written for a service, and where specifications and packages
  other than the tool are published. New packages join the release declaration as every internal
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
- **Kept until the last service has switched**: the route reader, extended into the
  comparison of D14 (tasks 8.3 and 10l.4).

No test has held a successful answer of the registry to a schema since the baseline went.
The answer check does from section 9 on (D16).

## 1. The release baseline and the operations' identities

Correction, 2026-12-28: this section's output was deleted at round 1's triage, and no later
task uses it ("What round 1 left" above).

Delivers the released service's identities and wire answers for the four reads,
captured from the newest marketplace release. Later sections freeze identities and
compare against this capture (D2, D5; "Each discovery operation declares its identity
and admission once", its released `operationId`).

Files:

- in `scripts/`, `capture_discovery_baseline.py`, and in `scripts/tests/` its tests,
  `test_capture_discovery_baseline.py`;
- in the discovery contract's `baseline/marketplace-v0.5.0/`: `operations.json`,
  `exchanges.json` and `README.md`. The directory takes the name of the captured
  release if a newer one is found.

- [x] 1.1 Find the newest marketplace release (D5): read `git tag -l 'marketplace-v*'`
  and `git ls-remote --tags origin 'marketplace-v*'`. Capture from it: from
  `marketplace-v0.5.0`, the initial reference, unless a newer release exists. Record
  the release and its commit in the baseline's `README.md`. Verify: the README names
  the tag, its full commit, and the command that captured it.

  Done: `git ls-remote` and the local tags name no release newer than
  `marketplace-v0.5.0`, commit `9f5eb034f55d53782dc4fa7c9458027690ca85fc`.
- [x] 1.2 Write `capture_discovery_baseline.py` in `scripts/` (D5, "Capture operation IDs
  and actual wire examples even where earlier schemas lack detail"). It runs in a
  worktree of the release, under that tree's own registry environment, and builds the
  released registry application in process. For each of the four reads it records:
  - the method, the path and the signed operation;
  - the served OpenAPI's `operationId` for that method and path, or its absence where
    the route is not in the served document.

  It drives the released application and records raw exchanges: the request's method,
  path, raw query and body, and the answer's status, headers and body bytes. The cases
  are:
  - the descriptor with the read gate off and on, and with RFQs on and off;
  - the filter specification and its `ETag`;
  - a search returning ten listings of seventeen, an empty page, an omitted status and
    an empty status;
  - a detail found and a detail missing.

  It signs through the release's own fixtures and test signers, which hold no real
  identifier. The record keeps the signed values and verifies them as verified
  outcomes, not as signature bytes.

  Verify: unit tests over an injected ASGI application. They cover the record's form,
  the case with no served `operationId`, and a refusal to write over an existing
  capture. They run through `make test-release-tooling`, its `TESTS` naming
  `test_capture_discovery_baseline.py`.

  Done: `test_capture_discovery_baseline.py` passes: four unit tests over an injected
  ASGI application, two of the records and the refused overwrite alone, and one over a
  temporary Git repository (external-process), refusing a tree that is not the release.
  `make test-release-tooling` now installs `httpx`, which the capture drives the
  application with. `--check` compares a new capture with the written one. The script
  takes its startup, migration and secrets from the release's suite, and signs with the
  release's `market_identity` directly: the suite signs only through pytest fixtures.
  No test covers `ReleasedRegistry`, which the capture itself runs.
- [x] 1.3 Run the capture, and commit `operations.json` and `exchanges.json` with the
  README's provenance (D5). Verify: a second run of the same command over the same
  release reproduces `operations.json` byte for byte, and `exchanges.json` up to the
  values the README names as varying (request IDs, signature values and timestamps).
  `make check-public-content` passes over the files.

  Done: captured from a worktree of the tag. `--check` over the same release passed,
  and a plain second run was refused, writing nothing. All four routes are in the served
  document, so each has a released `operationId`. The registry's time is held at one
  instant, so timestamps do not vary: only `Market-Request-ID` and `Signature` do.
  `make check-public-content` passes with the files staged.
- [x] 1.4 Verification. These are tooling tests:
  - `make test-release-tooling`, its `TESTS` naming
    `test_capture_discovery_baseline.py`, passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the capture, and none is owed. It reads a released tag in
  process.

  Done: `make test-release-tooling` with that `TESTS` passes, and so does
  `change-workflow run pre-commit`. Production modules are unchanged. End-to-end: none,
  confirmed. Owed by validation: nothing.

  Handoff:
  - The released listing answers carry `publication`, with the seller's signed request.
    Its request IDs are derived from the listing IDs in the capture, or no search or
    detail body would be reproducible.
  - The released application opens its engine as it is imported, so `DATABASE_URL` is
    set before the import.
  - The refusals section 2 declares are not in the capture, whose cases are 1.2's.
  - The clone has no local `dev`; "production unchanged" is read against
    `origin/dev`'s merge base.

## 2. The discovery bundle and its checks

Correction, 2026-12-28: D10 to D17 replace this section's bundle and checks. Task 8.5
deletes them, and section 9 writes the registry's whole specification.

Delivers the OpenAPI 3.1 bundle, its `x-scm-operation` declarations, its manifest and
its extension profile, with the check that refuses an incomplete or contradictory
bundle before anything is generated:
- D1, D2 and D4;
- "Each discovery operation declares its identity and admission once", its scenarios
  "A listing detail binds its listing", "A declaration is incomplete" and "Two method
  names collide";
- "Discovery clients share a checked contract", its scenario "Authentication
  information disappears".

Files:

- `sdk/contracts/discovery/openapi.json`, `sdk/contracts/discovery/manifest.json`
  and `sdk/contracts/discovery/README.md`;
- in `scripts/`, `sdk_contract.py`, and in `scripts/tests/`, `test_sdk_contract.py`;
- the root `Makefile`, its `check-sdk-contract` target.

- [x] 2.1 Author `openapi.json` for the four reads (D1, D2), in the released HTTP forms
  that section 1 captured.
  - **Identities.** Each operation's `operationId` is the released one where the
    release served one, and the stable protocol name where it did not.
  - **Listing search.** `status` defaults to open listings, and an empty `status`
    removes the restriction. The publisher pair is `publisher_scheme` with
    `publisher_identifier`. `limit` runs 1–200 with default 50, then `offset` and
    `filter_spec_etag`. Every other query parameter is a filter that the selected
    registry's filter specification names at runtime, and the bundle enumerates none.
  - **Listing detail.** `listing_id` is one lossless path segment.
  - **Responses.** Schemas are strict about required fields: `items`, `count` and
    `total_after_filter` on search, and `listing` on detail. The descriptor's fields
    follow `market_core.registry_descriptor`. The filter specification has `version`,
    `etag`, `listing_shape`, `filters`, an optional `schema`, and its `ETag` header.
    The schemas stay open to domain fields, keep integers unbounded, and tell an
    absent field from a null one.
  - **Refusals.** The released refusals are declared: `If-Match` (400), a stale
    `filter_spec_etag` (412 with `current_etag`), an unpaired publisher (400), a
    missing listing (404), and the admission refusals by body code.

  Verify: the validator of 2.5 accepts the document. Each response schema accepts the
  matching answer in section 1's `exchanges.json`, through a test in
  `test_sdk_contract.py`.

  Done: `test_sdk_contract.py` holds each captured answer's body to its response schema,
  refuses an answer lacking `items`, `count`, `total_after_filter`, `listing` or
  `filters`, and tells an absent descriptor field from a null one. The runtime filters are
  one free-form query parameter, `filters`, so the document names none.

  Outside the plan's files: `test_discovery_contract_refusals.py`, application
  integration over the unchanged registry with raw signed requests, holds its refusals to
  the declared schemas, on SQLite and PostgreSQL. It covers every declared status but 500
  and 503, and not the 401 for an account certificate or the 409 for a request still
  running. No test holds the `ETag` header to the document.
- [x] 2.2 Declare each operation's `x-scm-operation` exactly as D4 settles it:
  - `registry.descriptor.read` is public, with no signature, roles, resource or
    credential, and no read key whatever the read gate.
  - `filter.get`, `listing.list` and `listing.get` are signed, admit the read roles,
    take `RERUN`, and name the credential policy `registry.read-key`.
  - Only `listing.get` binds a resource, `listing_id`. `listing.list` declares its
    absence explicitly.

  Each declaration names its audience, the request and response profiles by version
  (`arkhai.market-request-signature.v3`, `arkhai.market-response-signature.v3`), and
  the extension's version. Verify: a unit test reads the four declarations from the
  committed document and asserts each field, `listing.get`'s binding and
  `listing.list`'s absence among them.

  Done: two unit tests assert every field of the four declarations. A third asserts each
  `operationId` and signed operation is the captured one. A public operation states its
  absences as `null` and an empty role list, so no field is ever left out.
- [x] 2.3 Write `manifest.json` (D1, D2):
  - the bundle version, 0.1.0;
  - the extension profile's version;
  - the identity profiles the declarations name;
  - each Python public method name, stable per operation;
  - each file of the bundle with its sha256, and the bundle's digest over them.

  Verify: the validator refuses a manifest whose digest or file list differs from the
  files.

  Done: `make refresh-sdk-contract` rewrites the file digests after an edit. The bundle's digest
  covers every file but the manifest and `baseline/`, which is evidence about a release
  and no part of what a consumer pins.
- [x] 2.4 Write `sdk/contracts/discovery/README.md`. It documents the profile and its
  rules for an independent client implementer (D1–D4), who needs no Python to read it:
  - the bundle's layout, its version and digest, and that a consumer pins both;
  - every `x-scm-operation` field, its access modes and retry policies;
  - the `registry.read-key` policy. With the read gate on, which the descriptor
    advertises as the `key-gated` posture, it asks for any active read- or
    write-scoped key; with the gate off it asks nothing. Native code enforces it, and
    no generated adapter enforces it again;
  - the evaluation order: signature, audience and resource, then role, then the
    read-key policy;
  - the method-name mapping and the collision rule;
  - filters resolved from the selected registry at runtime;
  - that a registry URL or a listing ID alone identifies no publication across
    marketplaces;
  - the versioning rule. An incompatible revision takes a new contract version: a
    minor bump before 1.0.0, a major one from 1.0.0, with an explicit migration.
    1.0.0 is a deliberate decision.

  Verify: the README's statements of each declaration match 2.2's test values, read by
  the reviewer of the round.

  Done. A unit test holds the README's declaration table to the document. The README also
  states what the plan's list omits and the registry does: the request-ID check between
  the role and the read key, `strict.<filter>`, and a filter's `requires`.
- [x] 2.5 Write the validator, `sdk_contract.py validate` (D1, D2, D4). It
  checks the document's OpenAPI 3.1 structure with an established validator library.
  It refuses, naming the operation and the field:
  - an unresolved reference;
  - an undeclared or unknown extension version;
  - a missing, conflicting or unknown `x-scm-operation` field or credential policy;
  - a signed operation without an exact retry policy;
  - a resource parameter absent from its path;
  - a public operation that declares roles, a resource or a credential;
  - a duplicate `operationId` or signed operation;
  - two Python method names that collide after name conversion;
  - a manifest that disagrees with the files.

  Verify: one unit test per refusal in `test_sdk_contract.py`, each over
  an altered copy of the committed bundle: the retry policy dropped, an unknown
  extension version, a resource absent from its path, two colliding method names, an
  unknown policy. A further test validates the committed bundle and passes.

  Done: `openapi-spec-validator` checks the document's structure. Each refusal has a unit
  test over an altered copy of the committed bundle, its digests refreshed so that the
  refusal under test is not hidden by the manifest's. A field given twice in one
  object is refused too, since `json` would keep the last and hide the conflict.
- [x] 2.6 Add `make check-sdk-contract`, which runs the validator over the committed
  bundle. Later sections extend it. Verify: it passes, and exits non-zero naming the
  operation over a copy with a declaration removed.

  Done: `make check-sdk-contract` passes. The command, run by hand over a copy with
  `listing.list`'s declaration removed, exits 1 naming
  `query_listings_listings_get`; a unit test holds the same for `listing.get`.
- [x] 2.7 Verification. These are tooling tests and a compliance check:
  - `make test-release-tooling`, its `TESTS` naming `test_sdk_contract.py`, passes;
  - `make test-deployment-packaging` passes;
  - `make check-sdk-contract` passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the bundle's checks, and none is owed. They read
  committed files.

  Done: `test_sdk_contract.py` (71 unit tests), `test_discovery_contract_refusals.py` on
  both databases, `make test-deployment-packaging`, `make check-sdk-contract` and
  `change-workflow run pre-commit` pass. Production modules are unchanged. End-to-end:
  none, confirmed. Owed by validation: nothing.

  Handoff:
  - An edit of any bundle file needs `make refresh-sdk-contract`, or the check refuses the
    digest.
  - `METHOD_NAMES` in `sdk_contract.py` is the one conversion of method names; the
    generator takes the converted names from it.
  - An unresolved reference is reported alone: the OpenAPI validator cannot walk a
    document holding one.
  - The released registry answers 422 for `limit` or `offset` out of range, which no task
    names; the document declares it.

## 3. The coverage inventory

Correction, 2026-12-28: there is no coverage inventory in the reviewed design. Task 8.5
deletes it, and task 8.3 keeps its route reader.

Delivers the classification of every route the market's applications serve, checked
against what each mounts in each optional configuration (D6; "Stable bindings and
explicit coverage", its scenario "A new optional route appears").

Files:

- `sdk/contracts/coverage.json`;
- in `scripts/`, `sdk_coverage.py`, and in `scripts/tests/`, `test_sdk_coverage.py`;
- the root `Makefile`'s `check-sdk-coverage` target, run by `check-sdk-contract`.

- [x] 3.1 Write `coverage.json` (D6). It has one row per method and path of each
  application that serves HTTP in the runtime service map: the registry, the VM,
  bare-metal and API-credit storefronts, the compute provisioning service, and any
  other HTTP application found there. Each row names:
  - the application, the method and path, and the signed operation;
  - the optional configuration that mounts it, such as RFQs or the injected-time
    route;
  - its consumers;
  - its status for each supported binding (`supported`, `pending` or `excluded`);
  - for an exclusion, its reason.

  Only an internal route is `excluded`. The four discovery reads are `supported` for
  Python, and every other public route is `pending`. Verify: 3.3's check passes over
  it.

  Done: 344 rows over six applications: 4 `supported`, 297 `pending`, 43 `excluded`. The
  sixth application is the API-credit service. `sdk/contracts/README.md`, a file the plan
  does not name, defines the fields. Three readings of the task are recorded there:
  - internal means a documentation page, or a route mounted only by a configuration for
    tests and local stacks, injected time or the provisioning service's mock profile. Admin,
    health and service-to-service routes are public, so `pending`;
  - `consumers` are the caller roles a route admits, or `admin` or `anyone` where it
    admits none, not a survey of who calls it. The check cannot tell those two apart;
  - `signed_operations` is a list, since a pool-override read serves two.

  The lane doubles and the API-credit sample application are not deployed market
  services, and have no rows.
- [x] 3.2 Write the route enumeration in `sdk_coverage.py` (D6, "against the
  server inventory"). For each application it lists the mounted methods and paths in
  each optional configuration, building the application in its own project
  environment as that project's integration tests build it. The registry is built with
  RFQs enabled and disabled. Verify: an external-process test of the registry with
  RFQs off lists no RFQ route, and with them on lists them.

  Done: each application is imported in its own project environment, refreshed first, from
  an empty directory and an empty user configuration, and its routes are read from the
  application. The registry with RFQs on refuses to start without a custody keyset, so the
  script makes a fresh one. The API-credit service signs nothing without its site
  configuration, so its operations are read from its route contracts, not its admission.

  The external-process test covers the registry alone, and finds no route under `/rfqs`
  with RFQs off. The operator's two routes under `/admin/rfqs` are mounted either way.
  The test is skipped where `make dist` has not built the wheels, and
  `make check-sdk-coverage` runs it with the skip refused. The other applications are read
  only by the check itself.
- [x] 3.3 Write the check (D6, "Fail on unclassified additions"). It fails, naming the
  application, method and path, on:
  - a mounted route without a row;
  - a row naming no mounted route;
  - a public route marked `excluded`;
  - a bundle operation that is not `supported` for every binding generated from it;
  - an operation of a `pending` or `excluded` row present in the bundle. Marking an
    operation pending therefore exposes no method.

  Verify: unit tests over injected route listings, one per refusal. They include an
  optional route mounted only under one configuration and missing from the inventory,
  which fails until its row records its status for each binding.

  Done. The check also refuses, each with a unit test, a route with two rows, a row that
  misstates its route's configuration, operations or caller roles, a malformed row, and a
  `supported` row no contract describes.
- [x] 3.4 Add `make check-sdk-coverage` to `check-sdk-contract`. Verify: `make
  check-sdk-coverage` passes over the committed inventory and the real applications.

  Done: `make check-sdk-coverage` passes over the committed inventory and the real
  applications, and `check-sdk-contract` runs it.
- [x] 3.5 Verification. Tooling unit tests, one external-process enumeration, and a
  compliance check:
  - `make test-release-tooling`, its `TESTS` naming `test_sdk_coverage.py`, passes;
  - `make check-sdk-contract` passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the inventory, and none is owed. It reads the
  applications in process.

  Done: `test_sdk_coverage.py` (26 unit tests and the external-process test),
  `make check-sdk-contract` and `change-workflow run pre-commit` pass. End-to-end: none,
  confirmed. Owed by validation: nothing.

  Handoff:
  - `make check-sdk-coverage`, and so `make check-sdk-contract`, needs the wheels
    `make dist` builds and `uv`; a CI job running it must build them first.
  - An application added to the runtime service map, or an optional configuration added to
    one, needs an entry in `APPLICATIONS` in `sdk_coverage.py`; no check finds one
    that is missing.

## 4. The pinned generator and reproducible bindings

Correction, 2026-12-28: the pins and the installer stay. Generated code is no longer
committed and templates are stock (D12, D13), so section 6 replaces the rest and task 8.5
deletes it.

Delivers a pinned OpenAPI Generator run offline into an empty tree, producing the
FastAPI and Python bindings deterministically from the bundle alone. This is proven
before any protocol behaviour is exercised, so a generator failure stands apart from a
protocol failure:
- D3 and D7;
- D1, each consumer pinning the bundle's version and digest;
- "Each discovery operation declares its identity and admission once", its scenario
  "A declaration is incomplete";
- "Stable bindings and explicit coverage", its sentence "Every supported binding SHALL
  be reproducible from the same pinned input".

Files:

- in `scripts/`, `openapi-generator-pins.toml` and `install_openapi_generator.py`,
  and in `scripts/tests/` its tests, `test_install_openapi_generator.py`;
- `sdk/generators/python-client/` and `sdk/generators/python-fastapi/`, the local
  templates and each generator's configuration;
- `sdk_contract.py`, its `generate` and `check-bindings`;
- the generated trees, `discovery_client/` and `discovery_server/` of `contract_bindings/`
  in `core/registry/tests/`;
- `core/registry/pyproject.toml`'s dev group and its lock;
- the root `Makefile`'s `install-openapi-generator`, `generate-sdk-bindings` and
  `check-sdk-bindings` targets.

- [x] 4.1 Pin OpenAPI Generator 7.29.0's CLI artifact and a Java runtime it supports
  in `openapi-generator-pins.toml` (D3). Each artifact has a URL and a sha256
  taken from a download, never from a published checksums file, as
  `scripts/gitleaks-pins.toml` pins gitleaks. `install_openapi_generator.py`
  verifies each artifact before it unpacks or runs anything, installs under the user's
  cache, and does nothing when a verified install is present. Verify: unit tests
  refuse an artifact whose digest differs and install nothing, and they skip a
  verified install.

  Done: the generator's jar, and a Temurin 21.0.13.1+2 runtime for Linux and macOS on x64
  and arm64, each with a sha256 computed from a download of it. The plan's Java runtime is
  one artifact per platform. The install records a digest of the unpacked runtime and is
  verified against it on each use, so an altered install is refused. `platform_name` and the
  verified download moved out of `install_gitleaks.py` into `pinned_artifacts.py`,
  which both installers use. `install` was run
  against the real artifacts on Linux x64 alone.
- [x] 4.2 Write the local templates and configurations (D3).
  - **Client.** Each generated operation builds a request descriptor: its
    `operationId`, the signed operation and resource its `x-scm-operation` declares,
    the method, the path, and the exact query and body. It hands the descriptor to a
    native transport interface, and the generated code carries no HTTP library, no
    signing and no path interpretation.
  - **Models.** They keep unknown fields, exact integers, and absent fields apart
    from null ones.
  - **Server.** The bindings are route declarations, models, admission declarations
    built from each `x-scm-operation`, and one handler interface per operation. An
    admission declaration names `registry.read-key` and enforces nothing of it.
  - **Provenance.** Each generated tree records the bundle version and digest it was
    generated from.

  Verify: 4.3's generation succeeds, and the trees hold these files.

  Done. Two directories the plan does not name: `sdk/generators/python-models/`, the
  templates both bindings share, and its `README.md`. The client's transport interface and
  the descriptor's type are in the generated `requests.py`, and each operation's handler
  interface in `discovery_api_base.py`. `create_router` takes the admission dependency's
  maker and each handler, so section 5's adapter supplies both. The models do not check a
  field's `pattern`, a list's uniqueness, or a rule relating one field to another, which the
  README says.

  Outside the plan's files: in `core/registry/tests/unit/`, `test_discovery_bindings.py`
  exercises the four generated operations and routes over a stand-in transport and handlers, and
  three of the client's models directly; the server's models come of the same templates. It
  verifies no signature and calls no registry handler, which are sections 5 and 7.
- [x] 4.3 Write `sdk_contract.py generate` (D3, D1).
  1. It validates the bundle first, and a refusal writes no file.
  2. It runs the pinned generator with the local templates into an empty temporary
     tree, from the installed artifacts and the bundle alone, with no network fetch.
  3. It generates twice and requires byte-identical trees.
  4. Only then does it replace the committed trees.

  `check-bindings` regenerates into an empty tree and fails naming each file that
  differs from, is missing from, or is extra to the committed trees. Verify:
  - unit tests: a refused bundle leaves the committed trees untouched, and a tree
    comparison names an added, a removed and a changed file;
  - `make check-sdk-bindings` passes after `make generate-sdk-bindings`.

  Done: `generate` copies its inputs into a temporary directory and names only those to the
  generator, which gets no environment of the caller's. The unit tests stand in for the
  generator; `make check-sdk-bindings` runs the real one. Run once by hand in a network
  namespace with no network, it passed.
- [x] 4.4 Generate and commit both trees. Declare in `core/registry`'s dev group each
  distribution they import that the group lacks, and lock it. Verify: `make lock`
  leaves the tree clean after the commit, and `cd core/registry && uv run python -c`
  imports both generated packages.

  Done: both trees are generated and committed. They import `pydantic` and `fastapi` alone,
  which the registry already declares, so its dev group and lock are unchanged.
- [x] 4.5 Show that generation reads no handler (D2, "A Python handler rename cannot
  change either identifier or the signed bytes"): the generator's inputs are the
  bundle, the templates and the configurations alone. Verify: a unit test lists the
  inputs `generate` passes the generator, and none lies under `core/registry/src/`.

  Done: the unit test compares every file present in the generator's directory with the
  bundle's document, the templates and the configuration, and requires every path in the
  command to be in that directory, but for the installed tools.
- [x] 4.6 Add `check-sdk-bindings` to `check-sdk-contract`. Verification. Tooling tests
  and a compliance check that runs the real generator:
  - `make test-release-tooling`, its `TESTS` naming
    `test_install_openapi_generator.py` and `test_sdk_contract.py`, passes;
  - `make check-sdk-contract` passes, its bindings regenerated byte-identical;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises generation, and none is owed.

  Done: `test_install_openapi_generator.py` (15 unit tests), `test_sdk_contract.py` (82),
  `test_discovery_bindings.py` (17), `make check-sdk-contract`, `make lock` leaving the tree
  clean, and `change-workflow run pre-commit` pass. End-to-end: none, confirmed. Owed by
  validation: nothing.

  Handoff:
  - `make check-sdk-contract` now needs `make install-openapi-generator`, which downloads
    about 80 MB once, and the wheels of `make dist`; section 10's CI job must run both.
  - An edit of the contract needs `make refresh-sdk-contract` and then
    `make generate-sdk-bindings`; a tree records the digest, so any edit changes both.
  - `OperationDeclaration.exact_retry` is the contract's word, `rerun`; the adapter maps it
    to the admission core's `ExactRetry`.
  - `transport.send` is given `read`, and must call it only with a verified answer whose
    `document` it decoded without losing an integer's digits.

## 5. Admission and routes read from a specification

Replanned against the reviewed design. Delivers the reader of a service's specification,
the routes and the one route table built from it, and the signed resource derived from a
template: D9, D11, D22 and D24, and D20's first three rows. Implements, in
`service-api-contracts`, "A specification declares how each operation is admitted", "A
signed operation states its resource as a template", "A service serves exactly the
operations its specification declares" and, of "Each service has one complete API
specification", the served document.

Files:

- `kit/identity`: `resource_templates.py` in `kit/identity/src/market_identity/`, and
  `signed_resources.json` in `kit/identity/src/market_identity/fixtures/`;
- `kit/authenticated-requests`: `specification.py` and `service_routes.py` in
  `kit/authenticated-requests/src/market_authenticated_requests/`, with its
  `application.py` and `routes.py`;
- tests beside those of both kits, and a small synthetic specification for them.

- [x] 5.1 Derive a signed resource from its template with one function in `kit/identity`
  (D11): the three runtime expressions, `percent_encode`, and the rules for body, path and
  query values and for the finished resource. A refusal names the field. Record the rules
  as `signed_resources.json`, one case for each boundary: a missing member, `null`, `""`, a
  number, a boolean, an array and an object in the body; an empty path or query value; a
  query name given twice; `/`, `gpu (east)`, `!*'()` and text outside ASCII under
  percent-encoding; a resource with a space at an end, outside printable ASCII, and of 1,024
  and 1,025 characters. The file ships in the package, since other packages' tests and
  another language's client replay it. Verify: unit tests replay every case, and hold the
  function to `quote(value, safe="")` over the characters pool names may hold.
  Done: `resource_templates.py` and `signed_resources.json`, read through
  `market_identity.fixtures.resources`. Unit: every example, percent-encoding against
  the rule and `quote(value, safe="")` over the printable ASCII characters and three outside
  it, the words of each refusal, and malformed templates. Beyond the plan's boundaries the examples
  settle that a body pointer is RFC 6901's, a list's index included, that a query's `+` is a
  space, and that half a surrogate pair is refused.
- [x] 5.2 Read a specification (D9, D11, D22): `x-scm-service`, with its version, profiles
  and conditions; each `x-scm-operation`; each operation's security; each path. Refuse,
  naming the operation and the field, a missing, unknown or contradictory declaration, an
  unknown extension version, an undeclared condition, a condition no operation names, a
  conditional operation with no 404, a path segment that is neither literal nor one
  parameter, and a trailing slash. The reader is ordinary JSON reading, with no generator
  and no OpenAPI library. Verify: a unit test for each refusal, over altered copies of the
  synthetic specification.
  Done: `specification.py`. Unit: one case per refusal, each altering a copy of the
  synthetic specification, and what is read of each access. The reader also refuses a
  template reading a path, query or body value the operation does not take, an
  `operationId` given twice, and a key no security scheme declares. It takes from the
  specification the status a handler's return is answered with, the lowest success declared.
- [x] 5.3 Build a service's routes from the specification, its `HANDLERS` and its
  `conditions` (D9, D22). Refuse startup, naming the operation, the condition or both paths,
  for each mismatch the requirement lists. A handler is required whether or not its
  operation's condition holds, and two contributions naming a handler for one operation are
  refused. A literal segment decides before a parameter. An operation whose condition does
  not hold is in neither the routes nor the table. Verify: a unit test for each refusal, and
  for `/listings/search` beside `/listings/{listing_id}` declared in either order.
  Done: `ServiceRoutes` in `service_routes.py`. Unit: each refusal, conditions, both
  declaration orders of overlapping paths, and two refusals the requirement does not list:
  an application route the specification does not declare, and a conditional path whose
  requests a less literal one would answer while the condition does not hold, which the
  requirement's own answer to such a request rules out.
- [x] 5.4 Admit by the route the application matched (D9): one match decides the route and
  its declaration, under a root path too, and unsigned routes are named by method and path.
  Public operations, answers to unserved requests and the 400 naming a body field stay as
  `marketplace-identity` requires. Let a service state that its admission is not installed,
  for D23's one use, with the routes unchanged. A service not yet converted keeps its form.
  Verify, by library integration tests over a test service of the kit:
  - a signed request under the root path `/x` is answered as with none, where today's table
    answers 404 `operation_not_served`;
  - an unsigned `POST` is refused on a path whose `GET` is open;
  - an operation whose condition does not hold answers the signed 404, or the framework's
    own where the request states no identity;
  - an exact retry, a recorded answer and an account certificate behave as in the per-route
    form.
  Done: `install_service`, whose `admission` is an admission core or `None`, stated
  outright. Library integration over the shelf service of
  `market_authenticated_requests.fixtures` and a real SQLite replay store, in
  `tests/integration/test_specified_service.py`: the four listed, with the root path given by
  the server, by the application behind a gateway that strips it, and behind one that does
  not. The retries and the certificate run under the server's root path alone, with the
  tests' own assertions: a recorded retry answers the first bytes with one dispatch, a re-run
  one runs again, and of the certificate's failed checks the signature's alone is tried. The
  rest, and a retry whose certificate changed, are the core's, whichever form binds the
  request, and `test_account_authentication.py` holds them in both older forms.
  The unsigned `POST` states no identity, so its refusal is the unsigned 400
  `unsupported_protocol` the core gives such a request. The wrapper now judges whether a
  route serves a request by the application's own root path where it states one, as the
  framework dispatches; that reaches services in their old forms too, and
  `test_admission.py` holds it for the per-route form.
- [x] 5.5 Answer `/openapi.json` with the whole packaged document, adding `servers` from the
  request's root path alone (D24). The documentation pages stay, outside the operations.
  Verify: library integration tests with and without a root path, under the FastAPI versions
  the services lock, find the prefix named once and nothing else changed.
  Done: the kit's own route answers `/openapi.json` in place of the framework's. Library
  integration, with admission and without: with no root path and under one given each of the
  three ways. The kit's integration suite and its route tests, 378 tests, were run once more
  under each pair of FastAPI and Starlette the six services lock (0.115.14 with 0.46.2,
  0.123.5 with 0.50.0, 0.136.3 with 1.3.0, 0.139.2 with 1.3.1) and passed. No target keeps
  that run: a list of releases would be a copy of the services' locks, and `make test` must
  run from its own lock offline.
- [x] 5.6 Verification. Unit and library integration:
  - `make -C kit test-identity` and `make -C kit test-authenticated-requests` pass;
  - the suites of every service still in its old form pass unchanged, through
    `change-workflow run pre-commit establish-shared-sdk-contract`.

  Done: unit and library integration, `make -C kit test-identity` 790 passed and
  `make -C kit test-authenticated-requests` 467 passed; `change-workflow run pre-commit`
  passed, with `make test` running every service's suite in its old form. Outside the plan,
  30 packages took a patch version and moved their exact pins of `kit/identity`, and every
  lock naming either kit was rewritten.

  End-to-end: none exercises the reader until a service uses it, and none is owed. Every
  lane still exercises the forms this section leaves in place.

Handoff:

- A service converts by `ServiceRoutes(load_specification("<package>"), HANDLERS, ...,
  conditions=...)` and `install_service(app, routes, admission=core)`. Its handlers read the
  admitted request from `request.state.authenticated_request`, as the middleware form leaves
  it. A route on the application that the specification does not declare refuses startup.
- Each converted service's suite should ask for `/openapi.json` with and without a root path:
  that is what keeps 5.5 true under the framework release the service locks.
- `mount` turns off the framework's redirect to a path without its trailing slash.
- An operation whose condition does not hold would leave its path to a less literal template
  that also matches it, so startup refuses a specification declaring such a pair unless one
  condition governs both.
- `kit/identity` is pinned exactly by 25 packages, so its bump moved those pins and, once
  each, the patch versions of 30 packages. A later section that changes one of them raises
  that version only where it needs a larger step.
- The shelf service in `market_authenticated_requests.fixtures` is the test service 7.5
  reuses. Its specification declares every access, a resource from the path, the query and
  the body, both retry rules, two conditions, a nullable field, and a key that may be off.
- Reproducing the root-path defect in today's table form was left to the design's record: a
  test of it would hold a form that goes in section 10l.

After the round's review:

- 54 O3: `handlers_named(specification, *modules)` gives each operation the function of its
  name that a module defines, and refuses one two modules define. A module's import of a
  function is not its handler, and an operation no module defines is left for `ServiceRoutes`
  to refuse. A kit whose factory builds its handlers still gives a map. Unit:
  `test_service_routes.py`, three tests; `make -C kit test-authenticated-requests` 484 passed.

## 6. Generated classes and clients from the build

Replanned against the reviewed design. Delivers generation of a service's classes and of
its Python client, reuse by digest, the wheels that carry them, the build's refusal of a
faulty specification, and the TypeScript compile: D8, D10, D12, D13 and D15. Implements
"A service's classes agree with its specification", "Generated code is built, never
committed, and reused by digest", "No service image holds a code generator", "Every
specification yields a TypeScript client that compiles", and the build's refusals in the
requirements of section 5.

Files:

- in `scripts/`: `api_specifications.py`, `check_api_specifications.py`,
  `generate_api_code.py` and `check_typescript_clients.py`, with tests in `scripts/tests/`
  and a synthetic service there to run them on;
- the root `Makefile`, `scripts/uv_project.py`, `scripts/check_project_layout.py`,
  `.gitignore`, and the scripts that read every project's `src/`.

- [x] 6.1 List the services once, in `api_specifications.py`: each specification, its class
  mapping `api-classes.toml`, the service package and the client package. Every script below
  and every Make target reads the list. Verify: a unit test holds each entry's paths to the
  tree, and a specification no entry names fails.
  Done: the list starts empty, and section 9 adds the registry. A fixture's specification
  and a client's copy of one are not looked for. Unit:
  `scripts/tests/test_api_specifications.py`.
- [x] 6.2 Check a specification with `make check-api-specifications` (D9, D11, D22, D24):
  the document's OpenAPI 3.1 structure by `openapi-spec-validator`; everything 5.2's reader
  refuses, by calling it; `servers` stated; an `operationId` not in snake case, or two that
  collide once converted; and a mapping row that names no schema or no importable class.
  Verify: a unit test for each refusal, naming the operation and the field.
  Done: the class a mapping row names is looked for in the source of this repository's
  projects, by parsing it, so the check imports no service; the service's own suite imports
  it, through 6.3's agreement check. Refused beside what the task lists: an `operationId` that is a
  Python keyword, and one that would take the name of another operation's other forms, such
  as `list_items_sync`. The names collide in camel case, the only form in which they can.
  Because the generated classes import a mapped class and no module the architecture check
  reads does, `scripts/architecture.py` counts each mapping row as an import of the class's
  package, which `test_architecture.py` shows undeclared.
  Unit, over a specification the test edits: `test_check_api_specifications.py`,
  one of whose tests runs the check over the real list, so `make test` holds it.
- [x] 6.3 Generate a service's classes with a pinned `datamodel-code-generator` into its
  package's `generated/` folder (D8). A schema in `[classes]` is imported from the path the
  row names, not generated. Provide the agreement check a service's tests run over its
  mapping: what a mapped class admits, refuses and serializes, its schema does. Verify: unit
  tests with one mapped class that agrees, and one given a required field its schema does
  not name, which fails naming the class and the field.
  Done: datamodel-code-generator 0.118.0, locked with everything beneath it in the virtual
  project `class-generator` of `scripts/`. Generated classes convert nothing and read a
  format as an annotation, so a number sent as text, or an integer sent for a `date-time`, is
  refused as its schema refuses it, and a time is given back as it was written. The agreement check is
  `market_authenticated_requests.fixtures.class_agreement.disagreements("<package>", *classes)`,
  given the classes the suite imported and naming any the mapping has beside them, in the
  kit every service already depends on and beside the reader, since a service's suite cannot
  import `scripts/`; its schema library is behind the extra `class-agreement`. Its instances are
  written here: a library that makes instances of a schema makes none just outside it, nor any
  at the class's own bounds. It tries both
  sides on instances made from the schema and varied one value at a time, not on every
  instance. Unit: `kit/authenticated-requests/tests/unit/test_class_agreement.py`, eleven
  differences, each naming the class and nine the field too, two only the schema's message
  about it, and one class that agrees. External-process:
  the mapped schema is imported and the rest generated, in
  `test_generate_api_code.py`.
- [x] 6.4 Generate a Python client from the stock templates of the pinned OpenAPI Generator,
  with its asynchronous and synchronous forms, into the client package's `generated/` folder,
  with a copy of the specification beside it for the signing transport to read (D12, D20).
  Method names are the operations' `operationId`. Verify, over the synthetic service: both
  forms have the same methods and no others; unknown fields and an integer above 2^53
  survive; and the settings hold no template of this repository.
  Done: one class, `DefaultApi`, whatever tags the operations carry, since the generator is
  handed a copy without them. External-process, the generated client imported and called over
  an `httpx` mock transport: `test_generate_api_code.py`. The methods compared
  are each operation's plain form and its `_sync` form; the generator also writes
  `_with_http_info` and `_without_preload_content` forms of both.
- [x] 6.5 Stamp and reuse (D13): `inputs` computed from the specification, the pinned
  generators, their settings, the mapping and the generation script; `output` from the files.
  Where they match, nothing runs. Otherwise the folder is filled whole from the per-user
  cache or by generating, so that an interrupted or a parallel run leaves no half-written
  folder. Verify: unit tests with a stand-in generator for each scenario of "Generated code
  is built, never committed, and reused by digest", and for two builds at once.
  Done: the cache is `~/.cache/simple-compute-market/generated-api-code`, or beneath
  `XDG_CACHE_HOME`, under one lock the system releases when its holder dies. A folder is
  written beside its place and renamed into it, so a run stopped between the two renames
  leaves no folder, which the next run fills. Unit, with a stand-in generator: nothing
  changed, a specification edited, five edits by hand, another checkout, an altered cache,
  a mapping edited, a generator that fails, and two builds at once, as threads of one process,
  the second having found the folder stale while the first held the lock. A killed process is
  not tested.
- [x] 6.6 Run it where wheels and environments are made (D13): `make generate-api-code`,
  before the wheels in `make dist`, `make dist-release` and `make dist-ci`, before a
  project's `reinit`, and in validation, a load's snapshot build among them. The generator is
  installed only when something must be generated. Ignore `generated/` in Git, and let a
  wheel target carry one `artifacts` entry, for that folder and no other. The checks that
  read `src/` from the tree — architecture, time reads, environment reads, local imports —
  answer the same with the folders present and absent. Verify: `scripts/tests/test_check_project_layout.py`
  admits that one entry and refuses any other; a unit test runs the tree-reading checks both
  ways; and the synthetic service's wheel holds its generated files and stamp.
  Done: every root target that builds a wheel names `generate-api-code` itself, so the order
  holds under `-j`, and a load's `make dist` in its snapshot has it with no change of its own;
  a test reads it of every target make itself finds building a wheel, and no load was run.
  `uv_project.py reinit` runs it for its project alone. Four checks walk the tree and now
  leave the folder out: architecture, time reads, environment reads and comment hygiene. The
  local-import check reads the change's diff, which holds no ignored file. `check-project-layout` also refuses a listed package without
  the entry, whose wheel would silently lack its code. Unit and external-process:
  `test_check_project_layout.py`, `test_generated_code_is_not_read.py`,
  `test_generated_code_precedes_wheels.py`, `test_uv_project.py`, and the wheels of the
  synthetic service and its client in `test_generate_api_code.py`.
- [x] 6.7 Compile a TypeScript client of every listed specification under `--strict`, with
  `make check-typescript-clients`: generated by the same pinned generator into a temporary
  directory, by a pinned TypeScript, naming the specification that fails (D15). Verify: the
  synthetic specification compiles, and a unit test with a stand-in compiler's failure names
  the specification.
  Done: TypeScript 5.9.3, one archive pinned by sha256 in `typescript-pins.toml`; Node
  is the machine's own. External-process: the synthetic specification compiles, and with the
  compiler's DOM library taken away the check names it. Unit: a stand-in compiler's failure
  names it, and the compiler's archive, a stand-in, is fetched once and verified on every run.
- [x] 6.8 Hold that no image carries a generator (D9, D13): a test refuses a service whose
  locked runtime dependencies hold either generator, and a Dockerfile naming one or a Java
  runtime in any stage. Verify: the test passes over every service's lock and Dockerfile,
  and fails over a copy with each.
  Done: `scripts/tests/test_images_hold_no_generator.py`, over every project's lock and every
  tracked Dockerfile. It follows runtime dependencies and extras: `kit/arkhai-payments` and
  `kit/arkhai-mediation` hold datamodel-code-generator among their development tools, for
  their committed models. A dependency group is followed where the project's Dockerfile
  installs it, by name as the buyer binary's does or by leaving `--no-dev` out; the tests put
  a generator beneath a runtime dependency and in a group, and in no extra.
- [x] 6.9 Verification. Script tests, unit and external-process:
  - `make test-release-tooling`, its `TESTS` naming the new files and
    `test_install_openapi_generator.py`, passes;
  - `make check-typescript-clients` and `make check-packaging` pass;
  - a second `make dist` starts no generator;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done: `make test-release-tooling`, whole, 2124 passed; `make -C kit
  test-authenticated-requests` 481 passed; `make check-typescript-clients`,
  `make check-api-specifications` and `make check-packaging` pass, and so does the pre-commit
  run, with every suite. The list is empty, so
  those checks and the second `make dist` say nothing yet of a real service: what shows them
  is `test_a_second_run_starts_neither_generator` and the other tests over the synthetic one,
  which run both pinned generators and the pinned compiler.

  End-to-end: none exercises generation, and none is owed. Every lane's images are built
  from the wheels once section 9 puts generated code in one.

Handoff:

- A service is added by one `Service(name, package, client)` in `scripts/api_specifications.py`,
  the `artifacts` entry in its and its client's `pyproject.toml`, and its `openapi.json`. Its
  classes are then `<package>.generated.models`, and its client
  `<client>.generated.DefaultApi`.
- Outside the plan: `uv run --with <distribution>` keeps the environment it first made for a
  version, so `make test-release-tooling` could run against an earlier build of
  `kit/identity`. `uv_project.py wheels` names each wheel's file, which uv does read again.
- Generated classes are strict. A hand-written class that converts, such as one with a plain
  `int` field, disagrees with its schema; section 9 meets this first, on `ListingRecord`.
- A schema of which no instance can be made by its types alone, one with a pattern, needs an
  `examples` entry for the agreement check.
- A client's wheel changes when its service's specification does, though no tracked file of
  the client's moved. Nothing asks for the client's version then but
  `make check-release-versions`, at a load.
- The generated client imports `httpx`, `pydantic`, `python-dateutil` and
  `typing-extensions`, which the client package must declare. The architecture check does not
  read the generated folder, so it does not ask for them.
- A model made by `from_dict` sends a nullable member it was not given as `null`.
- The tests that run a pinned generator or Node skip where the machine has not got it, except
  under `API_GENERATORS_REQUIRED=1`, which `tests.yml` sets in the job
  `test · test-deployment-packaging`, where the scripts' tests run.
- A suite's own test of its package's import boundary also walks `src/`: `kit/site`'s and the
  provisioning service's do. One over a package given a `generated/` folder reads it too.
- Task 11.9's promotion also has to correct what these say of the build:
  `docs/guidance/engineering/packaging-python.md` ("Nothing remaps the package"),
  `docs/guidance/repository/project-environments.md` and
  `openspec/specs/deployment-state/architecture.md` (what `reinit` does),
  `docs/guidance/repository/packaging-checks.md` (what a build fetches, and what the time and
  environment checks read), `docs/guidance/repository/package-layers.md`, "Layers" (what the
  architecture check reads), `openspec/specs/market-change-workflow/README.md`, "The closing
  checks" (that comment hygiene exempts nothing), and
  `docs/guidance/repository/static-configuration-tests.md` (the variables CI requires tools
  with).
- A hand-written class with a `datetime` field disagrees with a schema of `format: date-time`,
  which admits any text. State the pattern, or let the class hold the text.

After the round's review:

- 52 F2: `test_the_clients_two_forms_take_and_give_the_same` compares the whole signature of
  each `_sync` form, the `_with_http_info` and `_without_preload_content` ones among them, with
  its asynchronous twin's. External-process. By hand, the same comparison over the registry's
  generated client names the method whose default or argument is altered in a copy.
- 54 O2: `generate-api-code` is a prerequisite of the two targets that build a wheel carrying
  generated code, `dist-registry-client` and `dist-arkhai-core-registry`, in place of 26.
  `test_generated_code_precedes_wheels.py`, a static configuration test, finds the projects
  that package a `generated/` folder and holds the Makefile to exactly the targets that build
  in such a project's directory, or in the nearest above it. Each service section adds its
  own: the test fails until it does.
- **The change returns to design here.** The owner decided on 54 O4 that the generic tool these
  scripts could be is made before the second round, and accepted that the generator then
  writes the closed and non-nullable classes section 9 maps by hand. Both change this
  section's scripts. The design states them under "Decided at the triage of round 1's review",
  and what each leaves to settle under its Open Questions.

## 7. The signing transport and the answer check

Replanned against the reviewed design. Delivers `kit/signed-http`, through which every
Python client signs, verifies and reports refusals, and the one check that holds an answer
to its specification: D12, D16's answers, and D20. Implements "Generated clients sign and
verify through one transport", "A client reports a refusal in one form" and "Answers are
held to the specification".

Files:

- `kit/signed-http/`, whose one package is `kit/signed-http/src/market_signed_http/`, with
  `kit/Makefile`;
- `docs/development/ARCHITECTURE.toml`, `[kind_allowlists.client]`.

- [x] 7.1 Create the distribution `arkhai-kit-signed-http`, depending on `kit/identity`, the
  time component and `httpx`, and add it to the client allowlist (D20). Verify:
  `make check-architecture` passes, and `make test-release-tooling
  TESTS=scripts/tests/test_publish_matrix.py` passes.
  Done: version 0.1.0, with a package allowlist of its own, its lock, its entry in
  `manifests/release-components.json` and its row in
  `docs/guidance/repository/published-packages.md`. Both checks pass.
- [x] 7.2 Write the transport, asynchronous and synchronous (D12, D20). It finds the
  operation in the specification it is given, derives the resource through 5.1's function,
  refuses before signing what that function refuses, signs, sends what it signed, and
  verifies status, headers and body before returning them. An `unsigned` operation is sent
  and accepted unsigned; a `public` one is sent unsigned and its answer verified. Trusted
  principals are a set, or a function called for each request. A request ID and origin come
  from per-call headers. The signed request and the verified answer go to the caller's
  capture. Verify: unit tests replay `signed_resources.json` and
  `kit/identity/src/market_identity/fixtures/market_v3.json`, and cover each scenario of the
  requirement.
  Done: one class, `SigningTransport`, is both forms, as `httpx.MockTransport` is, over an
  inner transport of either. Beyond the plan it takes `account`, a function giving the
  certificate a signed request carries: the registry's client sends one today, and only what
  signs can cover it. An origin is the caller's only where the caller gives one. Unit, in both
  forms: `kit/signed-http/tests/unit/test_transport.py`, over a transport that answers in
  process, the vectors under both schemes.
- [x] 7.3 Raise one refusal error (D20): status, verified body and code, or, for an answer it
  cannot verify, the status and whether the answer was unauthenticated or its proof failed,
  with no body, header value or credential. Carry over the cases
  `test_identity_http.py`, among `core/buyer`'s unit tests, holds for `core_buyer`'s transport, whose own
  copies go with it in 10l. Verify: unit tests, the 502 page and the signed 409 of the
  requirement among them.
  Done: `RefusalError`, raised for every answer that is not a verified success, an unsigned
  operation's refusal among them, whose body is not verified. An answer lacking part of its
  authentication counts as a proof that failed, naming the header. The code is the body's
  `code` or `error`, or its `detail`'s, the forms the services answer with, and prose there is
  no code. Carried over: every
  case of `test_identity_http.py` but the settlement retry, which tests `core_buyer`'s own
  loop. Unit, in both forms, the signed refusals and failed proofs under both schemes:
  `kit/signed-http/tests/unit/test_refusal.py`.
- [x] 7.4 Write the answer check (D16) as a wrapper of an `httpx` transport, so that it sits
  beneath a generated client, an old client and a raw request alike: the status is declared,
  each required header present, the body valid under its schema. Ship it in the package's
  `fixtures/`, its schema library behind an extra, since services' suites, the client
  packages' and `e2e-tests` all use it. A request declared as a rejection test asserts status
  and code alone. Verify: unit tests, with an undeclared 409 and a page lacking
  `total_after_filter` each failing by operation and field.
  Done: `AnswerCheck` in `market_signed_http.fixtures.answer_check`, behind the extra
  `answer-check`. A rejection test is a request sent with
  `extensions=rejection_test(status, code)`. It does not assert a schema's `format`. Unit, both
  forms, and beneath the signing transport in the synchronous one:
  `kit/signed-http/tests/unit/test_answer_check.py`.
- [x] 7.5 Prove the transport against the real admission core, by library integration over
  the test service of 5.4 with a generated client of its specification (D20, "Not yet
  proven"): a signed request is admitted; one repeated under its caller's request ID and
  origin is answered as an exact retry, with one dispatch where it is recorded; a tampered
  answer builds no class; and a changed trusted principal takes effect on the next request.
  Verify: the four pass in both client forms.
  Done: library integration, `kit/signed-http/tests/integration/test_shelf_client.py`, over a
  real SQLite replay store, through both forms of the generated client's methods and under both
  schemes, with the answer check beneath the transport. Both forms run the transport's
  asynchronous form, since the generated `_sync` methods run the asynchronous client; its
  synchronous form is proven by the unit tests alone. The build generates the client into the kit's tests, from the entry
  `FIXTURE_CLIENTS` in `scripts/api_specifications.py`, so `make dist` now runs the pinned
  generator once for each cache.
- [x] 7.6 Verification. Unit and library integration:
  - `make -C kit test-signed-http`, new and in `kit/Makefile`'s `test`, passes;
  - `make check-packaging` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done: `make -C kit test-signed-http`, 281 passed, and `make check-packaging` pass. The
  pre-commit run passed every suite and check but one, the history wording of a comment in
  `test_shelf_client.py`. The comment was reworded, and `make check-repository` and the kit's
  suite passed after it; the whole run was not repeated for it, and section 8's covers it.

  End-to-end: none exercises the transport until section 10, and none is owed here.
  Owed by validation (ci tests.yml): job `test · test-kits` — `kit/signed-http`'s suite runs and passes among the kits'.

Handoff:

- A client's `signed_client(...)` sets `api.rest_client.pool_manager` to an `httpx.AsyncClient`
  over a `SigningTransport`, given the `openapi.json` beside the generated client; the `_sync`
  methods run the same asynchronous client. The integration test's fixture shows it whole.
- `httpx` resolves `..` in a path as it makes the request, before any transport sees it, so an
  ID of `..` signs and calls another operation. A slash in an ID is signed as part of the ID,
  as the shared examples require, and no service here can receive it, since a server decodes
  the path before it is split. Section 10.4's "not one path segment" is therefore the client's
  to refuse, before `httpx`.
- The answer check refuses a status the specification leaves out, the admission core's own
  among them: a request addressed to a principal the service no longer has is answered 421.
  Sections 9 on declare each status a signed operation can be refused with.
- The transport's tests read `market_v3.json` from `kit/identity/tests/`, where the plan names
  it. Beside `signed_resources.json`, in `market_identity.fixtures`, it would reach another
  package's tests through the installed wheel, as a shared fixture should; the round's triage
  can settle whether it moves, since the design cites it where it is.

After the round's review:

- The vectors moved there, where 7.2 names them since, and
  `load_signed_message_vectors()` in `market_identity.fixtures.messages` gives them to both
  suites. Unit: `make -C kit test-identity` 790 passed and `make -C kit
  test-signed-http` 293 passed.

## 8. The comparisons, their CI job, and the end of the earlier contract

Replanned against the reviewed design. Delivers the comparison of a specification across
versions, the comparison of a service's routes with its specification, the CI job running
the new checks, and the removal of what the earlier design left: D14's second step, D16 and
D18. Implements "A specification's version says when it breaks".

Files:

- in `scripts/`: `compare_api_specifications.py` and `compare_service_routes.py`, the second
  made from the coverage inventory's `sdk_coverage.py`, with their tests in
  `scripts/tests/`;
- `.github/workflows/tests.yml`, `.github/workflows/e2e.yml` and the root `Makefile`;
- deleted: `sdk/`; in `scripts/`, `sdk_contract.py` and `sdk_coverage.py`, with their tests
  `test_sdk_contract.py` and `test_sdk_coverage.py`; and in `core/registry/tests/`,
  `contract_bindings/` and `test_discovery_bindings.py`.

- [x] 8.1 Choose the comparison's tool, before the section's other work (D16). Try existing
  OpenAPI comparison tools on pairs of OpenAPI 3.1 documents: a required answer field
  removed, a request field made required, a nullable type written the 3.1 way, an operation
  removed, a status removed, an added optional field. Record what each reports. Pin the one
  that judges them rightly, by version and digest. If none handles OpenAPI 3.1, stop here
  and put the finding to the owner. Verify: the trial's table is in this task's note.

  Done: oasdiff 1.46.0 judges this task's six pairs rightly but for a refusal's status, and
  is pinned for four platforms in `oasdiff-pins.toml`, each digest computed from a
  download. Three tools were run,
  without a network, over the shelf's specification and 37 edits of it; pb33f's
  openapi-changes 0.6.0 and OpenAPITools' openapi-diff 2.1.8 are the others. Optic was not
  run: its newest release is of August 2025. The last two columns say what each tool's exit
  status said; oasdiff's says the level it gives.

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

  oasdiff names each change by an identifier, so `compare_api_specifications.py` corrects its
  level by a short list with reasons: a refusal's status or an optional field or header of an
  answer removed, a default changed in a request, and a union put on a request or taken from
  an answer where that narrows or widens it. Its warnings count as breaks too, such as a
  query parameter removed. It has 815 kinds of change and only reports 416.

  It is silent on some breaks, found by trying some 80 edits more, most of them ones a
  FastAPI service's models make. It excuses the removal of whatever was marked deprecated once
  its sunset is past, and every change to an operation marked `alpha`, so those marks are
  taken out before it compares. It compares no limit inside a parameter's union, which is how
  FastAPI writes every optional parameter, so a value that may be null is written as one
  schema first. It does not compare how a query's list is written, nor a path parameter's
  name, so code here does.

  What is known to be left:
  - passed, though a break: a limit tightened on the items of a query parameter's list, and
    an answer header's enum widened;
  - refused, though compatible: a request's model, or a list's items, given a union it is a
    branch of; one literal made an enum holding it; any object in an answer made a union of
    models; a required request field made optional with a default.
- [x] 8.2 Write `make compare-api-specifications CHANGE_BASE=<branch>` (D16): each listed
  specification against itself on the landing branch and at the newest release tag holding
  one, read from Git, through 8.1's tool, with code of ours for the two extensions and
  security alone. Any change of access, signed name, roles, resource, security, retry rule or
  condition is incompatible, whether it admits more callers or fewer. Before 1.0.0 an
  incompatible difference needs a minor version. Where no release holds the specification,
  say so and compare with the branch alone; one new on the branch has nothing to compare
  with. Verify: unit tests over temporary Git repositories for each scenario of the
  requirement.

  Done: `test_compare_api_specifications.py`, 73 tests. Those over temporary Git repositories
  cover the requirement's four scenarios. They run Git, and those that judge what a client
  sends or reads run the pinned oasdiff, so both are external-process integration; the rest
  are unit tests. "The landing branch" is read at the merge base, as
  every other check of a change reads it, so what `dev` gained since is not taken for the
  change's. The archive kept in the user's cache is code `check-typescript-clients` had,
  moved to `pinned_artifacts.py`.
- [x] 8.3 Extend the route reader into `make compare-service-routes SERVICE=<name>` (D14,
  D22). It imports the application in each configuration that changes its routes — the default,
  injected time, the registry's RFQs, provisioning's mock profile — and compares with the
  specification every operation's access, signed name, roles, resource and retry rule, and
  the condition it is served under. Resources are compared by deriving both over probe
  requests, since today's are functions. It reads today's five kinds of declaration. Verify:
  unit tests over injected routes, one for each field that differs, and the external-process
  test over the registry, RFQs on and off, carried over.

  Done: `test_compare_service_routes.py`, 38 tests: over injected routes; over a small
  application declaring a route in each form, its own admission, a public operation's, a
  contract's, an installed table's, and none; and the external-process test, which CI refuses
  to skip (`SERVICE_WHEELS_REQUIRED`). Requests are made from the specification: the
  examples of its parameters and bodies, a body and query of every member and of the required ones, values an encoded
  resource changes, and an empty body. No service has a specification yet, so the command
  itself is first run whole in section 9. By hand, its reader imported all six applications
  in every configuration and read a declaration for each route: 14 operations more under the
  registry's RFQs, 13 under provisioning's mock profile and 1 in each service under injected
  time, as D22 counts them. The API-credit service's two contract tables, installed only
  where it has an identity, are read that way alone, by no test.
- [x] 8.4 Add the job `check · api specifications` to the Tests workflow (D15, D16, D18):
  `make check-api-specifications`, `make compare-api-specifications` against `dev`, with the
  branch and the tags fetched, and `make check-typescript-clients`. In every workflow that
  builds wheels, cache the generators and the generated code by their pins and inputs, so
  that a matrix of jobs does not download them each time. Verify: `make test-release-tooling
  TESTS=scripts/tests/test_tests_workflow.py` passes, and the job's commands pass locally in
  its order.

  Done: both. The cache is one composite action, `.github/actions/api-code-cache/`, before
  the wheels in each of the two workflows' jobs that build any, held by a test that reads the
  `make` commands of every workflow. A saved cache is never rewritten, so the two jobs that
  fetch more than the generators keep one each. The three commands cover no specification until section 9 lists the registry's.
- [x] 8.5 Delete the earlier contract, listed above, with its Make targets and its place in
  the declared tooling dependencies (D18). `core/registry/tests/integration/test_discovery_contract_refusals.py`
  stays, reading no schema until section 9 gives the registry its specification. No name left
  behind holds "sdk". Where a completed section above cites a deleted path outside `sdk/`,
  respell it so that no citation breaks, changing nothing it says was done. Verify: `make
  test-registry` and `make test-release-tooling` pass, and a search of the tree finds no
  reference to a deleted path or target.

  Done: both pass, and outside this change's documents the search finds none. The refusal
  tests hold each status, and the code where they state one; the body is held again from
  section 9 on. `jsonschema` left the scripts'
  tests with the validator's. The design's two citations are respelled with this file's.
- [x] 8.6 Verification. Script tests, unit and external-process:
  - `make test-deployment-packaging` passes;
  - `make check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev` and
    `make check-typescript-clients` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done: the pre-commit passed, its `make test` running `make test-deployment-packaging`, where
  the scripts' 2139 other tests and the stand-in packing image's three passed. The three
  commands passed over no specification. The first run failed in those three alone: `docker
  push` to the registry container the test starts exited 1, its message discarded. They
  passed by themselves and in the second run. Outside the plan, `test_pack_chart.py` now says
  what Docker answered. The cause is not known.

  End-to-end: none exercises the comparisons, and none is owed.
  Owed by validation (ci tests.yml): job `check · api specifications` — it checks, compares with `dev` and compiles in TypeScript the registry's specification, saying that no release holds one.
  Owed by validation (ci tests.yml): job `test · test-deployment-packaging` — the tooling's tests pass on a clean runner, the generator installed from its pins.

Handoff:

- `compare-service-routes` takes a service whose name is in both `SERVICES`
  (`scripts/api_specifications.py`) and `APPLICATIONS` (`compare_service_routes.py`),
  and a specification's condition holds in the configuration of the same name: `rfqs`,
  `injected-time`, `mock-profile`. A condition by another name is reported.
- It asks both sides for the declaration of the same requests. Where an application's own
  code parses the body or the query, as an identity rotation's and a pool override's do, give
  the body or the parameters an example that code accepts: without one the operation is
  reported as refusing requests, and with one a refusal of a made-up request is not reported.
- It compares no `security`: no route's declaration names a key. A service's tests hold it.
- Its reader calls private members of `kit/authenticated-requests`: the three functions the
  admission core itself binds a request with, and the one that says a route is open. It goes
  at task 10l.4.
- `compare-api-specifications` finds the earlier specification by its path, so one whose
  package moves is new to it, and it says that none is there.
- A compatible difference needs no new version, since the requirement asks none.
- For the round's triage: `compare_api_specifications.py` judges more of the wire than D16's
  "the two extensions alone", and two kinds of break are known to pass (8.1's note).
  Whether to accept that, or to add code or another tool, is a design question.
- For the round's triage: 8.5 respelled citations in this change's completed records, as it
  was told to, while `documentation.md`, "Citations resolve", says a change's documents are
  never reworded to follow a removal. `make check-doc-citations` refuses them unrespelled.
- Task 10.3 moves the discovery refusals the client can send onto the client, a search's
  inputs and a missing listing, and drops the assertions there on more than status and code.
- The scripts' tests download oasdiff, 7 MB, the first time; without a network they skip
  what runs it, except in CI.

After the round's review:

- 52 F1: the two breaks 8.1's note lists as passed are refused, with others found beside them:
  a list parameter's `minLength`, `pattern` and `uniqueItems`, a list named through a union
  with null or an `allOf`, a list made one value, and an answer header's enum taken away.
  oasdiff compares these in a body, so it is given both documents with each list parameter and
  each header stated as a member of one, and a break is reported naming its operation.
  External-process: `test_compare_api_specifications.py`, 96 tests, 23 of them new; 16 fail
  against `46cb972e1`, 11 for a break it passed, 4 for the words it was reported in, and 1 for
  a schema of `true` or null, which stopped the script.
  Found by hand, over about 130 pairs, and left, beside what 8.1 lists as refused:
  - passed, though a break: any change of a header or parameter stated through `content`; a
    header's `explode`; a limit inside a parameter's union of two types or inside one that is
    an object; and a list with no `items` given limited ones;
  - refused, though compatible: a list parameter's items made text from a number, its `$ref`
    put in an `allOf`, a literal of its items or of a header made an enum holding it, and an
    optional parameter that may no longer be null.
- 54 O1: this change's targets sit with the others of their action, and the `.PHONY` block is
  grouped by action. By hand, make's own database before and after holds the same targets and
  recipes; the block gains 17 targets that had none. The rule is new in
  `docs/guidance/repository/makefile-targets.md`.
- Outside the plan: `docs/guidance/engineering/documentation.md`, "Citations resolve", says that
  an open change's documents keep their citations resolving, as 8.5 did, and that a finished
  record is left as written.

## 9. The registry builds its routes from its specification

Replanned against the reviewed design. Delivers the registry's specification of its 44
operations and the registry serving from it: D8 to D11, D14, D16's key-issuance contract,
D17, D22 and D24. Implements the `service-api-contracts` requirements for this service, and
in `registry-discovery` "The filter specification's ETag is its body's" and "The key issuance
contract is recorded in versioned artifacts".

Files:

- `core/registry/src/core_registry/openapi.json`, with `api-classes.toml` beside it;
- `core/registry/src/core_registry/`: its `main.py`, `api/`, `key_issuance.py` and
  `contract_data/`;
- `core/registry/tests/`, `core/registry/pyproject.toml` and `core/registry/Dockerfile`;
- the documents citing the deleted contract files, `docs/operator-handbook.md` among them.

- [x] 9.1 Write the specification from the application as it stands (D10, D11, D14, D17,
  D22), version `0.1.0`:
  - the administrator, read and write keys and the account certificate as security schemes,
    with `{}` where a gate may be off;
  - conditions `rfqs`, on the 14 operations under `/rfqs`, and `injected-time`;
  - `operationId` from the method names of today's client;
  - each operation's rules in its description, its condition and what a page's total counts
    among them, and the order of the registry's checks in the introduction;
  - example bodies in `components.examples`;
  - the issuance, withdrawal and revocation operations as the key-issuance requirement
    states them, and the filter specification's `ETag` header.

  Verify: `make check-api-specifications` passes.
  Done: it passes, over 44 operations. The six operations today's client has no method for
  are named here: `check_health`, `list_api_keys`, `create_api_key`, `revoke_api_key`,
  `issue_api_key` and `withdraw_api_key_issuance`. An `If-Match` header on a search is no
  parameter, since the registry only refuses it: the description says so.
- [x] 9.2 Compare it with the running application before any route changes (D14):
  `make compare-service-routes SERVICE=registry` in the default configuration, with RFQs, and
  under injected time; then the registry's suites with the answer check beneath their test
  connection. Every difference is settled in the specification, or, where the application is
  wrong, named in the note. Verify: the comparison reports none, and `make test-registry` and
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
- [x] 9.3 Switch every route in one commit (D9, D14, D22, D24). The registry names its
  handlers and its conditions, generates its classes with the shared ones mapped
  (`ListingRecord` first), and runs the agreement check over the mapping. Its account
  certificates and its key gates are enforced by its code in the route-table form, in the
  released order (D17). Delete its per-route admission, its routers' route statements, its
  assembled OpenAPI document and its own `servers` code. Tests give `conditions` when they
  build the application, in place of mounting routers. Verify, by application integration on
  SQLite and PostgreSQL:
  - with the read gate off and on, a signed read with no key, a read key and a write key;
  - an account certificate a write requires, missing, refused and admitted;
  - `POST /rfqs` with RFQs off answered the signed 404;
  - an operation left without a handler refusing startup;
  - `/openapi.json` under a root path.

  Done, all 44 operations in one commit. `HANDLERS` in `main.py` names a function for each
  operation and `create_application(conditions)` builds the application, for the process and
  for the tests. After it: `test-unit` 447 passed; application integration 736 passed on SQLite
  and 711 on PostgreSQL, none skipped there, the answer check beneath every connection to the
  in-process registry but the reads of `/openapi.json`. `make compare-service-routes
  SERVICE=registry` answers `OK` and shows nothing more, the routes being the specification's
  own: 9.2's run is the evidence. The cases above are in `test_served_operations.py`,
  `test_api_keys.py` and `test_write_admission.py`. One test sends all 44 operations no key and
  each kind of key with both gates on, and holds the grants a refused write names to the
  specification's; another sends them no key with the gates off. Their requests name what does
  not exist, so they show which keys an operation takes, not that it then does its work. The
  first failed when one handler was given the wrong gate and another none. A write admitted by
  an account certificate is shown on three of the eight that take one: creating, answering and
  closing an RFQ.

  What differs from the plan:
  - `ListingRecord` is no class of this repository, so a listing is generated. Shared classes
    mapped: `RegistryPrincipal`; the registry's own closed request bodies, since the generator
    drops `additionalProperties: false` and its class would admit unknown fields; and
    `ListingCandidate` and `ListingUpdate`, since it types a member that may be left out as
    one that may be null, which their schemas refuse.
    `RegistryDescriptor` cannot be mapped, because it writes a null `rfqs.retention` it
    refuses to read; the generated class is filled from its `to_wire()`.
  - Two bodies are judged by a class or service that is not mapped, and no test holds either to
    its schema: `RotationRequest` is `market_identity`'s, which checks an identifier against its
    scheme, as no schema can state, and is answered 400 once the publisher is found; `TimeSet`
    is read by the shared time service. Trying the first in the mapping found that the schema
    left out the one protocol the registry admits, which it now states.
  - The key gates are functions a handler depends on, held to the specification's `security`
    by the tests above. They run on the event loop: the sessions of an application on SQLite
    share one connection, and a thread's read would fall inside another request's transaction.
    `system_stats` is `async` for the same reason, fixed outside the plan. The administrator's
    `create_api_key`, `list_api_keys`, `take_down_rfq` and `read_rfq` still run on threads, as
    they did; `db/database.py` states what that risks on SQLite.

  What a caller can see change:
  - a request wrong in its key and its inputs is answered for the key, as D17 orders; it was
    answered 422;
  - a listing update whose `status` is no string, null included, is answered 422, where it was
    400; one whose `oracle_address` is neither a string nor null is answered 422, where it was
    accepted. Either is answered before the listing or its owner is looked for;
  - a dry run of a publish whose `max_duration_seconds` is `"3600"`, `true` or `3600.0` is
    answered 422, where it was read as a whole number;
  - a path with a slash added is answered 404, where it was redirected (D9).
- [x] 9.4 Fold the key-issuance contract in (D16): delete
  `api-key-issuance.v1.openapi.json` and `api-key-issuance.served.json`, and replay every
  cases file the package carries, on both databases, held to the specification; a case naming
  an undeclared operation fails. Correct the documents that cite the two files. Verify:
  `core/registry/tests/integration/test_api_key_issuance_contract.py` passes, and a unit test
  over an altered specification names the missing operation.
  Done: both files are deleted; the replay reads every `api-key-issuance.v*.cases.json` and
  passes on both databases. `test_recorded_cases.py` alters the specification and is told the
  operation. The operator handbook and `registry-discovery`'s companion, "The recorded
  contract", are corrected here, and the requirement itself changes with the archive. The
  separate document's test that an answer carries no field its schema leaves out went with it.
- [x] 9.5 Show that today's `RegistryClient`, unchanged, works against the converted registry
  (D14), so that callers may move in the next section. Verify: `make test-registry-client`
  and the registry's suites pass through it.
  Done: the client's code is unchanged. Its unit and library integration tests pass, 173, and
  the registry's suites above reach the registry through it but for the raw requests they
  already made, among them those for the filter specification, the dry run and some filtered
  searches, which section 10 moves to a client; so does the buyer's integration test of its RFQ
  commands (`core/buyer`, 355 with its units). Its package gained what the generated client beside it imports, `pydantic`,
  `python-dateutil` and `typing-extensions`, so 19 locks moved, and its `make typecheck` leaves
  the generated folder out, whose stock output does not pass it.
- [x] 9.6 Verification. Unit and application integration:
  - `make test-registry`, `make test-registry-postgres` and `make test-registry-client` pass;
  - `make check-api-specifications` and `make check-typescript-clients` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done: each passes, the pre-commit run with every suite of the repository in it: the registry's
  447 unit, 736 application integration on SQLite and 711 on PostgreSQL, none skipped there; the
  client's 173; the end-to-end harness's own 1779. No scenario ran: those below exist by name
  and are validation's to run.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq` and `e2e_account_login`, and every
  scenario that publishes or discovers a listing, `e2e_bare_metal_publication` and
  `e2e_credits_deal` among them.
  Owed by validation (ci tests.yml): job `test · test-registry-postgres` — the converted registry's suite passes on PostgreSQL with none skipped.

Handoff:

- `create_application(conditions)` builds the registry's application. The suites' `app` is the
  process's own and serves neither condition; `full_app` serves both and shares its state and
  overrides; `served(application)` is the transport carrying the answer check.
- `test_client_parity.py` and the client's `client.py`, `models.py` and `auth.py` are untouched, for section 10. The client stays 0.16.2: section 10's
  incompatible change takes it to 0.17.0 once, and moves the exact pins with it.
- A handler's parameter that names no path value, query or dependency becomes a query
  parameter silently: `request: Request` without its import did, and answered 422.
- The generator's classes admit two things a schema may refuse: an unknown field, where the
  schema is closed, and a null, where a member may be left out and is never null. A service
  maps a class of its own for each such request body, as `api-classes.toml` does here. For the
  round's triage: nine services will meet this, and a check that lists such request schemas
  unmapped, or a generator setting, would find them all; it is a design question.
- Dependencies are resolved before FastAPI judges a body or a parameter, so a key gate written
  as a dependency is judged first, except that a body that is not JSON is answered 422 before.
- Listing a service in `scripts/api_specifications.py` is read by every script test that takes
  the list by default: `test_check_project_layout.py` failed on its trees and now names its own.
- `core/buyer` takes the registry for its tests at `>=0.12.0`, which first has
  `create_application`.
- `make check-locks` cannot compare a post-release version, so the VM storefront's
  `python-dateutil` moved from `2.9.0.post0` to the `4.0.0` every other lock holds.

After the round's review:

- 54 O3: eight functions took their operation's name, `system_stats` and `read_rfq` among them,
  now `get_system_stats` and `get_admin_rfq`, and `HANDLERS` is `handlers_named` over the nine
  modules. `make test-registry`: 446 unit and 750 application integration passed on SQLite.
- The owner accepted the generator setting this handoff asks for. It is made with the tool
  section 6's note names, in the design the change returns to.

## 10. The registry's client and its callers

Replanned against the reviewed design. Delivers the generated registry client, every caller
on it, and discovery's recorded examples: D12, D14's fourth step, D16 and D17. Implements
"Each service has one generated client" for this service and, in `registry-discovery`,
"Discovery's behaviour is recorded in examples".

Files:

- `core/registry-client/`, whose `client.py`, `models.py` and `auth.py` go and whose
  `query.py` stays;
- callers in `core/buyer/src/core_buyer/`, `core/storefront/src/core_storefront/`, the three
  storefronts, `domains/bare_metal/buyer/` and `kit/capacity-publication/tests/`;
- `core/registry/src/core_registry/`, its `examples.json`; `core/registry/tests/`; and
  `e2e-tests/`.

- [x] 10.1 Generate the client into `core/registry-client`, with `signed_client(...)`, in both
  forms, keeping the query compiler (D12). It states no route, name, role or resource itself.
  The certificate source, the descriptor's bootstrap and the other calls that use its methods
  extend the generated class or move to the package that owns their subject. Verify: unit
  tests of what is hand-written, and one that the package installs no service, persistence or
  web-framework package.
  Done: `core/registry-client` 0.17.0, 54 tests: unit, and `signed_client` through its whole
  transport against an in-memory answer. `signed.py` builds the generated class over the
  signing transport, `certificates.py` attaches a certificate and explains a refused
  admission, `bootstrap.py` reads a descriptor knowing no principal, and `publishers.py` holds
  what a caller makes of a publisher's principals. `RegistryClient` adds one method,
  `read_descriptor`, which holds the answer to the market's own class. Three pieces that name
  no registry went to `kit/signed-http` (293 tests, unit and library integration):
  `request_identity`, `NetworkTransport`, which sends by the proxies and authorities the
  environment names, and `require_path_segments`; and a client of public operations alone needs no signer. A path
  value that is not one segment, and a publisher's scheme or identifier alone, are refused
  before anything is signed.
- [x] 10.2 Move every caller (D12, D14), and delete the hand-written client. A page's total is
  read from `total_after_filter`. Verify: `make test-core` and the storefronts' and buyers'
  suites pass, with a buyer test reading 17 for a page of ten.
  Done: the hand-written `client.py`, `models.py` and `auth.py` are deleted, and
  `core/storefront`, `kit/capacity-publication`, `core/buyer`, the three storefronts and the
  bare-metal buyer call the generated client. `make test-core`, `make test-kits` and `make
  test-domains` pass. The bare-metal buyer's
  `test_list_prints_how_many_listings_match_beside_its_page` (unit) reads 17 for a page of ten.
  The VM storefront's `test_registry_client_contract.py` is deleted: the
  client's own tests show how a publication is signed and sent, and `core/storefront`'s what
  it holds.

  What a caller can see change:
  - `market` bare-metal `list` prints `count` and `total` beside its page, and no `limit` or
    `offset`;
  - `market rfq` says that a registry's answer could not be read, naming the fields, where the
    failure was not told;
  - a bare-metal storefront reports a registry whose answer it could not verify as
    `unverified: http_<status>`, where it said `http_502` for any.
- [x] 10.3 Call the registry through its generated client in its own suites (D16). Delete
  `test_client_parity.py`, which the generation makes empty. A request the client cannot
  build stays raw, labelled a rejection test. Verify: `make test-registry` and
  `make test-registry-postgres` pass, the refusals of
  `core/registry/tests/integration/test_discovery_contract_refusals.py` held to the
  specification.
  Done, application integration but for the units: `make test-registry` and `make
  test-registry-postgres` pass, counted in 10.6, and `test_client_parity.py` is deleted. The
  suite's global replacement of `httpx.AsyncClient.request` is gone. What stays raw goes
  through `RawClient`, labelled `rejection_test`, but for the recorded issuance cases, sent as
  recorded; the tests that send every operation of the specification; and the read of
  `/openapi.json`, which is no operation. A rejection test asserts the status and code alone,
  but where the requirement asks more: the refusal of `If-Match` is still held to naming it,
  and the descriptor's refusals to their signature and their `Allow` header.
  Dropped for being held elsewhere: which values a mismatched request stated and was bound to
  and which refusals are signed (`kit/authenticated-requests`, library integration). Dropped
  with nothing in its place: the text of the refusal of a string that is no Unicode text.
- [x] 10.4 Write the registry's `examples.json` with every case the requirement lists, each
  the exact request and the verified answer or refusal (D17), and replay them through the
  client: against one registry, two of different authorities, and one at two addresses.
  Verify: the replay passes on both databases, and a changed total or a missing publication
  in a copy fails it. A publisher scheme alone, and a listing ID that is not one path segment,
  sign and send nothing.
  Done: `core_registry/examples.json` states what two registries hold, and ten cases, each
  step the operation, its inputs, the exact request and the verified answer, or no request
  where the inputs are refused first. `test_discovery_examples.py` (application integration,
  13 tests on each database) publishes the listings and replays every case through the client,
  comparing the request sent with the one recorded, and for the two-registry and two-address
  cases the publications read, each with the authority whose signature was verified and its
  addresses. A changed total and either publication removed each fail the replay. For
  the refused inputs nothing was signed or sent; they are a scheme or an identifier alone, and
  a listing ID that is empty, `.`, `..` or holds a slash. A version of the filter
  specification is no recorded value: a step reads it and later steps name it. The two
  registries are one process serving each database and signer in turn, the two addresses two
  base URLs of one in-process registry.
- [x] 10.5 Put the answer check beneath the end-to-end harness's registry calls and move them
  onto the client (D16). Verify: `make test-e2e-unit` passes.
  Done: `e2e-tests/tests/helpers/registry.py` is the one place the harness builds a registry
  client, `checked_registry_client`, with the answer check beneath it; the harness is 0.4.1.
  `make test-e2e-unit` passes: 1780 unit, 1 skipped, and 10 integration, among them that an
  answer outside the specification fails the call. Every scenario module collects; no
  scenario ran.
- [x] 10.6 Verification. Unit and application integration:
  - `make test-registry-client`, `make test-registry`, `make test-registry-postgres`,
    `make test-core`, `make test-kits`, `make test-domains` and `make test-e2e-unit` pass;
  - `make check-packaging` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq`, `e2e_account_login`,
  `e2e_buy`, `e2e_bare_metal_publication` and `e2e_credits_deal`, each reaching the registry
  through the generated client with the answer check beneath it. None is owed beyond them.
  Confirmed by reading, none having run, with one correction: `multi_registry` stages 05a and
  05b search through the buyer's own discovery code, which the answer check is not beneath;
  its other registry calls have it. The buyers and storefronts in every scenario are deployed
  processes, so the check is beneath the harness's calls alone.

  Done: each passes, the pre-commit run with every suite of the repository in it. The
  registry's: 444 unit, 750 application integration on SQLite and 725 on PostgreSQL, none
  skipped there. The clients' and callers', unit and integration together:
  `core/registry-client` 54, `core/buyer` 357, `core/storefront` 312,
  `kit/capacity-publication` 141, the VM, bare-metal and API-credit storefronts 1956, 807 and
  323, and the VM and bare-metal buyers 359 and 90.

Outside the plan:

- `generate_api_code.py` drops `const` and `enum` from a boolean schema it gives
  OpenAPI Generator, whose client compared `consent: true` with the text `'true'` and refused
  every value. `test_the_client_sends_a_boolean_its_schema_holds_to_one_value` shows it sent,
  and fails with the fix taken out; the server's class still holds the value to the schema.
  All generated folders were rebuilt.
- Two rows of the change index's unowned work are closed and removed: the registry's route
  contract stated twice, and its client's missing methods for the administrator's key routes.
- Documents that were wrong or cited what is gone: the registry's README and
  `registry-discovery`'s companion on the bootstrap and on an RFQ search's ETag, that
  capability's evidence list, `buyer-compute-rfqs`' `testing.md` on raw calls, the validation
  runbook, which said the client has no tests, and `published-packages.md`. The
  local Helm values lose the registry's `authority_id_setting`, which nothing reads.

Handoff:

- **The pattern for the next clients.** `signed.py` is what a service's client adds:
  `_Keys`, for bearer schemes the generated class would give one key; `_Requests`, which
  refuses before signing and sets the timeout; and `connected`. Only the names in it are the
  registry's. An inner transport is asynchronous for both forms.
- **The generated classes.** A constructor drops a field it does not know, silently, and sends
  only what is set, while `from_dict` sends a nullable member as null. A listing's published
  fields are in `additional_properties`, and `to_dict()` puts them back beside the registry's.
  Inputs are held to the specification before a request exists, as pydantic's
  `ValidationError`, so a test of the service's own refusal sends its request raw.
- `RefusalError` carries no headers, so a caller cannot read the `Retry-After` of a 503
  `issuance_busy`; no caller here does. A string that is no Unicode text cannot be sent.
- **A service's suite.** `client_of`, `RawClient` and `answered` in the registry's integration
  `conftest.py`. Never replace `httpx.AsyncClient.request` for the process: the generated
  client uses it, and a replacement that rebuilt the URL lost its filters.
  `registry_pair`'s `serving` now serves a registry's listings from its own database too.
- The specification's example `ListingPublication` states no settlement and no region, so the
  packaged filter specification refuses it; `examples.json` states terms that it accepts.
- `httpx` logs each request twice, for the client and for the transport beneath it.
- The client's fixtures are builders with no validator beside them: they build the generated
  classes, and the registry's suites hold its real answers to the same specification.
  `contract-fixtures.md` asks for the pair, and its rewrite at closeout (D21) says which holds
  for generated clients.

After the round's review:

- 52 F2: `core/registry/tests/unit/test_client_parity.py` compares the two pairs the client
  writes by hand, the bootstrap and the descriptor's read, unit, and fails for a method the
  client adds in one form alone. The generated methods are compared by the generator's test
  (section 6).

Checks of the fixes made after the round's review, of every section:

- `change-workflow run pre-commit establish-shared-sdk-contract` on the finished code; only this
  note was written after it. Its hooks closed "after-functional-change … passed, exit 0",
  "pre-commit-functional … passed, exit 0" and "pre-commit at
  46cb972e14c6ed9431a7dc1162ea1bf0c0cf8548: passed, exit 0". `make check-packaging` and every
  suite of the repository ran in it. The registry's: 447 unit, 750 application integration on
  SQLite and 725 on PostgreSQL. The kits': `kit/identity` 790, `kit/authenticated-requests` 484
  and `kit/signed-http` 293. The scripts': 2167.
- Two fresh-context checks of the diff. Fixed: what 52 F1's comparison still passed, and its
  crash; the parity test, which listed its pairs by hand; the place of the Makefile's
  `SPECIFICATION_READER` and the wording of its rule; decisions left under the design's Open
  Questions; the promotion list; and wording. Declined: removing three `review-wheelhouse*`
  names no rule makes, which a row of the change index's unowned work holds; changing
  `integration-tests.md` before closeout, where D21 puts it; and matching a wheel to its
  generated folder more finely than by directory.
- No end-to-end scenario ran on these fixes. The next validation owes them.

## 10a. The build tool, on its own

Delivers `tools/openapi-build`, a standalone component that builds from any repository's
specifications: D25, D29, D30, D31 and D32. Implements, in `openapi-build`, "The build tool
stands alone", "A settings file supplies the services", "A specification no client can be made
from is refused", "A repository's own rules are a module it names", "Generated folders are made
current by digest", "An incompatible difference without its version is refused", "A
specification's TypeScript client compiles", "The programs the tool runs are pinned with it" and
"The tool's commands report in one form".

The code comes from `scripts/`, whose copies stay in use until section 10b deletes them. The
classes and clients it writes do not change here (D28).

Files:

- `tools/openapi-build/`, new, laid out as `tools/build-inventory/` is: `LICENSE`, `README.md`,
  `Makefile`, `pyproject.toml`, `uv.lock`, `src/openapi_build/` and `tests/`;
- the root `Makefile`, for `test-openapi-build`; and `.github/workflows/tests.yml`.

- [x] 10a.1 Make the project and its settings reader (D25, D29, D31).
  - The distribution is `arkhai-openapi-build` 0.1.0, its import `openapi_build`, and it
    requires Python 3.11. Its one dependency is `openapi-spec-validator`, which `check` alone
    loads.
  - The reader takes `openapi-build.toml` from the working directory, or the file `--settings`
    names, with the standard library alone. It is importable by itself, since this repository's
    checks read the settings through it.
  - It refuses an unknown key or output, naming it and its service, and derives a generated
    package's import path from the folders above it that hold an `__init__.py`.

  Verify: unit tests of a file with every key, one service with no output, `ruby-client`, an
  unknown key, a missing specification, and `tests/shelf_client/generated`.
  Done, unit: `test_settings.py`. `[compare]` and its two keys are required, a test
  client takes `python-client` alone, and `release-tags` holds `{version}` once. A missing
  specification is two cases: a service that states none is refused by the reader, and a file
  that is not there by `check` and `generate`. That the reader needs nothing but the standard
  library, and loads no other module of the tool but its errors, is shown by an interpreter
  with no package installed (external-process, `test_wheel.py`).
- [x] 10a.2 Move `generate` and `install` (D13, D25, D30, D31).
  - The pins, the generators' settings and the class generator's locked project are package
    data. The class generator runs from its lock, through `uv`.
  - Downloads and generated folders are kept in `~/.cache/openapi-build`, by digest.
  - The stamp's inputs include the tool's own generating files. A folder is replaced whole, two
    runs at once wait for each other, and `--within` limits a run to one path.

  Verify, over a sample service that names nothing of the marketplace. Unit: every case of
  "Generated folders are made current by digest", a download that does not match its pin, a
  platform with no pin, and generation where the rules module is missing. External-process, with
  the real generators: a class and a client generated and used, and every method of the
  client's two forms compared by its whole signature (D21).
  Done. Unit, over stand-ins for the generators and downloads: `test_generate.py`,
  `test_writers.py`, `test_openapi_generator.py` and `test_programs.py`. External-process, with
  the real generators: `test_generated_code.py`, the comparison of the client's forms among them.
  That neither `generate` nor `install` loads the rules module is `test_wheel.py`'s, whose
  settings name one that is not installed. The generators' settings are the scripts', so what they
  write is too; 10b.1 is where that is shown on this repository's folders.
- [x] 10a.3 Move the general checks into `check`, and load the rules module (D25, D29). `check`
  judges what the left column of D25's second table gives it. The module is imported by name
  from the running environment; one that is missing, or lacks `problems` or `differences`, is
  refused by name. Verify: unit tests of every scenario of "A specification no client can be made
  from is refused" and "A repository's own rules are a module it names", and of a name that is a
  Python keyword.
  Done, unit: `test_check.py` and `test_rules.py`. A refusal names the service and its file,
  `orders (services/orders/openapi.json): …`. That `compare` reports a rules module's difference
  is `integration/test_compare.py`'s, and "Another repository installs its rules beside the tool"
  `test_wheel.py`'s, both external-process.
- [x] 10a.4 Move the comparison into `compare` (D16, D25). It judges paths, methods, keys,
  parameters and bodies, and adds what the rules module gives. It looks for the branch locally
  and on every remote, takes the newest common commit, and finds releases by the settings'
  pattern. Verify: unit tests of each kind of difference; and external-process tests in
  temporary Git repositories of the scenarios of "An incompatible difference without its version
  is refused", with a branch it cannot find.
  Done. Unit: `test_compare.py` holds each difference in how an operation is called, which of
  oasdiff's changes count, and the versions. External-process, with the pinned oasdiff and real
  Git: `integration/test_compare.py`, those of what a client sends and reads moved
  from `scripts/tests/` onto the sample service.
- [x] 10a.5 Move the TypeScript compile into `compile-typescript` (D25, D30). A test client is
  not compiled, and nothing is left in the tree. Verify, external-process: the sample service
  compiles, and a specification whose client does not is refused by name.
  Done, external-process with Node and the pinned compiler: `test_typescript.py`. The refused
  specification has two members, `placed_by` and `placedBy`, that a TypeScript client writes as
  one. One the generator itself refuses is named too, beside the others.
- [x] 10a.6 Hold the boundary (D31). A structure test, over the source and the built wheel, holds
  that no internal package is imported or declared, that nothing names a market concept, and that
  the modules `generate` and `install` load import the standard library alone. Verify,
  external-process, with the built wheel installed beside a sample rules package from a folder not
  named `.dist`, in a temporary Git repository with no path to this checkout:
  - all five commands run and `check` and `compare` report the rules module's sentences;
  - a success prints one `OK:` line on standard output, and a refusal prints none, writes to
    standard error and exits non-zero.
  Done. Unit: `test_structure.py` over the source, with a planted breach for three of its rules:
  a third-party import, a module that loads `check` as it is imported, and a market term; and
  `test_cli.py` for the form a command reports in. External-process: `test_wheel.py`, over
  the wheel `make build` writes. `check` is the one module importing a third-party library,
  and the command line loads it when `check` runs. `install` and `generate` run from source in
  an interpreter started with `-I -S`, which sees no installed package; `install` finds the
  generator in the user's cache there, and downloads nothing.
- [x] 10a.7 Write the tool's `README.md` (D25, D29 to D31): the settings reference, the five
  commands, what the machine supplies, the snake case rule, and how another repository installs
  the wheel by version and SHA-256 beside its own rules. Verify: a test loads each settings
  example the README gives.
  Done, unit: `test_readme.py`, which also holds that the two examples state every key between
  them.
- [x] 10a.8 Add `make test-openapi-build` to `make test`, its `.PHONY` group and the Tests
  workflow's matrix (D32). No root target builds the wheel. In that job
  `API_GENERATORS_REQUIRED` is set, so a generator that is absent fails and does not skip.
  Verify: `test_tests_workflow.py` passes.
  Done: it passes, in 10a.9's run of the scripts' tests.
- [x] 10a.9 Verification. Unit and external-process integration, of tooling:
  - `make test-openapi-build` passes with no test skipped;
  - `make test-release-tooling` and `make check-packaging` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done. `API_GENERATORS_REQUIRED=1 make test-openapi-build`: 289 passed, none skipped, 187 of them
  unit and 102 external-process; the unit tests pass on Python 3.11 too. `make check-packaging`
  passes. In the pre-commit run every check passed but one part: `make test` stopped in
  `make test-release-tooling`, where the three tests of `test_pack_chart.py` that push an image
  failed as this machine's Docker credential helper did not answer. That file passed, 12 of 12,
  run again by itself, and so did each target `make test` had not reached.

  End-to-end: none, and none is owed, since nothing deployed uses the tool.
  Owed by validation (ci tests.yml): job `test · test-openapi-build` — the tool's tests pass on a clean runner, its generators installed from their pins and none skipped.

Outside the plan:

- The class generator is given the Python its own project declares, so an environment that sets
  `UV_PYTHON` to another does not stop it.
- An install of the generator is made under a lock, as generation is: two commands installing at
  once would each replace the other's.
- What a check refuses names more than the scripts' copies did: a reference that leads nowhere, a
  mapping that cannot be read, and an operation whose name is the raw form or the request of
  another's in TypeScript.
- An operation of a path stated by reference is seen by every command. The client generator writes
  none of a path it is given by reference, and says nothing, so it is given each in place.
- One service that cannot be read leaves the others judged, in `check`, `compare` and
  `compile-typescript`, and so does a rules module that fails on it.
- What the branch or a release holds that is no specification `check` accepts is said, and not
  compared with: a repository that starts to use the tool could not mend it.
- `compare` has oasdiff judge every parameter as a member of a body, where the scripts' copy did so
  for lists alone: it is silent on a plain parameter's constant and on what an object holds. A
  parameter of one value that becomes a list stays where it stands, since a caller writes it as it
  did.
- The class generator took formatter settings from any folder above the one it writes, the user's
  own among them, which no stamp records. It now writes beside a file that ends the search.
- The project declares Python 3.11.4, the first 3.11 whose `tarfile` takes an extraction filter.
- The settings refuse an output's folder that holds a file they name, or another output, since the
  folder is replaced whole.
- `test_images_hold_no_generator.py` admits the tool's copy of the class generator's project beside
  the scripts'. 10b.5 leaves the tool's alone.
- A path's own extension that holds an object is no operation. The scripts' copies took one for
  an operation with no `operationId`; no specification here states one.

Handoff:

- `openapi_build.programs` holds the verified download `install_gitleaks.py` is to take:
  `Artifact`, `Fetch`, `InstallError`, `download`, `platform_name` and `verified` keep their
  names and meanings. `Settings.generated_folders()` is what a check that skips generated code
  reads, and `load(path)` the reader.
- A stamp's inputs are `writers.input_files`: the specification, `writers.py` and the mapping, or
  `openapi_generator.py` and `documents.py`, with the generator's pins or lock. A setting given to
  a generator is in `writers.py` or `openapi_generator.py`, so that changing it regenerates. An
  edit to `generate.py` alone does not.
- `compare` takes the rules module's differences over the two documents as they are written; its
  own are judged over a restated copy.
- The tests keep generated folders in a cache of their own, and take the downloaded programs from
  the user's. `API_GENERATORS_REQUIRED=1 make test-openapi-build` downloads what is missing.

After the round's review:

- 80 F1: the settings reader refuses a test client that states no `python-client`, naming both. The
  delta and the README say the table is required. Unit, `test_settings.py`: a test client with a
  name and a specification alone, and one whose table is headed `services.python-client`, which
  TOML gives to the last service. Both cases fail against `984d4b00a`.
- Checks: `API_GENERATORS_REQUIRED=1 make test-openapi-build`, 295 tests, unit and
  external-process, none skipped, with the type check. End-to-end: none, as for the section.

## 10b. This repository builds through the tool

Delivers the Make targets, the checks and CI running the tool, and `scripts/` without what moved
into it: D20, D25, D26, D28's first step, D31 and D32. Implements, in `service-api-contracts`, "No
service image holds a code generator", the refusals of the build in "Each service has one complete
API specification" and "A specification declares how each operation is admitted", and "A
specification's version says when it breaks" for the extensions.

Files:

- `openapi-build.toml`, new, at the repository's root;
- `kit/authenticated-requests/src/market_authenticated_requests/`, its new module
  `specification_rules.py`, with its tests;
- the root `Makefile`, `.gitignore`, `.github/actions/api-code-cache/action.yml` and
  `.github/workflows/tests.yml`;
- in `scripts/`, what reads the list of services: `uv_project.py`, `architecture.py`,
  `api_specifications.py`, `check_comment_hygiene.py`, `check_time_reads.py`,
  `check_environment_reads.py`, `check_project_layout.py` and `compare_service_routes.py`; and
  `install_gitleaks.py`, with the tests of each;
- deleted from `scripts/`: `generate_api_code.py`, `install_openapi_generator.py`,
  `compare_api_specifications.py`, `check_typescript_clients.py`, `check_api_specifications.py`,
  `pinned_artifacts.py`, the class generator's project, the three pin files of what moved, and
  their tests.

- [x] 10b.1 Record the SHA-256 of every file in the registry's classes, its client and the shelf
  test client, as they are before this section (D28). Verify: this task's note holds one digest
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
- [x] 10b.2 Write the rules module in `kit/authenticated-requests` (D20, D25). `problems` gives
  what the services' own reader refuses, and `servers` stated on the document, a path or an
  operation. `differences` gives each change of profile, access, signed name, roles, resource,
  retry and condition. The kit imports nothing of the tool, and keeps the one version bump it has.
  Verify: `make -C kit test-authenticated-requests` passes, with a unit test for each field of the
  extensions and one that the same admission written otherwise is no difference.
  Done: the suite passes, 512 tests. The rules' own are 28 unit tests, over altered copies of the
  shelf service's specification; that file is not collected at this section's base, which has no
  such module.
- [x] 10b.3 Write `openapi-build.toml` and run the tool from the Make targets, which keep their
  names (D25, D31, D32).
  - `generate-api-code`, `install-openapi-generator` and `check-typescript-clients` run it from
    source under plain `python3`.
  - `check-api-specifications` and `compare-api-specifications` run it in its own locked
    environment, with the rules module's wheels added from `.dist`, which both build first.
  - `uv_project.py` still makes a project's folders current before it syncs one, and still runs in
    an image build, where only that script is copied.

  Verify: 10b.1's digests are unchanged, stamps aside; a second `make dist` starts no generator;
  and `test_generated_code_precedes_wheels.py` passes.
  Done: the tool generated all three folders again, and each digest is 10b.1's. Of two `make dist`
  run in turn, the second reports the folders current and generates none.
  `test_generated_code_precedes_wheels.py` passes. In `test_uv_project.py`, external-process: the
  script runs the tool from its source, over a project nothing is generated for, and starts with
  no other file beside it, as an image build has it.
- [x] 10b.4 Read the services from the settings, through the tool's reader, in every script that
  skips generated folders or lists the services (D25, D32). Two checks stay here and run with
  `make check-api-specifications`: that no `openapi.json` in the tree is missing from the settings,
  and that a mapped class exists. Verify: their tests, each refusing a tree that breaks it.
  Done, by unit tests over small trees: `test_api_specifications.py` for the two checks and the
  reader, `test_generated_code_is_not_read.py` for four checks that skip the folders, and
  `test_architecture.py`, whose mapping has a name only the settings give.
  `check_project_layout.py` now holds a wheel's `artifacts` to the folders the settings put in
  that project's source, neither more nor fewer.
- [x] 10b.5 Delete from `scripts/` what moved (D32). `install_gitleaks.py` takes the verified
  download from the tool's source. The CI cache action keeps `~/.cache/openapi-build`, and
  `API_GENERATORS_REQUIRED` leaves the job `test-deployment-packaging` once no test there runs a
  generator. Correct any citation of a deleted file in this change's documents, changing nothing
  said to have been done. Verify: a search of the tree finds no use of a deleted file, and
  `make install-gitleaks` installs into an empty folder.
  Done: the search finds a deleted file named in this change's documents alone. Where they gave its
  path they now give its name. `make install-gitleaks` does nothing where the pinned release is
  already on `PATH`, as it is here, so the install was run by its script, with a `PATH` that has
  none, into an empty folder: it installed 8.30.1, which ran.
- [x] 10b.6 Refuse a project that depends on the tool (D26): `check_project_layout.py` fails for
  any project but the tool that declares `arkhai-openapi-build` in any group, or whose modules or
  tests import `openapi_build`, naming the project. `test_images_hold_no_generator.py` names the
  tool too. Verify: unit tests of each, over a tree that breaks it.
  Done, by such tests in `test_check_project_layout.py`, which cover each place a requirement is
  stated and each form of import statement, and in `test_images_hold_no_generator.py`.
- [x] 10b.7 Verification. Unit and external-process integration, of tooling and of one kit:
  - `make test-openapi-build`, `make -C kit test-authenticated-requests` and
    `make test-release-tooling` pass;
  - `make check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev` and
    `make check-typescript-clients` pass, and an altered copy of the registry's specification is
    refused for `servers` and for a role added under a patch version;
  - `make check-packaging` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done, each as listed. Unit and external-process: `make test-openapi-build` 289 tests with
  `API_GENERATORS_REQUIRED=1`, none skipped; the kit's 512; `make test-release-tooling` 2043,
  within the pre-commit. `make compare-api-specifications` passes with nothing to compare, since
  neither `dev` nor a release holds the specification. So the refusals were tried in a repository
  of its own, whose `dev` holds the registry's specification, by the same command:
  - unaltered, `check` and `compare` pass;
  - with `servers`, `check` refuses it, naming `servers`;
  - with `admin` added to `get_health` at 0.1.1, `compare` refuses it, naming the operation and the
    role, and 0.2.0 as the version it takes.

  `change-workflow run pre-commit` passes whole, `make check-packaging` and `make test` within it.

  End-to-end: none, and none is owed, since the generated code is byte for byte what it was.
  Owed by validation (ci tests.yml): job `check · api specifications` — the registry's specification is checked, compared with `dev` and compiled through the tool.
  Owed by validation (ci tests.yml): job `test · test-deployment-packaging` — the scripts' tests pass on a clean runner without the code that moved.

Outside the plan:

- `test_a_wheel_laid_out_so_carries_generated_code_git_ignores` in `test_check_project_layout.py`
  replaces the generator's test of the same: it builds a wheel, and what it proves is this
  repository's layout.
- `check_project_layout.py` refuses `artifacts` in a project nothing is generated into, which it
  admitted before by the folder's name.
- `test_tests_workflow.py` counts `make compare-api-specifications` among what builds wheels, as it
  now does.
- The services' reader took any member of `paths` for a path. An extension there is now passed
  over, by it and by the rules, as OpenAPI admits one.
- Task 11.9 gives D26 one more destination, the list of what `check-project-layout` refuses.

Handoff:

- `scripts/api_specifications.py` is where a script here reads the settings: `settings`,
  `generated_folders`, `class_mappings` and `without_generated`, the last given the tree's root.
- A service converted later is a table in `openapi-build.toml`, `artifacts` in its two projects,
  and nothing in `scripts/`.
- The specification is not on `dev` yet, so `make compare-api-specifications CHANGE_BASE=dev`
  compares nothing until this change lands. 10b.7's note says how the comparison was tried.

## 10c. Generated classes keep closed and null rules, and the registry takes them

Delivers generated classes that refuse what their schemas refuse, and the registry on pydantic
2.14 without eight of its hand-written classes: D8, D27 and D28's second step. Implements, in
`openapi-build`, "A generated class keeps its schema's closed and null rules", and, in
`service-api-contracts`, "A service's classes agree with its specification" for this service.

Files:

- `tools/openapi-build/src/openapi_build/` and its tests;
- `core/registry/`: its `pyproject.toml`; in `core/registry/src/core_registry/`, its
  `api-classes.toml` and `api/`; and its tests;
- the locks holding `arkhai-core-registry`: the registry's and `core/buyer`'s.

- [x] 10c.1 Change what the tool gives the class generator (D27): each open schema is marked open
  in the tool's own copy of the specification, in place of `--extra-fields allow`, and the
  generator runs with `--use-missing-sentinel`. Review `--strict-nullable`, which the sentinel may
  make needless. Verify, over the sample service: the four scenarios of "A generated class keeps
  its schema's closed and null rules", and that the client generated for it is unchanged.
  Done. External-process, in `test_generated_code.py`: the four scenarios, over classes the pinned
  generator wrote. Unit, in `test_writers.py`: which schemas are marked, nested ones among them,
  and that the specification is left as it is. Both of the sample repository's clients have the
  same digests from the tool at 10b's commit and from this one, and the registry's client and the
  shelf's keep 10b.1's.
  - `--strict-nullable` stays. Without it a member with a default admits null: the same schema's
    `n: StrictInt = 3` became `n: StrictInt | None = 3`.
  - The generator is also told `--target-pydantic-version 2.14`, or it imports the sentinel from
    where pydantic 2.12 had it.
- [x] 10c.2 Move the registry to pydantic 2.14 and read its handlers for `MISSING` (D27): the
  close of an RFQ, the dry run of a publish, a listing's update and the issuance of a key each
  read a member a caller may leave out. Relock with `make lock`. A buyer's requirements do not
  change. Verify, by application integration, one test for each that leaves the member out, and:
  - an update with a new `oracle_address` and no `status` changes the address alone;
  - an update with `"status": null` is refused 422 naming `status`, the listing unchanged;
  - a field a closed schema does not name is refused, naming it.

  Done: pydantic 2.14.4 in the registry's lock and `core/buyer`'s. Two handlers needed an edit: the
  close of an RFQ, whose replacement left out is none, and the dry run, whose lists left out count
  zero. The update compares with `MISSING` in place of `model_fields_set`, to the same effect, and a
  key's `scope` has a default, so it never reads as `MISSING`. Application integration, on SQLite
  and PostgreSQL, one test for each member left out and one for each case above; the unknown field
  is a withdrawal's. With the handlers' comparisons taken out, the tests of the close, the dry run
  and the update fail.
- [x] 10c.3 Delete the eight classes D27 lists, from the code, the mapping and the agreement
  test. Before deleting each, run the agreement helper over the generated class and record the
  result here (D8). `Principal`, `ApiKeyIssuanceRequest`, `RfqResponseSubmission` and
  `RfqSelection` stay mapped, each still held to its schema. Verify: `make test-registry` passes.
  Done. The kit's `class_disagreements`, over each class generated with its row out of the mapping
  and before its hand-written one was deleted, found none for any of the eight:
  `ListingCandidate`, `ListingUpdate`, `RfqDeadlineMove`, `RfqClose`, `RfqAction`,
  `RfqRetentionShown`, `RfqResponseDisclosed` and `RfqSelectionDisclosed`. `listing_model.py` is
  gone with its two. The mapped RFQ classes nest two generated ones, whose module imports neither.
  `make test-registry` passes: 446 unit tests, and 756 integration tests on SQLite.
- [x] 10c.4 Verification. Unit, library integration and application integration:
  - `make test-openapi-build`, `make test-registry`, `make test-registry-postgres` with none
    skipped, `make test-registry-client` and `make test-core` pass;
  - `make check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev` and
    `make check-packaging` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  The note names what a caller of the registry can see change, or says that nothing can.
  Done, each as listed. `make test-openapi-build` 293 tests with `API_GENERATORS_REQUIRED=1`, none
  skipped; `make test-registry` 446 unit and 756 integration on SQLite;
  `make test-registry-postgres` 731 of the registry's and 116 of the custody kit's on PostgreSQL
  16, none skipped; `make test-registry-client` 54; `make test-core` 996 over its four projects.
  `make check-api-specifications` passes, and so does `make compare-api-specifications`, which has
  nothing to compare yet. `change-workflow run pre-commit` passes whole, `make check-packaging` and
  `make test` within it.

  A caller of the registry can see nothing change. Its specification is untouched, and so is its
  client. The eight hand-written classes on the pydantic 2.12.5 locked before, and the generated
  ones on 2.14.4, were given the same 954 bodies, the variations the agreement helper makes: each
  body was admitted by both, reading and writing the same, or refused by both with the same
  location, type and message.

  End-to-end: `registry`, `multi_registry`, `e2e_buyer_rfq`, `e2e_account_login`, `e2e_buy`,
  `e2e_bare_metal_publication` and `e2e_credits_deal`, which publish to, search and close at the
  registry.
  Owed by validation (ci tests.yml): job `test · test-registry-postgres` — the registry passes on PostgreSQL with the sentinel's classes, none skipped.

Outside the plan:

- A schema stating `unevaluatedProperties: false` is closed too, and is not marked open.
- `documents.py` is an input of the classes' stamp, now that it reads their specification.
- The tool's README has a section on its Python classes, `MISSING` among it.

Handoff:

- A service converting next needs `pydantic>=2.14`, and each handler reading a member that may be
  left out compares it with `MISSING`. A member with a default never is `MISSING`.
- A class a mapping names may nest a generated one only while the generated module does not import
  the mapped class, as it does where another generated schema refers to it.
- `answer` leaves out what was not set, and `MISSING` is not written either, so answers needed no
  edit.

After the round's review:

- Validation 81 is no evidence for `registry`, which this section and sections 9 and 10 name. It is
  the registry's Helm smoke test, and no lane and no part of the Helm run selected it.
- Outside the plan: Helm validation now runs the release's `-smoke-test` pods, the registry's, the
  storefront's and the provisioning service's, after its payments and mediation checks
  (`scripts/validate_slice.py`). `.agents/evidence/helm.md` and `TESTING.md` say so. The next
  validation is the first to run them.
- Checks: `test_validate_slice.py`, unit, over a stand-in for the cluster. Each of the three pods
  runs and keeps its log; one that fails fails the part, and the others still run; a release with
  none is warned; and those three charts' templates alone state the name. No pod has run on a cluster yet.

Checks of the fixes made after the round's review, of sections 10a and 10c:

- `change-workflow run pre-commit establish-shared-sdk-contract` on the finished code; only this
  note was written after it. "after-functional-change … passed, exit 0" and "pre-commit at
  984d4b00afa85add5f3744a62c85d7ab673d302d: passed, exit 0"; "pre-commit-functional … failed, exit
  2". In it `make check-packaging` passed, and `make test` stopped in `make test-release-tooling`:
  2044 passed, and three tests of `test_pack_chart.py` could not start, as Docker would not publish
  a port. That file passed, 12 of 12, run again by itself, and so did each target `make test` had
  not reached, the chart render checks among them.
- Two fresh-context checks of the diff. Fixed: a step in task 11.8 that ran the smoke tests at
  closeout, which dispatches no run; the pipeline guide, which did not say where they run; and
  wording. Declined: naming the check pods in `market-change-workflow`'s companion, which has never
  described them.
- No end-to-end scenario and no smoke test pod ran on these fixes. The next validation owes them.

After the validation of those fixes, record 87:

- The registry's smoke test pod passed on Helm at `a1631b350`: three cases, none skipped. They read
  its health and its publishers, so they show the deployed registry answers those; publishing,
  search and closing rest on this section's other scenarios.
- Outside the plan (87 V1): the provisioning smoke test's unsigned read expected 401 or 403. It now
  expects 400 `unsupported_protocol`, and `docs/development/TESTING.md`, which gave the old answer,
  is corrected with it. The service has answered so since version 3 admission (`54c42b687`, before
  this change), as `physical-provisioning`'s companion describes for a request stating no identity,
  and `kit/authenticated-requests`' `test_specified_service.py` asserts it. No scenario in a
  specification names a request with no signature at all. Validation 87 was the first of this change
  to run that pod.
- Checks: the corrected case passed against the service's application served on a local port, without
  its startup, so with no database or worker. The earlier assertion's failure is validation 87's.
  The case has not run in its pod; the next validation owes that.
- `change-workflow run pre-commit establish-shared-sdk-contract`: "pre-commit-functional at
  a1631b350af9a3ec8b53c2273d83d4c88651d3f4: failed, exit 2", and "pre-commit at
  a1631b350af9a3ec8b53c2273d83d4c88651d3f4: passed, exit 0". The failure is the check that the tree
  stays as it was: this note was edited while the suites ran. `make check-packaging` passed and
  `make test` exited 0, on the code and `TESTING.md` as committed; only this file differs from what
  they read. They were not run again.
- A fresh-context check of the diff found no break of guidance. Fixed: this note, which cited
  `TESTING.md` for an answer the same fix had corrected there, and claimed more of the registry's
  pod than its cases show. Declined: rewording the assertion's message, which is accurate for the
  request it sends.

## 10d. The API-credit service, its client, and its mode without an identity

Delivers the API-credit service's 32 operations served from its specification, its generated
client, the middlewares' clients held to the specification, and the shared-key mode kept
beside it: D8 to D12, D14, D16, D22, D23 and D27. Implements, in `api-credits`, "The credits
service without an identity admits by its shared key", "The credits service's site authority
admits the administrator on every route" and "Credits service time is configured and set by
its administrator"; and, for this host, the three requirements of `site-capacity`.

Files:

- `domains/apicredits/service/`: `openapi.json`, `api-classes.toml` and `generated/` in
  `domains/apicredits/service/src/apicredits_service/`, with its `main.py`, `admission.py`,
  `controllers/` and `middleware/`;
- `kit/site/src/market_site/`, whose handlers both of its hosts name;
- `domains/apicredits/service-client/`, with `domains/apicredits/Makefile`; and
  `openapi-build.toml`;
- `domains/apicredits/middleware/`, its three ports' tests.

- [x] 10d.1 Write the specification, version `0.1.0`, with the condition `injected-time` and
  the site authority's and the pools' schemas mapped to `kit/site`'s and the pool contracts'
  classes (D10, D11, D17, D22). Its introduction states the shared-key mode in prose, as D23
  lists. Verify: `make check-api-specifications` passes.
  Done: 32 operations, version `0.1.0`; `make check-api-specifications` passes. Eight schemas are
  mapped: the principal, the key target and the six request bodies of `kit/site`'s routes.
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
- [x] 10d.3 Offer `kit/site`'s handlers by operation (D9, D10), its hand-written classes kept
  and its present router left for the provisioning service until 10f. Verify: `make -C kit
  test-site` passes.
  Done: `market_site.handlers.capacity_handlers` gives the 16 handlers by operation, and
  `make_capacity_router` mounts the same ones. `kit/site` is 0.16.0. `make -C kit test-site`:
  489 passed, `tests/unit/test_handlers.py` (unit) new among them.
  - Outside the plan's words, needed by the agreement: the six request bodies are read strictly,
    and `resource_type` admits no empty text. Of the eight bodies the new test gives them, the
    classes at this section's starting commit admitted five. The provisioning service shares the classes, so it now
    refuses those bodies too.
- [x] 10d.4 Switch every route in one commit (D9, D14), with the mapping's agreement check.
  Require pydantic 2.14, and read the handlers for members a caller may leave out (D27).
  Delete the service's route contracts and per-route code. A test holds that every signed
  operation admits `admin`, and that status and time admit it alone. Verify: application
  integration tests of an unknown path, a known path under another method and an omitted body
  resource, answered 404, 405 and 400; and one leaving out each optional member a handler reads.
  Done. Two handlers read a member a caller may leave out, the issuance and the adjustment. The
  derived fulfillment ID and the digest are no part of a schema, so the service checks them after
  the class (422, its detail a sentence). `middleware/route_contracts.py`, the routers and eleven
  hand-written classes are gone.
  - Unit: `test_class_agreement.py`, all eight mapped classes; `test_operation_declarations.py`,
    the roles and retry of every signed operation and whether it has a target, read from the
    specification: each
    admits `admin`, and status and time admit it alone.
  - Application integration, `test_served_operations.py`: an unknown path 404, another method 405
    with `Allow`, an omitted body resource 400 naming it; one test leaving out every optional
    member of the issuance, the adjustment and the commit at once; and a number written as text
    422 and a path with a slash more 404.
  - The clients the callers use today, unchanged, against the converted service: the suite as
    found, with its own clients, gave 59 passed and two failed. Both read `main.api`, which is
    gone. Its two files over the deleted contracts, and the migrations', were not run so.
  - `make compare-service-routes` still finds no difference; its entry for this service now gives
    it a development identity, without which it would admit nothing signed.
- [x] 10d.5 Keep the mode without an identity (D23): the same routes and conditions, no
  admission core, today's key check, and the log line at startup. Verify, by application
  integration over a service composed with no identity:
  - the Python middleware's client in its shared-key form verifies and consumes a key, each
    answer's status and body held to the specification;
  - without the key, a key verification and `/api/v1/system/version` are refused 401 and
    `/health` is answered;
  - with no key configured the gate is open;
  - a service with an identity refuses the shared key, running no handler.
  Done: `test_shared_key_mode.py`, application integration, the four cases the plan names and
  two more: the same requests are unroutable in this mode; and a service given a credential alone,
  principals alone or neither is in it, and its startup log says so.
- [x] 10d.6 Hold the three middlewares' clients to the specification, their paths, their
  bodies and the answers they read (D12). The TypeScript and Rust ones send no signature, so
  theirs is not checked. Verify: `make -C domains/apicredits test-middleware` passes, and a
  copy of the specification with a changed path fails each port.
  Done. `conformance/calls.json` holds nine calls, each with its answer and what a client makes of
  it; each port makes them all and holds its path, method, body and answer to the specification,
  as it holds the answers `session.json` scripts. A copy of the specification with another path,
  another body or another answer fails in each. `make -C domains/apicredits test-middleware`
  passes: Python 46, TypeScript 18, Rust 9. Unit in Python and TypeScript, over an in-memory
  transport; the Rust client reaches a local server.
  - TypeScript validates with `ajv`, a new development dependency. Rust has a small reader of the
    keywords these operations use, which refuses any other: a crate could not be fetched, as the
    session's sandbox holds cargo's home read-only.
  - What the Python port signs is held by the service's `test_callers_own_clients.py`.
- [x] 10d.7 Generate `domains/apicredits/service-client`, both forms, and call the service
  through it in its own suites, the exact-retry and time tests among them (D12, D16). Delete
  `test_credits_route_parity.py`, of its integration suite, and the
  route-contract coverage test, which generation makes empty. Verify: `make -C
  domains/apicredits test-service` passes.
  Done. `make -C domains/apicredits test-service`: 150 passed. `make -C domains/apicredits
  test-service-client`: 9 passed (unit), and its types check. The signed round-trip suite, which
  had stand-in handlers over the deleted contracts, is replaced by `test_callers_own_clients.py`:
  the middleware's client and the storefront's, over the composed service, every operation of each.
- [x] 10d.8 Verification. Unit, library integration and application integration:
  - `make -C kit test-site`, `make domains-test-apicredits` and `make check-packaging` pass;
  - `make check-typescript-clients` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes on the section's
  code, `make check-packaging` and `make test` with each of the listed suites within them; only
  this note was edited after it. The run before it failed on three of `test_pack_chart.py`'s
  tests, whose `docker push` got no answer from the workstation's credential helper; the same
  tree then passed.
  `make check-typescript-clients` passes, over two specifications.

  End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal`, whose sample application
  gates on the service.
  Owed by validation (ci tests.yml): job `test · domains-test-apicredits` — the TypeScript and Rust middlewares' tests against the specification run and pass on the workflow's toolchains.

What a caller of the service can see change:

- A number, a truth value or a text of another JSON type is refused 422 where it was converted.
  `kit/site`'s request classes do the same on the provisioning service.
- A path with a slash more is answered 404 where it was redirected.
- An issuance whose ID or digest is not its own is still 422, its `detail` a sentence and no list.
- `/openapi.json` answers the specification itself, version `0.1.0`.

Outside the plan:

- `compare_service_routes.py` loses its reading of a service's contracts by import path,
  which this service alone used.
- `sign-multi-language-credits-middleware` and `test-affected-suite-selection` cited the deleted
  table and suites; they cite what replaces them.
- `core/registry-client` states its `allowed-dependencies`, as the new client does.

Two fresh-context checks of the diff found no defect in what runs. Fixed: an assertion that the
shared-key mode signs nothing, made of an operation neither mode signs; four operations of the
storefront's client that lost their test with the parity suite; a table that held the retry and
roles of the service's own operations alone; an undeclared test dependency; the new client's
missing dependency list; requests made by hand where a client or a seed serves; a unit test among
the integration ones, now in the domain package; and a sentence added to
`docs/guidance/repository/contract-conformance.md`, which waits for closeout. Declined:

- Asserting nothing of a 400's `detail`: `site-capacity` requires it to name the field.
- A crate in place of the Rust port's reader of schemas, for the reason above; the handoff has it.
- Splitting the new client's tests by level and lowering its pin of `kit/identity`: it follows
  `core/registry-client` in the first, and 25 other projects in the second.
- Sharing the clients' `signed.py` and the services' `answer`: see the handoff.
- The deleted table's name in `repair-storefront-alkahest-configuration`'s finished tasks, which
  record what they did.

Handoff:

- `apicredits_service_client/signed.py` is the registry client's but for that one's keys and
  bootstrap: `specification()`, the path check, the timeout and the context managers. A third client
  is the point to compose them from `kit/signed-http`.
- `sign-multi-language-credits-middleware` changes the Rust client next, and should replace the
  reader in `rust/tests/specification.rs` with a JSON Schema crate where cargo can fetch one.
- Closeout: `contract-conformance.md` can name `calls.json` beside `session.json`.
- 10e: `controllers/answers.py` is the registry's `answer` for one body. A third copy would be a
  reason to move it to the reader.
- 10e: `TokensClient` and the storefront's `CreditsServiceClient` are tested together in
  `test_callers_own_clients.py`; the storefront's half and the domain package among the service's
  development dependencies go with its client. The suites build an issuance with that package.
- 10f: `capacity_handlers` takes what `make_capacity_router` takes. Mapping `kit/site`'s six
  request classes needs nothing more of them.
- A composition a test makes afresh must forget every module that reads the container, controllers
  among them, and the attribute its package keeps (`composition.forget_modules`).
- The agreement check tries no declared dimension, so it does not see that
  `ResourceRegisterRequest` would write an amount as text. Nothing serializes that class.
- `make test` builds the Rust port with the crates its lock already names.

## 10e. The API-credit storefront, its client, and the credits buyer

Delivers the API-credit storefront's 27 operations served from its specification, its
client, the storefront signing every call to its credits service, and the credits buyer
reaching its storefront only through that client: D8 to D12, D14, D15, D19, D22 and D27.
Implements, in `api-credits`, "The API-credit storefront signs every request to its credits
service"; and, for this buyer, "A production buyer reaches a storefront only through its
client" and "The typed client settles Agreement deals apart from EVM deals".

Files:

- `domains/apicredits/storefront/`: `openapi.json`, `api-classes.toml` and `generated/` in
  `domains/apicredits/storefront/src/apicredits_storefront/`, with its controllers,
  `services/`, `settings.toml`, `retired_settings.py` and `utils/config.py`;
- `domains/apicredits/storefront-client/`, and `openapi-build.toml`;
- `domains/apicredits/src/arkhai_apicredits/settlement/credits_client.py`;
- `core/buyer/src/core_buyer/` and `domains/apicredits/buyer/`;
- `kit/capacity-publication/` and `kit/storefront/`;
- `docs/cookbooks/vllm-apicredits-seller.md`.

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
  handlers for members a caller may leave out (D27). The route kits this storefront
  shares, in `kit/storefront`, gain handlers by operation, and keep their routers for the two
  compute storefronts. Verify: application integration tests of an operator's write admitted
  and refused, a condition unstated refusing startup, a request under a root path, and one
  leaving out each optional member a handler reads.
  Done. The controllers hold plain handlers named by operation; `routes.py` states them and the
  condition `injected-time`; `admission.py` keeps whom each role trusts and loses the declared
  table. `kit/storefront` (0.14.0) gains `handlers.py`, the trading pause, the lifecycle
  operations and the time setting by operation, and `StorefrontOperations`, the form of a
  composition whose routes come from its specification. Its routers stay for the two compute
  storefronts.
  - Application integration, `test_served_operations.py`: an operator's write admitted and
    another principal's refused 403; a pause and a resume beneath a gateway's prefix; an opening, a
    buyer's round, an administrator's round and a publication leaving out the optional members
    their handlers read.
  - Unit: `kit/storefront`'s `test_handlers.py`, the trading pause, a storefront with no loops yet
    answering 503, an unknown loop 404 and a stream of events 400; `test_class_agreement.py`, every
    mapped class; `test_operation_declarations.py`, the roles and the retry of every signed
    operation, which are unsigned, and the routes refusing to be built with a condition unstated
    or an operation with no handler. The startup builds the routes so; the plan had these two as
    application integration.
  - `make compare-service-routes` finds no difference still.
- [x] 10e.3 Generate `domains/apicredits/storefront-client` with `settle_agreement` and
  `settle_evm` over the one settle operation (D12). Move the operator commands and the
  storefront's own suites onto it. The helpers of `arkhai-core-storefront-client` that call no
  route and that these callers use move to the packages owning their subjects. Verify: a unit
  test holds that an Agreement settle carries the negotiation ID and the principal and no EVM
  field.
  Done. The client is a method for each operation with `settle_agreement` and `settle_evm`, and
  `unsigned_client` for the public reads. `make -C domains/apicredits test-storefront-client`
  passes, 12 tests, unit over an in-memory transport, the Agreement settle's body among them, and
  its types check. The operator commands and the storefront's suites call it, with the answer
  check beneath each client that calls the application in process; the operator commands' tests
  reach a loopback server or a stand-in transport, with none.
  No helper moved: `arkhai-core-storefront-client`'s helpers that call no route are private to its own
  methods, or fixtures that other storefronts' tests alone use. Nothing under
  `domains/apicredits` imports that package now.
- [x] 10e.4 Call the credits service through its client (D12). `credits_client.py` keeps its
  models and digests and loses its route calls. `credits.admin_key` and
  `credits.admin_key_file` join the retired settings, ignored where stated. The storefront
  refuses to start without `credits.expected_authorities`, naming it. Verify: application
  integration tests of that refusal, of an unsigned answer to an issuance refused as
  unauthenticated, and of an issuance repeated exactly.
  Done. `credits_client.py` keeps the issuance's models and digests, and `CreditIssuer`, the
  Protocol the fulfillment adapter calls; the storefront's `services/credits_service_client.py`
  implements it over the generated client. Application integration: `test_credits_issuance.py`,
  an issuance answered unsigned refused as unauthenticated, and one whose answer was lost sent
  again unchanged by the buyer's next settle and granted once; the startup refusal without
  `credits.expected_authorities` is with the storefront's other startup refusals. Its
  credits service is a stand-in in memory, which verifies each request and signs each answer. The
  second issuance is one by its fulfillment ID and digest, not an exact retry of the first
  request: each call signs with an ID of its own, as before. The real service is held to the same
  client in its own suites (10d.7); no test runs the two applications together below the lane.
  Unit: `test_credits_service_client.py`. The two retired settings need no code: a
  setting the storefront does not read is ignored, and `retired_settings.py` says why.
- [x] 10e.5 State the capacity calls `kit/capacity-publication` makes as a Protocol (D19), and
  supply them here from the credits service's client. The compute storefronts supply theirs
  from the present site client until 10g. Verify: `make -C kit test-capacity-publication`
  passes, and a unit test in this storefront holds that its client answers every call the
  Protocol states, with the parameters it states.
  Done. `SiteCapacityCalls` in `site_calls.py`, and `CapacityRuntime` requires the factory that
  supplies them; `kit/capacity-publication` (0.15.0) no longer depends on `arkhai-kit-site-client`.
  `services/quota_site.py` implements it over the credits service's client; the VM
  storefront supplies `arkhai-kit-site-client`'s, and bare metal composes no `CapacityRuntime`. `make -C
  kit test-capacity-publication` passes. Unit,
  `test_quota_site.py`: this storefront's client answers every stated call with its stated
  parameters; and in the VM storefront, `test_remote_capacity_client.py`, the same of
  `arkhai-kit-site-client`'s.
- [x] 10e.6 State `StorefrontCalls` in `core_buyer` and give the shared loop its four calls
  (D19). The credits buyer supplies them from its storefront's client, with a function
  returning its seller's principals, a caller's request ID and origin for each repeat, and a
  capture that keeps today's evidence. The compute buyers supply them over the present
  transport until 10i and 10k. An opening carries `settlement_selection` beside the proposal,
  and a policy's rejection sends `exit` with its reason (D15). Verify: unit tests of the loop
  over a stand-in, a unit test that the credits buyer's calls fit `StorefrontCalls`, and tests
  of that buyer against its in-process storefront:
  - a selection with no amount;
  - a rejected counter ending the negotiation;
  - a settle repeated under the first request's ID and origin, resolved as an exact retry.
  Done. `core_buyer` (0.12.0) states `StorefrontCalls` in `storefront_calls.py`, and
  `direct_calls.py` supplies it over the present transport for the VM and bare-metal buyers.
  `poll_settlement_status` is gone, with no caller left. The credits buyer (0.11.0) builds a
  client for each call.
  - Unit: `core/buyer`'s `test_storefront_calls.py`, the loop over a stand-in, the selection
    beside the proposal, and a rejection sent as `exit` with its reason, `buyer_reject` where
    the policy gives none; and the credits buyer's `test_storefront_calls.py`, its calls fitting
    the Protocol by name and parameter.
  - Library integration: `test_direct_calls.py`, the present transport against a loopback
    server, a repeat carrying the first request's origin.
  - Application integration, `domains/apicredits/storefront`'s `test_buyer_storefront_calls.py`,
    the buyer's calls against the storefront in one process: an accepted counter, a rejected one
    ending the thread as `failure`, and a settle whose answer was lost repeated under its first
    ID and origin with one issuance made. A selection with no amount is admitted by the
    specification and refused 409 `missing_amount`: this storefront prices every option per
    credit, so none completes without an amount.
  - The credits commands stored no signed evidence and pass no capture; the calls accept one,
    which those tests exercise. The compute buyers' captures are unchanged.
- [x] 10e.7 Rewrite the vLLM seller cookbook for a credits service with an identity, naming
  the capacity site its storefront requires and no shared key (D23). Verify: a test loads
  the cookbook's storefront configuration and the storefront starts with it.
  Done. `test_seller_cookbook.py`, application integration: the cookbook's storefront
  configuration, read from the document, starts a storefront. A second test holds that the
  cookbook states no shared key. Its credits-service profile, compose fragments and gateway
  settings were checked against the code by reading, and no test loads them.
- [x] 10e.8 Move the credits lane's helpers onto both clients with the answer check beneath
  (D16), and verify. Unit, library integration and application integration:
  - `make domains-test-apicredits`, `make test-core`, `make test-kits`,
    `make test-e2e-unit` and `make check-packaging` pass;
  - `make check-typescript-clients` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal`; `e2e_buy` and
  `e2e_bare_metal_payment_deal` for the shared loop over the compute buyers' present calls.
  Done. `e2e-tests/tests/helpers/apicredits.py` builds each of the two clients with the answer
  check beneath it. The lane's administrator, the seller's refund and lane time's two credits
  parties use them; the storefront is a lane-time party of its own kind, `credits-storefront`.
  Library integration, `test_apicredits_clients.py`, against a loopback server and no stack: a
  health answer outside either specification fails the call, and a party of each kind, built
  from a profile's entry, is set and read. The lane's two modules collect; neither has run.
  `change-workflow run pre-commit establish-shared-sdk-contract` passes, `make check-packaging` and
  `make test`, with each of the listed suites, within it; `make check-typescript-clients` passes
  over three specifications. Unit and integration together: the credits storefront 357, its
  client 12, the credits buyer 44, the domain package 35, the service 148; `core/buyer` 368;
  `core/storefront` 313; `kit/storefront` 157, `kit/capacity-publication` 141,
  `kit/signed-http` 297, `kit/authenticated-requests` 514; the VM buyer 359, 1 skipped, and
  storefront 1183 unit, 1 skipped, and 774 integration; the bare-metal buyer 90 and storefront
  807. The end-to-end harness: 1780 unit, 1 skipped, and 16 integration. Only these notes were
  edited after that run.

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
  three generated clients shared is `kit/signed-http`'s (`clients.py`). 10d's handoff asked both.
- `core_storefront`'s failure ranking reads a refusal's `status` as it reads `status_code`.
- `hold-the-api-credit-lane-timers`, `compose-one-alkahest-fulfillment-step` and
  `buyers-use-the-storefront-client` named what this section deleted; they say what is there now.

A fresh-context check of the diff found one defect, a line in `scripts/resolve-review-scope.py`
that gave the service client's review the wrong package. Fixed with it: three claims in these notes
that overstated their tests; the missing test that `arkhai-kit-site-client`'s client fits the kit's
Protocol; a skew behind and the verification of a refusal's signature, which two converted tests had
lost; two comments; two integration tests that were unit tests; and a patched module global.
Declined:

- Splitting the new client's tests by level: its two siblings are flat, and 10d declined the same.
- A seam in place of the patched `fetch_listing_dict` in `core/buyer`'s loop tests: three tests
  there patch it, and the hook takes no such dependency.
- Signing through `kit/identity`'s message fixtures where a test signs by hand: those build one
  fixed request, and these state an operation, a body or an instant of their own.

`change-workflow run test-before` at the section's first commit: `core/buyer`'s
`test_storefront_calls.py` fails there for the changed signatures alone, and
`test_operation_declarations.py`, `test_seller_cookbook.py` and `test_lane_time_profiles.py` as they
are collected, for modules only this section adds. None shows more than that.

Handoff:

- 10g: the calls `SiteProjectionState` in `kit/capacity-publication` makes for its projection are
  not stated as a Protocol: D19's table does not name them.
- 10h, 10j: a compute storefront composes with `StorefrontOperations` in place of
  `StorefrontRouteHooks`, and names its handlers from `market_storefront_kit.handlers`. Its
  routers in the kit go with the second of the two.
- 10i, 10k: `direct_calls.py`, with `signed_storefront_json`, goes with the last compute buyer.
- Closeout: `core/buyer`'s resume reads a run log that holds a selection inside its proposal, a
  compatibility read that needs its row in the release handbook's "Compatibility to retire".
- A stand-in for `StorefrontCalls` must call `trusted()`, as the Protocol says: the loop reads the
  principals it resolved.
- A test project whose target does not refresh its environment runs a stale internal wheel after
  its version moves; run `make reinit` in it.
- `hold-the-api-credit-lane-timers`: the shared hold and step helpers (`compute_deal.py`) call the
  canonical client's methods, whose `_sync` forms this lane's client has.
- 10h, 10j: lane time's `storefront` kind builds the canonical client; each converted storefront
  takes a kind or a client of its own there.

## 10f. The provisioning service

Delivers the provisioning service's 110 operations served from one specification, whoever
contributes their handlers, with its paths in one form: D8 to D11, D14, D16, D22 and D27.
Implements, in `physical-provisioning`, "Every provisioning route admits the administrator",
"Host import belongs to the execution implementation that reads its format", "The
provisioning service answers an unroutable request by what failed to match" and "Domain
routes are bound through accessors"; and `site-capacity`'s two requirements on a site
authority's routes, for this host.

Files:

- `provisioning/compute/service/`: `openapi.json`, `api-classes.toml` and `generated/` in
  `provisioning/compute/service/src/compute_provisioning_service/`, with its `main.py`,
  `route_table.py`, `admission.py`, `controllers/` and `middleware/`;
- `openapi-build.toml`;
- the contributions: `provisioning/compute/src/compute_provisioning/`,
  `provisioning/compute/ansible/`, `domains/vms/provisioning/adapter/`,
  `domains/bare_metal/provisioning/adapter/`, `kit/site/` and `kit/resource-pools/`;
- every sender of a slash form: the clients and contracts of 10g's list,
  `e2e-tests/tests/smoke/test_provisioning_smoke.py`,
  `tools/issue-discovery/config/phases/local.yaml` and
  `docs/development/VALIDATION_RUNBOOK.md`.

- [x] 10f.1 Write the specification (D10, D11, D17, D22), with the conditions `injected-time`
  and one for the mock profile over its 13 operations under `/test`, the 9 slash operations
  declared without their slash, and the family's, the pools' and the site's schemas mapped to
  their contracts' classes. Verify: `make check-api-specifications` passes.
  Done. 110 operations over 98 paths. `make check-api-specifications` passes over four
  specifications. The family's, the pools' and the site's request schemas are mapped to their
  classes, but for the pools' three writes, the fulfillment body and the principal rotation,
  whose operations take the generated class and `controllers/bodies.py` reads the contract's
  from it: the classes of the first four disagreed with the specification on some bodies. A
  request that has no class of its own in a contract takes the generated one. `Principal` is
  the one mapped schema an answer holds. The mapped request classes became strict in
  their own packages: a member of another JSON type is refused where it was converted.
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
  Done. `vm_handlers`, `bare_metal_handlers`, `host_import_handlers` and `kit/site`'s
  `capacity_handlers` each give a mapping from operation to handler, and `routes.py` in the
  service gives them their accessors. The hosts, relays, pools, jobs, leases, events and
  fulfillment handlers are the service's own modules, so `kit/resource-pools` is unchanged.
  Unit: `test_handlers.py` in the VM adapter, the bare-metal adapter, the Ansible package and
  `kit/site`, the first three with a collaborator not composed raising a 503 refusal; in the
  service, `test_routes.py`, two contributions naming one operation refused.
- [x] 10f.4 Switch every route in one commit (D9, D14), and with it every old client, script
  and document that sends a slash form. Delete the composed route table, its overlap check
  and the routers. The service refuses to start over a signed operation that omits `admin`.
  Require pydantic 2.14, and read the handlers for members a caller may leave out (D27).
  Tests state the mock condition in place of mounting its router. Verify, by application
  integration:
  - `/api/v1/pools/` answered as a path no operation serves, and `/api/v1/pools` answered;
  - 404, 405 with `Allow`, and 400 naming the field;
  - each condition true and false, and one unstated refusing startup;
  - a request leaving out each optional member a handler reads;
  - each present client's suite passing against the converted service.
  Done. `create_application(conditions)` builds the service from its specification.
  - Application integration, `test_served_operations.py`: four collections served at one path and
    404 with a slash more; both conditions, each true and false; an unstated condition refusing
    the application; a member of another JSON type, and a rotation of another role, refused 422;
    a caller past the rate limit answered 429, signed; an operation of each contribution
    answered 503 while its collaborator is not composed. Sent with only what it must state: a
    host, a relay, a pool, a definitions import, a deal's capacity to its release, a schedule, a
    lease's end, a VM and one VM action, an event destination's resume, a mock rule and both dry
    runs. Not among them are `replace` of the host key capture and the `contract_version` of a
    lease's oversight, whose defaults are their contract classes'.
    `test_unroutable_requests.py`: 404, 405 with `Allow`, and 400, by status and `Allow`. That
    the 400 names the field is `kit/authenticated-requests`' suite's to show.
  - Unit: `test_routes.py`, a signed operation omitting `admin` refused as the routes are built,
    and an unstated condition; `test_operation_declarations.py`, the roles and the retry of
    every signed operation and whether it has a target; `test_class_agreement.py`, every mapped class.
  - `make compare-service-routes` finds no difference now. The converted suite found one more
    mistake in the specification, a pool's `capacity_backing` naming a value nothing accepts.
  - One generated class with a member that may be absent is read directly, the event
    destination's resume.
  - The present clients drive the service in its own integration suite, with the answer check
    beneath each but the one of `test_credential_file_startup.py`. The clients' own suites pass over their stand-ins.
  - What is left of the route table in `compute-provisioning-contracts` is the rows the present
    clients sign from; its overlap check and its optional slash are gone.
- [x] 10f.5 Delete `kit/site`'s router and the parity and declaration tests bound to it, now
  that both its hosts name handlers (D9, D15). Its tests that need an application build one
  from a small specification of their own. Verify: `make -C kit test-site` passes, with every
  ledger, replay and time case kept.
  Done. `router.py` and `auth.py` are deleted; `TrustsNoOne` is in `identity.py`. The small
  specification and its application are `market_site.fixtures.application`, which this kit's
  suite, compute delivery's and the two compute storefronts' use where they stood up the router.
  `make -C kit test-site` passes, 431 tests where there were 489: the parity, declaration and
  route-resolution cases are deleted, and the projection router's are library integration now,
  in `test_capacity_projections.py`. No ledger, replay or time test is removed.
- [x] 10f.6 Verification. Unit, library integration and application integration:
  - `make test-provisioning`, `make test-compute-provisioning`,
    `make test-compute-provisioning-ansible`, `make test-compute-provisioning-client`,
    `make test-compute-provisioning-contracts`, `make domains-test-provisioning-adapter`,
    `make domains-test-bare-metal`, `make test-kits`, `make test-e2e-unit` and
    `make check-packaging` pass;
  - `make check-typescript-clients` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `provisioning`, `provisioning_readonly` and `provisioning_security`;
  `e2e_deal`, `e2e_pool_declared_modes`, `e2e_compute_dynamic_listings` and
  `e2e_vm_payment_deal`; `e2e_bare_metal_mock_deal` and `e2e_bare_metal_payment_deal`.
  Helm validation runs the first three's pod with no administrator credential, so every
  `provisioning_readonly` case skips there and is no evidence for this section.
  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes, with
  `make check-packaging` and `make test`, each of the listed suites among them, within it;
  `make check-typescript-clients` passes over four specifications. The service: 314 unit and 744
  application and library integration. Unit and library integration together: the family 641,
  its Ansible package 257, client 100 and contracts 180; the VM adapter 332 and the bare-metal
  adapter 155; `kit/site` 431; compute delivery 147. With their application integration: the VM
  storefront 1183 unit, 1 skipped, and 774 integration; the bare-metal storefront 807. The
  end-to-end harness: 1780 unit, 1 skipped, and 16 integration. Only these notes were edited
  after that run.

  End-to-end, confirmed by reading: the scenarios above exercise the deployed service, through
  the smoke tests' own requests and through the storefronts' and the harness's present clients. Every
  `provisioning_readonly` case skips in Helm validation, as the plan says. None is owed by a
  push.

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
- `/openapi.json` answers the specification itself, which `kit/authenticated-requests`' suite
  shows.

Outside the plan:

- The rate limit's refusal, above: a middleware raised it, beneath which nothing answers.
- `compute_provisioning.app`, the family's application builder, is deleted with its tests: the
  service was its one caller.
- `test_held_work_is_routed_to_the_push_sink` waited for an idle queue before the job was
  dispatched, and now waits for the job.
- The service declares VM's operator client in its `adapters` extra, whose request classes the
  class mapping names, and `published-packages.md` lists it.
- Citations of the deleted files are corrected in the `physical-provisioning` and
  `site-capacity` evidence lists, `openspec/changes/README.md`,
  `negotiation-capacity-feasibility-probe` and `repair-storefront-alkahest-configuration`.

A fresh-context check of the diff found a citation of a deleted file in another change's tasks,
comments that still described the assembled route table, a pin whose stated reason was not its
reason, four operations tested by raw requests that a client can send, a schedule and an event
destination's resume whose tests did not reach the member left out, and several claims in these
notes that overstated their tests. All are fixed. Declined:

- Moving the four uncountable claims of `test_capacity_projections.py` to a unit test: the
  refusal is the ledger's, not a model's, and each case shows that nothing is reserved.
- Moving the VM storefront's `kit/site` dependency to its development group: its own code
  imports the package.
- Holding `market_site.fixtures.application` to a host's specification: the plan asks for a
  specification of the fixture's own, and each host's suite holds its own.
- `sign-multi-language-credits-middleware`'s mention of `canonical_site_request_body`: no such
  function was there before this section.
- A direct request with a body of its own, sent through the family client: 10g's client
  replaces it.

`change-workflow run test-before` at the section's first commit: `compute-provisioning-contracts`'
`test_route_table.py` fails there, a pattern with an optional slash accepted;
`test_served_operations.py` fails as it is collected, the old service importing a module the
rebuilt family wheel no longer has, which shows nothing more.

Handoff:

- 10g: the family client's rows (`ProvisioningRouteTable`, `resource_pools_contracts`' routes,
  the mock mounts' declarations) go with the hand-written clients. The generated client is one
  more output of the `compute-provisioning` entry in `openapi-build.toml`.
- 10g: `test_served_operations.py` sends a body without its optional members through the family
  client's `authenticated_request`, since the typed methods write their models' defaults; a
  generated client sends what it is given.
- 10g: the suite's `SigningTransport` signs a raw request as its operation requires; a test
  that sends one for want of a client method can use the generated client.
- 10h, 10j: a storefront suite that stands up a site takes `site_application`, never a router.
- 10l: the middleware form of the admission core's installation has no caller in this service.
- Closeout: `production-code.md`, "Route contracts and their HTTP binding", and
  `physical-provisioning`'s architecture describe the composed route table, its overlap check
  and `kit/site`'s router; `site-capacity`'s `testing.md` and the architectures of
  `compute-delivery` and `api-credits` name that router.
- A suite started in parts must refresh its environment first: parts that begin as a lock
  changes install over one another.

## 10g. The provisioning client and the storefront code that calls it

Delivers one generated client over all the provisioning service's operations, and every
caller of the four clients it replaces: D12, D14, D16 and D19. Implements "Compute-owned
caller contract", "The pool wire contract and client are thin distributions" and
"Capacity-definition import has a thin typed client".

Files:

- `provisioning/compute/client/`, `provisioning/compute/contracts/` and `openapi-build.toml`;
- `kit/capacity-publication/`, `kit/pool-overrides/`, `kit/resource-pools-contracts/` and
  `domains/compute/delivery/`;
- the two compute storefronts' site, capacity and provisioning calls;
- `domains/vms/provisioning/adapter/`, which reads the VM operator models; and `e2e-tests/`.

- [x] 10g.1 Generate the client into `provisioning/compute/client`, both forms, offering the
  family's, the pools', the site's, the VM operator's and the mock rules' operations (D12).
  The VM operator's request models move to the package that owns VM actions. Verify: a test
  that its environment holds no service, persistence or web-framework package, and unit
  tests of what is hand-written.
  Done. `ComputeProvisioningClient`, from `signed_client`, has a method for each operation of the
  specification and a `_sync` form of each. `ProvisioningSite`, over one, makes the calls the two
  compute storefronts' shared code states: capacity as mappings, fulfillment and leases as the
  family's contract classes. `HostDiagnostics` is the typed parse of a diagnostics job's result,
  which the specification leaves untyped and `physical-provisioning` requires of the operator's
  client. `make test-compute-provisioning-client` passes, 64 unit tests, those that call an
  operation over a stand-in that answers in the service's place; `test_package.py` reads what the
  client's environment has installed, and `test_signed_client.py` that each operation has both
  forms, taking the same parameters. The VM request models are in
  `domains/vms/provisioning/adapter` (0.23.0), under `models/`, and the service's class mapping
  names them there.
- [x] 10g.2 Move its callers (D12, D19). Both compute storefronts supply
  `kit/capacity-publication`'s calls from it. `kit/pool-overrides` and
  `domains/compute/delivery` take the shared refusal error, and reach a client only through
  the objects they are given. Verify: `make -C kit test-capacity-publication`, `make -C kit
  test-pool-overrides` and `make domains-test-compute-delivery` pass, a refused and an
  unauthenticated answer each told apart; and a unit test in each compute storefront holds
  its client to the Protocol, as 10e.5's does.
  Done. The three suites pass. A refused answer and one that is not verified are told apart, by
  library integration over stand-in sites, in compute delivery's `test_drive_commit.py`, an
  unverified 404 or 409 repeated where a verified one ends the deal, and in pool overrides'
  `test_service.py`. Unit: the VM storefront's `test_remote_capacity_client.py` and the
  bare-metal storefront's `test_site_clients.py` hold `ProvisioningSite` to `SiteCapacityCalls`,
  by name and parameter. `kit/capacity-publication` needed no change.
- [x] 10g.3 Call the service through it in its own suites (D16), and delete the hand-written
  client, `test_provisioning_client_endpoint_coverage.py`, the client contract test, and the
  route rows in the contracts packages that nothing reads any more. Verify: `make
  test-provisioning` passes.
  Done. The integration suite calls the service through the generated client, with the answer
  check beneath each but `test_credential_file_startup.py`'s. Some refused requests, and a time
  setting signed outside the skew, are still sent raw. Deleted with the client:
  `compute_provisioning_contracts.routes`, the host-import client of the Ansible package, and
  `arkhai_bare_metal`'s `provisioning_routes`, which declared its mock mount's rows for the old
  client. `MockRouteMount` and `resource_pools_contracts`' rows stay: the packages 10l deletes
  still read them.
- [x] 10g.4 Move the harness's provisioning calls onto it, with the answer check beneath (D16).
  Verify: `make test-e2e-unit` passes.
  Done. `e2e-tests/tests/helpers/provisioning.py` builds every provisioning client the harness
  uses, with the answer check beneath. `make test-e2e-unit` passes: 1779 unit, 1 skipped, and
  20 integration. Library integration, `test_provisioning_client.py`, against a loopback
  server and no stack: an answer outside the specification fails the call, a degraded status is
  read, and lane time sets and reads the service. No lane has run. So the scenarios' use of the
  answers was type-checked once, by hand, in a copy with the client's class named at each
  fixture, which found two modules comparing a lease's instants, state and signed reports with
  the answer's plain text; they read the lease in the family's class now. A value that reached
  a scenario untyped was not checked.
- [x] 10g.5 Verification. Unit, library integration and application integration:
  - `make test-compute-provisioning-client`, `make test-compute-provisioning-contracts`,
    `make test-provisioning`, `make test-kits`, `make test-domains`, `make test-e2e-unit` and
    `make check-packaging` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: those of 10f, and `e2e_vm_payment_purchase`, `e2e_vm_rate_servicing`,
  `e2e_bare_metal_publication` and `e2e_bare_metal_rate_servicing`, whose storefronts
  reserve, deliver and release through this client.
  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes, with
  `make check-packaging` and `make test`, each of the listed suites among them, within it. The
  service: 281 unit, and 736 application and library integration. Unit and library integration
  together: the generated client 64, its contracts 80, the family 641, its Ansible package 256;
  the VM adapter 332 and the bare-metal adapter 155; capacity publication 141, pool overrides
  89, `kit/site` 431 and compute delivery 150. With their application integration: the VM
  storefront 1184 unit, 1 skipped, and 774 integration; the bare-metal storefront 808. The
  end-to-end harness: 1779 unit, 1 skipped, and 20 integration. Only these notes were edited
  after that run.

  End-to-end, by reading: the plan's scenarios exercise the deployed service through this
  client, and so does every other compute scenario of the harness, whose fixtures it builds.
  `e2e_vm_activation_lapse` is added to the list: its lease reads changed here. None is owed by
  a push.

What a caller of the packages can see change:

- `arkhai-compute-provisioning-client` 0.15.0 is another client: a method for each operation,
  named by it, whose answers are the specification's classes. Timestamps and enumerated values
  in them are plain text. A refusal, and an answer that is not verified, is `RefusalError`,
  told apart by its `unverified`.
- A degraded status is a refusal with 503, whose body states it; the harness's
  `service_status` reads it there.
- `arkhai-compute-provisioning-contracts` 0.20.0 has no route table, the Ansible package 0.11.0
  no host-import client, `arkhai-bare-metal` 0.17.0 no provisioning routes, and
  `arkhai-kit-site-client` 0.15.0 no fixture: the resource-pool fixture is
  `market_resource_pools_contracts.fixtures`.
- `kit/pool-overrides` and `domains/compute/delivery` catch `RefusalError` from the client they
  are given, where they caught the old clients' errors. `compute_delivery` gives what a failed
  site call raises as `SITE_ERRORS`, and its reason as `site_reason`; the VM storefront handles
  its site calls by them.

Outside the plan:

- The VM storefront read `resource_id` from a reservation, which the site states as
  `settlement_resource_id` once it has assigned one, and `resource_state` where it states
  `state`. A release after a failed fulfillment and an administrator's fulfillment event read
  the members the site states now, as does the harness's `DealLease`. The stage events
  `capacity_hold_placed` and `capacity_reserved_by_admin` no longer carry a `resource_id`, which
  was always null: a new reservation is assigned none.
- `RefusalError` has a `reason`, the service's own words where its refusal states any, which
  compute delivery, pool overrides and the VM storefront's administrator routes report.
- The exact-retry tests of the service gave a retry the request's ID but a new origin time, which
  is another request when the second changes between them. They keep one identity for both.
- Two scenarios of the `physical-provisioning` delta said that a caller receives a contract
  class; they say the client's typed class.
- The harness's cleanup-order test covers the checked clients.
- `storefront-publication`'s citation of the moved fixture is corrected, and
  `resource-pool-management`'s clause citing a deleted client test is dropped.
- `domains/Makefile` no longer builds the operator client for the adapters' suites.

Three fresh-context checks of the diff. The first found that a storefront whose trust in a site
could not be read, as while `ServicePeerTrust` reloads, had its error escape every caller that
handles a failed site call, where the old clients raised their own: `ProvisioningSite` raises it
as an unanswered call now, and nothing is sent. It found that compute delivery did not handle a
verified answer the specification does not describe; that the harness imported the VM adapter;
two stage events still reading `resource_id`; refusals reported without the site's reason; and
test comments and doubles that stated what is no longer so. The second, after those fixes, found
the undescribed answer still unhandled in the VM storefront; no client offering the typed parse
of host diagnostics; the order of the job list, and the two forms of each operation, shown by no
test since the deletions; a site failure reported with no text; an assertion that could not
fail; duplicate fixtures; and documents missing from the list for closeout. The third read the
second's fixes, and found that an answer that cannot be decoded, as a broken gateway's, escaped
the same callers; that a new reservation names no resource, which the VM storefront's fake
hid; that the client's own stand-in verified no request; a refusal sent raw that the client can
send; and comments no longer accurate. All are fixed, and the third's fixes were not checked
again. Declined:

- Dropping the harness's checks that a truncation answered a reservation: the site answers null
  where the reservation is unknown or no longer held.
- Declaring an exception for the time setting that `test_admission.py` signs by hand and that is
  accepted: a client in the service's process signs at the service's instant, so none can send it.
- Handling a verified success whose body is null or is not JSON, which raises neither error the
  callers name: the service signs each answer it builds from its specification.
- Moving the parse of host diagnostics out of the family's client: D12 makes it VM's operator
  client, of which `physical-provisioning` requires the parse.
- Sending the seller-signed and wrong-role refusals of `test_admission.py` through a client: they
  are rejection paths, one test over many routes by path.
- Rendering a refusal's `detail` that is an object other than as its text, as before.
- A validator beside `build_answer`: `kit/signed-http`'s answer check holds an answer to its
  specification.

`change-workflow run test-before` at 2953812b8: `test_service.py` of pool overrides fails as it
is collected, the shared refusal error not being installed there, and the client's `test_site.py`
as its suite is, against the rebuilt contracts wheel. Neither shows more than that.

Handoff:

- 10l: `arkhai-kit-site-client`, `arkhai-kit-resource-pools-client` and `arkhai-vms-provisioning-operator-client` have
  no importer in production code. `MockRouteMount` and `resource_pools_contracts`' rows go with
  them. `kit/site`'s development group and its tests use `market_site_client` still, and these
  name the package: `domains/apicredits/tests/conftest_wheels.py`, `kit/Makefile`'s
  `dist-capacity-publication`, `scripts/resolve-review-scope.py` and the docstring of
  `apicredits_middleware/signing.py`. `physical-provisioning`'s "Provisioning adapters import
  neither each other nor the deployed service" names `vm_provisioning_operator`, so its deletion
  needs that requirement in the delta.
- 10h to 10j: a scenario that compares a lease's instants or state, or an event's signed report,
  reads it through `lease_view`, `relay_leases` or `operator_events` in
  `e2e-tests/tests/helpers/provisioning.py`; the generated answer's text equals neither.
- A generated class given a mapping drops the members it does not name, and
  `PolicyTags.from_dict` must be given each of its three tags that may not be null.
- An exact retry repeats the origin time with the ID: `request_identity` once, given to both.
- Unit fakes of the client do not show a scenario's misuse of an answer. Type-checking the
  scenarios with the client's class named at each fixture did, and is worth repeating in 10h
  and 10i.
- Closeout: these describe the old clients or `compute_provisioning_contracts.routes`:
  `physical-provisioning/architecture.md`; `site-capacity`'s `architecture.md`, `testing.md` and
  `spec.md`; the architectures of `resource-pool-management` and `api-credits`;
  `compute-delivery/architecture.md` and its `delivery-path` diagram; `ARCHITECTURE.md` and its
  diagrams; and `production-code.md`. `resource-pool-management/testing.md` says malformed hints
  are refused through the typed client, where they are sent raw. The attachments under
  `docs/attachments/` that call the old client are records and stay.

## 10h. The VM storefront and its client

Delivers the VM storefront's operations, 57 with the pool-override read split, served from
its specification, with its client and its operator's commands on it: D8 to D12, D14, D16,
D22, D24 and D27. Implements, for this storefront, "One pool override is read by an operation of
its own", "Storefront clients verify signed authority responses" and "Compute operator
preemption delegates through the typed lifecycle client".

Files:

- `domains/vms/storefront/`: `openapi.json`, `api-classes.toml` and `generated/` in
  `domains/vms/storefront/src/market_storefront/`, with its `server.py`, `container.py`,
  `admission.py`, `controllers/`, `cli_*.py` and `groups/`;
- `domains/vms/storefront-client/`, with `domains/Makefile`; and `openapi-build.toml`;
- `kit/storefront/`, `kit/deal-servicing/`, `kit/contact-exchange/` and
  `kit/pool-overrides/`, whose route services gain handlers by operation;
- `e2e-tests/`.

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
  bare-metal storefront until 10j (D9). Verify: `make -C kit test-storefront`, `make -C kit
  test-deal-servicing`, `make -C kit test-contact-exchange` and `make -C kit
  test-pool-overrides` pass.
  Done. `kit/storefront`'s handlers are there since 10e. `kit/deal-servicing` (0.7.0) gains
  `lifecycle_handlers`, `kit/pool-overrides` (0.5.0) `pool_override_handlers`, and
  `kit/contact-exchange-storefront` (0.2.0) `introduction_handlers`: the storefront's half of the
  mechanism, since `kit/contact-exchange` stays free of a web framework. The last two take `fastapi`
  as a dependency. The router of `kit/deal-servicing` answers from the same function its handlers
  do. All four suites pass, and `make -C kit test-contact-exchange-storefront`: 157, 252, 146, 97
  and 133 tests. Library integration: `test_routes.py`, each lifecycle case but one over the router
  and over the handlers, and `test_introduction_admission.py`, over the introduction handlers. Unit:
  `kit/pool-overrides`' `test_handlers.py` and `test_route_service.py`, one override's read and the
  list's apart. That kit's typed client still reads one override at the list's path, which the
  bare-metal storefront serves until 10j.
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
  Done. `market_storefront.routes` names every operation's handler and what each resolves about its
  caller, and the admission core admits what the specification signs. The tests that held routes to
  declarations are deleted. Application integration, `test_served_operations.py`: each case above.
  The calls are the generated client's with the answer check beneath, but for the list given an
  override's three identifiers, signed by hand, and `/openapi.json`, read raw. The publication is
  admitted for the seller, whose operation it is, and not for the administrator the task names. The
  members left out are read for a publication, a pool override, a hold, an opening and its trial, a
  round, and, as the class handed to a stand-in for the listing service, a refund and an
  arbitration. An interruption's are read in `test_interrupt_retries.py`, a heartbeat's in
  `test_deals_controller.py`, and a hold naming no escrow in `test_pool_overrides_api.py`. A
  settlement trial's and a capacity-released report's are shown by no test of their own. Unit:
  `test_operation_declarations.py`, the roles each signed operation admits, the unsigned reads, and
  `set_time` served only where time is injected; `test_class_agreement.py`, the four mapped classes:
  the principal and the three request bodies the kits' handlers take. The other bodies are generated
  classes, from which `body_as` reads the contract's, but for four, which a handler reads raw and no
  test holds to a schema: a lease's end, whose signed bytes are kept, the lifecycle's command and
  message, and the time, each judged by its contract's class. A buyer's message states in its
  operation's description what its schema leaves out.
- [x] 10h.4 Generate `domains/vms/storefront-client`, both forms, `settle_evm` and
  `settle_agreement` kept, with the lifecycle's commit, hint, end, read and notice (D12). Move
  this storefront's operator commands and its suites onto it, `deals preempt` keeping its
  operation key and `at`. Delete its client parity tests. Verify: a unit test that an answer
  from another authority, a changed body and another request's ID each fail, and the preempt
  command displaying the authority's status.
  Done. `VmStorefrontClient`, from `signed_client`, has a method for each operation and a `_sync`
  form of each, with `settle_evm`, `settle_agreement` and the lifecycle's commit, hint, end and
  notice written by hand over them; its read is the generated operation. Unit: the client's
  `test_signed_client.py`, the three answers above each refused, and each method's two forms taking
  the same values; `test_package.py`, no service, persistence or web-framework package installed;
  and the storefront's `cli/test_deals.py`, the authority's status displayed for a pending, an
  unknown and an accepted notice, and a rejected one's reason, over a stand-in for the client
  itself. Application integration: `test_spot_notice.py`, the preempt command over the real client.
  The storefront's integration suite calls it through this client; some requests are still sent raw
  or signed by hand, most of them refused. `examples/payment_smoke.py` uses it too, and was run
  once. The three parity tests are deleted here. That of `arkhai-core-storefront-client`'s pair, which
  ships until 10l, is the bare-metal storefront's `tests/unit/test_storefront_client_parity.py`.
- [x] 10h.5 Move the VM lane's storefront calls onto it, with the answer check beneath (D16).
  Verify: `make test-e2e-unit` passes.
  Done. `e2e-tests/tests/helpers/storefront.py` builds the client with the answer check beneath, and
  lane time has a party of its own kind for it, `vm-storefront`. The stages both compute lanes share
  call operations by the generated client's names, which `helpers/bare_metal_storefront.py` answers
  over the present client until 10j. `make test-e2e-unit` passes: 1781 unit, 1 skipped, and 30
  integration. Library integration, against a loopback server and no stack:
  `test_service_clients.py`, which was `test_apicredits_clients.py`, an answer outside the
  specification failing the call; and `test_compute_storefront_clients.py`, both lanes' clients
  opening a negotiation and reading the seller's deals, and the VM's reading a lifecycle. The rest
  of the bare-metal adapter is exercised by no test. No lane has run. As 10g advised, the scenarios
  were type-checked once, by hand, in a copy with the client's class named at each fixture, and
  every literal body was held to its class. That found two misuses the unit fakes hid: a pause's
  answer used as a mapping, and the lifecycle's outcome rebuilt from the generated class. A value
  that reached a scenario untyped was not checked.
- [x] 10h.6 Verification. Unit, library integration and application integration:
  - `make domains-test-storefront`, the new client's target in `domains/Makefile`,
    `make test-kits`, `make domains-test-bare-metal`, `make test-e2e-unit` and
    `make check-packaging` pass;
  - `make check-typescript-clients` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `storefront`, `e2e_deal`, `e2e_listing_shapes`, `e2e_compute_dynamic_listings`,
  `e2e_vm_payment_deal`, `e2e_vm_rate_servicing`, `e2e_vm_activation_lapse` and
  `e2e_vm_introduction`.
  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes, with `make
  check-packaging` and `make test`, each of the listed suites among them, within it; `make
  check-typescript-clients` passes over five specifications. The VM storefront: 1178 unit, 1
  skipped, and 785 application and library integration. Unit and integration together: its client
  17; `kit/deal-servicing` 252, `kit/pool-overrides` 102, `kit/contact-exchange` 146,
  `kit/contact-exchange-storefront` 133, `kit/storefront` 157 and `kit/authenticated-requests` 516;
  the bare-metal storefront 811; the credits storefront 358; the VM buyer 359, 1 skipped; compute
  delivery 150; the provisioning service 281 and 736. The end-to-end harness: 1781 unit, 1 skipped,
  and 30 integration. Only these notes were edited after that run.

  End-to-end, by reading: the plan's scenarios exercise the deployed storefront through this
  client. The stages both compute lanes share changed with it, so every other compute deal
  scenario of the two lanes covers part of this section: the VM lane's buyer-command, purchase,
  recurring, watchdog, dispute and qualification modules, and the bare-metal lane's deal modules
  through the adapter. None is owed by a push.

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
- A pause or a resume of the timer loops is logged by the kit's loop controller, for every
  storefront, where the VM's routes logged it.
- An override stating nothing is refused by the storefront, with 422 as before, where
  `pool-override set` refused it before sending it.

Outside the plan:

- 10e's `RoundProposal` named no members, so the generated client dropped what a round proposes:
  a credits buyer's counter reached the storefront without its amount. Both specifications name
  the members now, the credits handler reads those sent, and `test_buyer_storefront_calls.py`
  counters with an amount. The credits specification's `NegotiationSummary.negotiated_scalar`
  admits the integer the storefront answers.
- `body_as` moved from the provisioning service to `kit/authenticated-requests` (0.3.0), for the
  two services that use it, with the unit tests it lacked.
- The unused `VmSystemStatusResponse` is deleted, and `storefront-publication`'s evidence list
  cites the test that replaced a deleted one.
- `PoolOverrideRecord` no longer refuses a record stating nothing, which no schema states simply;
  `PoolOverrideService` refuses the write, before it asks the site, for both compute storefronts.
- `site-capacity`'s evidence for the status answer names the client this storefront's suite uses.
- The loop controller of `kit/storefront` logs a pause and a resume.
- `domains/compute/delivery`'s lock is refreshed for `kit/deal-servicing`'s new version.

Two fresh-context checks of the diff. The first found the three request bodies the kits' handlers
take neither mapped nor held to their schemas, two of them stricter; two integration suites whose
answers skipped the answer check; two undeclared test dependencies; no test that the client's
hand-written methods agree in their two forms; no test resuming the loops; log lines lost; stale
docstrings; and six claims in these notes that overstated their tests. The second, after those
fixes, found four bodies read raw that the notes said were generated; a unit test of a model the
status route no longer answers with; the old client's pair left with no parity test; the two escrow
commands' reports of a failure untested; one more false citation; stale docstrings; and four more
claims. All are fixed, and the second's fixes were not checked again. The first pre-commit run then
found two exact retries that took a new origin time, and so failed when the second changed between
them; each keeps one identity now. Declined:

- Holding the four bodies read raw to their schemas by the agreement test: their handlers need the
  bytes, and an encoded or signed member has no instance the helper can make.
- Grouping the client's tests by level, as 10d and 10e declined for theirs.
- A real listing service beneath the refund and arbitration cases: both act on the chain, and what
  the cases show is how the handler reads the member left out.
- Two programs under `docs/attachments/` that import what this section removed: attachments are
  records of the revision each names.

`change-workflow run test-before` at 6ad63d90e, with the domains' wheels rebuilt from it:
`test_buyer_storefront_calls.py` fails there in the new test alone, the counter sent with no
`fields`. The section's other new tests import what only it adds, and were not run there.

Handoff:

- 10i: the generated client validates a dictionary body into its class, dropping what the class
  does not name and refusing a required member left out; an unnamed member of a specification is
  a silent loss, as `RoundProposal`'s was. Hold every literal body to its class once.
- 10i, 10j: an answer's `to_dict()` states null for each nullable member absent from it, which the
  lifecycle contracts refuse: an outcome with no `filing`, for one. Parse such an answer from its
  raw body, as `lifecycle_read` in `e2e-tests/tests/helpers/storefront.py` does.
- 10i, 10j: the client's methods without `_sync` are coroutines, and one passed where a plain
  call is expected is no type error. Repeat the type check of the scenarios.
- 10i: `domains/vms/storefront/tests/loopback.py` serves the buyer's introduction commands over the
  present client, and its docstring names that client.
- 10j: these go with the bare-metal storefront's move: the routers in `kit/storefront`,
  `kit/deal-servicing`, `kit/pool-overrides` and `kit/contact-exchange-storefront`; the
  pool-override client's read at the list's path; in `e2e-tests`,
  `tests/helpers/bare_metal_storefront.py`, the lane-time kind `storefront`, and the
  `StorefrontClientError` half of `refund_may_clear`.
- 10j: the signing principal wrapped in the status answer is generated as `Any`.
- 10j: map the three request bodies the kits' handlers take, with their schemas as this
  specification states them, and an `examples` entry for the agreement check. Delete the parity
  test of the old client's pair with that client's last use there.
- 10j: the lifecycle command's `reason` is taken from the body before its class reads it, so its
  type is checked by nothing.
- An exact retry built twice from one request ID is another request once the second changes: build
  `request_identity` once, with its origin, and give it to both.
- 10j: a new package is unknown to `scripts/tests/test_init_targets.py`, which reads tracked
  files, until it is staged: `make test-deployment-packaging` fails before that.
- Closeout: these describe the old clients or this storefront's old routes: `ARCHITECTURE.md`'s
  "Thin client kits"; `test-placement.md`, whose instance is the old client's fixture;
  `deterministic-tests.md`, on the `StorefrontClient` methods every storefront shares;
  `production-code.md`'s route pattern, whose instance is `kit/pool-overrides`;
  `VALIDATION_RUNBOOK.md`'s storefront client commands; and the architectures of
  `storefront-publication`, `deal-lifecycle`, `physical-provisioning` and `injected-time`.
  `repair-storefront-alkahest-configuration`'s tasks name a deleted parity test as deleted, and
  stay.

## 10i. The VM buyer

Delivers the VM buyer reaching its storefront only through the generated client, and the
shared introduction and lifecycle code stating the calls it makes: D15 and D19. Implements
"The mechanism owns the buyer's introduction commands" and, for this buyer, "A production
buyer reaches a storefront only through its client" and "Compute buyers end delivery through
the canonical lifecycle client".

Files:

- `domains/vms/buyer/src/arkhai_vms_buyer/` and `domains/vms/buyer/tests/`;
- `kit/contact-exchange/` and `kit/deal-lifecycle-buyer/`.

- [x] 10i.1 State the introduction calls of `kit/contact-exchange` and the lifecycle calls of
  `kit/deal-lifecycle-buyer` as Protocols (D19). The mechanism still validates a request by
  its operation's model before anything is signed. The VM buyer and the VM storefront's
  commands supply them from the generated client; the bare-metal ones supply them from the
  present clients until 10j and 10k. Verify: unit tests in both kits, among them 17 contact
  entries and a malformed obligation reference each refused with nothing sent, and deleted
  payloads reported with success; and a unit test in the VM buyer holding its client to each
  Protocol it supplies, `StorefrontCalls` among them once 10i.2 is done.
  Done. `kit/contact-exchange` (0.7.0) states `BuyerIntroductionCalls`, `SellerIntroductionCalls`
  and `OperatorIntroductionCalls`, and does what is around them in `BuyerIntroductions` and its two
  siblings. `kit/deal-lifecycle-buyer` (0.5.0) states `LifecycleCalls`, over which `StorefrontPeer`
  is its `BuyerPeer`, with the checks the present lifecycle client makes. The VM buyer supplies the
  buyer's three kinds of call in `storefront_calls.py`. The bare-metal buyer supplies the
  introduction calls through `DirectIntroductionCalls`, over the present client, and its lifecycle
  peer stays the present `LifecycleClient`. Differs from the plan: neither storefront's commands
  make an introduction call, since `contact redeliver` reads the storefront's own database, so
  nothing supplies the seller's or the operator's Protocol; the kit's tests prove both over a
  stand-in. The design's D19 table names the storefront commands there; the design is not edited.
  Unit: `make -C kit test-contact-exchange`, 226, among them 17 contact entries refused with a
  usage error, seven malformed references each refused for every call that names one, and deleted
  payloads reported with success, each of the refusals with nothing sent; `make -C kit
  test-deal-lifecycle-buyer`, 78; and the VM buyer's `test_storefront_calls.py`, which compares each
  call's signature with its Protocol's for the three it supplies, and sends an introduction's start
  and end whole.
- [x] 10i.2 Move opening, continuing, settling and settle status onto the client (D15, D19),
  with the seller's principals from a function, a repeat's request ID and origin kept, and
  the evidence captured as today. Rewrite the tests bound to `core_buyer`'s transport.
  Verify, against the in-process storefront: an opening with a selection and no amount; a
  rejected counter sending `exit`; a settle whose answer was lost, resolved as an exact retry.
  Done. `VmStorefrontCalls` gives the shared loop the storefront's own JSON, read from the answer's
  raw body, so a run log holds the members the storefront sent and no nulls for the others. One
  function, `storefront_client`, builds every
  client of a storefront the buyer opens, and is what the tests replace. Application integration,
  in the VM storefront's suite, over the real application and database with the answer check
  beneath: `test_introduction_origins.py`, an opening naming its selection and no amount, accepted;
  `test_buyer_selection_negotiation.py`, a counter the policy rejects ended with `exit` and the
  policy's reason, and the exchange kept as evidence that the pricing pin verifies against again;
  `test_buyer_storefront_calls.py`, a settle of a payments deal whose first answer is lost, sent
  again three seconds later under one request, delivery started once. That one runs over a loopback
  port, and the test itself decides to send again: as before, the buyer's commands retry a settle
  only where the seller's node has not read the escrow, and commit a payments deal through the
  lifecycle rather than settle it. It proves the client's repeat and the storefront's, not a
  command's. Unit: the buyer's transport-bound tests now
  stand in for the seller beneath the client. The stand-in refuses a request the buyer did not sign
  or that names another seller, and signs each answer; it does not hold a request's operation to its
  route, which the integration tests do. `test_buy_resume_cli.py`, a continuation refused,
  unanswered, or answered outside its class ends `negotiate` and `buy` with its reason.
- [x] 10i.3 Move the end, watchdog and introduction commands onto it (D19), their options and
  results unchanged. Verify: a delivery-only end sends no payment stop; an unreachable
  storefront reports an accepted stop and an unacknowledged hint apart; a site's report is
  kept byte for byte; and a run log written before this change resumes.
  Done. Application integration: `test_lifecycle_ends.py`, a once-only deal ended through the
  buyer half with no stop reaching the payments engine, its retry answered at the first receipt's
  time, and both site reports kept with the bytes the storefront holds; `test_spot_notice.py`, a
  rate deal's stop and hint both accepted; and `test_watchdog_buy.py`, `market buy --watchdog`. The
  end commands' options and printed result are the buyer half's, which this section did not change.
  Library integration: `test_watchdog_rate_stop.py`, the stop accepted and the hint unknown where no
  storefront answers. Unit: `test_introduction_cli.py`, an answer verified against the principals
  the registry names now; and `test_buy_resume_cli.py`, whose recorded runs are written event by
  event in the form they had before this section and were not edited by it. No run log written by an earlier
  release's own command is among them. `test_buy_orchestrator.py`, a payments commit refused or
  unanswered ends a resumed settle with its reason.
- [x] 10i.4 Verification. Unit, library integration and application integration:
  - `make domains-test-vms-buyer`, `make domains-test-storefront`, `make test-kits`,
    `make domains-test-bare-metal`, `make test-core` and `make check-packaging` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `e2e_deal_buyer_cli`, `e2e_buy`, `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_vm_rate_watchdog`, `e2e_vm_rate_dispute`,
  `e2e_vm_dispute_ruled_end` and `e2e_vm_introduction`.
  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes, with `make
  check-packaging` and `make test`, each of the listed suites among them, within it. The VM buyer:
  388, 1 skipped. The VM storefront: 1178 unit, 1 skipped, and 788 application and library
  integration. Unit and integration together: `core/buyer` 370, `kit/contact-exchange` 226,
  `kit/deal-lifecycle-buyer` 78, the bare-metal storefront 811 and buyer 90, and the credits buyer
  44. Only these notes were edited after that run.

  End-to-end, by reading, with none run here: the plan's scenarios but `e2e_vm_dispute_ruled_end`
  run this buyer's commands against the deployed storefront. That one opens and settles through the
  harness's own use of the storefront's client, so it is 10h's evidence and not this section's.
  `e2e_vm_rate_servicing` and `e2e_listing_shapes` buy with `market buy`, and are added. So do the
  VM qualification and live modules, which need a real host or real payments. None is owed by
  a push.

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

- `market service` signed its heartbeats by hand, through a private function of `core_buyer`. No
  task names them, but "A production buyer reaches a storefront only through its client" covers
  them, so they are sent by the generated client. Unit, `test_service_cli.py`, the request;
  application integration, `test_deals_controller.py`, the storefront recording it.
- `core_buyer`'s `STOREFRONT_FAILURES` did not hold what a generated client raises for a verified
  answer outside its class, so the credits buyer's commands, and now the VM's, ended in a traceback
  with the run's log open. It does now, and `failure_text` names the faulty members and none of
  their values.
- `e2e-tests/README.md` named the present lifecycle client for two VM scenarios that 10h moved.

A fresh-context check of the diff found that error escaping, and refusals that lost the
storefront's reason; no test of what a command prints or logs when a call fails; two introduction
calls and the heartbeat tried by no test beyond their signatures or a stand-in; a stand-in that
accepted any signer; a site report compared with a copy of itself; four more claims here that
overstated their tests; and a stale comment. A second check, of those fixes, found a payments commit
refused or unanswered escaping `buy` and `settle` in a traceback with the run's log open; the
bare-metal introduction command printing a refusal's detail twice, with the URL; a test that
replaced the function reading the status rather than the seller; another stale comment; and five
more claims here that were wrong or too broad. All are fixed or, for claims, corrected; the second's
fixes were not checked again. Declined:

- Holding a request's operation to its route in the buyer's stand-in: the storefront's admission
  does, in the integration tests, and a second table of routes would only copy the specification.
- Amending D19's table: what it says of the storefront commands is recorded under 10i.1.
- An introduction command against a storefront that does not answer, or answers outside its class,
  still ends in a traceback, as before: the kit's commands know the shared refusal alone.
- A lifecycle answer outside its model is raised as pydantic's error, not `LifecycleCallError`, as
  the present client does.
- One wording for a refusal: `core_buyer.failure_text` and the kit's commands each write it, since a
  kit may not depend on a role package.
- `test_introduction_cli.py` replaces the identity function `introduction_cli` imports: that module
  offers no factory of its own, the gap in `ROADMAP.md` that `test-placement.md` cites.

`change-workflow run test-before` at d0bf1cd57: `core/buyer`'s `test_storefront_calls.py` fails
there in the two cases of a misshapen answer alone. `test_buyer_client.py` fails there as it is
collected, on a module only this section adds, and the contact-exchange kit's
`test_buyer_commands.py` on `market_signed_http`, which the kit did not depend on yet; neither shows
more than that. The others that changed import the same modules, and were not run there.

Handoff:

- 10j: with the bare-metal client, delete `DirectIntroductionCalls` and the kit's
  `buyer_client.py`, `client.py` and `admin_client.py` once `test_bare_metal_introduction.py`, the
  end-to-end scenario that calls them, has moved. `arkhai-core-storefront-client` then leaves the
  kit's dependencies.
- 10k: the bare-metal buyer's peer becomes `StorefrontPeer`, with `SignedExchanges` as its client's
  capture. The VM's `_EvidencePeer` adds only the site reports, which the bare-metal buyer does not
  keep.
- 10k: `LifecycleCallError` is a `ValueError` because the shared read command reports one as a
  usage error. Raise it for a refusal and for a lost answer alike.
- 10k: a call of a storefront is a client opened and closed, and a repeat must state the first
  origin: `VmStorefrontCalls` remembers it by request ID.
- 10l: `core_buyer.orchestration._signed_json` has `signed_storefront_json` as its last caller.

## 10j. The bare-metal storefront and its client

Delivers the bare-metal storefront's operations, 52 with the pool-override read split, as
10h does the VM's: D8 to D12, D14, D16, D22, D24 and D27. Implements the same requirements for
this storefront.

Files:

- `domains/bare_metal/storefront/`: `openapi.json`, `api-classes.toml` and `generated/` in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/`, with its `api.py`,
  `server.py`, `admission.py` and command modules, and its `examples/`;
- `domains/bare_metal/storefront-client/`, with `domains/Makefile`; and `openapi-build.toml`;
- `kit/pool-overrides/`, `kit/contact-exchange/` and `kit/deal-servicing/examples/`;
- `e2e-tests/`.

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
  Done. `arkhai_bare_metal_storefront.routes` names every operation's handler, its own and the
  kits', and the admission core admits what the specification signs. The tests that held routes to
  declarations are deleted. Application integration, `test_served_operations.py`: a pause and a
  pool-override write admitted for the administrator and refused to the buyer; the override's
  entry read, 404 for none, and the list given the three identifiers answered as a list; a pool
  named with a `/` and one with a space; a signed request and `/openapi.json` under the root path
  `/storefront`. This storefront has no publication operation: the seller's close stands for it,
  and that file shows only its refusal to the buyer, since a close needs a registry;
  `test_listing_controls.py` shows it admitted for the seller and refused to the administrator. The members left out are read for a
  pool override, a hold, an opening and its trial, a round and an interruption. A settlement
  trial's and a capacity-released report's are shown by no test of their own. Unit:
  `test_operation_declarations.py`, the roles each signed operation admits, the unsigned reads,
  and `set_time` served only where time is injected; `test_class_agreement.py`, the four mapped
  classes: the principal and the three request bodies the kits' handlers take. As in 10h, four
  bodies are read raw and held to no schema by a test: a lease's end, the lifecycle's command and
  message, and the time.
- [x] 10j.3 Generate `domains/bare_metal/storefront-client`, and move this storefront's
  operator commands, its suites, its examples and those of `kit/deal-servicing` onto it (D12,
  D16). Delete the hand-written pool-override client and the introduction clients of
  `kit/contact-exchange` that nothing calls any more. Verify: `deals preempt` and the
  introduction and pool-override commands pass their command tests, and the examples run.
  Done, but for the examples of `kit/deal-servicing`. `BareMetalStorefrontClient`, from
  `signed_client`, is built as the VM storefront's is, and `unsigned_client` reads the listings
  and the health. Unit: its `test_signed_client.py` and `test_package.py`; `test_pool_override_cli.py`
  and `test_status_command.py`, the commands over a stand-in for the client. Application
  integration: the storefront's suites, over this client with the answer check beneath, but for
  requests sent raw or signed by hand, most of them refused; and the VM storefront's
  `test_spot_notice.py`, `deals preempt` of both storefronts over their real clients and the VM's
  application. The storefront's one introduction command, `redeliver-introduction`, calls no
  storefront, and its test is unchanged. The purchase and introduction cases still run the buyer's
  own clients, which 10k moves. `examples/lifecycle_first_use.py` ran in each of its three modes.

  Deviation: `kit/deal-servicing` is market-neutral, and an example of its own over the
  bare-metal client would make it depend on a domain. Its three route examples and its route tests
  run over the kit's handlers, mounted from a specification of the five lifecycle operations in
  `examples/lifecycle_app.py`, called through `kit/deal-lifecycle-buyer`'s
  `StorefrontPeer` over `kit/signed-http`. `make -C kit/deal-servicing first-use` ran all ten
  examples to the end. The kit's router is deleted.

  Deleted: the typed client and contract of `kit/pool-overrides`; the three introduction clients
  of `kit/contact-exchange`; the lease-ready evidence's clients and route contract in
  `domains/bare_metal`, whose check of an answer stays as `signed_lease_ready_evidence`; the
  routers form of `kit/storefront`'s composition. The parity test of the old client's pair moved
  to `arkhai-core-storefront-client`'s own tests, which go with that package.
  `ContactExchangeClient` stays, the buyer's commands' own, and `DirectIntroductionCalls` until
  10k.
- [x] 10j.4 Move the bare-metal lane's storefront calls onto it, with the answer check beneath
  (D16). Verify: `make test-e2e-unit` passes.
  Done. `tests/helpers/storefront.py` builds both compute storefronts' clients with the answer
  check beneath, and `helpers/bare_metal_storefront.py`, the adapter, is deleted. Lane time's kind
  for this storefront is `bare-metal-storefront`; `storefront` is gone, as is the
  `StorefrontClientError` half of `refund_may_clear`. `make test-e2e-unit` passes: 1779 unit, 1
  skipped, and 34 integration. Library integration, against a loopback server and no stack:
  `test_service_clients.py`, this client's answer outside the specification failing the call, and
  lane time set and read through it; `test_compute_storefront_clients.py`, both lanes' clients
  opening a negotiation, reading the seller's deals and reading a lifecycle. No lane has run. The
  bare-metal scenarios and the shared stages were type-checked once, by hand, in a copy with the
  client's class named at each fixture, and one instance of every literal body was held to its
  class, none losing a member. Reading before that check found one misuse the unit fakes would
  hide: a held projection used as a mapping. A value that reached a scenario untyped was not
  checked.
- [x] 10j.5 Verification. Unit, library integration and application integration:
  - `make domains-test-bare-metal`, `make domains-test-storefront`, `make test-kits`,
    `make test-e2e-unit` and `make check-packaging` pass;
  - `make check-typescript-clients` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `e2e_bare_metal_publication`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`, `e2e_bare_metal_rate_servicing`,
  `e2e_bare_metal_introduction` and `e2e_bare_metal_unbacked_introduction`.
  Done. All those targets pass, with `make test-core`, `make test-release-tooling` and the credits
  storefront's suite beside them. The bare-metal storefront's suite: 817 passed, its unit, library
  integration and application integration tests together; the VM storefront's: 1178 unit, 1
  skipped, and 788 integration; the new client's: 17; `domains/bare_metal`'s: 224. The first
  pre-commit run failed twice: `test_pack_chart.py` could not have Docker expose a port, and
  passed alone and in the second run; and another change's design cited a file deleted here.

  End-to-end, by reading: the plan's scenarios exercise the deployed storefront through this
  client, and so do `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute` and
  `e2e_bare_metal_rate_watchdog`, whose supply, loop steps and seller's reads are its calls:
  every default scenario of the bare-metal lane. The real-host modules use it too and are in no
  lane. Lane time's kinds and the refund's retry are shared, so a VM lane run also covers those.
  None is owed by a push.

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

- `kit/contact-exchange-storefront`'s `introduction_handlers` takes the composition a deletion
  goes through apart from the one that serves introductions: this storefront refuses an operator's
  deletion with 404 while contact exchange is disabled, though it still serves the deals revealed
  before.
- `core/storefront`'s `status_document` takes the answer as a mapping, for both storefronts.
- `kit/storefront`'s handlers take the trading pause through a callable, since this storefront
  has it only once its runtime is built; the credits and VM storefronts pass one.
- The VM storefront's extra pinned the bare-metal storefront's last version, whose wheel a
  wheelhouse may still hold; it pins this one.
- Citations of what went are corrected in the evidence and architecture of
  `storefront-publication` and in `physical-provisioning`'s architecture, and `e2e-tests/README.md`
  no longer names the old lifecycle client.
- The designs of `kit-owned-storefront-shell` and `own-settlement-evidence-in-kit` cited what this
  section deleted; their accounts of how a storefront's routes are declared and admitted say what
  is so now. Their decisions and questions are untouched.

A fresh-context check of the diff found six integration suites whose client had no answer check
beneath it, among them the only ones that call `refund_settlement` and `lifecycle_notice`; one
false claim in these notes; three comments or docstrings that described the old admission or
client, and one that did not parse; and the old client's pair left with no parity test while two
packages still use it. All are fixed, and the suites pass with the answer check beneath; the fixes
were not checked again. It read by excerpt the description documents and the capabilities'
documents. Declined:

- Sharing the hand-written half of this client with the VM's, which it matches but for its
  names: D12 has each package subclass its own generated classes, and the shared part of signing
  is already in `kit/signed-http`. The round's review may weigh it.
- Moving `signed_lease_ready_evidence` out of `domains/bare_metal`: only tests and the lane call
  it, but it is the rule by which a caller checks that the evidence matches its digest.
- Moving `test_pool_override_cli.py` under `tests/unit`: its place predates this section.

`change-workflow run test-before` at ef598e0ed: `core/storefront`'s `test_administrator_output.py`
fails in its six tests of the status document, which was given a client's answer, and
`kit/storefront`'s `test_handlers.py` in the tests that build the handlers, over an argument they
did not take; both show an interface that changed, not a defect. `domains/bare_metal`'s
`test_evidence_routes.py` fails as it is collected. The other new tests import the client this
section adds and were not run there.

Handoff:

- 10k: the bare-metal buyer still calls through `BareMetalFulfillmentTransport`,
  `LifecycleClient` and `DirectIntroductionCalls`, whose errors this storefront's tests still
  catch. `tests/loopback.py` there serves its `urllib` calls, and the lane's `buyer_fulfillment`
  and `fulfillment_or_none` read them.
- 10k: provisioning reaches both compute storefronts through the VM's client, whose
  `LeaseReportTaken.status` admits `no_deal` alone; the bare-metal storefront also answers
  `recorded`.
- 10k: this storefront's path parameter is `negotiation_id` wherever the VM's is `neg_id` or
  `escrow_uid`; a call by keyword does not fit both.
- 10k: a client built here closes with the command that opened it. A test handing one instance to
  two commands fails on the second.
- 10l: the declarations that remain for the per-route form: `INTRODUCTION_ROUTES`, which the
  kit's own tests alone read, and `RouteAdmission` in the route kits' tests; the `routers`
  argument of `core/storefront`'s `build_storefront_app`; and
  `arkhai-core-storefront-client`'s `unmounted_settlement_routes`, which its own test alone calls.
- 10l: `kit/deal-servicing` depends on neither `arkhai-kit-deal-lifecycle-client` nor
  `arkhai-core-storefront-client` any more, and nor does either compute storefront outside its tests.
- Closeout: as 10h lists, with `production-code.md`'s reference instance, `kit/pool-overrides`,
  which has neither a contract nor a client now, and the "signed-resource contract" that
  `storefront-publication`'s requirement on bare metal's pool overrides still names.
- Closeout, with 11.6: `kit-owned-storefront-shell`'s decisions and questions still weigh the
  admission core's per-route and table forms and a mounted lifecycle router, which no storefront
  has now. Its design session must reread them.

## 10k. The bare-metal buyer, and provisioning's calls to storefronts

Delivers the last two callers of the old storefront client: the bare-metal buyer, as 10i
does the VM's, and the provisioning service's four calls (D15, D19). Implements, for this
buyer, the requirements of 10i, and "The provisioning service's storefront calls fit both
compute storefronts".

Files:

- `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/` and
  `domains/bare_metal/buyer/tests/`;
- `provisioning/compute/service/src/compute_provisioning_service/services/`, its
  `deal_event_sink.py`, `lease_end_reports.py` and `system_status.py`, with the service's
  `app_runtime.py`, `examples/` and tests.

- [x] 10k.1 Move the bare-metal buyer's openings, settles, ends, watchdog and introductions
  onto its storefront's client (D15, D19), and rewrite the tests bound to `core_buyer`'s
  transport. `market bare-metal teardown` stays the deprecated alias its requirement states.
  Verify: 10i.2's and 10i.3's cases for this buyer, a unit test holding its client to each
  Protocol it supplies, and the alias printing its notice and the end's progress alone.
  Done. `storefront_calls.py` supplies the shared loop's calls, the introductions' and the
  lifecycle's from the bare-metal storefront's client, with the `result` and `access` reads, and
  one function, `storefront_client`, builds every client the buyer opens; `fulfillment.py`, the
  hand-built transport, is deleted, and `kit/contact-exchange`'s `DirectIntroductionCalls` with its
  last caller. In the buyer's suite, unit: `test_storefront_calls.py` compares each call's
  signature with its Protocol's for the three it supplies; `test_cli_completion.py`, a negotiation
  the storefront refuses or does not answer ends `buy` and `request-introduction` with its reason
  in one line; `test_rate_end_cli.py`, unchanged, `teardown` printing its notice and the end's
  progress alone. Library integration, with the real run log or evidence store:
  `test_run_log_recovery.py`, a run `buy` recorded recovered and read back, though no run log
  written by an earlier release's own command; `test_watchdog_rate_stop.py`, unchanged, the stop
  accepted and the hint unknown where no storefront answers. Application integration, in the
  bare-metal storefront's suite, over the real application and database:
  `test_buyer_storefront_calls.py`, a counter the policy rejects ended with `exit` and its reason,
  and a settle whose first answer is lost sent again as the same request, delivery started once;
  `test_buyer_lifecycle_recovery.py`, a once-only deal ended through the buyer half with neither a
  stop nor a refund reaching the payments engine, its retry answered at the first receipt's time;
  `test_spot_notice.py`, a rate deal's stop and hint both accepted; `test_http_introductions.py`,
  `request-introduction` and `settlement contact introduce`; and `test_watchdog_buy.py`, `market
  bare-metal buy --watchdog`. `test_buyer_storefront_calls.py` proves the calls and the storefront,
  not a command: this buyer's commands bargain no amount, and commit through the lifecycle rather
  than settle. A site's report read through the client matches the one sent, compared as JSON, in
  `test_lifecycle_dispatch.py`; that the buyer keeps its bytes is the shared buyer half's, proved
  in 10i.3 over the VM's client and not here.
- [x] 10k.2 Make provisioning's four storefront calls through the VM storefront's client, with
  no setting naming the storefront's kind (D19). Verify: a test holds each request, and the
  parts of each answer the service reads, to both compute storefronts' specifications, and
  fails naming the storefront and the operation over an altered copy of the bare-metal one.
  Done. The service reads one member of one answer, a lease-ended report's `status`, and reads it
  from the storefront's own JSON: the VM's class admits `no_deal` alone, and the bare-metal
  storefront also answers `recorded`. Of the others it reads the status code, a refusal's code and
  reason, and that health is JSON. Unit: `test_storefront_calls.py` sends the four requests through
  the service's own code, captures them, and holds each to both specifications; four copies of the
  bare-metal one, each altered in what one operation admits, fail naming the storefront and the
  operation. Written answers to the two reports, those each storefront gives, are read beneath the
  answer check, and a copy whose lease-ended answer lacks `recorded` fails the same way. The
  specifications come with the two client packages, the bare-metal one a development dependency of
  the service. `test_lease_end_route.py` holds the provisioning contracts' `LEASE_ENDED_CALLBACK`
  to both. Neither specification declares the `unsupported` status, nor a 405 or 501 answer: only
  an older storefront gives them, and the service still parks on each.
- [x] 10k.3 Verify that delivery behaves as it did: the outbox's retries, a report repeated
  under its identity, and a storefront that is down (D19). Verify: the service's
  `test_capacity_released_callbacks.py`, `test_lease_end_reports.py` and
  `test_operator_events_api.py` pass over the new client.
  Done. The three pass, with `test_paused_site_sends.py` and `test_storefront_outbox_migration.py`,
  each over a stand-in for the storefront beneath the client. Application integration, the
  service's running application through its typed clients: `test_capacity_released_callbacks.py`,
  `test_operator_events_api.py`, `test_paused_site_sends.py` and the second half of
  `test_lease_end_reports.py`. Library integration: that file's first half, and the migration's.
  One thing changed, by intent: a lease-ended report now states as its origin the instant its event
  was recorded, as the capacity callback already did, where it stated the time of the send. So a
  report repeated after the service restarts is an exact retry to the storefront, where it was a
  changed reuse of its request ID; both storefronts run both reports again on a repeat, so an old
  origin is not refused. The client sends a report's members in another order than the service
  stored them; the signed payload within is the same string, and six tests that compared the whole
  body's bytes now compare what it reads as.
- [x] 10k.4 Verification. Unit, library integration and application integration:
  - `make domains-test-bare-metal`, `make test-provisioning`, `make test-core`,
    `make test-kits` and `make check-packaging` pass;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_rate_dispute`,
  `e2e_bare_metal_rate_watchdog` and `e2e_bare_metal_introduction` for the buyer;
  `e2e_compute_dynamic_listings`, `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`
  for provisioning's calls to each storefront.
  Done. `change-workflow run pre-commit establish-shared-sdk-contract` passes, with `make
  check-packaging` and `make test`, each of the listed suites among them, within it; only this
  sentence was added after that run. The counts, unit and integration together where one is given:
  the bare-metal buyer 114, the bare-metal storefront 819, the provisioning service 298 unit and
  736 integration,
  `kit/contact-exchange` 150, `core/buyer` 370, and the lane's own 1780 unit, 1 skipped, and 34
  integration. `make -C provisioning/compute/service first-use-lease-end`, the example, runs.

  End-to-end, by reading, with none run here: the plan's scenarios for the buyer run its commands
  against the deployed storefront, and so do `e2e_bare_metal_payment_deal` and
  `e2e_bare_metal_rate_servicing`; `e2e_bare_metal_unbacked_introduction` and
  `e2e_bare_metal_mock_deal` read a delivery or end through the client the lane now builds for its
  buyer. For provisioning, `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing` step its
  event delivery, which sends a capacity callback and a lease-ended report to each storefront, and
  so do `e2e_deal` and `e2e_bare_metal_mock_deal`; `e2e_deal` also reads the service's status of
  its storefront. `e2e_compute_dynamic_listings`, which the plan names, posts its release itself
  and exercises none of these calls. None is owed by a push.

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

- The lane's bare-metal conftests, drivers and helpers used the deleted transport, and use the
  storefront's client with the answer check beneath; an end they send states an operation key.
- `scripts/resolve-review-scope.py` names the consumers of both compute storefronts' clients, the
  service among them, and no longer the service as the old client's, and the changes index's row on unverifiable refusals names the
  error raised now.
- The bare-metal storefront's fulfillment tests that needed a loopback server for the buyer's
  `urllib` transport run the application in process.
- `test-placement.md`'s sentence on the buyer's factories, `published-packages.md`'s rows, and
  `physical-provisioning`'s architecture on what sends a report name what is there now, and so do
  the designs of `buyers-use-the-storefront-client` and `kit-owned-storefront-shell` where they
  cited the deleted transport. The first change's table still describes the VM and credits buyers'
  requests as they were before 10e and 10i; its design says it is owed a reverification.

A fresh-context check of the diff found two claims in these notes that were wrong, a payments stop no
test counted and a lane scenario that makes none of these calls, and several that named a test's
level or reach loosely; no altered answer among 10k.2's cases; a test replacing a name its command
module imports; two bare mocks; an undeclared development dependency; the loopback server where the
client takes a transport; and four comments and two records out of date. A second check, over the
fixes, found that the lane's `fulfillment_or_none` took a 404 it could not verify for proof that no
host was delivered; no test of a watched `buy` whose delivery read is refused; no entry for the
bare-metal client in the review scope; and a false statement in another change's design, with two
sentences that still said a report's bytes are kept. All are fixed, and the suites pass; those last
fixes were not checked again. Both read by excerpt the description documents and the capabilities'
documents, and neither read all the guidance: that on charts, images and migrations was left out.
Declined:

- Moving `test_http_introductions.py` off the loopback server: its introductions are the kit's
  synchronous calls, made from inside the test's own event loop.
- Splitting the buyer's flat `tests/` by level: its place predates this section, and the VM buyer's
  has a row in the changes index; one for this buyer is added there.

`change-workflow run test-before` at 0d1183861: the service's `test_lease_end_reports.py` fails in
one test of 16, the report resent after a crash, whose origin was the time of the send. The
buyer's `test_cli_completion.py` and the storefront's `test_buyer_lifecycle_recovery.py` fail as
they are collected, over helpers this section adds, which shows nothing about behaviour. The new
files import the clients and were not run there.

Handoff:

- 10l: `core_buyer.orchestration`'s `_signed_json` and `signed_storefront_json`, and
  `core_buyer.direct_calls`, have no production caller. `kit/deal-lifecycle-buyer`'s
  `tests/integration/test_negotiation_capture.py` still uses the last, beside `core/buyer`'s own
  tests.
- 10l: outside its own package, `arkhai-core-storefront-client` is used by `core/storefront`'s
  `test_admission.py` and `test_system_models.py` alone, `arkhai-kit-site-client` by `kit/site`'s tests
  alone, and `arkhai-kit-deal-lifecycle-client` and `arkhai-kit-resource-pools-client` by no package. Three
  examples under `docs/attachments/` import `storefront_client` or `market_deal_lifecycle_client`.
  `test-placement.md`'s contract-fixture example cites `arkhai-core-storefront-client`.
- 10l: `LEASE_ENDED_CALLBACK` in the provisioning contracts is read by tests and
  `examples/README.md` alone.
- In the bare-metal buyer's and the provisioning service's suites a test stands in for a storefront
  beneath the client, through `tests/seller.py` and `storefront_peer_double.py`.
- `RefusalError` has a status also when the answer could not be verified. Code that reads a 404 as
  absence must look at `unverified` first, as the lane's `fulfillment_or_none` does.

## 10l. What nothing uses any more

Delivers the retirements that end the second round: the old shared clients, `core_buyer`'s
transport, the per-route admission form and the conversion's own tooling (D9, D12, D15, D18
and D20). Implements what remains of "Each service has one generated client" and "A
production buyer reaches a storefront only through its client".

Files:

- deleted: `arkhai-core-storefront-client`, `arkhai-kit-site-client`, `arkhai-kit-resource-pools-client`,
  `arkhai-kit-deal-lifecycle-client` and `arkhai-vms-provisioning-operator-client`;
- `core/buyer/src/core_buyer/negotiation_client.py` and `orchestration.py` beside it;
- `kit/authenticated-requests/`, `core/storefront/src/core_storefront/` and the route kits;
- `manifests/release-components.json`, the Makefiles, `docs/development/ARCHITECTURE.toml`,
  and the documents citing what goes.

- [x] 10l.1 Delete the five client packages (D12), once a search finds no importer: their
  release entries, table rows, Make targets, locks' references and the storefront client's
  override row. Any helper still used is in the package owning its subject, and the shared
  test fixtures they shipped are with their producers. Correct each document that cites them.
  Verify: `make check-packaging` and `make test-release-tooling` pass.
  Done. A search finds no import, dependency, lock or Make target naming any of the five. Their
  last users were tests: `core/storefront`'s `test_admission.py` and `test_system_models.py`, and
  `kit/site`'s suite, which now calls its authority through a signed caller of its own
  (`kit/site/tests/integration/site_authority.py`). None of the fixtures they shipped had another
  user: the identity report's shape is asserted in `core/storefront`'s own test, and the escrow
  builders were used nowhere, so both went. `make check-packaging` passes and `make
  test-release-tooling` passes with 2006 tests.
- [x] 10l.2 Delete `core_buyer`'s transport, its request signing and answer verification, and
  the tests of 7.3's cases that repeat `kit/signed-http`'s (D15, D20). Verify: `make
  test-core` passes, and a test in each buyer's package holds that no production module there
  or in `core_buyer` names a storefront route or signs a storefront request.
  Done. `direct_calls.py`, `negotiation_client.py`'s request and answer functions and
  `orchestration.py`'s signed calls are deleted, with `test_identity_http.py`, whose cases
  `kit/signed-http` holds, and `test_direct_calls.py`, of whose two one, each call a signed operation
  of its own, is the generated clients' and the other, that a repeated request states the time it was
  first sent, is each buyer's: unit, `test_a_repeated_request_states_the_time_it_was_first_sent` in
  each buyer's `test_storefront_calls.py`, which only the bare-metal buyer had.
  `test_every_request_to_a_storefront_is_its_client_s`, in the same three files, is a compliance
  check with no test level: it reads the source of `core_buyer` and of that buyer's package for a
  string holding a path of its storefront's specification, up to the path's first parameter, or for
  a name that signs a request (`sign_market_request`, `SigningTransport`). So it does not find a help
  text saying `/settle` alone, nor a path built from pieces. The reader is `kit/signed-http`'s
  shipped fixture `hand_made_calls`, with a test of its own. `kit/deal-lifecycle-buyer`'s `test_negotiation_capture.py`, library integration
  with the real evidence store, runs the round loop over `SigningTransport` and a seller that
  answers in process.
- [x] 10l.3 Delete the per-route admission form, the unmatched-request fallback, the startup
  inventory, the path-pattern route table, the routers the route kits still carry and
  `core/storefront`'s OpenAPI assembly (D9). Verify: `make -C kit test-authenticated-requests`
  passes, and every service starts.
  Done. `kit/authenticated-requests` keeps one form: `ServiceRoutes` and `install_service`. No
  package builds an `APIRouter` or includes one. Unit and library integration, `make -C kit
  test-authenticated-requests`: 347 pass. That every service starts is shown in process, by the six
  services' application integration suites, which build each application and, where a test needs it,
  run its lifespan; no service was started as a process of its own here. Two things the plan does
  not name stay: `served_routes` still walks a router the framework includes lazily, since
  `ServiceRoutes` refuses an undeclared route found there; and `LIFECYCLE_ROUTES` in
  `kit/deal-lifecycle-contracts` stays, since `kit/deal-lifecycle` and `kit/deal-servicing` read its
  operation names, though only tests read its paths and roles.
- [x] 10l.4 Delete `compare_service_routes.py`, its target and its tests, since every service's
  routes now come from its specification and the comparison would be circular (D14, D18).
  Verify: `make test-release-tooling` passes.
  Done. Nothing names the script or its target any more, and the suite passes as 10l.1 gives it.
- [x] 10l.5 Verification. All levels below system:
  - `make test` and `make check-packaging` pass;
  - `make check-api-specifications`, `make compare-api-specifications CHANGE_BASE=dev` and
    `make check-typescript-clients` pass over six specifications;
  - `make check-architecture-change CHANGE=establish-shared-sdk-contract` passes;
  - `change-workflow run pre-commit establish-shared-sdk-contract` passes.

  End-to-end: every default scenario of the three lanes, since each now runs with none of
  the deleted code installed.
  Owed by validation (ci tests.yml): job `check · api specifications` — six specifications are checked, compared with `dev`, and compiled in TypeScript.
  Done. The three specification checks pass over six specifications: `dev` and the newest release
  hold none of them, so the comparison has nothing to compare any with yet. `make
  check-architecture-change` passes. `change-workflow run pre-commit establish-shared-sdk-contract`
  passes, with `make check-packaging` and `make test` within it; after that run only this sentence
  and the wording of these notes changed.

  The end-to-end scenarios and the line owed by validation stand as the plan has them; no scenario
  was run here.

What a buyer can see change:

- Two errors of a negotiation that opens badly no longer name the route: "Unexpected seller action
  on opening a negotiation", and "The seller countered an opening and named no negotiation_id".

What an operator or a caller can see change:

- Nothing in what the services answer. `make compare-service-routes` is gone.

Outside the plan:

- The delta of `physical-provisioning` modifies "Provisioning adapters import neither each other nor
  the deployed service", whose permanent text names a deleted package.
- Two diagrams showed a deleted package and are redrawn: `kit-areas` and compute delivery's
  `delivery-path`.
- Ten other active changes' documents, and the changes index, cited deleted paths, and those
  citations name what is there now; none of their decisions changed. The designs of
  `kit-owned-storefront-shell` and `buyers-use-the-storefront-client` still weigh the deleted
  admission form and transport as they stood: each opens by saying it is owed a reverification
  against this change. Earlier notes in this file name the five packages by distribution rather than
  by a path that no longer exists.
- `site-capacity`'s architecture, "Typed site clients", describes the client that is there now, which
  11.9 had left to closeout.
- Three examples under `docs/attachments/` import the deleted clients. They are dated records and
  stay as they are.

A fresh-context check of the diff found a false comment on what signs a request; three development
dependencies with no lower bound; a stale client name in `site-capacity`'s evidence and one in
`ARCHITECTURE.md`; an emptied table left in the changes index and a count in
`align-package-paths-with-layers`; two behaviours left with no test, `Allow` naming several
methods in order and the VM and credits buyers' repeated request keeping its first origin; and five
statements in these notes that were wrong or loose. All are fixed, each behaviour has a test, and the
fixes were not checked again. It read the touched capabilities' documents by excerpt, and left out
six files of the repository guidance: `helm-charts.md`, `local-clusters.md`,
`migration-chain-tests.md`, `migrations-at-startup.md`, `operator-events.md` and
`service-configuration.md`. Declined:

- Sending `kit/site`'s rejection paths through its tests' own caller: that caller is a test's, not a
  service's typed client, and a rejection path may be a raw request. Its docstring no longer says
  the caller could not make them.
- Rewriting the analysis in the two designs named above, which their reverification does.

`change-workflow run test-before` at bd534ecc5, with `core_buyer`'s wheel rebuilt from there: each
buyer's `test_storefront_calls.py` fails in one test, `core_buyer`'s case of the new one, which
finds the paths in `direct_calls.py` and `negotiation_client.py`. The case over each buyer's own
package passes there, since 10e, 10i and 10k had already moved it.

Handoff:

- 11.9: `physical-provisioning`'s architecture, "Canonical requests, durable replay, and signed
  responses", still describes the middleware form over one route table, the errors its resolution
  raised, two client errors for an unsigned answer that nothing raises now, and `ProvisioningRouteTable` with
  its path patterns. 11.9 names that document for D19 alone, so this passage is in no task. The other
  permanent documents describing the deleted form are ones 11.9 lists: `production-code.md`,
  `marketplace-identity`'s architecture, "The admission core", and `buyer-compute-rfqs`'s, "Current
  limits".
- 11.5: the roadmap's citations of the deleted clients are corrected.
- `make compare-api-specifications` takes the branch without its remote, `CHANGE_BASE=dev`; it
  refuses `origin/dev`.

Fixed at round 3's triage (`reviews/104-implementation-owner.triage.md`):

- O4, of 10j.3: `lifecycle_app.py`, the storefront three examples of `kit/deal-servicing` call, was
  among the kit's integration tests, so those examples ran only with that folder on `PYTHONPATH`.
  It is in `examples/`, where a script finds it, and the kit's pytest settings name that folder for
  the four test modules that import it or run an example that does. The kit's README no longer
  describes the deleted typed client and router.
  Library integration and unit, `make -C kit/deal-servicing test`: 242 pass; its `first-use` runs all
  ten examples with no prefix.
- O2, of the six client packages: `pyproject.toml`, `__init__.py` and `signed.py` said that the
  package is generated. `__init__.py` says that `generated/` alone is, and the other two no longer
  call the package generated. The suites pass: registry 54, provisioning 64, VM storefront 17,
  bare-metal storefront 17, API-credit storefront 12, API-credit service 9.
- O3, outside the plan: `make dist-registry`, an alias nothing called, is deleted.
- Review 102's readiness note: 11.9 names the stale passage of `physical-provisioning`'s
  architecture that the handoff above gives.

A fresh-context check of the fixes found the README's line on the deleted router, one docstring in
each client's `signed.py` that still called the client generated, and three loose statements in the
moved module and these notes. All are fixed, and the fixes were not checked again. Declined: moving
`verified_by` out of `lifecycle_app.py`, which a route test alone calls, since it goes with the
module's other calls. The bare-metal storefront's own example still runs with its tests on
`PYTHONPATH`; it predates the change, and the owner was told that it stays.

`change-workflow run test-before` was not run: no fix adds a test. `change-workflow run pre-commit
establish-shared-sdk-contract` passes, with `make check-packaging` and `make test` within it; only
this sentence was written before it ended.

Fixed at the triage of the pre-closeout review of `dev`'s merge
(`reviews/119-pre-closeout.triage.md`):

- F1, of 7, 10e, 10g, 10h and 10j: four operations hold a request until something
  happens or a wait ends, and the generated clients gave up on them after 30 seconds, which can be
  before the service answers. They are the storefronts' `get_events` (`wait_seconds`) and
  `wait_for_settlement` (`timeout`), and provisioning's `drain_jobs` and `wait_for_job`
  (`timeout`). The storefront client this change deletes had allowed the first two their wait and
  ten seconds more. An answer is now waited for until the client's own timeout past the hold, by
  the value the call gives or the specification's default; reaching the service still takes the
  client's timeout alone, and a time the call gives itself is kept. `CheckedRequests.held_by` in
  `kit/signed-http` does it, and each of the four clients names its parameters there. No
  specification changes. The review found the first operation; the rest were found as the fix began,
  and the owner accepted the wider fix.
- The end-to-end harness's own three allowances for the same calls are gone, so the lanes wait as
  the clients do.

Checks of that fix:

- Unit, over an in-memory transport: `kit/signed-http` 311 pass, its library integration tests among
  them; the VM storefront's client 21, the bare-metal storefront's 21, the API-credit storefront's
  15, provisioning's 65; and, unchanged, the registry's 54 and the API-credit service's 9. Each
  client type-checks. The harness's unit tests: 2014 pass, 1 skipped. No scenario ran.
- `change-workflow run test-before` at d9b4416ab: the new cases that hold a request fail in each of
  the four client suites, on the timeout sent. The kit's fail for want of `held_by`, which shows
  less.
- A fresh-context check of the diff found that the hold also lengthened the time allowed to connect;
  a stale module docstring in the harness's tests; a harness test that restated the kit's arithmetic;
  and one case tested in three clients that belongs to the kit. All are fixed, and the fixes were not
  checked again. Declined: renaming `held_by`.
- `change-workflow run pre-commit establish-shared-sdk-contract` passes, with `make check-packaging`
  and `make test` within it; only this sentence was written before it ended.

Handoff to 11.9: the companion's "Clients and signing" says how long a client waits for an operation
that holds its request, and that a new one's parameter is named in its client by hand.

## 11. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only, and a part that needs a code edit
returns the change to implementation.

- [ ] 11.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`,
  `change-workflow check change-names establish-shared-sdk-contract` and
  `change-workflow check task-references establish-shared-sdk-contract`. Read what sections
  5 to 10l added for wording that narrates the conversion or names a review, a decision or a
  task: the build tool, the scripts, both kits, the handlers, the client packages, the tests, and the
  descriptions inside the six specifications. Anything to rewrite returns the change to
  implementation.
- [ ] 11.2 **Import placement — confirm.** Check the imports the change added: the build tool, the scripts,
  the kits, each service's handler table and its contributions, and the hand-written parts of
  the clients. One that should move returns the change to implementation.
- [ ] 11.3 **Documentation compliance.** Re-check D8 to D32 against the workflow's placement
  rules and `openspec/README.md`, "Documentation placement". Confirm the documents 11.9
  writes describe the current state, with no wording relative to the change.
- [ ] 11.4 **Narrative compression.** Shorten the completed tasks' notes, those of sections 1
  to 4 included, to final behaviour, material evidence, deferred work and destinations. The
  comparisons D14 asks for keep their results. Rationale moves into `design.md` first.
- [ ] 11.5 **Roadmap currency.** The change sits under the change index's lesser goal
  "Package and release readiness" and serves no roadmap goal. Confirm that
  `docs/development/ROADMAP.md` names no gap this change closes and that 10l corrected its
  citations of the deleted clients, and record that disposition in the promotion record.
- [ ] 11.6 **Campaign index currency.** Update the change's row in
  `openspec/changes/README.md`, and the rows that say what this change took or left:
  `buyers-use-the-storefront-client`, `kit-owned-storefront-shell`,
  `complete-service-identity-lifecycle`, `generate-typescript-clients`,
  `sign-multi-language-credits-middleware`, `move-settle-out-of-core`,
  `unify-vm-and-bare-metal-storefronts`, `align-package-paths-with-layers` and
  `discover-open-ended-compute-listings`. Leave each `Depends on` for archive cleanup. Run
  `make check-change-index`.
- [ ] 11.7 **Packaging.** Run `make check-packaging` and resolve every failure, then
  `make check-architecture-change CHANGE=establish-shared-sdk-contract`. The change owns no
  architecture row. Run `make check-agent-skills`, since the change edits
  `.agents/evidence/helm.md`.
- [ ] 11.8 **End-to-end pipeline.** Record the pipeline run the latest passing validation
  gathered, its result, and the scenarios sections 9 to 10l name, from that validation's
  record.
- [ ] 11.9 **Promotion.** Write the permanent documents and complete the design promotion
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
- [ ] 11.10 **Guidance placement.** Read each guidance section the change added, moved or
  rewrote against the layer test: D21's first four principles with a neutral example in the
  engineering layer, the last two in the repository's. Run `make check-guidance`.
- [ ] 11.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=establish-shared-sdk-contract` and `make check-citations
  CHANGE=establish-shared-sdk-contract`, and resolve every match, then `change-workflow
  openspec validate establish-shared-sdk-contract --strict`.
- [ ] 11.12 **Archival.** Run `change-workflow openspec archive
  establish-shared-sdk-contract -y`. It creates `service-api-contracts` and `openapi-build`
  and merges the other nine deltas: `api-credits`, `buyer-orchestration`, `contact-exchange-settlement`,
  `deal-lifecycle`, `physical-provisioning`, `registry-discovery`,
  `resource-pool-management`, `site-capacity` and `storefront-publication`. Correct any link
  it reports. Then read each merged `spec.md` against the code shipped, and fix there any
  text it trails.
