# One SCM discovery contract

## Context

A client implementer needs a contract usable without reading Python. Today a
handler can return an untyped dictionary and a client can silently read the
wrong count. Existing installations must keep working during adoption.

## Decisions

### D1 — Author OpenAPI in SCM

Maintain OpenAPI 3.1, a documented extension profile, protocol examples and
a manifest together under `sdk/contracts/discovery/`. Version this bundle
independently with SemVer, starting the first local bundle at 0.1.0, and
identify its exact bytes by digest. Pin both in each consumer. Reject missing references and undeclared extension versions.
A Python wheel may carry these files but never defines them. Exporting FastAPI
misses untyped results and forces a Python build on other implementers.

Cover the public descriptor and signed filter specification, listing search
and listing detail first. Keep envelopes strict about required fields while
retaining arbitrary domain fields, integer precision and absent versus null
values. Resolve filters from the selected registry at runtime. A registry URL
or a listing ID alone cannot identify a publication across marketplaces.

### D2 — Keep operation identities stable

For each method and path freeze the existing released OpenAPI operationId
where present. For a new one use the stable protocol name. Record the exact
signed operation separately in the extension. Map each operation to a stable
public method per language and reject collisions after name conversion.
For example, GET /listings records listing.list as its signed operation.
A Python handler rename cannot change either identifier or the signed bytes.
Deriving public names from controller names would break callers on refactors.

### D3 — Generate bindings and isolate protocol code

Pin OpenAPI Generator 7.29.0 by artifact digest, local templates and build
dependencies. Generate offline into an empty tree and compare deterministic
outputs. Generate FastAPI route declarations, model bindings, admission
declarations and handler interfaces. Attach existing business handlers through
an adapter in a test app. Import and exercise the generated app. A valid schema
or a compiling client alone misses server import failures.

Generate Python operations and models as a test consumer here. Each generated
operation yields a request descriptor — its operationId, the signed operation
and resource its `x-scm-operation` declares, the method, the path and the exact
query and body — and enters one operation-aware native protocol transport
(design review 01, F1). The transport signs the declared operation, sends the
exact bytes, and verifies the raw status, headers and body before any generated
model conversion; a response that fails verification reaches no model. The
descriptor read enters the same transport as an explicit unsigned public
bootstrap carrying only a request identity, verified against the principals its
answer names. The transport takes its operation and resource from the
descriptor, never from a path switch, so the generated operations are the one
route list. The existing Python transport, `RegistryClient` and its
`request_route`, is unchanged and serves only as an independent baseline.
Compare the generated consumer with both the live handler wire results and that
baseline before convenience mapping. Keep the
legacy page adapter discrepancy visible separately. The Python SDK migration
will ship generated bindings in a native package behind compatible interfaces.
Each language owns its generated client and native package. Keep trust
decisions with callers and reusable signing, verification,
lossless decoding and retries outside templates. Stock model conversions can
silently inject nulls, round integers or discard fields. A convenience SDK
wraps the generated client without duplicating its route list.

### D4 — Declare admission once and migrate separately

Document an x-scm-operation object per operation with signed name, access
mode, permitted roles, audience, resource parameter or explicit absence,
credential rules and retry policy. Reference the versioned marketplace
identity profile for exact byte encoding and verification. Identity v3 signs
the method, the raw query, the content digest and its covered fields, never
the base path or target URI: the route derives the operation and resource, so
a proxy's path spelling changes no signed byte. For listing.get
bind listing_id. For listing.list bind no resource. Reject missing, conflicting
or unknown policies before generation. Separate read-key enforcement from
role checks. The server decides admission even when a client skips its checks.

The four declarations preserve the released admission (design review 01, F3).
`registry.descriptor.read` is public: no signature, roles, resource or
credential, and no read key whatever the registry's read gate. `filter.get`,
`listing.list` and `listing.get` are signed always, admit the read roles, take
`RERUN`, bind `listing_id` for `listing.get` alone, and name one credential
policy, `registry.read-key`. The extension profile defines that policy: when
the registry's read gate is on, which its descriptor advertises as the
`key-gated` access posture, a request presents any active read- or
write-scoped key; when it is off, the policy asks nothing. The policy is
declared, not generated: the existing native handler keeps enforcing it, and a
generated adapter never enforces it again. Evaluation keeps the released order —
signature, audience and resource first, then role, then the read-key policy — so
each refusal is the one the released service gives. The generated application
proves a signed success and each refusal with the gate on and off.

Prove the one-admission-path guarantee in a mixed test application (design
review 01, F2): the existing registry router with the four routes substituted by
their generated declarations, in both optional configurations, RFQs enabled and
disabled. Composing it refuses, before serving any request, a method and path
that two routes would both match, naming them, so a generated declaration
cannot sit unreached behind an existing one. Signed successes and refusals
agree with the unchanged service. Keep production unchanged. A global switch with partial coverage would
leave gaps. The routing change owns full inventory parity, unmatched requests,
cutover and rollback. Do not copy policies into a second authored table.

### D5 — Compare behavior across versions

Use marketplace-v0.5.0 as the initial released service reference and check
for newer releases at implementation. Capture operation IDs and actual wire
examples even where earlier schemas lack detail. Compare with the last released
contract and landing branch thereafter. Fail closed on missing required
baselines. Reject unreviewed breaking changes even after regeneration.
The bundle follows the repository's versioning rule (design review 01, F4): an
incompatible revision is never made in place but takes a new contract version,
with a minor bump before 1.0.0 and a major one from 1.0.0, and an explicit
migration. Use minor versions for compatible features and patches for
compatible fixes. Moving the bundle to 1.0.0 is a deliberate decision, not a
consequence of a change.

Check ten items out of seventeen, empty pages, wrong detail IDs, two sources
for one listing, optional RFQ fields, unknown fields and exact large integers.
State each result's expected provenance as its authority and the source URL
it was read from, for independent authorities and for two endpoints of one
authority, a publisher field named `source` altering neither. Prescribe no
native result shape and no merging of results.

Trace each input of the released reads to the exact query or path sent and
the verified answer. An omitted status reads open listings; an empty one removes the
restriction. An empty filter value is sent and the registry ignores it. An
unknown filter name, or a `strict.` override of one, is sent and answered
with a verified 400. Explicit pagination is sent unchanged; omitted pagination
takes the registry's defaults. The ETag, an empty one included, travels as the
signed `filter_spec_etag` parameter, never as `If-Match`. An incomplete
publisher pair, a reserved key among the filters and a listing ID that is not
one lossless path segment are refused before signing. Every published ID is
returned unchanged. Errors of a host language's types stay native.

Exercise Ed25519 and EIP-191, query encoding, modified proofs, wrong role,
authority and resource, stale filters and exact retries. Compare verified
outcomes, allowing randomized signatures. Run common checks once in existing
test lanes and package checks per language. Keep running-service exercises
in existing end-to-end lanes. Do not introduce per-commit remote runs.

### D6 — Grow to the complete public SCM API

Track method, path, operation, optional configuration, consumers, status by
language and reason for any exclusion against the server inventory. Fail on
unclassified additions. Only internal routes can be permanently out of scope.
Demand orders delivery. It cannot remove a public operation from the goal.
After discovery, verify consumer usage at each stage and use it to prioritize
operations, including RFQs. Independent developers must ultimately have access
to every public operation.

### D7 — Review three rounds

One implementation session and review per round. First define the bundle,
inventory and generator inputs. Second exercise the generated server and
Python bindings against real handlers. Third enforce compatibility, negative
examples and CI. This separates generator failures from protocol failures
without waiting for another SDK, production routing or publication.

## Settled at round 1's triage

The triage of round 1 (`cf16faf5a`, validated with `dev` merged at `41bd99102`)
widened the change past what D1–D7 decide, so it returns to design. The owner settled
what follows. D1–D7 stand as written until the design revises them, and where they
disagree with this section, this section holds. Labels name the finding: F1–F5 are
implementation review 06's, O1–O3 the owner's notes in 09.

### The specs are the only contract

- **Every application's API is specified in this change** (O1, F3). OpenAPI documents
  cover the 316 routes discovery does not: provisioning 110, the VM storefront 56, the
  bare-metal storefront 51, the registry's other 40, the API-credit service 32, its
  storefront 27. Nineteen of them are test controls. Their controllers and clients are
  generated and tested before the next release. Every documented operation is generated
  onto every client: there is no "internal" or "excluded" route. Documentation pages
  (`/docs`, `/redoc`, `/openapi.json`, `/docs/oauth2-redirect`) are not operations and
  are listed nowhere. This replaces D6's inventory: `coverage.json` and its check go.
- **`x-scm-operation` stays on each operation** (O1) as the OpenAPI extension that says
  how its request is signed and admitted. It names no Python class.
- **`manifest.json` goes** (O1, F1). Each operation's public method name moves into its
  `x-scm-operation`, one name that each language converts to its own spelling. The
  version is `info.version`. The digest is computed from the contract's files, so it
  covers the method names. A test shows that renaming a method changes it. This
  replaces D1's manifest.
- **No captured release answers are kept** (O1). They are deleted, with their capture
  script. Compatibility compares a spec with the same spec on `dev` and at the last
  release's tag, read from Git. `marketplace-v0.5.0` holds no spec. Before the deletion
  its ten captured answers satisfied the discovery schemas, and its four `operationId`s
  and signed names were the contract's. This replaces D5's captured reference.

### Checks

- **Admission declarations are held to independent references** (F2, with the
  reviewer's condition). No table of correct values is kept in a validator.
  - Before generated controllers serve an application, its spec is compared with the
    application as it stands, on every admission field: access mode, signed name,
    audience, roles, resource and retry rule. Compared afterwards, the check would be
    circular. `scripts/sdk_coverage.py` already reads the names and roles of mounted
    routes, and its reader is kept and extended.
  - The handlers enforce the read key whatever a spec says. Its tests therefore take
    the expected result from the spec, with the read gate on and off.
  - After the switch, an admission change is compared with the spec on `dev` and at the
    last release. A breaking one needs a new version and a reviewed migration.
- **One shared check holds a whole answer to its spec** (F5): a declared status, every
  required header, and the body. Application tests and the end-to-end scenario use it.
  One more assertion holds the filter specification's `ETag` to the body's `etag`.
- **Integration tests use the generated client** (F4). A request no client can build
  stays raw, is labelled a rejection test, and asserts the status and error code alone.
  The shared check sits in the test connection beneath both.
- **CI runs each check from the section that adds it**, not from a last section. Until
  then a check that needs built wheels can be skipped in CI unseen.

### Generation

- **No template is written by hand** (O2). The spec holds the facts, the generator's
  own templates write the client, and a small tested library signs, verifies and
  admits. A stock template that proves unusable comes back to the owner before one is
  written. This replaces D3's local templates.
- What was tried, on the four discovery reads with OpenAPI Generator 7.29.0 and no
  template of ours:
  - The stock Python client passes every call through `ApiClient.param_serialize`, with
    the method and the path as the spec writes it. A hook there finds the operation's
    declaration and resource without interpreting a path.
  - With `disallowAdditionalPropertiesIfNotPresent=false`, its models returned all nine
    captured successful answers exactly. Two malformed answers were accepted: a missing
    required nullable field became null, and a null the schema forbids was dropped.
  - The stock FastAPI server could not be imported with the free-form `filters`
    parameter or with the look-ahead in `listing_id`'s pattern. With both removed it
    ran, but a handler is given no request, and a returned dictionary lost unknown
    fields and gained `additional_properties`. A returned response kept its bytes.
  - A 21-line function that builds the routes from the spec at startup served all four
    reads, their filters and the `ETag`.
  - Not tried: real signing or verification, request bodies, any other operation.

### Terms

- **"Client", not "SDK"** (O3). A generated client has one method for each operation. A
  client package is what someone installs: the generated client, signing, and helpers.
  Folders, scripts and Make targets lose "sdk"; `openapi/` is suggested for the specs.
  The change keeps its name.

### Correction to D4

The released registry checks more than D4's order states: the signature, the operation
and resource, the audience, freshness; the role, then a certificate the request
carries; the request ID; the read-key policy. The discovery README states this order.
D4 and the delta take it.

## Open Questions

For the design that revises D1–D7:

- How are the specs divided between applications that share routes, and between
  packages that ship them?
- How do generated or spec-built controllers take over production routes, application
  by application, and how is a cutover rolled back? D4 leaves production unchanged.
- Which parts of
  [`contract-driven-authenticated-routing`](../contract-driven-authenticated-routing/proposal.md)
  and [`kit-owned-storefront-shell`](../kit-owned-storefront-shell/design.md) does this
  change supersede? The owner expects all of the first and part of the second, whose
  route contract table the specs would replace and whose non-goals name a generator.
- Are the server's routes built from the spec at startup, or generated by the stock
  templates with the spec and handlers adapted? Settle it by trying both on harder
  operations, a signed `POST` with a body among them. Round 1's triage leaned to the
  first. `kit/authenticated-requests` already admits from a route table.
- Which access modes does `x-scm-operation` need beyond `signed` and `public`? Thirty-one
  of the 316 routes are outside the request signature: 14 behind an administrator key
  and 17 open to anyone, whose answers `public` would wrongly promise are signed.
- Do the generated clients replace the seven existing client packages in this change,
  or first sit beside them?
- Is generated code committed, or ignored and generated by the build? The stock client
  is about 6,300 lines for four operations, and generating it needs Java.
- Should the contract README's repeated rules move into the OpenAPI descriptions,
  leaving it the extension's fields, the order of checks, versioning, naming and what
  identifies a publication? Recommended.
- Should example bodies sit once in `components.examples`, with one `examples.json`
  holding the scenarios OpenAPI cannot express? Recommended.
- What cadence suits a change of 320 operations? D7's three rounds were for four.

For later:

- At first public distribution choose the hosting location and release
  credentials. Local versioned artifacts suffice for the discovery stage.
