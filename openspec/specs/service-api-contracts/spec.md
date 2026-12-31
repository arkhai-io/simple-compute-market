# Service API Contracts

## Purpose

This specification defines what each of this market's six services states of its API, and what is held to the statement: the one OpenAPI document a service ships, the two extensions saying how each operation is admitted and what its signature covers, the routes and classes a service takes from it, the generated clients and the one transport they sign and verify through, and the versions and checks that keep the document true. The tool that checks, generates and compares is [`openapi-build`](../openapi-build/spec.md); how a request is authenticated is [marketplace identity](../marketplace-identity/spec.md); the [architecture companion](architecture.md) explains why.

## Requirements

### Requirement: Each service has one complete API specification

Each of the registry, the compute provisioning service, the VM, bare-metal and API-credit storefronts and the API-credit service MUST ship one OpenAPI 3.1 document in its own package that describes every operation it serves, administrator, test-control and unsigned operations included. The service MUST answer `/openapi.json` with that whole document, operations it does not serve in its present configuration included, adding only a `servers` entry naming the root path the request arrived under, where there is one. The document itself MUST NOT state `servers`, and the build MUST refuse one that does. Pages that only document the API are not operations. A route two services serve is described in each one's document, and the descriptions need not agree.

#### Scenario: An implementer reads a service's API

- **WHEN** a caller requests `/openapi.json` from a running service
- **THEN** the answer is the document its package ships, holding every operation the service serves

#### Scenario: A service is deployed behind a gateway's prefix

- **WHEN** a storefront whose configured root path is `/storefront` is asked for `/openapi.json`
- **THEN** the answer is the document its package ships with `servers` naming `/storefront`, and nothing else differs

#### Scenario: A specification states an address

- **WHEN** a specification states `servers`
- **THEN** the build refuses it

#### Scenario: Two storefronts describe one route differently

- **WHEN** the VM and the bare-metal storefront's documents differ in a field of an operation both serve
- **THEN** no check fails for the difference, and each service is held to its own document

### Requirement: A specification declares how each operation is admitted

A specification MUST state its request and response signature profiles once, in `x-scm-service`, with the version of these extensions. Each operation MUST carry one `x-scm-operation` stating its access: `signed`; `public`, an unsigned request with a signed answer; or `unsigned`. A signed operation MUST state its signed operation name, every role it admits, its resource or `null`, and whether an exact retry is `rerun` or `recorded`; a public one states its signed operation name alone. The keys an operation asks for beside a signature MUST be OpenAPI security schemes, an empty alternative saying a gate may be off. An operation served only in some configurations MUST name its condition in `served_when`, one of those the document declares, each with a description, in `x-scm-service`; it MUST declare a 404 answer, and its description MUST state the condition. The build MUST refuse a condition no operation names. A missing, unknown or contradictory declaration MUST be refused by the build and at the service's startup. The API-credit service's declarations state how it admits a request when it has an identity; how it admits one without, [api-credits](../api-credits/spec.md) governs.

#### Scenario: A signed operation omits its retry rule

- **WHEN** a signed operation's declaration states no exact-retry resolution
- **THEN** the build refuses the specification, and a service given it refuses to start, naming the operation

#### Scenario: An operation names a condition nobody declared

- **WHEN** an operation's `served_when` is `rfq` and the document declares `rfqs` alone
- **THEN** the build refuses the specification, and a service given it refuses to start, naming the operation and the condition

#### Scenario: An operation is open to anyone

- **WHEN** a specification declares a storefront's listing read `unsigned`
- **THEN** the service answers it with no signature required, and a client expects no signature on its answer

#### Scenario: A read gate is off

- **WHEN** an operation's security offers a read key or nothing, and the registry's read gate is off
- **THEN** a correctly signed request with no key is answered, and with the gate on it is refused after its signature and role are admitted

### Requirement: A signed operation states its resource as a template

A signed operation that acts on one object MUST state its resource as a template of OpenAPI runtime expressions over the request's path, query and body, percent-encoding each value where it says so, and one that acts on none MUST state `null`. The service and every client, in any language, MUST derive the signed resource from that template and nothing else, by these rules:

- A value from the body MUST be a non-empty JSON string. A missing member, `null`, an empty string, a number, a boolean, an array and an object name no resource.
- A value from the path or the query MUST be its decoded text and MUST NOT be empty. A query name the template reads MUST appear once.
- Percent-encoding MUST encode the UTF-8 bytes of the value, every one but the ASCII letters and digits and `-`, `.`, `_` and `~`.
- The resource MUST be printable ASCII with no surrounding whitespace, of at most 1,024 characters.

A client MUST refuse a request that breaks a rule before signing it. A service MUST refuse one whose template cannot be filled, naming the field, as [marketplace-identity](../marketplace-identity/spec.md) refuses a request that cannot be bound. The rules MUST be recorded as shared examples covering each boundary, which the services and each language's client that signs reproduce.

#### Scenario: A resource is composed of two path values

- **WHEN** a client advances negotiation `n-7` of listing `l-3`, whose template is `{$request.path.listing_id}/{$request.path.neg_id}`
- **THEN** it signs the resource `l-3/n-7`, and the service admits the request under the same value

#### Scenario: A value holds the separator

- **WHEN** a template that percent-encodes its values binds the pool `a/b` beside the site `s`
- **THEN** the signed resource is `s/a%2Fb`, which no other pair of values produces

#### Scenario: The body names no such value

- **WHEN** a request's body omits the field its operation's template reads
- **THEN** the service answers 400 naming the field, and no handler runs

#### Scenario: The body's value is not text

- **WHEN** the body member a template reads is `null`, `""`, `5`, `true`, a list or an object
- **THEN** a client refuses the request before signing it, and a service that receives it from another sender answers 400 naming the field

#### Scenario: A query names a value twice

- **WHEN** a request's query holds two `pool_id` values and its operation's template reads `pool_id`
- **THEN** the service answers 400 naming `pool_id`, and no handler runs

#### Scenario: A value holds characters languages encode differently

- **WHEN** a template that percent-encodes its values binds the pool `gpu (east)` beside the site `s`
- **THEN** every client and the service derive `s/gpu%20%28east%29`

### Requirement: A service serves exactly the operations its specification declares

A service MUST build its routes from its specification when it starts, giving each operation the one handler named for its `operationId`. It MUST state whether each condition the specification declares holds, and MUST NOT serve an operation whose condition does not: a request for one MUST be answered as a request no operation serves. It MUST refuse to start, naming the operation, condition or path, over an operation with no handler, whether or not its condition holds, an operation given two handlers, a handler with no operation, a declared condition it does not state, a condition it states and the specification does not declare, two paths one request could match of which neither is the more literal, an operation served under a condition whose requests a less literal path would answer while the condition does not hold, or a route of its application the specification does not declare, the pages that only document the API excepted. A literal segment MUST decide before a parameter. Each segment of a path MUST be literal text or one parameter. A path MUST be declared without a trailing slash and served in that form alone. Every operation MUST be admitted by the admission core before its handler runs, from the one route table built from the specification, under the declaration of the route that serves the request, whatever root path the request arrived under. The API-credit service without an identity is the one exception, which [api-credits](../api-credits/spec.md) governs.

#### Scenario: A handler is left out

- **WHEN** a service's specification declares an operation its handlers do not name
- **THEN** the service refuses to start, naming the operation, and the test that builds its application fails in CI

#### Scenario: An operation's condition does not hold

- **WHEN** a client signs `POST /rfqs` to a registry whose condition `rfqs` does not hold
- **THEN** the registry answers the signed 404 `operation_not_served`, and no handler runs

#### Scenario: A service leaves a condition unstated

- **WHEN** a specification declares `injected-time` and the service's composition does not say whether it holds
- **THEN** the service refuses to start, naming `injected-time`

#### Scenario: A signed request arrives under a gateway's prefix

- **WHEN** a storefront configured with the root path `/storefront` receives, through its gateway, a signed request a caller sent to `/storefront/api/v1/admin/pool-overrides`
- **THEN** it is admitted and answered as the same request to a storefront with no root path

#### Scenario: A literal path and a parameter overlap

- **WHEN** a specification declares `/listings/search` and `/listings/{listing_id}` and a request names `/listings/search`
- **THEN** the first operation's handler answers

#### Scenario: Two templates cannot be ordered

- **WHEN** a specification declares `/a/{x}/c` and `/a/b/{y}` under one method
- **THEN** the service refuses to start, naming both paths

#### Scenario: A conditional path has a less literal neighbour

- **WHEN** a specification declares `/listings/recent` served when `recent` holds and `/listings/{listing_id}` under the same method and always served
- **THEN** the service refuses to start whether or not `recent` holds, naming both paths, since the second would answer the first's requests in place of a 404

#### Scenario: A route is added in code alone

- **WHEN** a service's application is given a route its specification does not declare
- **THEN** the service refuses to start, naming the route

#### Scenario: An open read and a signed write share a path

- **WHEN** a specification declares `GET` on a path unsigned and `POST` on the same path signed, and an unsigned `POST` arrives
- **THEN** it is refused, and its handler does not run

#### Scenario: A request adds a trailing slash

- **WHEN** a caller requests `/api/v1/pools/`
- **THEN** it is answered as a path no operation serves

### Requirement: A service's classes agree with its specification

The classes a handler takes and returns MUST be generated from the service's specification, or be hand-written classes the service's class mapping names for a schema. For each mapped class, a test MUST show that the class and the schema admit the same instances and refuse the same ones, and that what the class serializes satisfies the schema. A generated class MUST keep its schema's closed and null rules, as [openapi-build](../openapi-build/spec.md) requires, and a handler MUST treat a member the caller left out as left out, and never as a value sent.

#### Scenario: A mapped class gains a required field

- **WHEN** a hand-written class mapped to a schema is given a required field the schema does not name
- **THEN** the service's tests fail, naming the class and the field

#### Scenario: A caller leaves out an optional member

- **WHEN** a request to update a listing holds a new `oracle_address` and no `status`, which its schema lets a caller leave out
- **THEN** the listing's oracle address changes and its status does not

#### Scenario: A caller sends null for a member that may not be null

- **WHEN** the same request holds `"status": null`, and the schema does not admit null
- **THEN** the service refuses the request, naming `status`, and the listing is unchanged

#### Scenario: A caller sends a field a closed schema does not name

- **WHEN** a request's body holds a field its closed schema does not name
- **THEN** the service refuses the request, naming the field

### Requirement: A specification's version says when it breaks

Each specification MUST carry its own semantic version in `info.version`. A check MUST compare it with the same specification on the branch a change lands on and at the last release that ships one, and MUST fail, naming the operation, for an incompatible difference without the version an incompatible change takes. A change of an operation's access, signed name, roles, resource, security, retry rule or condition is an incompatible difference, whether it admits more callers or fewer.

#### Scenario: A required answer field is removed

- **WHEN** a change removes a required field from an answer, regenerates every client and leaves the version unchanged
- **THEN** the check fails, naming the operation and the field

#### Scenario: A role is added to an operation

- **WHEN** a change adds `buyer` to the roles of an administrator's operation and takes a patch version
- **THEN** the check fails, naming the operation and the role

#### Scenario: A conditional operation becomes always served

- **WHEN** a change removes `served_when` from the operation that sets a service's time and takes a patch version
- **THEN** the check fails, naming the operation and the condition

#### Scenario: No release holds the specification

- **WHEN** no released version ships the specification
- **THEN** the check compares with the landing branch alone, and says so

### Requirement: Answers are held to the specification

Tests that call a service over HTTP MUST hold each whole answer to its specification through one shared check: the status is declared, every required header is present, and the body satisfies its schema. Integration tests MUST call a service through its generated client. A request the client cannot build MAY be sent raw to show that it is refused, asserting the status and the error code. A test of the API-credit service without an identity calls it through a middleware's client that sends the shared key, since a generated client always signs, and MUST hold the status and the body of each answer to a request that mode admits to the specification.

#### Scenario: A handler answers a status nobody declared

- **WHEN** a handler answers 409 on an operation whose specification declares no 409
- **THEN** the test that received it fails, naming the operation and the status

#### Scenario: A page's total is lost

- **WHEN** a registry holding seventeen matches answers a page of ten without `total_after_filter`
- **THEN** the check fails, and it does not take the page's length for the total

### Requirement: Each service has one generated client

Each service MUST have one Python client class generated from its specification, with one method for each operation, named by its `operationId`, in an asynchronous and a synchronous form. A client package MUST NOT state an operation's method, path, signed name, roles or resource itself. It MAY extend the generated class with calls that use its methods. A client package MUST install no service, persistence or web-framework package.

#### Scenario: A specification gains an operation

- **WHEN** an operation is added to a service's specification and the clients are built
- **THEN** the service's client has a method of that name, with no client source edited

#### Scenario: A handler is renamed

- **WHEN** a service renames the function that handles an operation, and not the operation
- **THEN** the service refuses to start, naming the operation, and the specification, the client's method names and the signed bytes are unchanged

### Requirement: Generated clients sign and verify through one transport

A generated Python client MUST send a signed operation through the shared signing transport, which signs the operation and resource its specification declares and verifies the answer's status, headers and body under the marketplace profile before any class is built from it. The transport MUST take the principals it trusts as a set or as a function called for each request, MUST accept a request ID and origin from its caller for an exact retry, and MUST hand the signed request and the verified answer to a capture its caller supplies. The transport MUST reproduce the shared signed examples. For a request that asks the service to hold its answer for a stated time, a client MUST wait for the answer its usual time past the end of that hold, taking the specification's default where the request states none.

#### Scenario: An answer is altered on the way

- **WHEN** a listing read's body is changed after the registry signed it
- **THEN** the transport refuses it, and no class is built from its body

#### Scenario: A caller repeats a request whose answer was lost

- **WHEN** a caller sends an operation again under the same request ID and origin
- **THEN** the service resolves it as an exact retry of the first request

#### Scenario: A seller rotates its principal during a deal

- **WHEN** a buyer's client is given a function that returns the seller's current principals, and they change between two requests
- **THEN** the second request is addressed to, and its answer verified against, the current ones

#### Scenario: A service answers as a hold ends

- **WHEN** a client reads a storefront's events asking it to wait 30 seconds, and its own timeout is 30
- **THEN** the client still reads an answer given at the end of the 30 seconds

### Requirement: A client reports a refusal in one form

Every generated Python client MUST raise the same error type for a refusal, carrying the status, the verified body and its error code. For an answer it cannot verify, the error MUST carry the status and say whether the answer held no response authentication or a proof that failed, and MUST contain no part of the body, no header value and no credential.

#### Scenario: A gateway answers in the service's place

- **WHEN** a signed operation receives a 502 page with no response authentication
- **THEN** the client raises the shared error, stating 502 and that the answer was unauthenticated, and holding none of the page

#### Scenario: A service refuses a request

- **WHEN** a storefront answers a signed 409 with the code `request_in_progress`
- **THEN** the error carries 409, that code and the verified body

### Requirement: Generated code is built, never committed, and reused by digest

Generated classes and clients MUST NOT be committed. Each generated folder MUST carry the digest of everything that determines it — the specification, the generator's pinned version and settings, the class mapping and the build tool's own files that generate — and the digest of its own files. The build, environment setup and validation MUST compare them before anything uses the code: they reuse a folder whose digests match, and otherwise replace it from a cache under the same digest or by generating it. The wheel MUST carry the generated files.

#### Scenario: Nothing changed

- **WHEN** a build runs with every input unchanged
- **THEN** no generator starts and the folder is unchanged

#### Scenario: A specification is edited

- **WHEN** a specification changes and validation runs
- **THEN** its classes and client are replaced before any test imports them

#### Scenario: Generated code is edited by hand

- **WHEN** a generated file's bytes differ from the digest its folder records
- **THEN** the folder is replaced before it is used

### Requirement: No service image holds a code generator

A service MUST run from the wheels the build produced, which hold its specification and its generated classes. Its image MUST NOT hold a code generator or a runtime only a generator needs, and a service MUST NOT generate code. No service, client package or kit may depend on the [build tool](../openapi-build/spec.md), its tests included: each uses the files the tool writes.

#### Scenario: An image is built

- **WHEN** a service's image is built from the wheels
- **THEN** it holds neither the generators nor a Java runtime, and the service starts without either

#### Scenario: A service's tests declare the build tool

- **WHEN** a service's, a client package's or a kit's project declares `arkhai-openapi-build` in any dependency group, or a module of it imports `openapi_build`
- **THEN** a repository check fails, naming the project

### Requirement: Every specification yields a TypeScript client that compiles

CI MUST generate a TypeScript client from every specification and compile it under strict type checking.

#### Scenario: A specification uses a form TypeScript cannot express

- **WHEN** a change to a specification makes its TypeScript client fail to compile
- **THEN** CI fails, naming the specification
