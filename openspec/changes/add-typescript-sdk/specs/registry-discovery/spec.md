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

- **WHEN** the descriptor names another base URL or the response fails verification against the configured authority
- **THEN** the client refuses the descriptor and keeps the original authority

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

### Requirement: Discovery retains filter semantics and result counts

The SDK MUST expose the served listing shape, filter vocabulary and ETag.
It MUST encode the selected filters, publisher pair, status and pagination
parameters in the signed query without allowing a dynamic filter to override
a reserved parameter. It MUST preserve the page's `items`, `count` and
`total_after_filter` and the detail response's listing.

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

#### Scenario: A field is renamed and bindings have been regenerated

- **WHEN** a supported response loses `total_after_filter` and generated files agree with the edited schema
- **THEN** comparison with the accepted interface still identifies the break
- **AND** regeneration alone cannot satisfy the compatibility check

#### Scenario: Implementations disagree about an exchange

- **WHEN** the same shared example yields a different request binding or proof decision in Python and TypeScript
- **THEN** the common suite fails and identifies the example

#### Scenario: The package reaches a real registry

- **WHEN** the isolated end-to-end scenario runs
- **THEN** the installed consumer verifies discovery, a filtered page, a matching detail and a signed refusal from that registry
- **AND** the results identify the tested revision and archive digest
