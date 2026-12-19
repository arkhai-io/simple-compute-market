# A TypeScript client for registry discovery

## Context

A consumer needs to know which registry answered, what filters it accepts,
what one page represents and what a particular listing contains. These reads
exercise the real authentication boundary without requiring a purchase.

The registry's [listing handlers](../../../core/registry/src/core_registry/api/listing_routes.py)
return dictionaries. Its [filter endpoint](../../../core/registry/src/core_registry/api/filter_spec.py)
returns a JSON response directly. Neither gives a generator a complete response
schema. The Python client's [route selection](../../../core/registry-client/src/registry_client/auth.py)
also repeats operation names from registry admission. Deriving a third list by
hand would make these inconsistencies harder to catch.

## Decisions

### D1 — Deliver registry discovery independently

The SDK will ultimately cover all registry and storefront operations, including
administration. Stage one covers these four GETs. Each method targets one registry.

| Method | Path | Operation | Consumer |
|---|---|---|---|
| `readDescriptor` | `/.well-known/arkhai/registry-descriptor.json` | `registry.descriptor.read` | A directory importer checking a proposed registry |
| `getFilterSpec` | `/filter-spec` | `filter.get` | A search form or automated discovery client |
| `listListings` | `/listings` | `listing.list` | An indexer or buyer reading one page at a time |
| `getListing` | `/listings/{listing_id}` | `listing.get` | A buyer checking the current offer by ID |

A caller can read the descriptor without a signing key. For direct reads the
caller supplies the approved endpoint, stable authority name and trusted
principals together (02 F1). Requiring another descriptor read would add a
network round trip for an already approved registry. Neither a URL nor a signing
key is a stable registry identifier. Two approved endpoints of one authority
can serve the same record. Two independent registries can carry the same seller's
listing intentionally. Preserve every source. Only the application decides
whether to combine results, poll or purchase.

Starting with all routes would couple discovery to settlement and administration.
Starting with requests for quotes would couple it to evolving buyer workflows.
The four reads form a complete first use. Later changes extend the same package
as described in D10.

### D2 — Generate from FastAPI's OpenAPI document

FastAPI owns the HTTP description. Export locally from a fixed, documented test
configuration without a live service, credentials or network discovery. Use
Pydantic models for the stable envelope and the actual serialized field names.
Reuse the existing descriptor representation. Describe the response on handlers
that return a response object directly, and check actual responses against
the exported schemas. Describing a response must preserve its bytes where
signed, field presence, aliases, nulls, status and headers.

Project only D1's operations and their reachable schemas into the SDK input.
Give them stable identifiers. Derive operation, access mode, roles, resource
binding and exact retry metadata from each route's admission declaration.
Where inspection cannot expose these fields, define them beside the route once
and have admission and export consume the same values. Represent them as
OpenAPI extensions. Fail generation on omissions, conflicting bindings or an
unclassified supported route. Compare the same projection with optional RFQ
routes enabled. Keep an inventory of excluded operations so newly mounted
routes are visible without automatically becoming SDK methods.

For example, the listing page's success schema carries this shape. A result
with no matches is a valid page.

```json
{"items": [], "count": 0, "total_after_filter": 0}
```

`count` describes this page. `total_after_filter` describes all matches. A
listing detail wraps the record in `listing`. Describe the common record
metadata and preserve the publisher's domain fields, publication evidence,
updates and nullable fields. Keep the filter declaration's `version`, `etag`,
`listing_shape`, `filters` and optional `schema`. Dynamic market filters and
listing fields come from that registry's declaration. Static generation must
not freeze one domain's vocabulary into the API.

Pin an OpenAPI 3.1 generator and its dependencies. Generate TypeScript operations,
parameter and result types and machine-readable route metadata. Use the same
schemas for runtime checks of decoded data. Commit deterministic outputs and
regenerate into a clean directory for comparison. Keep the transport and proof
logic outside generated files. The transport must control the exact query bytes.

**Integer precision (03 F1).** Verify the original bytes. Decode integer
tokens from their original digits before any rounding. Return a single view
with `number` for safe integers and `bigint` for larger magnitudes, including
negative values and nested publisher fields. For example, a JSON integer
`9007199254740993` becomes `9007199254740993n` in Node. Preserve strings as
strings. Keep the JSON wire schema unchanged. Where an integer result can
exceed the safe range, generate `number | bigint` and check integer constraints
without converting a bigint to a number. Two views would leave consumers
to decide which values to trust. Document that plain `JSON.stringify`
rejects bigint and show an explicit decimal string conversion for applications
whose destination accepts strings. Exercise page and detail reads through the
installed package against the same Python wire values.

**Response consistency (03 F2).** After verifying a signed success, check the
envelope and its relationship to the request once in the SDK. Require the
returned listing ID to match the requested ID exactly. Require nonnegative
integer counts with `count` equal to the length of `items` and
`total_after_filter` at least `count`. A valid signature alone cannot establish
these relationships. Report a descriptive response format error without a
successful result or retry on any mismatch. An offset past the last match
may return zero items with a positive total.

Maintaining separate YAML would duplicate the HTTP handlers. Refactoring every
capability into a common Python contracts package first would postpone a usable
client. This approach reuses existing contracts where available and leaves
the broader registry contract consolidation in the campaign index.

### D3 — Keep Python callers working during adoption

The synchronous and asynchronous Python clients keep their interfaces and
implementations. Buyer discovery, publication and administration continue to
use them. Generating both languages now would couple delivery to a migration
of those callers. Exercise both languages against shared protocol examples
instead. Compare wire data before any language-specific convenience mapping.

The [Python page adapter](../../../core/registry-client/src/registry_client/models.py)
can lose the total when it reads `total`. A shared test must assert the actual
server key and value, including a nonzero total larger than the page, and the
TypeScript result. Assert the Python transport's decoded wire page and compare
the public clients' common semantics. Record the Python adapter discrepancy
explicitly for Python follow-up. Do not substitute the page length, claim the
adapter returns that total, or weaken the wire assertion to accept either key.

### D4 — Let applications hold keys and the SDK handle the protocol

Use the existing marketplace identity version 3 profile. The application
selects the endpoint, stable authority name, trusted principals, role, signer
and optional read credential. It decides whether to act. A signer supplies its public
identity and signs the prepared bytes, synchronously or asynchronously. A
remote key service can implement that interface without exporting a key.
The SDK never asks for the private key, manages account login or selects a
user's authority. Neither a credential vault nor handing every consumer the
entire signing protocol fits this boundary.

**Endpoint policy (02 F3).** Check the configured URL before any dispatch,
including bootstrap and calls through an injected transport. Require HTTPS with
certificate verification. Only explicit `allowInsecureHttp: true` permits HTTP
for local development or tests. It never disables TLS verification on HTTPS.
Refuse other schemes, embedded credentials, queries and fragments in the base
URL. Preserve the base path, ignoring a trailing slash when comparing endpoints.
The transport must honor TLS verification, cancellation and the no-redirect
policy. A transport that cannot honor them is unsuitable. This matches the
[registry bootstrap rule](../../specs/registry-discovery/spec.md#requirement-registry-self-description-is-authority-authenticated)
and permits the existing local test stack without provisioning certificates.
The endpoint cannot set the policy for its own first request.

The public descriptor call carries a fresh request identity and no signature,
account credential or bearer key. For first contact, validate the descriptor
shape, check the base URL against the requested registry and verify the answer
against the advertised principals. This proves possession only. The application
must approve the URL, authority name and pins before signed reads. A bootstrap
failure without a verifiable authority is never a trusted refusal. A configured
descriptor read checks the approved name and URL and verifies the proof against
the configured pins. Neither a new endpoint nor a key rotation silently changes
that configuration. A failed bootstrap cannot establish trust.

For the other three reads, bind the permitted buyer, seller or service role,
actual signer, expected audience, operation, request identity, signing time,
origin, body digest and exact query according to the profile. Only the
individual read binds a resource, the listing ID. Treat it as one path segment.
Preserve the configured base path. Encode query pairs once in order using the
profile's percent encoding, including `%20` for spaces. Send exactly what was
signed. Apply an optional bearer read key only to the intended signed endpoint.
Refuse redirects. Allow cancellation and bounded timeouts including time spent
waiting for a signer. A failed or expired signing attempt dispatches nothing.

Validate response identity, request binding, status, body and freshness against
the expected authority before trusting data or an error. Follow the registry
client's 300 second skew bound. Distinguish transport failure, failed proof,
malformed verified data and a verified service refusal. Never treat unverified
content as a trusted error. A verified 404 is distinct from a bad signature.
A verified 412 tells the caller to refresh the filter declaration. Never retry
with wider filters. The signed reads use the registry's existing rerun rule.
**Automatic exact retries (02 F2).** Only a verified 503 on a signed read
with body code `admission_unavailable` triggers another attempt. Let the SDK
keep request state rather than requiring each caller to reconstruct it.
Snapshot the endpoint, role, signer identity, audience, method, operation,
resource, request ID, original signing instant, headers carrying credentials,
query and body bytes. Reuse those inputs and obtain a new signature with
`created` read again from the protocol clock. A fresh reading can yield the
same second. Never generate a replacement request ID, move the origin, change
the target or silently switch signers.

The call has one finite `timeoutMs` including signing, dispatch, response and
retry waits. `maxRetries` counts extra attempts, separate from the first.
Use a default of one retry and a 30 second overall timeout. Reject negative
or fractional retry counts and nonpositive or nonintegral timeouts before
dispatch. Require both to be safe integers within the runtime's timer range.
Zero retries explicitly stops at the first eligible refusal. Before each
attempt, including immediately after signing, check cancellation and the
remaining budget. Cancel in-flight work on expiry and discard late results.
On exhaustion report the last verified refusal with the attempt count.
Report cancellation and deadline expiry distinctly. No implicit retry follows
a transport or proof failure, any other status or code, a malformed answer,
or a public descriptor request. Writes remain outside this stage.

### D5 — One npm package with separate entry points

The registry and identity modules share a version and one installation. Use
`@arkhai/scm` as the working package name, following the scope used by the
credits middleware. The intended consumer shape is illustrated below.

```ts
import { readDescriptor, RegistryClient } from "@arkhai/scm/registry"
import type { Signer } from "@arkhai/scm/identity"

const descriptor = await readDescriptor({ baseUrl })
const { name, principals } = await approveAuthority(descriptor)
const signer: Signer = applicationSigner
const registry = new RegistryClient({
  baseUrl, authority: name, principals, role: "service", signer,
  maxRetries: 1, timeoutMs: 30_000
})
const { data: spec } = await registry.getFilterSpec()
const { source, data: page } = await registry.listListings({
  limit: 50, offset: 0, filterSpecEtag: spec.etag
})
for (const item of page.items) {
  observe(source.authority, source.baseUrl, item)
}
```

**Source and configuration (02 F1).** The application supplies the approval
function, signer and observer. The standalone bootstrap function returns the
verified descriptor for inspection. A configured client requires an authority
name satisfying the descriptor's name rule and one or two distinct valid pins.
Reject missing, empty or malformed trust data, invalid roles and unsupported
identity schemes before calling a signer. Match the descriptor's semantic
checks as well as its schema, including uniqueness and scheme-specific
identifier syntax. A configured client's reads return
`{ source: { authority, baseUrl }, data }`. Derive source from the approved
configuration once the proof verifies. Keep it outside the wire data so a
seller's fields cannot override it. Preserve names such as
`data.total_after_filter` and `data.listing`. Expose typed errors and results
through the public exports. Keep the unverified transport internal.

**Wire inputs (02 F4).** Preserve existing API semantics. For example,
`listListings({})` omits status and selects open listings, whereas
`listListings({ status: "" })` sends `status=` and removes that restriction.
Accept filters as a map of wire strings. Send empty ordinary filter values
unchanged. The registry ignores them. Forward unknown names, strict overrides
and representable invalid values to the registry and report its verified
answer. Never drop a supplied filter, silently broaden a query or implement a
second vocabulary. A verified 400 for an unknown nonempty filter is a service
refusal. A stricter local policy would change what the same input means.

Model publisher identity as a pair. An absent optional argument or
`undefined` omits the parameter. Reject ambiguous input that cannot form the
typed request, including nulls, wrong JS types, an incomplete publisher pair,
duplicate reserved keys in the filters map or unsupported options. A string
holding the wrong domain value is still a string. Preserve explicit integer
pagination values and let the server decide their ranges. An omitted limit
and offset use the registry defaults. Send the ETag as the signed
`filter_spec_etag` parameter, including a supplied empty string. Omit the
`If-Match` header the handler intentionally refuses.

Return every published ID unchanged, even when it cannot be fetched separately.
For `getListing(id)` only, require a lossless single path segment and a valid
[identity resource](../../../kit/identity/src/market_identity/records.py).
Reject an empty, non-signable, oversized or path-changing ID locally with a
typed input error before signing or sending. For example, `a/b` splits the
path and `..` changes its meaning. Percent-encode an addressable ID once and
bind the original ID as the resource. Never rewrite a listing to make it fit.

Separate packages would require coordinating versions of the same protocol.
A global client would obscure which authority a caller selected. Separate
instances allow simultaneous registries with different credentials and trust.
Add a storefront export when it has operations to offer.

### D6 — Qualify Node.js first

Use the Node.js 22 environment already exercised by the
[TypeScript CI job](../../../.github/workflows/tests.yml) as the initial test
baseline. Ship JavaScript modules with TypeScript declarations. Prefer standard
byte arrays, URLs, cancellation and fetch interfaces. Keep runtime-specific
signing adapters, randomness and transport dependencies behind small interfaces.
A consumer can use its own signer and transport. CI exercises the default
Node.js path as well. A portability claim for Bun, browsers or edge workers
would require additional tests and deployment assumptions. Each runtime can
be qualified separately without requiring a change to the public operations.

**Clocks (02 F5).** Read protocol time in whole Unix seconds from one
process clock for request origin, every signature and response freshness,
including descriptor verification. Default to system time. The test harness
can supply the lane's current time through a clock adapter without a separate
registry. Read the adapter at each use. An unavailable configured clock fails
the call instead of falling back to wall time. Use a separate monotonic
elapsed-time source for timeouts so pausing or advancing lane time cannot
freeze or prematurely exhaust a call budget.

### D7 — Version the package and test the matching service revision

Use the repository's [package version policy](../../../docs/guidance/repository/package-versions.md).
One SDK version covers both exports. Before 1.0 a fix takes a patch and a new
public operation or incompatible change takes a minor bump. Compare against
the landing branch and record the SDK version and service revision tested
together. Consumers pin the tested pair and upgrade together. An intentional
break requires an explicit description, the applicable version changes, an
updated consuming example and passing checks. A versioned protocol still
requires a new identifier for incompatible semantics.

The release record at `marketplace-v0.5.0` includes the registry and Python
clients. It contains no TypeScript registry package. These four HTTP exchanges
retain their deployed forms and no stored state changes. No migration is needed.
Maintaining several API generations would expand the compatibility matrix
before a consumer needs that guarantee. Reassess the commitment at 1.0.

### D8 — Deliver a tested npm archive

Build and pack the SDK locally with locked dependencies. Record its digest,
package version and source revision with the validation evidence. Test the
actual archive in a clean Node.js project with no workspace paths or Python
runtime dependency. Install that same artifact for use. Keep archives and
test outputs out of source control.

Installing a repository checkout would test a source tree with development
dependencies. Publishing directly from CI would skip the repository's
[release controls](../../../docs/guidance/repository/published-packages.md).
Public distribution is separate work once a store and release process can
preserve the exact validated bytes. No public upload or release is part of
the acceptance test.

### D9 — Check compatibility at the source

Add `make test-typescript-sdk` to the root test aggregate and the matching
[CI matrix](../../../.github/workflows/tests.yml). Run it for functional
changes through local validation and on the existing CI triggers, including
changes outside the SDK directory. The suite must work without the change
workflow installed. A separate SDK-only path filter would miss server changes.

- Re-export and regenerate. Fail on drift. Check the supported OpenAPI projection
  and public TypeScript interface against the landing baseline even if generated
  files were updated. For the first addition establish the baseline and run
  negative cases on a modified copy. Distinguish a compatible addition from a
  removed field, narrower input, changed authority or retry rule. Enforce D7.
- Replay one data-driven trace in Python and TypeScript following the repository's
  [conformance guidance](../../../docs/guidance/repository/contract-conformance.md).
  Compare request binding, encoded query, verified bytes, acceptance and refusal
  outcomes. Include both supported identity schemes, changed bodies, wrong
  authority, wrong request, stale proof and missing proof. Verify each other's
  valid messages without requiring identical randomized signature bytes.
- Compile and execute a small consumer against the packed installation. Use local
  doubles for transport failures, cancellation, schema violations and credential
  boundaries. A deliberately misspelled total must fail type checking.
- In the [end-to-end pipeline](../../../.github/workflows/e2e.yml), exercise
  an installed archive against an isolated running registry with a known
  listing. Check the descriptor, declaration, filtered page, detail and signed
  refusal. Retain the tested revision and artifact digest for that run.
  A newly packed artifact needs its own installation proof. Local mock tests
  cannot demonstrate that a real authority accepts a signature.

**Git comparison (02 F6).** Resolve and record the base and tested commit
IDs once. For local uncommitted work record the tested tree too. Compare the
candidate to the committed contract and public exports at that base. Read
baseline files as data. This avoids maintaining a second snapshot store.
Choose the comparison as follows.

| Run | Baseline |
|---|---|
| Ordinary local test on a clean checkout at the selected landing branch tip (03 F3) | First parent of the tested commit |
| Local validation or manual dispatch of a change | Merge base of the tested revision and the specified landing branch, defaulting to dev |
| Pull request | The event's exact target commit, `pull_request.base.sha` |
| Push to dev or staging | The event's previous tip, `before` |

For an ordinary local `make test` or `make test-typescript-sdk` on the clean
landing branch at its tip, compare the last integration with its first parent.
Record both revisions and fail if the parent is unavailable. This keeps the
documented command usable after a merge without requiring a revision argument.
The exception applies only to this local case. Keep the existing triggers.

Fetch the needed history in the SDK job before comparison. Manual dispatch
on a landing tip must supply the earlier comparison revision if the default
would compare a committed revision with itself. Local edits on a branch tip
may compare the working tree to its committed base. Reject a missing, zero,
unresolvable or self-comparing baseline for a committed change. Never use
the current branch tip as a substitute for an unavailable event revision.
Allow initialization only when the resolved earlier tree contains no SDK.
A partial or unreadable baseline fails. Test all triggers, a regenerated
break, a real first addition and missing history. The SDK suite checks npm
version changes directly because the existing [version check](../../../scripts/check_version_bumps.py)
reads Python packages.

Use shared cases for endpoint aliases, repeated publications, verified
exact retries and refused inputs. Exercise the real lane with an injected
instant more than 300 seconds ahead of host time. Freeze that clock during
a local signer timeout and confirm that a late signature cannot send a request.

These checks establish SCM compatibility independently of downstream consumer
CI. Record the relevant jobs and evidence at validation. Leave publication out
of every job.

### D10 — Three reviewed rounds within the first change

Each round takes one implementation session followed by review. A round is a
review boundary within this change. Stage one can merge after its own validation
and closeout without any later change landing.

1. **Contract and package.** FastAPI descriptions, deterministic projection and
   generation, module structure and build. Check real response shapes and the
   generated types before relying on either.
2. **Identity and discovery.** Signer interface, verified transport and the four
   public reads. Prove protocol and consumer behavior with focused tests.
3. **Distribution and continuous checks.** Clean installation, compatibility
   checks, local and CI integration and the running-registry exercise. Prove
   the checks detect intentional regressions.

One round for everything would defer feedback on the contract. One change for
the entire SDK would delay adoption until seller administration was complete.
Separate follow-ups cover storefront discovery, negotiation and contact
exchange, then requests for quotes, then settlement and servicing, then remaining
seller and administrative operations. Each owns its own release-independent
acceptance. npm publication, Python migration and additional runtimes can
advance separately when ready.

## Open Questions

- When the first publication is prepared, confirm registry ownership of the npm
  name and the mechanism for promoting validated artifacts.
- When the request-for-quote stage starts, inventory the then-current routes and
  roles. The design of that stage follows the contract available at that time.
