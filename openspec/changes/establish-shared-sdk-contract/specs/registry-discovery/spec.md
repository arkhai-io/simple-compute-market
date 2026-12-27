## ADDED Requirements

### Requirement: Discovery clients share a checked contract

SCM SHALL expose one language-independent description of registry discovery
authored in OpenAPI and shared by server and client generators. It SHALL
cover the descriptor, filter
specification, listing search and listing detail. SCM SHALL check this
description against the service and supply common protocol examples that
client packages can exercise independently. Each example SHALL state a
result's expected provenance as the registry authority and the source URL it
was read from, without prescribing a client's result shape or merging results,
and SHALL trace each input of the four reads to the exact request a client
sends and the verified answer it receives, leaving errors of a host language's
own types to that language. A generated client operation SHALL enter one
operation-aware protocol transport with the operation and resource its
declaration names, never with a path the transport interprets, and SHALL
convert no response to a model before its raw status, headers and body are
verified; the descriptor read SHALL enter it as an explicit unsigned public
bootstrap.

#### Scenario: A partial page contains fewer listings than the total

- **WHEN** a registry returns ten listings out of seventeen matches
- **THEN** the shared contract check requires the response to report seventeen in `total_after_filter`
- **AND** the check fails if a new description omits that field or silently substitutes the page length

#### Scenario: Two registries publish the same listing

- **WHEN** two independent registry authorities return the same listing identifier in the shared examples
- **THEN** the examples retain both publications and identify the authority and the source URL that supplied each one

#### Scenario: One authority answers on two endpoints

- **WHEN** two configured endpoints of one registry authority return the same listing identifier in the shared examples
- **THEN** each expected result names the same authority and its own source URL
- **AND** a publisher field named `source` alters neither value

#### Scenario: A listing search keeps the released meaning of its inputs

- **WHEN** the shared examples search listings with status omitted, status empty, an empty filter value, an unknown filter name, a `strict.` override of an unknown filter, or a filter-spec ETag that is empty
- **THEN** each example names the exact query string sent and the verified answer: open listings for an omitted status, no status restriction for an empty one, the empty filter ignored, a verified 400 for either unknown name, and the ETag sent as the signed `filter_spec_etag` parameter with no `If-Match` header

#### Scenario: An input that cannot form the request is refused before signing

- **WHEN** the shared examples supply an incomplete publisher pair, a reserved key among the filters, or a listing identifier for detail that is not one lossless path segment
- **THEN** the expected outcome is a refusal before any request is signed or sent
- **AND** a listing search still returns every published identifier unchanged, including one that cannot be fetched separately

#### Scenario: A generated client receives an unverifiable answer

- **WHEN** a generated listing read receives a response whose signature or binding does not verify
- **THEN** the transport refuses it before any model is built from its body

#### Scenario: Authentication information disappears

- **WHEN** a signed read loses its exact retry rule or names a resource absent from its path
- **THEN** the shared check rejects the input before it can become a client or server binding

#### Scenario: A generator silently changes data

- **WHEN** a regenerated client introduces a null retention field in an RFQ-disabled descriptor or drops a registry-specific listing field
- **THEN** the shared examples expose the difference from the original verified response

#### Scenario: The registry migrates one route at a time

- **WHEN** a test application serves the existing registry routes with the four discovery routes substituted by their generated declarations, with RFQs enabled and with them disabled
- **THEN** each request meets one admission path and the normal inventory check passes
- **AND** signed successes and refusals agree with the unchanged service

### Requirement: Each discovery operation declares its identity and admission once

Each operation of the shared contract SHALL keep its released OpenAPI `operationId` where one was served, or take its stable protocol name where none was, and SHALL record its exact signed operation name separately. Each SHALL map to one stable public method per client language, and a generator SHALL refuse two operations whose method names collide after name conversion. Each operation SHALL carry one `x-scm-operation` declaration naming its signed operation, access mode, permitted roles, audience, resource parameter or its explicit absence, credential rules and exact retry policy, and SHALL defer the signed bytes and their verification to the `marketplace-identity` request profile it names by version. A declaration that is missing, conflicting, or carries an unknown policy or extension version SHALL be refused before any binding is generated. Read-key enforcement SHALL be declared apart from role checks, as a named credential policy the server's native code enforces and no generated adapter enforces again, and the server SHALL decide admission whatever checks a client performs. The descriptor SHALL be declared public, needing no signature, role or read key whatever the registry's read gate; the filter specification, listing search and listing detail SHALL be declared signed, admitting the read roles, and SHALL name the read-key policy, which asks any active read- or write-scoped key while the read gate is on and nothing while it is off. Admission SHALL keep the released order: the signature, audience and resource, then the role, then the read-key policy. Wherever generated and existing route declarations coexist, each request SHALL meet exactly one admission path, and an application in which two routes would match one method and path SHALL be refused before it serves a request.

#### Scenario: A listing detail binds its listing

- **WHEN** the declaration for `listing.get` is read
- **THEN** it binds `listing_id` as the resource, and the declaration for `listing.list` binds no resource

#### Scenario: A read gate is on

- **WHEN** a registry's read gate is on and a client reads the descriptor unsigned and keyless, then sends a correctly signed listing search with no key
- **THEN** the descriptor is answered, and the search is refused by the read-key policy after its signature and role are admitted
- **AND** with the read gate off the same search is answered, while an unsigned one is refused in either setting

#### Scenario: A declaration is incomplete

- **WHEN** an operation's `x-scm-operation` omits its retry policy, or names an extension version the generator does not know
- **THEN** generation is refused and no binding is written

#### Scenario: Two method names collide

- **WHEN** two operations convert to the same public method name in one client language
- **THEN** generation for that language is refused

#### Scenario: A client skips its own checks

- **WHEN** a client sends a listing read without the role or read key its declaration requires
- **THEN** the registry refuses it under the declaration, whatever the client checked

#### Scenario: A route is declared twice

- **WHEN** a generated route declaration and an existing one would both admit the same request
- **THEN** the application is refused before it serves a request, naming the method and path

### Requirement: Stable bindings and explicit coverage

SCM SHALL classify each public operation by client coverage and preserve published identifiers independently of server handler names. Every supported binding SHALL be reproducible from the same pinned input.

#### Scenario: An implementation changes name

- **WHEN** a handler is renamed without a contract change
- **THEN** regeneration preserves the public operation ID, signed name and native method names

#### Scenario: A new optional route appears

- **WHEN** an optional public route is missing from the coverage inventory
- **THEN** the inventory check fails until its delivery status is recorded for each supported binding
- **AND** marking the operation pending does not expose a method prematurely

#### Scenario: Regeneration masks a break

- **WHEN** a candidate removes a required result field and refreshes all bindings without an approved migration
- **THEN** the comparison with the released baseline still fails
