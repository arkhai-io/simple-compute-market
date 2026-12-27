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

## Open Questions

- At first public distribution choose the hosting location and release
  credentials. Local versioned artifacts suffice for the discovery stage.
