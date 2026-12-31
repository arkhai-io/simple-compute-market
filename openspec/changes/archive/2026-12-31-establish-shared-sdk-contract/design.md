# One API specification per service, with controllers and clients generated from it

## Context

Six services answer 320 operations: provisioning 110, the VM storefront 56, the
bare-metal storefront 51, the registry 44, the API-credit service 32 and its storefront
27. Nothing states any of these APIs completely in a form another language can read.

- **A route is stated several times.** The server declares it, the client restates it,
  and buyers write some of it a third time over `core_buyer`'s own transport. The
  declarations have five row types.
- **Copies have drifted.** A registry page of ten listings out of seventeen reports
  `total_after_filter: 17`, and the Python page adapter reads `total` and loses it. A
  production buyer sends a selection-only opening in a spelling the typed client does
  not. No test noticed either.
- **Admission has two forms.** Provisioning and the API-credit service check a request
  against a route table before the application runs. The registry, the storefronts and
  deal-servicing check inside each route, and need a fallback and a startup inventory to
  cover what no route runs.
- **Seven hand-written client packages** (about 12,500 lines) hold what a generator can
  write, and exist in Python alone.

The operations by how they admit: 282 signed, 6 more signed pool-override routes that
bind a composite resource, 1 public (the registry's descriptor, unsigned request and
signed answer) and 31 unsigned (14 behind the registry's administrator key, 17 open to
anyone). Of the signed ones, 187 re-run an exact retry and 95 answer it from the record;
109 act on no single object, 144 bind one path parameter, and the rest bind a body field
or a value composed of several. Splitting the pool-override read (D11) on the two compute
storefronts makes the specifications' total 322.

Two things vary with a service's configuration. Thirty-three operations are served in some
configurations alone (D22), and the API-credit service without an identity checks a shared
key, or admits anyone where none is set (D23).

An earlier design, D1 to D7, covered the registry's four discovery reads: a contract bundle
under `sdk/`, generated test bindings and a coverage inventory. The triage of what it built
widened the change, and D8 to D24 replace it whole. The reviews and the ledger still cite
D1 to D7 by number, and Git history holds them. What was built of it and this design does not
use is deleted.

The registry has since been converted under D8 to D24, as round 1 (D18). The triage of its
review returned the change to design for two things, which D25 to D32 settle: the build's
half, some 1,400 lines under `scripts/` that name little of this marketplace, becomes a tool
other repositories can use; and generated classes keep two rules of a schema that the
generator loses.

## Decisions

### D8 — Request and response classes are generated from the specification, and a hand-written class can stand in

A service's handlers take and return classes generated from its specification by
`datamodel-code-generator`. A hand-written class can stand in for any schema, named in the
service's class mapping by its import path. A test holds each mapped class and its schema
together: what one admits, refuses and serializes, the other does.

```toml
# the registry's class mapping
[classes]
ListingRecord = "market_core.publications.ListingRecord"
```

The mapping is the list of what is still written by hand. A service converts with many
rows, and a row goes when its class has no behaviour a schema cannot state. A generated
class refuses an unknown field where its schema is closed, and tells a member left out from
one that is null (D27).

Rejected: generating every class at once, since some carry validation shared with code
that reads no HTTP; and keeping every class by hand, which leaves the specification a
second statement.

### D9 — A service builds its routes from its packaged specification when it starts

A handler has its operation's name, its `operationId`, and a service says which modules hold
its handlers and nothing else about a route:

```python
HANDLERS = handlers_named(SPECIFICATION, negotiation_routes, settlement_routes)
```

An operation's handler is the function of its name that one of the modules defines, not one it
imports. A map of names to functions would state each pair a second time. A component that
builds its handlers around collaborators it is given, as a route kit's factory does, still
contributes a map, from the same names.

A reader in `kit/authenticated-requests` loads the specification shipped in the service's
wheel, builds the admission core's route table and registers each route with its handler.
It is ordinary JSON reading: on a synthetic specification of 112 operations and 600 KB,
parsing took 2 ms and adding the routes 6 ms, without building the admission rules, which
were not written.

- **No code generator runs in a service or ships in its image.** Generated classes are
  made by the build and packaged in the wheel (D13).
- **Startup refuses a mismatch**: an operation with no handler, a handler with no
  operation, a declaration that is incomplete or of an unknown version, a condition the
  service does not answer (D22), or two paths whose order cannot be decided. CI builds each
  service's application, so each refusal is met there first.
- **Every service uses the route-table form.** The per-route form, the unmatched-request
  fallback and the startup inventory retire. A request no operation matches is answered as
  [marketplace-identity](../../../specs/marketplace-identity/spec.md) requires. The API-credit
  service without an identity is the one exception (D23).
- **One match decides the route and its admission.** The core binds a request by the route
  the application matched, and does not match the path again. Today's table matches the raw
  path, which holds a gateway's prefix where the server is given one, as the storefronts'
  `gateway.root_path` gives it. Under uvicorn with the prefix `/x`, the admission kit's own
  test service answered a signed request 200 in the per-route form and 404
  `operation_not_served` in the table's.
- **The table's unsigned routes are named by method and path.** By path alone, as the core
  marks them today, an open read would open a signed write on the same path.
- **A literal segment decides before a parameter**, as OpenAPI says. Two templates neither
  of which is the more literal are refused. None of the six services has such a pair.
- **A path has one form, without a trailing slash.** Five of provisioning's paths, nine
  operations, are declared with one: `/hosts/`, `/hosts/{host}/vms/`, `/jobs/`, `/pools/`
  and `/relays/`. The slash form stops being served.
- `/openapi.json` answers the whole specification, naming a gateway's prefix where there is
  one (D24). The documentation pages are not operations and are declared nowhere.
- Where a specification cannot say something, the service's code does: that setting an
  injected clock is exempt from request freshness is decided by whether the clock is
  injected.

Rejected:

- **Generating the controllers with the stock server templates.** Under the earlier design the
  generated application could not be imported with two of the registry's patterns, gave
  handlers no request, and lost unknown fields.
- **Generating a route file at build time.** It keeps routing off the specification at
  runtime, but needs a generator of our own, and the image would hold the same facts
  twice.
- **Keeping hand-written routes, tested against the specification**, which leaves two
  statements of each route.

### D10 — Each service has one complete specification, shipped in its own package

A service's specification describes every operation it serves, in one OpenAPI 3.1 JSON
document inside its Python package. Services that serve the same route each describe it.
The copies may differ, and nothing compares them: that the services work together is what
the end-to-end tests prove.

Two results follow:

- No contracts package is created for the specifications.
- Routes a kit provides to several services, the site authority's and the deal lifecycle's
  among them, keep that kit's hand-written classes permanently. Each service's
  specification is mapped to them (D8) and tested against them.

Rejected: one specification per capability in a contracts package, assembled per service.
A shared route is written once, but every service's API is then spread over several
documents that an implementer must assemble.

### D11 — Two OpenAPI extensions state how requests are signed and admitted

The document states its profiles once:

```json
"x-scm-service": {
  "version": "1",
  "request_profile": "arkhai.market-request-signature.v3",
  "response_profile": "arkhai.market-response-signature.v3"
}
```

Each operation states its own admission:

```json
"post": {
  "operationId": "advance_negotiation",
  "x-scm-operation": {
    "access": "signed",
    "signed_operation": "advance_negotiation",
    "roles": ["seller"],
    "resource": {"value": "{$request.path.listing_id}/{$request.path.neg_id}"},
    "exact_retry": "recorded"
  }
}
```

| Field | Value |
|---|---|
| `access` | `signed`; `public`, an unsigned request with a signed answer; or `unsigned`, neither signed |
| `signed_operation` | The operation name the signature covers. Absent from an `unsigned` operation |
| `roles` | Every role admitted, the administrator's included |
| `resource` | `null`, or a template of OpenAPI runtime expressions: `{$request.path.x}`, `{$request.query.x}`, `{$request.body#/a/b}`. `"percent_encode": true` encodes each value, for one composed of parts that may hold a `/`. What a value may be is below |
| `exact_retry` | `rerun` or `recorded`, on a `signed` operation |
| `served_when` | Optional: the condition under which the operation is served, one the document declares (D22) |

- **A resource is made of non-empty text, and anything else is refused.** Every language
  must derive the same bytes, so the rules leave no value to a language's own conversion:
  - a body value is a non-empty JSON string. A missing member, `null`, `""`, a number, a
    boolean, an array and an object are refused;
  - a path or query value is its decoded text, not empty, and a query name the template
    reads appears once;
  - `percent_encode` encodes the value's UTF-8 bytes, all but the letters, the digits and
    `-`, `.`, `_`, `~`. That is what `quote(value, safe="")` does today. JavaScript's
    `encodeURIComponent` leaves `!`, `*`, `'`, `(` and `)` as they are, and a pool's name
    may hold any of them;
  - the finished resource is one the profile can carry: printable ASCII with no space at
    either end, at most 1,024 characters.

  A client refuses before it signs, and a service answers 400 naming the field. One
  function in `kit/identity` applies the rules for the services and the Python clients
  alike, held to one file of examples covering each boundary, which a client in another
  language is held to as well.
- **Keys are OpenAPI `security`.** `admin_key`, `read_key`, `write_key` and
  `account_certificate` are security schemes; alternatives are separate entries, and `{}`
  among them says a gate may be off. A service's code enforces them, and a specification
  never turns one on.
- **The audience is not declared.** A core has one signer, so a service's audience is
  always its own principals.
- **`operationId` is the public method name**, in snake case, taking the names today's
  clients use. The triage of the earlier design had put a method name in the
  extension beside an `operationId` FastAPI had made from a handler's name.
- **One method and path is one operation.** The single pool-override read shares
  `GET /api/v1/admin/pool-overrides` with the list today, told apart by its query. It
  becomes `GET /api/v1/admin/pool-overrides/entry?site_id=…&pool_id=…&offering_mode=…`.
- An unknown field, value or version is refused, by the build and at startup.

Rejected: naming the profiles, the audience and a credential policy on each operation,
which repeats one value 320 times; and naming a resource by a function in service code,
which a client in another language cannot read. Also rejected: a text form for every kind of
value, which would need one spelling of a number across languages, where a TypeScript client
already loses digits above 2^53, and which no operation needs, since each binds its body's
value as a non-empty string today.

### D12 — Generated clients replace the seven client packages

Every service has one client class, with one method per operation, sync and async. OpenAPI
Generator 7.29.0 writes it from stock templates, for every language, so there is one
generator's behaviour to learn.

| Client | Package | Takes over from |
|---|---|---|
| Registry | `core/registry-client` | itself; it keeps the query compiler |
| Provisioning | `provisioning/compute/client` | itself, and the resource-pool, site and VM operator clients |
| VM storefront | `domains/vms/storefront-client` | the storefront and deal-lifecycle clients |
| Bare-metal storefront | `domains/bare_metal/storefront-client` | the same |
| API-credit storefront | `domains/apicredits/storefront-client` | the storefront client |
| API-credit service | `domains/apicredits/service-client` | the site client |

`signed_client(...)` builds one with signing attached. Signing is a transport beneath the
generated class: an `httpx` transport in Python, `fetchApi` in TypeScript. It is the only
layer this repository writes per language, and it is held to shared signed examples such as
`market_v3.json`, which `kit/identity` ships in `market_identity.fixtures` with a loader, as
it does the signed resource's.

The two forms, the signing and the refusal error (D20) are what a Python client owes. Of
TypeScript this change proves only that each specification yields a client that compiles
(D15); what such a client owes beyond the rules of a signed resource (D11) is settled by
`generate-typescript-clients`.

A package may subclass its generated class where a caller needs more than the
specification says. The storefront clients keep `settle_evm` and `settle_agreement` that
way, two named forms of one operation. About 740 lines of helpers that call no route move
to the packages that own their subjects.

`credits_client.py`, in the API-credit domain package, calls the API-credit service
itself. Its route calls move to that service's client, which always signs. The storefront's
shared-key path to that service goes with them: `credits.admin_key` and
`credits.admin_key_file` retire, and the storefront refuses to start without
`credits.expected_authorities`, naming it.

The API-credit middleware's small Python, TypeScript and Rust clients stay hand-written
and are tested against the API-credit service's specification: their paths, bodies and the
answers they read. The TypeScript and Rust ones do not sign, so their signatures are not
checked.

What was tried: a stock Python client of the storefront, with a signing transport, sent a
signed `negotiate_new` that the real admission core admitted; its exact retry was answered
from the record with one dispatch, and a tampered answer was refused. Large integers and
unknown fields were kept. A required field that is null-able, when missing, reads as null:
accepted, since the answer check (D16) catches it in tests. The TypeScript client compiled
under `--strict`.

Rejected: `openapi-python-client`, whose operations are functions in modules and which
would be a second generator beside TypeScript's; and leaving today's packages beside
generated ones, which keeps every route stated twice.

### D13 — The build produces generated code, which is never committed and is reused by digest

Generated folders are ignored by Git. Each holds a stamp, packaged with it:

```json
{"inputs": "sha256:9f2c…", "output": "sha256:41ab…"}
```

- **`inputs`** covers the specification, the pinned generator's version, its settings, the
  class mapping and the build tool's own files that generate (D25). It is computed from those
  files, never written by hand.
- When `inputs` matches, nothing runs. Otherwise the folder is filled from a per-user
  cache keyed by that digest, or generated.
- **`output`** covers the generated files, so a hand edit is detected and replaced.
- `make dist`, environment setup and validation check the stamp first, so tests never run
  on stale code.

Only a machine that builds wheels needs the generator and its Java runtime, a pinned
download of about 190 MB that is then cached.

The wheels must carry files Git ignores, which Hatchling omits unless the wheel target
lists them as `artifacts`. The packaging rule that nothing beside `packages` configures
the wheel is amended to admit that one entry for generated code.

Rejected: committing it, about 150,000 lines of Python that every change of a
specification would rewrite in review; and generating it in every build, which costs Java
and time when nothing has changed.

### D14 — One change converts all six services, each in one step

The six services convert in this change, the bare-metal storefront as fully as the rest:
the change that would delete it, `unify-vm-and-bare-metal-storefronts`, has no date, and a
service left between two forms is maintained in both.

For each service:

1. Write its specification from the application as it stands.
2. Compare the two on every admission field: access, signed name, roles, resource and
   retry; and the condition each is served under (D22), by reading the application's routes
   in every configuration that changes them. Run the service's tests with the answer check
   (D16). Both come before any route
   changes; afterwards the comparison would be circular.
3. Switch every route in one commit. The service then requires pydantic 2.14, and each handler
   that reads a member a caller may leave out is checked (D27).
4. Generate its client, move its callers, and delete what it replaces.

There is no runtime switch. Rolling back is deploying the previous version, which is safe
because no stored state changes. Signed messages are unchanged, so an old client works
against a converted service, except on the paths this design changes (D9, D11), whose old
client is corrected in the same commit. That is what lets services and their callers move
at different times.

Rejected: a change per service or group of services; and serving both forms behind a flag,
which doubles what every test must cover.

### D15 — What this change takes from its neighbours, and what follows it

- **`contract-driven-authenticated-routing` and `site-route-contracts` are absorbed
  whole** and retired. D9 gives every authority one admission form, and D8 and D10 settle
  what `kit/site`'s routes and classes are.
- **From `kit-owned-storefront-shell`**: declaring the storefronts' routes and building
  them from the declaration. Its shared table disappears, since each storefront has its own
  specification. It keeps the kit's route services, the contracts carve-out, the
  convergence of behaviour and the listing controls.
- **From `buyers-use-the-storefront-client`**: production buyers move onto the generated
  clients, `core_buyer`'s own transport is deleted, and the tests bound to it are
  rewritten. It keeps the four buyer behaviours of its D9 and what remains of its open
  questions.
- **From `sign-multi-language-credits-middleware`**: nothing.
- **From `complete-service-identity-lifecycle`**: the storefront's shared-key path (D12). It
  keeps the removal of the API-credit service's shared-key mode and the Python middleware's,
  and with them deletes D9's exception (D23).
- **`generate-typescript-clients` follows this change.** It owns the TypeScript signing
  transport, its tests against running services, and shipping the packages. The clients it
  ships are one more output table of the build tool's settings (D25). Here, CI
  generates and compiles a TypeScript client from every specification, so a specification
  that language cannot use is refused as it is written.

Moving the buyers changes two things they send, both toward what every storefront already
serves: an opening carries its settlement selection beside the proposal, the member the
request names; and a buyer whose policy rejects sends `exit`, since the route admits no
`reject`. API credits' `chain_name` stays, stated in that storefront's own specification.

### D16 — Specifications are versioned, compared across versions, and held to real answers

- **Version.** Each specification has its own, in `info.version`, starting at `0.1.0`. Its
  package's version would change with every internal fix and regenerate the clients for
  nothing. Before 1.0.0 an incompatible revision takes a minor version and no
  compatibility path
  ([`versioning.md`](../../../../docs/guidance/engineering/versioning.md#before-100)).
- **Digest.** Computed from the document when wanted. It is recorded in no manifest.
- **Comparison.** CI compares each specification with the same one on `dev` and at the last
  release's tag, read from Git, and refuses a break with no minor version. A change of any
  admission field, the condition an operation is served under included (D22), is reported by
  name; admitting more callers is a break as admitting fewer
  is. `marketplace-v0.5.0`, the newest release tag, holds no specification, so there is
  none to compare with until the next release.
- **oasdiff compares, and little is written here.** The build tool (D25) runs it and judges
  the rest of what is plain OpenAPI, where oasdiff is silent or judges otherwise than this
  repository does. Where oasdiff judges a value whole in a body and only in part where a
  specification states it, as it does a parameter's list and an answer's header, the two
  documents are restated for it rather than the comparison written again. This repository's
  rules module compares the two extensions, which no such tool knows.
- **Answers.** One check holds a whole answer to its specification: a declared status, each
  required header, and the body. It sits in the test connection, beneath the generated
  client and beneath a raw request alike, and the end-to-end scenarios use it. A request
  no client can build stays raw, is labelled a rejection test, and asserts the status and
  code alone.
- **The key-issuance contract folds into the registry's specification.** Its separate
  OpenAPI document and its list of served versions go. Its recorded cases stay, one file for
  each version, and are checked against the registry's specification. The specification's
  paths and those files say what is served: the tests replay every cases file the package
  carries, and a case naming an operation the specification does not declare fails, so a
  version cannot lose its routes while its cases remain. A breaking version still takes a
  path and a cases file of its own beside the earlier one. The separate document and the
  list are in no release, and no consumer outside the repository is known.

Rejected: captured release answers, which the earlier design kept and its triage deleted; and a
second key-issuance document, or a list of its versions, held equal by a test.

### D17 — Rules and examples live in the specification

- A rule about one operation is in that operation's description, the condition it is served
  under among them (D22), since a generated client shows no extension field.
- An example body is written once, in `components.examples`.
- One `examples.json` beside a specification holds what OpenAPI cannot express: a request
  repeated, two registries answering with one listing ID, the inputs refused before
  signing.
- The [`service-api-contracts`](specs/service-api-contracts/spec.md) capability's companion
  explains the extensions, the order in which a service checks a request, versioning, and
  what identifies a publication across marketplaces.

The order the registry checks in is the released one: the signature, the operation and
resource, the audience, freshness; the role, then a certificate the request carries; the
request ID; the key; the operation's own inputs.

Rejected: a README beside each specification, which repeats it and can disagree with it.

### D18 — Implementation cadence: three rounds

**Round 1 proved the shared parts on one service, the registry**, and is built and reviewed:
the extensions and their reader, generation with its stamp and cache, the signing kit, the
answer check, the compatibility comparison and the TypeScript compile; then the registry's
specification, its switch, its client and its callers. It deleted what the earlier design
had built, but for the route reader in its coverage script, which D14's comparison uses.

The registry is the service because it has nearly every kind of access: signed, public,
administrator, read and write keys, and account certificates. It also has operations under
two conditions (D22), RFQs and injected time.

**Round 2 is the build tool, in one session** (D25 to D32), in the two steps D28 gives: the
code moves into `tools/openapi-build` with the registry's generated output unchanged; then the
generator keeps the closed and null rules, and the registry moves to pydantic 2.14 and loses
eight hand-written classes.

**Round 3 converts the other five services**, in an order that lets each stand on
what is done: the API-credit service, with its mode without an identity (D23), and
storefront, with the credits buyer and the shared buyer loop's calls; provisioning, its
client and the storefront code that calls it; the VM storefront and its buyer; the
bare-metal storefront, its buyer and provisioning's calls to storefronts. It ends by
deleting the old shared clients and `core_buyer`'s transport. It takes one or two sessions for
each service with its client and callers, and one for the retirements. A service finishes, with
its suites passing, before the next begins, so the round can be stopped between services. Each
check runs in CI from the session that adds it.

Rejected: one round for the shared parts and every service, which would build five services on
parts nobody had reviewed; the tool reviewed with those services (D28); and a round for each
service or pair, whose reviews cost more than they would catch once the pattern is proven.

### D19 — Shared code states the calls it needs, and each application supplies them

Code that serves several markets cannot import one market's client. It declares the calls
it makes, and each buyer or storefront passes them from its own client:

```python
class StorefrontCalls(Protocol):          # in core_buyer
    def negotiate_new(self, body: dict, *, request_id: str) -> dict: ...
    def negotiate_continue(self, negotiation_id: str, body: dict, *, request_id: str) -> dict: ...
    def settle_escrow(self, escrow_uid: str, body: dict, *, request_id: str) -> dict: ...
    def settle_status(self, escrow_uid: str) -> dict: ...
```

| Shared code | Calls it states | Supplied by |
|---|---|---|
| `core_buyer` | open, continue, settle, settle status | each market's buyer |
| `kit/capacity-publication` | reserve, commit, release, truncate and activate a lease, subscribe, snapshot | each storefront, from the provisioning client or the API-credit service's |
| `kit/contact-exchange` | start, read and end an introduction | the VM and bare-metal buyers |
| `kit/deal-lifecycle-buyer` | commit, hint, end delivery, read | the VM and bare-metal buyers |

`kit/pool-overrides` and `domains/compute/delivery` use a client only through objects they
are given, and take the shared refusal error in place of the site client's.

**The provisioning service uses the VM storefront's client for both compute storefronts.**
It makes four calls to the one storefront it is configured with: capacity released, lease
ended, health and system status. A test checks the four requests, and the answers read from
them, against both storefronts' specifications.

Rejected: a client for "a storefront" in general, whose specification would belong to no
service (D10); and a provisioning setting naming the storefront's kind, which every
deployment would have to fill in and which one compute storefront makes pointless. That
setting is revisited if the four operations come to differ between the storefronts.

### D20 — Where the code lives, and what the signing kit does

| What | Where |
|---|---|
| A specification, its class mapping and its `examples.json` | Its service's Python package |
| Reading a specification, building routes and the route table | `kit/authenticated-requests` |
| Checking, generating, comparing and compiling from a specification (D25) | `tools/openapi-build`, run by the build alone |
| Which services it builds, and with which outputs | `openapi-build.toml`, at the repository's root |
| This repository's own rules of a specification, and its comparison of the extensions (D25) | `kit/authenticated-requests`, as the module the settings name |
| The helper holding a mapped class to its schema (D8, D26) | `kit/authenticated-requests`, shipped as test fixtures |
| Deriving a signed resource from its template (D11), and its examples | `kit/identity`, which `kit/authenticated-requests` and `kit/signed-http` both use |
| Signing for Python clients, `signed_client`'s transport and the refusal error | A new kit, `kit/signed-http` |
| The answer check (D16) | `kit/signed-http`, shipped as test fixtures: it wraps an `httpx` transport, and the services' suites, the clients' and the end-to-end harness all use it |
| Clients | The packages of D12 |

`kit/identity` is not the place for the transport: everything that signs or verifies would
then install an HTTP library. The architecture check's client allowlist gains
`kit/signed-http`, the one internal package a client needs beyond what it may use today.

The signing kit:

- signs the operation and resource the specification declares for the request, and never
  reads them from a path of its own;
- verifies an answer's status, headers and body before a class is built from it;
- takes the principals it trusts as a set or as a function returning one, called for each
  request, since a buyer resolves its seller's principals each time;
- takes a request ID and origin from its caller, through the generated methods' per-call
  headers, so an exact retry repeats the identity of the request it repeats. The templates
  accept such headers in Python and TypeScript. In Python this has been run: a header given
  to one call reached the transport on that request and on no other;
- hands the signed request and the verified answer to a capture its caller supplies, which
  buyers keep as evidence;
- raises one error for a refusal, carrying the status, the verified body and its code. For
  an answer it cannot verify, the error says whether the answer carried no authentication
  or a proof that failed, and holds no body, header value or credential. This takes over
  what `name-unverifiable-responses` gave `core_buyer`, with its tests.

### D21 — The guidance is rewritten around specifications and generated code

The owner settled six principles, each with the layer that holds it:

| Principle | Layer |
|---|---|
| A service's API specification is its only API contract: everything else about the API is generated from it or tested against it | engineering |
| Generated code comes from the build, is never committed, and is reused until one of its inputs changes | engineering |
| A code generator runs in the build and never ships in an image | engineering |
| A service uses what a generator writes and depends on no generator or build tool, its tests included | engineering |
| A build may assume its machine has Python | repository |
| Each service owns its whole specification: copies of a shared route may differ, and the end-to-end tests prove the services work together | repository |

The first changes how the guidance structures contracts and model classes, so it is a
rewrite and no added sentence:

- `docs/guidance/engineering/implementation.md`, "Route contracts and their HTTP binding",
  gives the capability that owns a route its contract, its wire models and its client. It
  becomes: the service's specification is the contract, classes and clients are generated
  from it, and a service's own code is its handlers and the route services beneath them.
  The diagram beside it is redrawn.
- `generated-code.md`, in `docs/guidance/engineering/`, is new, under a new `generated-code`
  tag: what is generated and what is written, inputs and digests, reuse, hand edits, where a
  generator runs, and that no service depends on one.
- `docs/guidance/repository/python-version.md` says the build may assume Python.
- `docs/guidance/engineering/packaging-hatchling.md` admits the one `artifacts` entry (D13).
- `docs/guidance/repository/production-code.md`, `package-layers.md` and
  `package-versions.md` follow: where each piece lives here, what a client package may
  depend on, and that a specification is a versioned contract.
- What the testing files say of typed clients and contract fixtures is brought to generated
  clients and the answer check.
- `docs/guidance/engineering/integration-tests.md`, "Sync and async client parity", asks each
  service's unit suite to compare its client's two forms. For a generated client the
  generator's own tests compare every form's whole signature once, over a sample service, since
  one generator writes them all; the service's unit suite compares the pairs its client
  package writes by hand.

Guidance is promoted at closeout, when the code it describes exists.

Rejected: leaving the shared layer as it is and declaring this repository's exceptions to
it. The principles hold in any repository, and the exceptions would contradict the rule
they except.

### D22 — The specification says when an operation is served, by a condition it declares

Thirty-three operations are served in some configurations alone:

| Operations | Condition | Required when it does not hold |
|---|---|---|
| The registry's 14 under `/rfqs` | `REGISTRY_RFQS_ENABLED` is on | A signed 404 `operation_not_served` ([buyer-compute-rfqs](../../../specs/buyer-compute-rfqs/spec.md)) |
| Each service's setting of its time, 6 in all | The process runs on injected time | No such route ([injected-time](../../../specs/injected-time/spec.md#requirement-an-instances-time-is-changed-only-under-injected-time)) |
| Provisioning's 13 under `/test` | Its mock profile is active | No such route |

Each specification declares its own conditions, and an operation names the one it is served
under:

```json
"x-scm-service": {
  "version": "1",
  "conditions": {
    "rfqs": "The registry offers RFQs.",
    "injected-time": "The service runs on injected time."
  }
}
```

```json
"x-scm-operation": {"access": "signed", "signed_operation": "rfq.create", "served_when": "rfqs"}
```

The service says which hold as it builds its routes:

```python
conditions={"rfqs": settings.rfqs_enabled, "injected-time": time_is_injected}
```

- **An operation whose condition does not hold is in neither the routes nor the admission
  table.** Its request is answered as one no operation serves: the signed 404 where the
  request states an identity, the framework's own 404 where it states none, as today.
- **A forgotten condition refuses startup.** The service answers every declared condition and
  no other, each true or false, so an omission cannot serve the operation that sets the
  clock. A handler is still required for every operation.
- **The build refuses** an operation naming an undeclared condition, a condition no operation
  names, and a conditional operation that declares no 404.
- **A client has the method whatever the condition**, and reports the 404 as any refusal. A
  buyer's RFQ command still reads the registry's descriptor first.
- **Tests give the conditions when they build the application**, in place of mounting routers
  on it afterwards.
- **`/openapi.json` answers the whole document**, operations that are not served included.
  Today it leaves them out. The registry's descriptor and a service's status say what an
  instance offers.

Rejected:

- **A fixed list of conditions in the shared kit.** The kit would name the registry's RFQs and
  provisioning's mock profile, and each new condition would need a release of it and a new
  version of the extension, since a reader refuses a value it does not know.
- **A list in the service's code.** The specification would say it in prose nothing checks,
  and an operation that became always served would pass the comparison (D16).
- **Serving the route always, its handler refusing.** It breaks the injected-time requirement,
  and an unsigned caller would be answered by admission in place of the 404.
- **Leaving unserved operations out of `/openapi.json`.** The served document would differ
  from the packaged one.

### D23 — The API-credit service keeps its mode without an identity until its middlewares sign

The API-credit service signs only with a credential and at least one trusted principal.
Without either it takes a shared secret, `X-Admin-Key`, from every caller, or admits anyone
where no key is set. `marketplace-v0.5.0` ships that mode. The TypeScript and Rust middlewares
send the shared key alone, so they work in no other.

It stays, as the one exception to D9's admission:

- the service builds the same routes from the same specification in both modes, conditions
  (D22) included. Without an identity it installs no admission core and keeps today's key
  check;
- the specification's declarations describe the signed mode, and its introduction states the
  other in prose: when it applies, the header it takes, what is open with a key set and with
  none, and that its answers are unsigned. Two operations declared open to anyone,
  `/api/v1/system/health` and `/api/v1/system/version`, take the key in this mode, as they
  do today;
- a test sends requests from the Python middleware's client, in its shared-key form, to a
  service composed without an identity, and holds the answers to the specification's statuses
  and bodies. No generated client can make such a request, since each one signs, and no test
  sends one through the key check today;
- `complete-service-identity-lifecycle` removes the mode, and these exceptions with it, after
  `sign-multi-language-credits-middleware`.

A storefront cannot sell from a service in this mode that holds its quota, which is the
default deployment. Its site client signs every read and refuses an unsigned answer: a signed
quota read sent to a service holding a shared key and no identity was answered an unsigned
401. So the default deployment loses nothing when the storefront's credits client always
signs (D12). A storefront whose quota another site holds must give its credits service an
identity.

The vLLM seller cookbook configures the shared key throughout, and names no capacity site,
which its storefront requires. It is rewritten here for a service with an identity.

Rejected:

- **Removing the mode in this change.** Two middlewares would have no service to call until
  three more changes land. The mode's removal here is revisited if nobody is known to run
  either.
- **Stating the shared key as an alternative on each signed operation.** `signed` would no
  longer mean signed, and generated clients would have to accept unsigned answers, for a mode
  that is to be removed.
- **Declaring the mode once, in `x-scm-service`.** A program could then discover it, but no
  client would use it: generated clients always sign, and the middlewares' own clients know
  the header. The shared reader and the version comparison would carry a field for one service,
  due to be deleted with the mode. This is revisited if a new client is to be written for the
  mode before it goes.

### D24 — `/openapi.json` names a gateway's prefix, and a packaged specification names no address

Where a request reaches a service under a root path, the answer to `/openapi.json` adds it:

```json
"servers": [{"url": "/storefront"}]
```

`kit/authenticated-requests` adds it from the request's root path, however the deployment set
it. Nothing else in the answer differs from the packaged document. A reader of a document with
no `servers` takes its paths to start at `/`, which behind a prefix is wrong, and the
documentation page would call the wrong address.

The build refuses a specification that states `servers`, since an address belongs to a
deployment.

The registry, the VM and the API-credit storefronts add the prefix today, by code this change
deletes. The framework does not do it for them: given a document of the service's own, the
FastAPI versions the registry and the storefronts lock add nothing, and the later ones the
API-credit and provisioning services lock do. The kit's answer names the prefix once under
either.

Rejected: answering the packaged document unchanged.

### D25 — One settings file at a repository's root tells the tool what to build

The build's half of this design — checking a specification, generating classes and clients,
comparing versions and compiling the TypeScript client — is a standalone component,
`tools/openapi-build`, which names nothing of this marketplace. A repository supplies its
particulars in `openapi-build.toml`. This repository's, in round 2:

```toml
[compare]
branch = "dev"
release-tags = "marketplace-v{version}"

[rules]
module = "market_authenticated_requests.specification_rules"

[[services]]
name = "registry"
specification = "core/registry/src/core_registry/openapi.json"

[services.python-classes]
folder  = "core/registry/src/core_registry/generated"
mapping = "core/registry/src/core_registry/api-classes.toml"

[services.python-client]
folder = "core/registry-client/src/registry_client/generated"

[[test-clients]]
name = "shelf"
specification = "kit/authenticated-requests/src/market_authenticated_requests/fixtures/openapi.json"

[test-clients.python-client]
folder = "kit/signed-http/tests/shelf_client/generated"
```

A repository whose one service is written in TypeScript states less:

```toml
[compare]
branch = "main"
release-tags = "v{version}"

[[services]]
name = "orders"
specification = "services/orders/openapi.json"
```

- **A service names its specification, then its outputs by language.** Each output is a table,
  and another kind of output is another table. An older tool refuses one it does not know, as
  it does any unknown key, naming it.
- **`[[test-clients]]` are generated and nothing else.** A fixture's specification is neither
  checked nor compared.
- **A consumer's own rules are a module it names.** It has two functions: `problems(document)`,
  what is wrong with one specification, and `differences(old, new)`, what differs
  incompatibly between two. Each gives a list of sentences, which the tool reports beside its
  own. The module is optional, and generation never loads it. The tool imports it from the
  environment it runs in, where the consumer installed it (D31).
- **A generated package's import path is read from the tree**: from the output folder up
  through each parent that is a Python package. No folder name, such as `src`, is assumed.
- **The landing branch is looked for locally and on every remote the checkout has**, and the
  newest common commit is the one compared with.
- **One reader of the file serves everyone.** This repository's checks that skip generated
  folders read it through the tool's, which needs the standard library alone.

What each side judges:

| The tool | This repository's rules module |
|---|---|
| OpenAPI validity, method names and their collisions | The two extensions (D11, D22), through the services' own reader |
| A mapping that names no schema | A specification that states `servers` (D24) |
| Breaking changes of paths, methods, keys, parameters and bodies | Changes of profile, access, signed name, roles, resource, retry and condition |

The module sits in `kit/authenticated-requests`, beside the reader it uses. The kit imports
nothing of the tool.

Rejected: a list of services in the tool, which would couple it to one repository; command-line
arguments for each service, which every caller would repeat; and a Python configuration object,
which would make each consumer write a program.

### D26 — A service uses what the tool writes, and depends on the tool nowhere

No service, client package or kit imports the tool or installs it, in its tests either. What
they share with it is files: the specification it reads and the folders it writes. A service
may be written in another language, and its container is assumed to hold nothing of the build.
A repository check refuses a project of any of them that declares or imports the tool.

So the helper that holds a hand-written class to its schema (D8) stays in
`kit/authenticated-requests`, and the answer check in `kit/signed-http` (D20): both are for
services and clients written in Python.

Rejected:

- **Moving that helper into the tool**, which every Python service's tests would then install.
- **Writing the agreement cases as data for each service to replay in its own language.** A
  trial did it from the schema alone. It found every class of the kit's deliberately wrong
  ones, and missed two length limits a class had and its schema did not state, which the
  helper finds. It is an open question, below, until an adopting repository shows what would
  be useful.

### D27 — A generated class keeps its schema's closed and null rules, and reads an omitted member as `MISSING`

The generator loses two rules a schema states: a closed one's refusal of an unknown field, and
the difference between a member left out and one that is null. The tool restores both:

- it marks each open schema open on its own copy of the specification, in place of
  `--extra-fields allow`, so a schema stating `additionalProperties: false` stays closed;
- it runs the generator with `--use-missing-sentinel`, written for pydantic 2.14, where
  the sentinel is stable.

For a member that may be left out and may not be null:

| Body | Without the sentinel | With it |
|---|---|---|
| `{}` | `None`, written back as `null` | `MISSING`, written back as nothing |
| `{"status": null}` | admitted | refused |

```python
if body.status is not MISSING:
    listing.status = body.status
```

- **All six services require pydantic 2.14 or later.** Copies of the four that lock an earlier
  one relocked to 2.14.4 without conflict. The generated clients do not use the sentinel, so a
  buyer needs nothing new.
- **`MISSING` is true in a condition, and has no length.** Each handler reading a member that may
  be left out is checked as its service converts, with a test that leaves the member out. In
  the registry two needed an edit.
- **Eight of the registry's twelve hand-written classes go**: `ListingCandidate`,
  `ListingUpdate`, `RfqDeadlineMove`, `RfqClose`, `RfqAction`, `RfqRetentionShown`,
  `RfqResponseDisclosed` and `RfqSelectionDisclosed`. In a trial each generated class agreed
  with its schema. With the eight deleted, the registry's SQLite integration tests gave the same
  result as before.
- The tool always writes this form. A setting to turn it off waits for a consumer that needs it.

Rejected:

- **Marking open schemas alone**, with no change of pydantic. It restores the first rule, and six
  of the eight classes agree. `--strict-nullable` does not restore the second: a request with
  a member that may be left out and not null would need a hand-written class in every service,
  and one forgotten would admit a null with nothing reporting it.
- **A check that lists such schemas with no hand-written class**, which keeps all eight and
  adds more with each service.
- **The sentinel in requests alone.** Requests and answers share nested schemas, so the tool
  would write two sets of classes.
- **pydantic 2.12**, where the sentinel is experimental and imported from another place.

This is revisited if a Python service in an adopting repository cannot move to pydantic 2.14.

### D28 — The tool has a round and a review of its own, before the other five services

The tool, this repository's move onto it and the registry's update are built and reviewed
before any of the five services starts (D18). Its settings, its commands and the classes it
writes are new, and what is wrong with them is found while one service uses them.

It is built in two steps. The first moves the code and changes no output: the registry's
generated classes and client are byte for byte what they were, stamps aside. The second is
D27's, so any difference in the output after it is D27's.

Rejected: the tool as the first section of the last round, reviewed beside 276 operations and
three buyers; and the tool as a change of its own. The code it is made from exists on this
branch alone, and that change would have to land while this one waited.

### D29 — The tool is `openapi-build`, one command with five subcommands

Its distribution is `arkhai-openapi-build` and its import `openapi_build`.

| Command | Does |
|---|---|
| `openapi-build check` | Refuses a specification that is invalid, or that no client can be made from |
| `openapi-build generate [--within <folder>]` | Makes the generated folders current |
| `openapi-build compare [--base <branch>]` | Refuses an incompatible difference without the version it takes |
| `openapi-build compile-typescript` | Refuses a specification whose TypeScript client does not compile |
| `openapi-build install` | Fetches and verifies the generator and its Java runtime |

Each reads `openapi-build.toml` in the working directory, or the file `--settings` names. They
are an interface other repositories run
([`cross-repository.md`](../../../../docs/guidance/engineering/cross-repository.md#a-repository-offers-its-consumers-commands-not-internals)):
on success one line beginning `OK:` on standard output, and everything else on standard error.

An `operationId` is in snake case, and the tool refuses any other: its check that two
operations do not give a client one method rests on that. The README states it, and it is an
open question for an adopter used to another case.

Rejected: a program for each check, as `scripts/` has now, which gives a consumer five
interfaces to follow.

### D30 — The tool pins the programs it runs, and its version moves with them

The component ships, as package data, the pins of OpenAPI Generator, its Java runtime,
oasdiff and TypeScript, each by digest, and the locked project of
`datamodel-code-generator`. It ships the settings it gives them too. Moving a pin is a new
version of the tool. Node, and `uv` for Python classes, are the machine's.

Rejected: pins in each consumer's settings. The settings passed and the restatements made for
each program hold for the version they were tried with, and most combinations would be
untried.

### D31 — It runs here from this checkout's source, and elsewhere from its published wheel

- **`generate` and `install` need Python's standard library alone** and run from source under
  plain `python3`, as `drawio-svg` does, so nothing is built before the wheels that need
  generated code. A structure test holds them to it. With every folder current, generation
  needs no network. The tool requires Python 3.11, the first whose standard library reads its
  settings file.
- **`check` and `compare` import the rules module from the environment they run in.** Whoever
  runs them installs it there. The tool installs no module and looks for none in a folder, so
  `.dist` is known to this repository's Make targets alone.
- **Here that is the tool's own locked environment**, to which the Make target adds the rules
  module's wheel and its dependencies from `.dist`. `make compare-api-specifications` therefore
  builds those wheels first.
- **It follows the conventions of `build-inventory`.** It is a standalone component with its own
  `LICENSE`, version and README, and its own Makefile builds its wheel. It is no release
  component, no root target builds it into `.dist`, and this repository names no store for it and
  has no target that pushes it. The owner publishes the wheel to a public store, outside this
  repository, whenever a version is ready.
- **Another repository takes the published wheel, pinned by version and SHA-256**
  ([`cross-repository.md`](../../../../docs/guidance/engineering/cross-repository.md#another-repositorys-artifacts-are-vendored-by-one-target)),
  so its CI needs no checkout of this one. One with rules of its own installs their package
  beside the tool, in an environment its own lock fixes:

  ```toml
  # build-checks/pyproject.toml, in the other repository
  [project]
  name = "build-checks"
  version = "0"
  requires-python = ">=3.11"
  dependencies = ["arkhai-openapi-build", "shop-rules"]

  [tool.uv]
  package = false
  ```

  ```
  uv run --locked --project build-checks openapi-build check
  ```

- **Generation comes before an image is built** and is never a step of a Dockerfile.

Rejected:

- **A setting naming a folder of wheels**, from which the tool would install the rules module. The
  tool would make a Python environment on each run and choose the versions of all the module
  needs, so one checkout could pass one day and fail the next, unless the settings named a lock
  too. Each CI job would also have to fill the folder first. This is revisited if an adopting
  repository cannot keep a small locked Python project for its build.
- **Making it a release component**, which would hold its fixes to the marketplace's releases.
- **Publishing it to PyPI now**, which fixes its interface before anyone else has used it.

### D32 — What leaves `scripts/`, and what stays

| Moves into the tool | Stays |
|---|---|
| The generator's script, the installer, the comparison, the TypeScript compile and the general checks, with their pins and tests | The Make targets, by the names they have, running the tool |
| The class generator's locked project | The list of services, as `openapi-build.toml` |
| | The check that no specification is missing from that list |
| | The check that a mapped class exists, which reads this repository's project layout |
| | The routes' comparison of D14, until the last service is converted |

- The tool keeps what it downloads and generates in `~/.cache/openapi-build`, each entry named
  by its content, so repositories share it safely. The CI cache action keeps that folder.
- `make test-openapi-build` joins `make test` and the CI matrix. The tool's tests use a
  service of their own that names nothing of this marketplace.
- `scripts/install_gitleaks.py` takes the verified download from the tool's source, as the
  release checks take `build-inventory`'s reader, so there is one of it.
- `docs/guidance/repository/package-layers.md` says no internal package is loaded by name.
  The tool loads the rules module so, and the rule names that one case.

Rejected: a second copy of the verified download in `scripts/`, which would keep the secret
scan apart from the tool at the cost of maintaining both.

## Risks

- **An edit to a specification changes who a service admits.** D16's comparison names every
  admission change against `dev` and the last release, so a loosened one cannot pass as a
  documentation edit.
- **The last round is large**: 276 operations and three buyers before a review. Its services
  are converted one at a time behind the pattern the registry proves, and each one's admission
  comparison is made before its routes move.
- **A handler tests an omitted member for truth.** `MISSING` is true, so the code for a member
  that was sent runs when it was not. Each converted service's handlers are read for it, and its
  tests leave out each such member a handler reads (D27).
- **Changes in flight edit the same files.** `dev` is merged into this branch between the
  rounds. A route another change adds meanwhile is added to its service's specification at
  the merge, and the service refuses to start until it is.

## Not yet proven

Met in round 2:

- The registry on PostgreSQL with the sentinel's classes. Its unit tests and its SQLite
  integration tests have been run so.
- The tool's own environment with the rules module added from `.dist`. A stub of the tool has been
  run so.
- The built wheel installed beside a sample rules package, with no checkout of this repository, and
  `check` and `compare` run there. A stub has been run so, from a locked project.

Met in round 3, as each service converts: the handlers of the other five services with
`MISSING`, which only the registry's have been tried with.

## Open Questions

- Whether the tool writes the cases that hold a class to its schema as data, which a service in
  any language replays (D26). Triggered when the shape of the adopting repository is known.
- Whether the tool admits an `operationId` in another case than snake case (D29), and which
  TypeScript code it writes for a service written in that language. The same trigger.
- Where specifications and packages other than the tool (D31) are published, and with which
  credentials. Triggered by
  the first publication outside this repository's own release, which
  `generate-typescript-clients` meets first.

## What the implementation found

What the sections found that a decision above does not say, beside the decision it belongs to.

- **D8.** The agreement check writes its own instances of a schema, because a library that makes
  instances makes none just outside the schema, nor any at the class's own bounds.
- **D8.** A schema is left unmapped where its contract's class disagrees with it on some bodies, as
  the pools' three writes and the fulfillment body do. The operation takes the generated class, and
  the handler reads the contract's class from it (`body_as` in `kit/authenticated-requests`).
- **D8.** Each compute storefront reads four bodies raw, and no agreement test holds them to their
  schemas: a lease's end, the lifecycle's command and message, and the time. Their handlers need the
  bytes, and an encoded or signed member has no instance the agreement helper can make.
- **D9.** `served_routes` still walks a router the framework includes lazily, although no package
  builds one any more, since `ServiceRoutes` refuses an undeclared route found there.
- **D10.** The API-credit specification's site answers are not mapped to `kit/site`'s classes, which
  say only that each is an object. Their schemas state every member, and the answer check holds
  them.
- **D11.** The registry's key gates run on the event loop and not on threads, because the sessions
  of an application on SQLite share one connection, and a thread's read would fall inside another
  request's transaction.
- **D12.** The build drops `const` and `enum` from a boolean schema it gives OpenAPI Generator,
  whose client compared a boolean with the text `'true'` and refused every value.
- **D12.** A generated client silently drops a body member its specification does not name, as it
  did a credits counter's amount while `RoundProposal` named no members. An answer's `to_dict()`
  states null for each nullable member absent from it, so an answer that a stricter contract parses
  is read from its raw body.
- **D12.** The hand-written halves of the two compute storefronts' clients match but for their names
  and are not shared. Each package subclasses its own generated classes, and the shared part of
  signing is already in `kit/signed-http`.
- **D16.** Oasdiff was chosen by trial over openapi-changes 0.6.0 and openapi-diff 2.1.8 on 37 edits
  of an OpenAPI 3.1 specification: it alone judged both ways of writing a nullable answer rightly,
  and what it misjudged could be corrected by its change identifiers. The others passed breaks
  outright, such as a query parameter made required (openapi-changes) and a field's type changed
  (openapi-diff).
- **D16.** What the branch or a release holds that is no specification `check` accepts is said, and
  not compared with. A repository that starts to use the tool could not mend it.
- **D19.** A lease-ended report states as its origin the instant its event was recorded, not the
  time of the send. A report repeated after the service restarts is then an exact retry, where it
  was a changed reuse of its request ID.
- **D19.** No storefront command makes an introduction call, since `contact redeliver` reads the
  storefront's own database: `kit/contact-exchange`'s calls are supplied by the two compute buyers,
  and the seller's and the operator's Protocols by tests alone.
- **D20.** The transport attaches the account certificate, through a function its caller supplies,
  because only what signs a request can cover the certificate it carries.
- **D20.** A client refuses a path value that is not one segment before the request reaches `httpx`,
  because `httpx` resolves `..` before any transport sees the path, so such an ID would sign and
  call another operation.
- **D20.** The refusal error has a status also when the answer could not be verified. Code that
  reads a 404 as absence must look at `unverified` first, or it takes an unproven answer for proof.
- **D20.** Four operations hold a request until something happens or a wait ends, and a flat
  30-second client timeout could end before the service answers. A client waits its own timeout past
  the hold, and reaching the service still takes the client's timeout alone.
- **D22 (with D9).** Startup refuses a conditional path whose requests a less literal path would
  answer while the condition does not hold, unless one condition governs both. Served as declared,
  such a request would reach the other operation in place of the 404 the requirement gives it.
- **D24.** The kit's `/openapi.json` answer was run once under each FastAPI and Starlette pair the
  six services locked, and no target repeats it. A kept list of releases would be a copy of the
  services' locks, and `make test` must run from its own lock offline.
- **D27.** `--strict-nullable` stays beside the sentinel. Without it a member with a default admits
  null: the same schema's `n: StrictInt = 3` became `n: StrictInt | None = 3`.
- **D31.** The tool declares Python 3.11.4, the first 3.11 whose `tarfile` takes an extraction
  filter.

## Design promotion record

`SAC` is `openspec/specs/service-api-contracts`, `OB` is `openspec/specs/openapi-build`, `ENG` is
`docs/guidance/engineering` and `REPO` is `docs/guidance/repository`, each written from the
repository's root. A `spec.md` is written by the archive from this change's deltas.

| Accepted decision | Permanent location |
|---|---|
| D8 — classes generated, a hand-written one standing in | `SAC/spec.md`, "A service's classes agree with its specification"; `SAC/architecture.md#classes` |
| D9 — routes built from the packaged specification | `SAC/spec.md`, "A service serves exactly the operations its specification declares"; `SAC/architecture.md#from-specification-to-routes`; `openspec/specs/marketplace-identity/architecture.md#the-admission-core`; `openspec/specs/registry-discovery/architecture.md#write-admission`; `openspec/specs/buyer-compute-rfqs/architecture.md` and its `testing.md`, on `rfqs_offered`; `openspec/specs/physical-provisioning/architecture.md`, "Canonical requests, durable replay, and signed responses" |
| D10 — one complete specification for each service | `SAC/spec.md`, "Each service has one complete API specification"; `SAC/architecture.md#one-specification-for-each-service`; `docs/development/ARCHITECTURE.md#service-api-specifications`; `REPO/production-code.md#a-services-api-specification-and-its-handlers` |
| D11 — two extensions | `SAC/spec.md`, "A specification declares how each operation is admitted" and "A signed operation states its resource as a template"; `SAC/architecture.md#the-two-extensions`; `openspec/specs/storefront-publication/spec.md`, "One pool override is read by an operation of its own", and its `architecture.md`, "Storefront pool overrides" |
| D12 — generated clients replace the client packages | `SAC/spec.md`, "Each service has one generated client"; `SAC/architecture.md#clients-and-signing`; `docs/development/ARCHITECTURE.md#kit-areas`; `openspec/specs/site-capacity/architecture.md`, "Typed site clients" |
| D13 — generated code built, never committed, reused by digest | `ENG/generated-code.md`; `ENG/packaging-hatchling.md`, "The wheel target names the one package"; `REPO/project-layout.md`, `REPO/packaging-checks.md` and `REPO/project-environments.md`; `OB/spec.md`, "Generated folders are made current by digest"; `SAC/spec.md`, "Generated code is built, never committed, and reused by digest" and "No service image holds a code generator" |
| D14 — one change converts all six services | None: how the services were converted ended with the conversion |
| D15 — what is taken from the neighbours | `openspec/specs/buyer-orchestration/spec.md`, "A production buyer reaches a storefront only through its client", and its `architecture.md`, "Identity-first execution"; the rest in the rows of `openspec/changes/README.md` |
| D16 — versions, comparison, and answers held to the specification | `OB/spec.md`, "An incompatible difference without its version is refused"; `SAC/spec.md`, "A specification's version says when it breaks" and "Answers are held to the specification"; `SAC/architecture.md#versions-and-breaks`; `openspec/specs/registry-discovery/spec.md`, "The key issuance contract is recorded in versioned artifacts"; `REPO/package-versions.md#versioning-policy`; `docs/development/TESTING.md`, "2. Integration Tests"; `docs/development/VALIDATION_RUNBOOK.md#4-code-level-tests` |
| D17 — rules and examples live in the specification | `SAC/architecture.md#one-specification-for-each-service`, `#the-order-in-which-a-request-is-checked` and `#what-identifies-a-publication`; `openspec/specs/registry-discovery/spec.md`, "Discovery's behaviour is recorded in examples" |
| D18 — implementation cadence | None: specific to this change |
| D19 — shared code states the calls it needs | `REPO/production-code.md#shared-code-states-the-calls-it-needs`; `openspec/specs/physical-provisioning/spec.md`, "The provisioning service's storefront calls fit both compute storefronts", and its `architecture.md`, "Scheme, credential, and package boundaries"; `openspec/specs/contact-exchange-settlement/spec.md`, "The mechanism owns the buyer's introduction commands" |
| D20 — where the code lives, and the signing kit | `SAC/spec.md`, "Generated clients sign and verify through one transport" and "A client reports a refusal in one form"; `SAC/architecture.md#clients-and-signing`, its table; `REPO/package-layers.md`, "Kind", with the allowlist in `docs/development/ARCHITECTURE.toml`; `docs/development/ARCHITECTURE.md#kit-areas` and its diagram |
| D21 — the guidance rewritten around specifications | `ENG/implementation.md#a-services-specification-is-its-api-contract` and its diagram; `ENG/generated-code.md`; `ENG/integration-tests.md`; `ENG/contract-fixtures.md`; `REPO/production-code.md`; `REPO/contract-conformance.md`; `REPO/python-version.md#a-build-may-assume-python`. `REPO/test-placement.md`, "Contract fixtures", already said what holds |
| D22 — a condition the specification declares | `SAC/spec.md`, the requirements of D9 and D11; `SAC/architecture.md#the-two-extensions` |
| D23 — the API-credit service without an identity | `openspec/specs/api-credits/spec.md`, "The credits service without an identity admits by its shared key" and "The API-credit storefront signs every request to its credits service"; the exceptions in `SAC/spec.md` and `SAC/architecture.md#from-specification-to-routes`; `openspec/specs/api-credits/configuration.md#the-shared-admin-key`; `docs/cookbooks/vllm-apicredits-seller.md` |
| D24 — a gateway's prefix, and no address in a specification | `SAC/spec.md`, "Each service has one complete API specification"; `SAC/architecture.md#one-specification-for-each-service` |
| D25 — one settings file, and a repository's rules | `OB/spec.md`, "A settings file supplies the services" and "A repository's own rules are a module it names"; `tools/openapi-build/README.md`; `docs/development/ARCHITECTURE.md#service-api-specifications`; `SAC/architecture.md#versions-and-breaks` |
| D26 — a service depends on the tool nowhere | `ENG/generated-code.md`; `SAC/spec.md`, "No service image holds a code generator"; `REPO/packaging-checks.md` |
| D27 — closed and null rules, and `MISSING` | `OB/spec.md`, "A generated class keeps its schema's closed and null rules"; `SAC/spec.md`, "A service's classes agree with its specification"; `SAC/architecture.md#classes` |
| D28 — the tool's round | None: specific to this change |
| D29 — one command with five subcommands | `OB/spec.md`, "The tool's commands report in one form", "A specification no client can be made from is refused" and "A specification's TypeScript client compiles"; `tools/openapi-build/README.md` |
| D30 — pinned programs | `OB/spec.md`, "The programs the tool runs are pinned with it"; `tools/openapi-build/README.md` |
| D31 — run from source here, from its wheel elsewhere | `OB/spec.md`, "The build tool stands alone"; `tools/openapi-build/README.md`; `tools/README.md`; `REPO/package-layers.md`, "Kind" |
| D32 — what leaves `scripts/` | `REPO/package-layers.md`, "Layers"; `docs/development/TESTING.md`, "2. Integration Tests"; `tools/README.md` |

Dispositions beside the decisions:

- **Roadmap.** No goal is affected: the change belongs to the change index's lesser goal "Package
  and release readiness", and `docs/development/ROADMAP.md` names no gap it closes. Two sentences of
  a completed goal's current state, on how the provisioning service composes its routes and who
  calls the mock mechanism's, follow the code.
- **Open Questions.** The first two are in `openspec/changes/README.md`, beneath the package
  campaign, as an unowned item; the third is `generate-typescript-clients`'.
- **Compatibility.** `core/buyer`'s reading of a run log whose messages hold the selection inside
  the proposal is a row of `docs/release-handbook.md`, "Compatibility to retire".
- **A guidance heading kept.** `ENG/integration-tests.md`, "No raw calls: the typed client is the
  contract", keeps its title, which two tests' docstrings cite.
