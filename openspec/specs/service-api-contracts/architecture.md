# Service API Contracts Architecture

The [normative contract](spec.md) states what each service's API specification says and what
is held to it. This document explains why each service has one specification of its own, what
its two extensions state, how a service's routes, classes and clients come from it, the order
in which a request is checked, what counts as a break, and what identifies a publication
across marketplaces. The tool that checks, generates and compares is
[`openapi-build`](../openapi-build/spec.md); how a signed request is admitted is
[marketplace identity](../marketplace-identity/architecture.md#the-admission-core); the rules
for the code are
[`production-code.md`](../../../docs/guidance/repository/production-code.md#a-services-api-specification-and-its-handlers).

## One specification for each service

Six services answer HTTP: the registry, compute provisioning, the VM, bare-metal and
API-credit storefronts, and the API-credit service. Each ships one OpenAPI 3.1 document,
`openapi.json`, inside its Python package, and it is the only statement of that service's
API. The service builds its routes from it, the build makes its classes and its client from
it, and a program in another language needs nothing else to call it.

**It is complete.** It holds every operation the service can serve: the administrator's, the
test controls, the unsigned reads, and those a configuration may turn off. An implementer
reads one file, and an operation cannot be served without being stated.

**It is the service's own.** The VM and bare-metal storefronts serve many like operations,
from the same kits' handlers, and each describes them whole. One document for each capability,
shared by the services, would write a shared route once and spread each API over several
files that a reader has to assemble. The copies may differ, and nothing compares them. The
end-to-end tests show that the services work together.

**It names no address.** Where a service is reached belongs to a deployment, so the build
refuses a specification that states `servers`. `/openapi.json` answers the packaged document
and adds `servers` for the root path the request arrived under, since a reader of a document
without it takes every path to begin at `/`. Nothing else differs, and operations not served
in this configuration stay in the answer: the document describes the service, and the
registry's descriptor or a service's status says what one instance offers.

**Rules sit with the operation they govern.** A rule of one operation is in its description,
which a generated client shows, as it shows no extension. An example body is in
`components.examples`. What OpenAPI cannot express is in `examples.json` beside the
specification, which the registry has: a request repeated, two registries answering with one
listing ID, inputs a client refuses before it signs. A document beside the specification
restating it could disagree with it, so there is none.

## The two extensions

OpenAPI has no words for a signature that covers an operation's name and its target, so two
extensions carry what a signer and a verifier must agree on.

`x-scm-service`, once at the document's root, states the extensions' own `version`, the
`request_profile` and `response_profile` its messages are signed under, and the `conditions`
its operations are served under. `x-scm-operation`, on each operation, states how that one
is admitted:

```json
"operationId": "advance_negotiation",
"x-scm-operation": {
  "access": "signed",
  "signed_operation": "advance_negotiation",
  "roles": ["seller"],
  "resource": {"value": "{$request.path.listing_id}/{$request.path.neg_id}"},
  "exact_retry": "recorded"
}
```

| Field | States |
|---|---|
| `access` | `signed`; `public`, an unsigned request with a signed answer; or `unsigned`, neither signed |
| `signed_operation` | The operation name the signature covers. An `unsigned` operation has none |
| `roles` | Every role admitted, the administrator's included |
| `resource` | `null` for an operation with no one target, or a template of OpenAPI runtime expressions over the path, the query and the body. `percent_encode` encodes each value, for a resource composed of parts that may hold a `/` |
| `exact_retry` | `rerun` or `recorded`: whether an exact retry runs again or is answered from the first attempt's record |
| `served_when` | The condition the operation is served under, where it has one |

`operationId` names the client's method, and `signed_operation` the bytes signed. They are
apart because a method can be named well for its callers while the signed name, which a
released client sends, stays as it is.

**A resource is text alone.** Every language has to derive the same bytes, and languages
differ in how they write a number, a boolean or a null. A body value is therefore a non-empty
string and nothing else, a path or query value is its decoded text, and percent-encoding
leaves only the letters, the digits and `-`, `.`, `_` and `~`, which is stricter than
JavaScript's `encodeURIComponent`. One function, `derive_resource` in `kit/identity`, applies
the rules for services and Python clients alike, and `signed_resources.json` beside it records
a case for each boundary, which a client in another language is held to as well.

**Keys are OpenAPI's own.** The registry's administrator, read and write keys and the account
certificate are security schemes. Alternatives are separate entries, and an empty one says the
operator may leave the gate off. The service's code enforces a key, and a specification never
turns one on. A service has one signer, so the audience is always its own principals and is
stated nowhere.

**A service declares its own conditions.** `conditions` names each one and says in a sentence
when it holds: the registry's `rfqs`, each service's `injected-time`, provisioning's mock
profile. The service says which hold as it builds its routes. A fixed list in the shared kit
would name one service's RFQs and another's mock profile, and each new condition would need a
new version of the kit and of the extension. An operation whose condition does not hold is
answered as one no operation serves, so a client has its method whatever the condition and
reports the refusal like any other.

## From specification to routes

`kit/authenticated-requests` reads the packaged specification as the service starts. A handler
has its operation's `operationId` as its name, and the service gives the modules that define
its handlers, with the handlers its kits contribute, and the conditions that hold:

```python
SPECIFICATION = load_specification("market_storefront")
HANDLERS = handlers_named(SPECIFICATION, deals_controller, listings_controller)
routes = ServiceRoutes(SPECIFICATION, HANDLERS, pool_override_handlers(get_service),
                       conditions={"injected-time": injected})
app = install_service(app, routes, admission=core)
```

The method, the path, the access, the roles, the resource and the retry are nowhere in the
service's code, so none can disagree with the specification. Reading it is ordinary JSON
reading and generates nothing.

**A mismatch refuses startup**, naming what is wrong: an operation with no handler, whether or
not its condition holds; a handler with no operation; a condition unstated or undeclared; an
extension that is incomplete or of an unknown version; a route on the application the
specification does not declare. Each service's suite builds its application, so a mismatch is
met there first.

**One match decides both the route and its admission.** The admission core asks the
application which route serves the request, and admits it by that route's declaration. A second
match of the raw path would disagree with the first behind a gateway's prefix. A literal
segment is matched before a parameter, and two paths neither of which is the more literal are
refused. So is a conditional path that a less literal one would answer for while its condition
does not hold, since its requests are owed a 404. A path has one form, with no trailing slash
and no redirect to it.

**The API-credit service without an identity is the one exception.** It installs no admission
core, takes a shared `X-Admin-Key` in place of a signature, and answers unsigned, because the
TypeScript and Rust middlewares send only that key. Its routes come from the same
specification, whose declarations describe the signed mode and whose introduction describes
this one ([its configuration](../api-credits/configuration.md#the-shared-admin-key)).

Setting an injected clock is exempt from the freshness check, which no extension says: whether
it applies depends on the clock the service runs on, so the service's code states it.

## Classes

The build writes a pydantic class for each schema into `generated/` beside the specification,
and a service's handlers take and return them. A class written by hand stands in for one where
`api-classes.toml`, beside the specification, names it:

```toml
[classes]
PoolOverrideRecord = "market_pool_overrides.records.PoolOverrideRecord"
```

The mapping is the list of what is stated twice. A row is kept for one of two reasons: the
class has behaviour a schema cannot state, such as a rule across two fields, or it belongs to a
kit or a domain package whose handlers serve several services. In every service but the
registry, most rows are of the second kind, among them the site authority's, the contact
exchange's and the compute family's. A test in each service holds every mapped class to its
schema (`disagreements`, in the kit's fixtures): the two admit the same instances and refuse
the same ones, and what the class writes satisfies the schema.

A generated class refuses a field its closed schema does not name, and keeps one an open schema
allows. A member that may be left out and may not be null has a third state beside a value and
a refusal, and reads as pydantic's `MISSING`:

| Body | Reads as |
|---|---|
| `{"status": "paused"}` | The value |
| `{}` | `MISSING`, and is not written back |
| `{"status": null}` | Refused |

Shared code takes its own classes. Where a handler receives a generated class and hands the body to
a kit whose class is written by hand, `body_as` builds the kit's class from it, and what that class
refuses is answered as a 422 naming the member, as the framework answers a body it refuses itself.

`MISSING` is true in a condition and has no length, so a handler compares the member with it
before reading it (`if body.status is not MISSING:`). One that tests the member for truth runs
the code for a value that was never sent.

## Clients and signing

Each service has one client, in a package of its own that installs no service, persistence or
web framework:

| Service | Client package |
|---|---|
| Registry | `core/registry-client`, which also holds the query compiler |
| Compute provisioning | `provisioning/compute/client` |
| VM storefront | `domains/vms/storefront-client` |
| Bare-metal storefront | `domains/bare_metal/storefront-client` |
| API-credit storefront | `domains/apicredits/storefront-client` |
| API-credit service | `domains/apicredits/service-client` |

The build writes the methods and answer classes into the package's `generated/` folder, one
method for each operation with an asynchronous and a synchronous form, and a copy of the
specification. Beside the folder is what a schema cannot say: `signed_client`, which builds the
client with signing attached; a named method for each form of an operation that has two, as the storefronts' settle operation
has `settle_agreement` and `settle_evm`; and adapters that make the calls shared code states
([`production-code.md`, "Shared code states the calls it needs"](../../../docs/guidance/repository/production-code.md#shared-code-states-the-calls-it-needs)).

**Signing is a transport beneath the generated class**, in `kit/signed-http`, so it is the only
layer this repository writes for each language. It finds the operation a request is for in the
packaged specification, signs the name and resource stated there, and verifies the answer's
status, headers and body before a class is built from any of it. A caller gives it the
principals it trusts, as a set or a function called for each request; the request ID and origin
of an exact retry; and a capture that receives the signed request and the verified answer, which
a buyer keeps as evidence. The kit is apart from `kit/identity` because everything that signs or
verifies uses that one, and few of them need an HTTP library.

**Every refusal is one error**, `RefusalError`, with the operation, the status, the verified body
and its code. An answer that cannot be verified gives its status and whether it carried no
authentication or a proof that failed, and nothing else of what arrived.

**A client waits past the hold of a request that asks to be held.** A few operations hold their
answer for as long as the request says: a storefront's event read and settlement wait, and
provisioning's job drain and job wait. The client waits its usual time past the end of that
hold, so an answer given as the hold ends is still read. The specification has no word for such
a parameter, so each client names its own by hand (`held_by`), and one added to a service is
added there.

| What | Where |
|---|---|
| A specification, its class mapping and its `examples.json` | Its service's package |
| Reading a specification, building routes, admitting | `kit/authenticated-requests` |
| This repository's own rules of a specification, and its comparison of the extensions | `kit/authenticated-requests`, `specification_rules` |
| Holding a mapped class to its schema | `kit/authenticated-requests`, in its fixtures |
| Deriving a signed resource, and its shared examples | `kit/identity` |
| Signing for Python clients, and the refusal error | `kit/signed-http` |
| Holding an answer to its specification | `kit/signed-http`, in its fixtures, beneath a test's client or raw request alike |
| Checking, generating, comparing, compiling | [`tools/openapi-build`](../../../tools/openapi-build/README.md), run by the build alone |
| Which services are built, and their outputs | `openapi-build.toml`, at the repository's root |

The API-credit middleware's small Python, TypeScript and Rust clients are written by hand, and
their tests hold their requests and the answers they read to the API-credit service's
specification. TypeScript clients of every specification are generated and compiled in CI, so a
form that language cannot use is met as it is written; none is shipped.

## The order in which a request is checked

A signed request is checked in the order its caller can act on what it is told:

1. its signature, then the operation and resource it states, against the route's own;
2. its audience, then its freshness;
3. its role;
4. an account certificate it carries;
5. its request ID, which finds an exact retry;
6. its key, or the account that grants the write;
7. the operation's own inputs.

Steps 4 and 6 are the registry's, the one service with keys beside a signature. Nothing about a
key or an input is told to a caller whose signature or role was refused. A JSON body that does not
parse is refused before the key is looked at, and the registry administrator's requests are
unsigned: the key, then the inputs. The core's part is
[marketplace identity's](../marketplace-identity/architecture.md#the-admission-core).

## Versions and breaks

A specification's version is `info.version`, its own. Taking the package's would change with
every internal fix and make every client again for nothing. An incompatible difference takes a
major version, or a minor one before 1.0.0
([`package-versions.md`](../../../docs/guidance/repository/package-versions.md#versioning-policy)).
CI compares each specification with itself where the branch left `dev`, and at the newest
release that holds it, and refuses a break whose version does not say so.

What is compared is divided by who can know it:

| Judged by | What |
|---|---|
| The build tool, for the most part through oasdiff | OpenAPI: paths, methods, parameters, bodies, answers, headers, keys |
| This repository's rules module | The extensions: the version and profiles, and each operation's access, signed name, roles, resource, retry and condition |

A change of an extension's field is a break in either direction. Admitting another role harms no
caller, and is named all the same: it changes who may act on a service, which a reviewer must
not meet as an edit to a document. The rules module also refuses, as the specification is
checked, whatever the service would refuse at startup, by the same reader.

## What identifies a publication

A listing ID is its registry's own: two registries may each answer with the ID `l-1` for
different sellers' listings. A publication is identified by two values together, the authority
that signed the answer it came in and its listing ID.

- One listing ID at two registries of different authorities is two publications.
- One registry reached at two addresses answers under one authority, and its listing is one
  publication.
- An address identifies none, since it says where a registry was reached and not who answered,
  and neither does a listing ID alone.

A client therefore keeps the verified authority of each answer beside the listings in it, and
the registry's `examples.json` records the cases.
