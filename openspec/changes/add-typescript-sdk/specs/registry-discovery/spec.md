## ADDED Requirements

### Requirement: A Node.js consumer can install registry discovery independently

The TypeScript SDK MUST provide one versioned npm archive with registry and
identity entry points, JavaScript modules and TypeScript declarations. A Node.js
consumer MUST be able to use descriptor, filter, listing page and listing detail
reads without a source checkout, Python installation or public package release.

#### Scenario: A clean consumer installs an archive

- **WHEN** a clean Node.js project installs the tested archive
- **THEN** its TypeScript program compiles using the public types and executes the four registry operations without importing internal files
- **AND** the tested package version, archive digest and service revision are identifiable

### Requirement: Every configured result identifies its approved source

A configured client MUST require a stable authority name, trusted principals
and a base URL before signed reads. It MUST return the approved authority and
source URL separately from verified payload data. It MUST preserve all
publications and leave aggregation to the application.

#### Scenario: A caller already knows the registry

- **WHEN** the caller supplies valid approved endpoints, authority names and principals
- **THEN** each client can read directly without a descriptor round trip
- **AND** missing authority names, empty or duplicate pins and malformed credentials are rejected before signing

#### Scenario: Endpoint aliases carry the same publication

- **WHEN** two approved URLs of one authority serve the same listing ID
- **THEN** each result has the same stable authority and its own source URL
- **AND** a publisher field named `source` cannot alter either value

#### Scenario: Registries have independent authority

- **WHEN** two configured clients read listings with the same ID from different registries
- **THEN** each result retains its source authority and neither client sends the other registry's credentials

### Requirement: Registry discovery bindings follow the served contract

Supported operations MUST be generated from the registry's FastAPI OpenAPI
description. Generation MUST retain the public or signed access mode, operation,
roles, resource binding and exact retry behavior applicable to each route.
The documented envelopes MUST match what the registry serves and preserve
domain-defined data. The SDK MUST check the stable fields at runtime.

#### Scenario: A registry serves an additional listing field

- **WHEN** a verified response has the required metadata and an additional domain-specific field
- **THEN** the SDK preserves that field, publication evidence and updates in both page and detail reads

#### Scenario: An integer exceeds the JavaScript safe range

- **WHEN** a verified listing contains nested integers `42`, `9007199254740993` and `-9007199254740993` and the string `"9007199254740993"`
- **THEN** the installed SDK returns a number for 42 and exact bigint values for the other integers on both page and detail reads
- **AND** the values agree with Python's decoded wire values and the string remains a string

#### Scenario: A signed success contradicts the request or page

- **WHEN** a verified detail returns a different listing ID, a page count differs from the length of its items or the filtered total is smaller than the count
- **THEN** the SDK returns a response format error identifying the inconsistency without retrying or returning a successful result

#### Scenario: The requested offset is past the last match

- **WHEN** a verified page at offset twenty has no items, count zero and filtered total thirteen
- **THEN** the SDK returns the empty page and preserves the total of thirteen

#### Scenario: A response has a missing or malformed required field

- **WHEN** an authenticated success omits a required envelope field or supplies an invalid count
- **THEN** the consumer receives a response format error and no successful page

#### Scenario: Optional capabilities change

- **WHEN** the registry is composed with or without request-for-quote routes
- **THEN** the four discovery operations retain the same generated contract
- **AND** enabling an extra route does not silently expose a new public client method

### Requirement: Descriptor bootstrap preserves the caller's authority decision

A bootstrap read MUST use a fresh public request identity without caller signing
or credentials. The client MUST check the advertised base URL and the response
proof against the advertised principals. Only the caller can authorize a new
trust set. A configured client MUST verify against its configured authority.

#### Scenario: A consumer discovers an authority

- **WHEN** the requested URL matches and the descriptor's proof verifies for this request
- **THEN** the caller can inspect the descriptor without a signing key
- **AND** discovery alone does not authorize a subsequent signed operation

#### Scenario: A descriptor attempts to replace trust

- **WHEN** the descriptor names another base URL, contradicts the approved authority name or fails verification against the configured principals
- **THEN** the client refuses the descriptor and keeps the original authority

### Requirement: Discovery uses verified HTTPS by default

The SDK MUST enforce the endpoint scheme before dispatch through any transport.
It MUST verify HTTPS certificates and allow plain HTTP only by explicit opt-in
for local development or tests. The exception MUST retain all identity,
endpoint and response verification rules.

#### Scenario: An application injects a transport

- **WHEN** the application uses a plain HTTP bootstrap URL without the local override or supplies an unsupported scheme
- **THEN** the SDK refuses the request before invoking the transport

#### Scenario: A local test explicitly enables HTTP

- **WHEN** the harness enables plain HTTP and the descriptor response has an invalid proof or a mismatched base URL
- **THEN** the SDK still refuses the descriptor
- **AND** the same option cannot disable certificate checks on HTTPS

### Requirement: The SDK signs discovery requests and verifies every answer

The SDK MUST accept an application-supplied signer and use the existing version
3 profile for filter, page and detail reads. The client MUST bind the admitted
role, signer, audience, operation, resource where applicable and exact request
content. It MUST verify the response against the request and trusted registry
before exposing success or a service refusal. It MUST refuse redirects.

#### Scenario: An external signer signs a read

- **WHEN** a buyer, seller or service supplies an asynchronous signer and an optional registry read key
- **THEN** the SDK requests a signature over the prepared bytes without acquiring a private key
- **AND** only the selected registry receives the signed request and applicable read key

#### Scenario: Signing fails or the call expires

- **WHEN** signing fails, the caller cancels or the deadline expires before dispatch
- **THEN** the SDK sends no request, even if a pending signer subsequently returns

#### Scenario: The registry returns a verified refusal

- **WHEN** a signed detail response for the requested listing and trusted registry verifies with status 404
- **THEN** the SDK reports the verified refusal distinctly from a transport or verification failure

#### Scenario: The answer cannot be authenticated

- **WHEN** the proof is absent, stale, signed by the wrong party, bound to another request or inconsistent with the status or body
- **THEN** the SDK reports a verification failure without exposing the content as a trusted result or service error

### Requirement: Exact retries preserve one signed read

Only a verified HTTP 503 with code `admission_unavailable` on a signed read
MUST trigger automatic retry while the configured attempt and time budgets
remain. The SDK MUST reuse the exact request with a refreshed signature.
Cancellation or exhaustion MUST stop all further dispatches. The default
allows one retry within one 30 second overall deadline.

#### Scenario: The registry cannot admit the first attempt

- **WHEN** the first response is a verified 503 with code `admission_unavailable`
- **THEN** the SDK re-signs using the current protocol time and the same request ID, origin, principal, role, audience, operation, method, resource, target, query, credentials and body
- **AND** it verifies the second response against that request

#### Scenario: The budget runs out

- **WHEN** the configured number of additional attempts has been used and the last verified refusal is still eligible
- **THEN** the client reports the refusal with the attempt count and sends nothing further
- **AND** a zero retry budget allows only the original attempt

#### Scenario: The caller cancels during a retry

- **WHEN** the caller cancels or the overall deadline expires while a retry is being signed
- **THEN** the SDK reports cancellation or timeout and discards any late signature

#### Scenario: A response is ineligible

- **WHEN** the answer has a different code or status, lacks a valid proof, is malformed or belongs to public bootstrap
- **THEN** the SDK makes no automatic retry
- **AND** a transport failure alone never authorizes another attempt

### Requirement: Simulated time cannot stall a deadline

The SDK MUST use one injectable clock for signing, request origin and proof
freshness, defaulting to system time. Timeouts MUST use monotonic elapsed
time independently of that clock.

#### Scenario: A running registry and client share lane time

- **WHEN** the lane advances both parties more than 300 seconds ahead of wall time
- **THEN** a correctly signed discovery request succeeds and its response verifies at lane time

#### Scenario: The protocol clock is frozen

- **WHEN** the signer waits longer than the elapsed time budget while simulated time is paused
- **THEN** the call times out without dispatch, even after the signer completes

### Requirement: Discovery retains filter semantics and result counts

The SDK MUST expose the served listing shape, filter vocabulary and ETag.
It MUST encode the selected filters, publisher pair, status and pagination
parameters in the signed query without allowing a dynamic filter to override
a reserved parameter. It MUST preserve the page's `items`, `count` and
`total_after_filter` and the detail response's listing.

#### Scenario: Omitted and empty strings have different meanings

- **WHEN** status is omitted
- **THEN** the registry applies its default open status
- **WHEN** status is the empty string
- **THEN** the SDK signs and sends `status=` so the registry removes that restriction
- **AND** an ordinary empty filter is transmitted unchanged and ignored by the registry

#### Scenario: The registry decides which filters it knows

- **WHEN** a caller supplies an unknown nonempty dynamic filter
- **THEN** the SDK transmits it and reports the registry's verified refusal
- **AND** it never drops the filter or reissues a broader query

#### Scenario: An input cannot form the typed request

- **WHEN** a filter value is an object, a parameter is supplied twice through a reserved name or the publisher identity lacks one member
- **THEN** the SDK returns a typed local input error before signing or sending

#### Scenario: A listing ID cannot identify one signed resource

- **WHEN** a page includes a published ID containing a slash or a character the identity profile cannot sign
- **THEN** the page retains that listing and its original ID
- **AND** a detail lookup for it returns a typed local input error without signing or sending

#### Scenario: A caller retrieves a partial page

- **WHEN** the registry returns one item and a filtered total of thirteen
- **THEN** the caller receives count one and total thirteen and can request the next offset with the same filters
- **AND** a detail read binds the chosen listing ID as the signed resource

#### Scenario: The filter vocabulary changes

- **WHEN** a caller supplies the previously returned ETag
- **THEN** the SDK sends it as `filter_spec_etag` in the exact query it signed, without an `If-Match` header
- **AND** a verified 412 is reported to the caller without retrying under changed or removed filters

### Requirement: SDK compatibility is checked in the repository

Local functional validation and CI MUST run the same SDK suite, including
regeneration, breaking change detection, shared Python and TypeScript protocol
examples and clean installation. The end-to-end pipeline MUST exercise the
installed package against a running registry. A breaking change MUST be
identified, versioned and verified with a matching client before acceptance.

#### Scenario: Implementations disagree about an exchange

- **WHEN** the same shared example yields a different request binding or proof decision in Python and TypeScript
- **THEN** the common suite fails and identifies the example

#### Scenario: The package reaches a real registry

- **WHEN** the isolated end-to-end scenario runs
- **THEN** the installed consumer verifies discovery, a filtered page, a matching detail and a signed refusal from that registry
- **AND** the results identify the tested revision and archive digest

### Requirement: Compatibility uses an identified Git baseline

The compatibility suite MUST compare the tested interface with a resolved
earlier Git tree and record both revisions and any locally tested tree.
It MUST fail on unavailable history. Initialization MUST require positive
evidence that the baseline predates the SDK.

#### Scenario: A developer runs the ordinary test command on a clean landing branch

- **WHEN** a local test runs at the clean tip of the selected landing branch without an explicit baseline
- **THEN** it records and compares the tested revision and its first parent, including for a merge commit
- **AND** it fails if that parent is unavailable

#### Scenario: Local and manually dispatched change validation

- **WHEN** a change is tested on a local feature branch or by manual dispatch
- **THEN** the check resolves the merge base against the specified landing branch, defaulting to dev
- **AND** a committed self-comparison fails unless an explicit earlier baseline is supplied

#### Scenario: A pull request or push triggers validation

- **WHEN** the SDK job runs for a pull request
- **THEN** it compares against the event's target commit
- **WHEN** the SDK job runs for a push to dev or staging
- **THEN** it compares against the event's pre-push tip even if the branch has moved

#### Scenario: Missing history is distinguishable from first installation

- **WHEN** the required revision is zero or unavailable, or its SDK baseline is incomplete
- **THEN** the check fails
- **WHEN** the resolved earlier tree genuinely contains no SDK
- **THEN** the first addition establishes its interface and exercises breaking change detection on a modified copy

#### Scenario: A field is renamed and bindings have been regenerated

- **WHEN** a supported response loses `total_after_filter` and generated files agree with the edited schema
- **THEN** comparison with the accepted interface still identifies the break
- **AND** regeneration alone cannot satisfy the compatibility check
