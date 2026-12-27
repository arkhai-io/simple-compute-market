# One SCM discovery contract

## Context

A client implementer needs a contract usable without reading Python. Today a
handler can return an untyped dictionary and a client can silently read the
wrong count. Existing installations must keep working during adoption.

## Decisions

### D1 — Author OpenAPI in SCM

Maintain OpenAPI 3.1, a documented extension profile, protocol examples and
a manifest together under `sdk/contracts/discovery/`. Version this bundle
independently with SemVer and identify its exact bytes by digest. Pin both
in each consumer. Reject missing references and undeclared extension versions.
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

Generate Python operations and models as a test consumer here. Reuse the
existing protocol implementation. Compare with both the live handler wire
results and existing Python transport before convenience mapping. Keep the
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

Compare generated and existing configurations in isolation, with optional
routes enabled and disabled. Each request encounters exactly one admission
path. Keep production unchanged. A global switch with partial coverage would
leave gaps. The routing change owns full inventory parity, unmatched requests,
cutover and rollback. Do not copy policies into a second authored table.

### D5 — Compare behavior across versions

Use marketplace-v0.5.0 as the initial released service reference and check
for newer releases at implementation. Capture operation IDs and actual wire
examples even where earlier schemas lack detail. Compare with the last released
contract and landing branch thereafter. Fail closed on missing required
baselines. Reject unreviewed breaking changes even after regeneration.
An incompatible change requires explicit migration and major version handling.
Use minor versions for compatible features and patches for compatible fixes.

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
