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

One caller can read the descriptor without a signing key. A caller with an
approved endpoint and authority can start directly with the other three methods.
Results identify the source registry so a caller combining results retains
authority and listing ID together. Selection, deduplication across authorities,
polling and purchase decisions stay with the caller.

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
selects the endpoint, allowed authority principals, role, signer and optional
read credential. It decides whether to act. A signer supplies its public
identity and signs the prepared bytes, synchronously or asynchronously. A
remote key service can implement that interface without exporting a key.
The SDK never asks for the private key, manages account login or selects a
user's authority. Neither a credential vault nor handing every consumer the
entire signing protocol fits this boundary.

The public descriptor call carries a fresh request identity and no signature,
account credential or bearer key. For first contact, validate the descriptor
shape, check the base URL against the requested registry and verify the answer
against the advertised principals. This proves possession only. The application
must approve the authority before signed reads. With a configured trust set,
verify against that set and reject silent replacement. A failed bootstrap
cannot establish trust.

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
The SDK introduces no automatic retry policy for writes.

### D5 — One npm package with separate entry points

The registry and identity modules share a version and one installation. Use
`@arkhai/scm` as the working package name, following the scope used by the
credits middleware. The intended consumer shape is illustrated below.

```ts
import { readDescriptor, RegistryClient } from "@arkhai/scm/registry"
import type { Signer } from "@arkhai/scm/identity"

const descriptor = await readDescriptor({ baseUrl })
const principals = await approveAuthority(descriptor)
const signer: Signer = applicationSigner
const registry = new RegistryClient({ baseUrl, principals, role: "service", signer })
const spec = await registry.getFilterSpec()
const page = await registry.listListings({ limit: 50, offset: 0, filterSpecEtag: spec.etag })
if (page.items.length) await registry.getListing(page.items[0].listing_id)
```

The application supplies the approval function and signer. Expose typed results
and errors through public exports. Preserve wire field names in data, including
`total_after_filter`. A caller can pass an optional publisher identity as a
pair and additional declared filters without constructing signed URLs.
Reject collisions with reserved parameters. Send the ETag as the signed
`filter_spec_etag` parameter. The server exposes `If-Match` in its handler
to refuse it, so the consumer API must omit it. Expose explicit page bounds
and preserve all filters across calls. Do not expose an unverified generated
transport as a public shortcut.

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
