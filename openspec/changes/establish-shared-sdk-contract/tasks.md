# Tasks

## Readiness

Planned 2026-12-27 against `design.md` (D1–D7), as design review 01's triage left it
(`reviews/01-design.triage.md`). The change lands on `dev`.

- **Order.** The sections follow D7's three rounds: sections 1–4 define the bundle,
  the release baseline, the coverage inventory and the generator inputs; sections 5–7
  exercise the generated server and Python bindings against the existing handlers;
  sections 8–10 hold the common examples, compatibility with the released baseline,
  CI and the end-to-end lane.
- **Production stays unchanged (D4).** No section edits a module under
  `core/registry/src/` or `core/registry-client/src/`. The generated bindings, the
  handler adapter, the operation-aware transport and the mixed application are test
  code of the registry's suite, under `core/registry/tests/contract_bindings/`. Each
  section's verification confirms `git diff --stat dev -- core/registry/src
  core/registry-client/src` is empty.
- **Dependencies.** No change in `Depends on` gates implementation.
  `contract-driven-authenticated-routing` is coordinated with, not waited on: it owns
  production routing, full inventory parity, unmatched requests, cutover and rollback
  (D4).
- **External inputs.** Section 4 downloads the pinned OpenAPI Generator and Java
  runtime once, and section 1 builds the released registry from the
  `marketplace-v0.5.0` tag, which this checkout holds. A session that cannot reach a
  download stops and names it; no task substitutes an unpinned artifact.
- **Protected paths.** No task writes a protected path.
- **The open question** (hosting and release credentials at first public
  distribution) is prescribed by no task. The bundle stays a local versioned artifact,
  and nothing is published.

## Return to design

Round 1's triage (reviews 06 to 09) returns the change to design. The owner widened it
from four operations to every application's API, about 320, with controllers that serve
production, and dropped the hand-written templates, the coverage inventory, the
manifest and the captured baseline. D1, D3 to D6 and sections 1 to 10 rest in part on
what was dropped, so a corrected plan needs a revised design first. What was settled, and the
questions left, are in `design.md`, "Settled at round 1's triage" and "Open Questions".
Sections 5 to 10 are not to be implemented as written.

Made at the triage, as work in progress, with no task checked for it:

- The captured baseline, its capture script and their tests are deleted, so section 1's
  output no longer exists. Just before that, `test_sdk_contract.py` passed all ten
  captured answers against the discovery schemas, and the four released identities.
- `test_sdk_contract.py` tests absent against null descriptor fields over a body of its
  own. No test now holds a successful answer of the registry to the schemas, until the
  shared answer check of the revised design (F5).
- The digest was refreshed and the bindings regenerated, since the contract's README
  changed.
- `test_discovery_contract_refusals.py` no longer says the typed client sends none of its
  requests (F4).

Left for the revised plan, since each depends on the design: removing `manifest.json`
(F1), removing `coverage.json` while keeping the route reader (F3, F2), replacing the
templates (O2), the shared answer check (F5), moving the refusal tests to the generated
client (F4), and dropping "sdk" from names (O3). `proposal.md`, which still excludes
production routing and client migration, and the delta's coverage and captured-release
scenarios are rewritten once the design settles the scope.

Checks of this work in progress, at `41bd99102` with it staged: `change-workflow run
pre-commit` passed, its `pre-commit-functional` running `make check-packaging` and `make
test`. A fresh-context check of the diff found three errors in these records, all
corrected afterwards: a miscounted route, D1 and section 2 missing above, and the two
other changes' index rows not naming this one.

## 1. The release baseline and the operations' identities

Delivers the released service's identities and wire answers for the four reads,
captured from the newest marketplace release. Later sections freeze identities and
compare against this capture (D2, D5; "Each discovery operation declares its identity
and admission once", its released `operationId`).

Files:

- in `scripts/`, `capture_discovery_baseline.py`, and in `scripts/tests/` its tests,
  `test_capture_discovery_baseline.py`;
- `sdk/contracts/discovery/baseline/marketplace-v0.5.0/`: `operations.json`,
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
    one, needs an entry in `APPLICATIONS` in `scripts/sdk_coverage.py`; no check finds one
    that is missing.

## 4. The pinned generator and reproducible bindings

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
- the generated trees, `core/registry/tests/contract_bindings/discovery_client/` and
  `core/registry/tests/contract_bindings/discovery_server/`;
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
  verified download moved out of `install_gitleaks.py` into `scripts/pinned_artifacts.py`,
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

  Outside the plan's files: `core/registry/tests/unit/test_discovery_bindings.py` exercises
  the four generated operations and routes over a stand-in transport and handlers, and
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

## 5. The generated registry application

Delivers the generated FastAPI routes serving the four reads in a test application.
The existing handlers are attached through an adapter, imported and exercised with
every signed success and refusal, with the read gate on and off:
- D3, "Attach existing business handlers through an adapter in a test app. Import and
  exercise the generated app";
- D4, the four declarations, the evaluation order and the read-key policy enforced
  once;
- "Each discovery operation declares its identity and admission once", its scenarios
  "A listing detail binds its listing", "A read gate is on" and "A client skips its own
  checks".

Files:

- `core/registry/tests/contract_bindings/adapter.py` and
  `core/registry/tests/contract_bindings/app.py`;
- `core/registry/tests/integration/test_generated_discovery_app.py` and
  `core/registry/tests/unit/test_generated_discovery_declarations.py`;
- `core/registry/tests/integration/conftest.py`, for the fixtures the tests share.

- [ ] 5.1 Write the adapter (D3, D4). It implements each generated handler interface by
  calling the existing handler unchanged: `get_registry_descriptor`, `get_filter_spec`,
  `query_listings` and `get_listing`. Each generated route's admission is the one its
  declaration builds: `PublicAdmission` for the descriptor, and `RouteAdmission` with
  its roles, `RERUN` and resource for the other three. The read key is left to the
  handlers' own `require_read_access`. Verify: `git diff --stat dev -- core/registry/src`
  is empty.
- [ ] 5.2 Write `app.py`. It composes the four generated routes into an application
  installed through the admission core's `install` as `core_registry.main` installs
  the registry. Verify: an integration test imports the generated server package and
  builds the application, so an import failure fails the suite.
- [ ] 5.3 Write the application integration tests through the registry's typed
  client, `RegistryClient` (D4, "The generated application proves a signed success and
  each refusal with the gate on and off"). Raw requests come from the registry suite's
  own signing fixtures. With the read gate off and on:
  - **The descriptor** is answered unsigned and keyless.
  - **Filter specification, search and detail**, signed with a read role:
    - With the gate off, each is answered.
    - With the gate on, one without a key is refused by the read-key policy, after its
      signature and role are admitted. One with a read-scoped key, and one with a
      write-scoped key, are answered.
  - **Unsigned**, each of the three is refused in either setting.
  - **Wrong role, audience or resource:** a role outside the read roles is refused
    before the key is read. A wrong audience, or a resource other than the path's, is
    refused first.
  - **Parity:** each refusal's status and body code equal the unchanged registry's
    answer to the same request.

  Verify: the tests pass on SQLite and on PostgreSQL, as the suite parametrizes its
  databases.
- [ ] 5.4 Prove the read key is enforced once (D4, "a generated adapter never enforces
  it again"). A test counts `require_read_access` calls across each signed read
  through the generated application, and requires exactly one. A unit test of the
  generated admission declarations requires:
  - `listing.get` binds `listing_id` and `listing.list` binds no resource;
  - each of the three signed reads names `registry.read-key`, and none builds a key
    check.

  Verify: both tests pass.
- [ ] 5.5 Verification. Application integration and unit tests:
  - `make test-registry` passes;
  - `make test-registry-postgres` passes;
  - `git diff --stat dev -- core/registry/src core/registry-client/src` is empty;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the generated routes, and none is owed. No deployed
  registry serves them, since production routing is unchanged (D4). The `registry`
  marker's scenarios still exercise the unchanged reads.

## 6. The mixed registry application

Delivers the one-admission-path proof. The existing registry router serves with the
four routes substituted by their generated declarations, with RFQs enabled and
disabled, and composing it refuses two routes matching one method and path before it
serves a request:
- D4 and design review 01's F2;
- "Each discovery operation declares its identity and admission once", its scenario "A
  route is declared twice";
- "Discovery clients share a checked contract", its scenario "The registry migrates
  one route at a time".

Files:

- `core/registry/tests/contract_bindings/mixed_app.py`;
- `core/registry/tests/unit/test_mixed_app_composition.py` and
  `core/registry/tests/integration/test_mixed_discovery_app.py`.

- [ ] 6.1 Write `mixed_app.py` (D4). It composes the existing registry routes, the
  RFQ router included only when RFQs are enabled, and removes the four discovery
  routes in favour of the generated ones. Before it returns an application, it refuses
  any method and path that two routes would both match, naming both routes. It decides
  the overlap over literal and `{param}` segments. Verify: 6.2's tests.
- [ ] 6.2 Unit tests of the overlap refusal (D4). They cover:
  - two identical declarations;
  - a parameter segment against a literal one at the same position;
  - the same path under different methods, which does not overlap;
  - the refusal naming the method and both paths.

  Verify: they pass.
- [ ] 6.3 Application integration tests of the mixed application, with RFQs enabled
  and disabled (D4, F2). For each:
  - the application composes, and the admission core's route inventory accepts it at
    `install`;
  - each route carries exactly one admission dependency;
  - signed successes and refusals agree with the unchanged service: the four reads,
    and a publication and an RFQ read where RFQs are on;
  - a composition that adds a generated route without removing the existing one is
    refused before serving, naming the method and path.

  Verify: the tests pass on both databases.
- [ ] 6.4 Verification. Unit and application integration tests:
  - `make test-registry` passes;
  - `make test-registry-postgres` passes;
  - production modules are unchanged, as in 5.5;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the mixed application, and none is owed. It exists only
  in the registry's suite (D4).

## 7. The generated Python consumer and its transport

Delivers the generated Python operations entering one operation-aware native
transport. The transport signs the declared operation, sends the exact bytes, and
verifies the raw answer before any model is built. The consumer is compared with the
live wire and with `RegistryClient`, and the legacy page adapter's discrepancy is kept
visible apart:
- D3 and design review 01's F1;
- "Discovery clients share a checked contract", its transport sentence and its
  scenarios "A generated client receives an unverifiable answer" and "A generator
  silently changes data".

Files:

- `core/registry/tests/contract_bindings/transport.py`;
- `core/registry/tests/contract_bindings/known_discrepancies.json`;
- `core/registry/tests/unit/test_discovery_transport.py` and
  `core/registry/tests/integration/test_generated_discovery_client.py`.

- [ ] 7.1 Write the transport (D3). It takes a generated request descriptor and
  interprets no path:
  - it signs the declared operation and resource through `kit/identity`'s version 3
    request signing, framing nothing itself;
  - it sends exactly the query and body it signed;
  - it verifies the raw status, headers and body through the identity kit's response
    verification, against the authority the caller trusts;
  - only then does it hand the bytes to the generated model conversion.

  The descriptor read is an explicit unsigned public bootstrap, carrying only a
  request identity. It is verified against the principals its answer names, and the
  trust decision stays with the caller. Verify: 7.2's tests.
- [ ] 7.2 Unit tests of the transport (D3, "a response that fails verification reaches
  no model"). An answer with a modified signature, a request ID it does not bind, or
  an unexpected authority is refused, and the model conversion is never called. The
  descriptor request carries no signature, audience, origin or digest. The operation
  and resource signed are the descriptor's, whatever the path. Verify: they pass.
- [ ] 7.3 Application integration tests (D3, "Compare the generated consumer with both
  the live handler wire results and that baseline before convenience mapping"). The
  generated client runs over the transport and an ASGI transport, against the
  unchanged registry application and the generated one. Each of the four reads:
  - returns the answer the live handler served, its body bytes equal;
  - is compared with `RegistryClient`'s result for the same request before convenience
    mapping.

  `known_discrepancies.json` classifies each known difference of the existing adapter,
  among them `ListingListResponse` reading `total` where the registry answers
  `total_after_filter`. An unclassified difference fails, and so does a classified one
  that no longer occurs. Verify: the tests pass, and `make test-registry-client`, the
  unchanged baseline's suite, still passes.
- [ ] 7.4 Show the models are lossless (D3, "Stock model conversions can silently
  inject nulls, round integers or discard fields"):
  - an RFQ-disabled descriptor's model has no retention field, and serializes none;
  - a listing's registry-specific field survives the model;
  - an integer beyond 2^53 is kept exactly;
  - model to wire reproduces the verified body's values, absent fields absent.

  Verify: these integration tests pass.
- [ ] 7.5 Verification. Unit and application integration tests:
  - `make test-registry` passes;
  - `make test-registry-client` passes;
  - production modules are unchanged, as in 5.5;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the generated consumer, and none is owed. No deployed
  client uses it.

## 8. The common examples

Delivers one data-driven suite of discovery examples in the bundle, each tracing an
input to the exact request sent and the verified answer, with each result's expected
provenance. The unchanged registry and the generated consumer both reproduce every
example:
- D5, its examples, provenance, input traces and protocol exercises;
- D1, filters resolved at runtime and publication identity;
- "Discovery clients share a checked contract", its scenarios "A partial page
  contains fewer listings than the total", "Two registries publish the same listing",
  "One authority answers on two endpoints", "A listing search keeps the released
  meaning of its inputs", "An input that cannot form the request is refused before
  signing" and "A generator silently changes data".

Files:

- `sdk/contracts/discovery/examples/`, its files listed in `manifest.json` and
  described in `sdk/contracts/discovery/README.md`;
- `core/registry/tests/integration/test_discovery_examples.py`;
- `core/registry/tests/contract_bindings/transport.py`, for the refusals before
  signing.

- [ ] 8.1 Define the example form, in the README (D5). Each example has:
  - its inputs;
  - the exact request: method, path, raw query and body;
  - the expected verified answer: status, the body or the values it must hold, and its
    binding;
  - for each result, its expected provenance: the registry authority and the source
    URL it was read from.

  Signatures are compared as verified outcomes, so randomized signatures pass. No
  example prescribes a native result shape or a merging of results. Verify: the
  validator of 2.5 checks every example file against the form, and the manifest's
  digests cover them.
- [ ] 8.2 Write the result examples (D5, D1):
  - ten listings of seventeen, with `count` 10 and `total_after_filter` 17;
  - an empty page;
  - a detail for a wrong ID, answered 404;
  - two independent authorities returning one listing ID, both publications kept,
    each with its own authority and source URL;
  - one authority answering on two endpoints: the same authority and each its own
    source URL, a publisher field named `source` altering neither;
  - a descriptor with RFQ fields present and absent;
  - unknown fields kept;
  - exact large integers.

  Verify: 8.5's runner passes over them.
- [ ] 8.3 Write the input traces (D5):
  - an omitted status reads open listings, and an empty one removes the restriction;
  - an empty filter value is sent and ignored;
  - an unknown filter name, and a `strict.` override of one, are each sent and
    answered with a verified 400;
  - explicit pagination is sent unchanged, and omitted pagination takes the
    registry's defaults;
  - the ETag, an empty one included, travels as the signed `filter_spec_etag`
    parameter with no `If-Match` header;
  - an incomplete publisher pair, a reserved key among the filters, and a detail ID
    that is not one lossless path segment are each refused before any request is
    signed or sent;
  - a search returns every published ID unchanged, one that cannot be fetched
    separately included.

  The consumer's refusals before signing are the transport's or the consumer's native
  errors, which stay Python's. Verify: 8.5's runner passes, and a unit test in
  `core/registry/tests/unit/test_discovery_transport.py` shows each refused input signs
  and sends nothing.
- [ ] 8.4 Write the protocol examples (D5, "Exercise Ed25519 and EIP-191, query
  encoding, modified proofs, wrong role, authority and resource, stale filters and
  exact retries"):
  - each signed read under an Ed25519 and an EIP-191 signer;
  - query encoding;
  - a modified proof;
  - a wrong role;
  - an answer from an unexpected authority, refused by the client;
  - a wrong resource;
  - a stale filter specification, answered 412 with `current_etag`;
  - an exact retry under `RERUN`.

  Verify: 8.5's runner passes over them.
- [ ] 8.5 Write the runner (D5, "Compare verified outcomes"). Each example runs against
  the unchanged registry application, whose answers are the examples' truth. The
  generated consumer then reproduces each client-side outcome. A disagreement fails,
  naming the example. Verify: the runner passes. It fails over a copy of the
  ten-of-seventeen example whose answer omits `total_after_filter`, and over a copy of
  the descriptor example into which a model injected a null retention field.
- [ ] 8.6 Verification. Application integration and tooling tests:
  - `make test-registry` passes;
  - `make test-registry-postgres` passes;
  - `make check-sdk-contract` passes, its manifest covering the examples;
  - `make test-deployment-packaging` passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the examples in a deployment. Section 10 adds the
  running-registry scenario.

## 9. Compatibility with the released baseline

Delivers the comparison of the bundle with the release baseline and the landing
branch's bundle. It fails closed on a missing release baseline, and it refuses an
unreviewed breaking change even after every binding is regenerated:
- D5, and its versioning rule from design review 01's F4;
- D2, identities stable across handler renames;
- "Stable bindings and explicit coverage", its scenarios "Regeneration masks a break"
  and "An implementation changes name".

Files:

- `sdk_contract.py compare`, and in `scripts/tests/`,
  `test_sdk_contract_compatibility.py`;
- `core/registry/tests/integration/test_discovery_baseline.py`;
- the root `Makefile`'s `check-sdk-contract`, which takes `CHANGE_BASE`.

- [ ] 9.1 Write `compare` (D5). It holds the candidate bundle against:
  - the release baseline section 1 captured. Each captured identity is unchanged, and
    each captured answer satisfies the candidate's schemas;
  - the landing branch's bundle, read with `git show <base>:sdk/contracts/discovery/…`,
    once that branch holds one;
  - the last released bundle, once one is recorded.

  A missing or unreadable release baseline fails. A breaking change fails unless the
  manifest takes a new contract version and records an explicit migration: a minor
  bump before 1.0.0 and a major one from 1.0.0. Breaking changes are a removed
  operation, a changed `operationId`, signed operation or method name, a removed
  response field or a newly required one, a narrowed type, or a changed parameter
  meaning. A compatible addition takes a minor bump and a compatible fix a patch. The
  check never proposes 1.0.0. Verify: 9.2's tests.
- [ ] 9.2 Tooling unit tests of `compare` (D5, D2):
  - a candidate that removes `total_after_filter`, with every binding regenerated and
    no migration, still fails;
  - the same removal with a minor bump and a recorded migration passes;
  - an incompatible change in place fails;
  - a compatible addition under a minor bump passes;
  - a missing release baseline fails;
  - a renamed handler leaves every identity and generated method name unchanged.
    Generation reads no handler (4.5), and the comparison finds no difference.

  Verify: `make test-release-tooling`, its `TESTS` naming
  `test_sdk_contract_compatibility.py`, passes.
- [ ] 9.3 Hold the running registry to the baseline (D5, "Treat the running registry
  as a compatibility check while existing routes remain live"). An application
  integration test replays each request of section 1's capture against the unchanged
  registry. It requires each answer to satisfy the bundle's schemas and to agree with
  the captured verified outcome. Verify: it passes on both databases.
- [ ] 9.4 Add `compare` to `make check-sdk-contract`, against `CHANGE_BASE`, which
  defaults to `dev`. Verify: `make check-sdk-contract CHANGE_BASE=dev` passes.
- [ ] 9.5 Verification. Tooling tests, an application integration test and a
  compliance check:
  - `make test-release-tooling`, its `TESTS` naming
    `test_sdk_contract_compatibility.py`, passes;
  - `make test-registry` passes;
  - `make test-registry-postgres` passes;
  - `make check-sdk-contract` passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: none exercises the comparison, and none is owed.

## 10. The checks in CI and the running registry

Delivers the contract's checks in the existing Tests workflow, and the running
registry's discovery answers held to the bundle in the existing end-to-end lanes, with
no new trigger and no per-commit remote run (D5, "Run common checks once in existing
test lanes … Keep running-service exercises in existing end-to-end lanes"; D3,
reproducible bindings).

Files:

- `.github/workflows/tests.yml`, a `check · sdk contract` job beside `check ·
  architecture`;
- in `e2e-tests/tests/e2e/`, `test_discovery_contract.py`;
- `e2e-tests/pyproject.toml`, if the scenario needs a dependency it lacks.

- [ ] 10.1 Add the `check · sdk contract` job to `tests.yml` under the workflow's
  existing triggers (D5, D3). It installs the pinned generator through `make
  install-openapi-generator`, builds what the coverage enumeration needs, and runs
  `make check-sdk-contract CHANGE_BASE=dev`: validation, coverage, regenerated bindings
  and compatibility. The registry's generated-app and consumer suites already run in
  the matrix's `test-registry` and `test-registry-postgres` jobs, and the tooling tests
  in `test-deployment-packaging`. Verify: `make test-release-tooling
  TESTS=scripts/tests/test_tests_workflow.py` passes, and the job's steps run locally
  in order.
- [ ] 10.2 Add an end-to-end scenario under the existing `registry` marker (D5). It
  reads the deployed registry's descriptor, filter specification, a partial page of
  search results and one listing's detail through the lane's signed registry helpers
  (`e2e-tests/tests/helpers/registry_helpers.py`). It requires each raw answer to
  satisfy the bundle's response schemas, read from
  `sdk/contracts/discovery/openapi.json`, including `total_after_filter` on the page.
  It imports no generated binding. Verify: `make test-e2e-unit` passes, the scenario's
  collection under the marker included, and the pipeline runs it.
- [ ] 10.3 Verification:
  - `make check-sdk-contract CHANGE_BASE=dev` passes;
  - `make test-release-tooling TESTS=scripts/tests/test_tests_workflow.py` passes;
  - `make test-e2e-unit` passes;
  - `change-workflow run pre-commit` passes.

  End-to-end: `registry`, its scenario `test_discovery_contract.py` added, run by each
  lane that selects the marker.
  Owed by validation (ci tests.yml): job `check · sdk contract`. It installs the pinned
  OpenAPI Generator and Java runtime, each verified against its sha256. It regenerates
  both binding trees into empty directories byte-identical to the committed ones, and
  passes the bundle's validation, the coverage inventory and the comparison against
  `dev`.

## 11. Closeout

The workflow's parts, in order, with this repository's own after "Campaign index
currency". Closeout changes documentation only, and a part that needs a code edit
returns the change to implementation.

- [ ] 11.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`,
  `change-workflow check change-names establish-shared-sdk-contract` and
  `change-workflow check task-references establish-shared-sdk-contract`. Read the
  comments, docstrings and READMEs sections 1–10 added for wording that narrates the
  change or names a review, a decision or a task. They are in the scripts, the
  templates, the tests and `contract_bindings/`, and in the bundle's README. Text the
  generator writes is read through the templates that produce it. Anything to rewrite
  returns the change to implementation.
- [ ] 11.2 **Import placement — confirm.** Check the imports the change added: the
  scripts, the tests, the adapter, the transport, and the generated trees through
  their templates. One that should move returns the change to implementation.
- [ ] 11.3 **Documentation compliance.** Re-check D1–D7 against the placement rules
  and the repository's placement table. Confirm the documents 11.9 writes describe the
  current state, with no wording relative to the change.
- [ ] 11.4 **Narrative compression.** Shorten the completed tasks' notes to final
  behaviour, material evidence, deferred work and destinations, moving rationale into
  `design.md` first.
- [ ] 11.5 **Roadmap currency.** The change sits under the change index's lesser goal
  "Package and release readiness" and serves no roadmap goal. Record that
  `docs/development/ROADMAP.md` is unchanged, and why, in the promotion record.
- [ ] 11.6 **Campaign index currency.** Update the change's row in
  `openspec/changes/README.md`. Add the work the change leaves unowned to that lesser
  goal's unowned-work table:
  - the later coverage stages D6 orders by verified consumer usage, among them the
    registry's RFQ routes, each public operation `pending` in
    `sdk/contracts/coverage.json`;
  - the Python SDK migration shipping the generated bindings behind compatible
    interfaces, which retires the `ListingListResponse.total` discrepancy that
    `known_discrepancies.json` classifies;
  - production routing from the generated declarations, coordinated with
    `contract-driven-authenticated-routing`, whose row is updated.

  Run `make check-change-index`.
- [ ] 11.7 **Packaging.** Run `make check-packaging` and resolve every failure, then
  `make check-architecture-change CHANGE=establish-shared-sdk-contract`. The change
  owns no architecture row. `make check-agent-skills` is not owed, since the change
  touches no `.agents/`, `.claude/` or `.codex/` path.
- [ ] 11.8 **End-to-end pipeline.** Record the pipeline run the latest passing
  validation gathered, its result, and the `registry` scenarios that exercise the
  change, `test_discovery_contract.py` among them, from that validation's record.
- [ ] 11.9 **Promotion.** Write the permanent documents and complete the design
  promotion record:
  - **D1** to `openspec/specs/registry-discovery/architecture.md`, a new section
    "Shared discovery contract" before "Related contracts", its subsection "Contract
    ownership and versioning". Also to `docs/development/ARCHITECTURE.md`, a new
    subsection "Shared discovery contract" under "Package and dependency layers",
    after "Registry self-description", in one paragraph linking the companion;
  - **D2** to the archive's merge of "Each discovery operation declares its identity
    and admission once" into `openspec/specs/registry-discovery/spec.md`, and the
    companion's subsection "Operation identities";
  - **D3** to the archive's merge of "Discovery clients share a checked contract",
    and the companion's subsection "Generated bindings and the native transport";
  - **D4** to the archive's merge of "Each discovery operation declares its identity
    and admission once", and the companion's subsection "Admission declarations and
    route migration";
  - **D5** to the archive's merge of "Discovery clients share a checked contract" and
    "Stable bindings and explicit coverage". Also to `docs/development/TESTING.md`, a
    new section "Shared contract checks" after "Four-Level Hierarchy", and to
    `docs/development/VALIDATION_RUNBOOK.md`, "4. Code-Level Tests", for the
    `check-sdk-contract`, `generate-sdk-bindings` and `install-openapi-generator`
    commands;
  - **D6** to the companion's subsection "Coverage of the public API";
  - **D7** has no permanent destination.

  `registry-discovery` has no `index.md`, so no index entry is written. Confirm the
  capability index `openspec/specs/README.md` still describes the capability and its
  companion, and run `make check-spec-index CHANGE=establish-shared-sdk-contract`.
- [ ] 11.10 **Guidance placement.** Read each guidance section the change added, moved
  or rewrote, promoted text included, against the layer test. Run `make
  check-guidance`, or record that the change touched no guidance.
- [ ] 11.11 **Documentation citations.** Run `make check-doc-citations
  CHANGE=establish-shared-sdk-contract` and resolve every match, then `change-workflow
  openspec validate establish-shared-sdk-contract --strict`.
- [ ] 11.12 **Archival.** Run `change-workflow openspec archive
  establish-shared-sdk-contract -y`. It merges the `registry-discovery` delta's three
  added requirements into `openspec/specs/registry-discovery/spec.md`. Correct any
  link it reports. Then read the merged `spec.md` against the code shipped, and fix
  there any text it trails.
