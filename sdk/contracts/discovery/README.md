# The registry discovery contract

How a client reads a listing registry: its descriptor, its filter specification, a
search of its listings, and one listing. It is written for someone implementing a client
or a server in any language.

## Files

| File | Holds |
|---|---|
| `openapi.json` | The four operations in OpenAPI 3.1: their paths, inputs, answers and refusals, and each one's `x-scm-operation` declaration |
| `manifest.json` | The contract's version, the profiles it uses, each operation's public method name per client language, and the files' digests |
| `README.md` | This document: the declaration's fields and the rules the OpenAPI document cannot state |

`baseline/` is not part of the contract. It holds what a released registry answered,
which the repository keeps to check compatibility.

## Pinning a version

A consumer pins both the contract's `version` and its `digest`, from `manifest.json`.
The version says what may have changed; the digest fixes the exact bytes. Each entry of
`files` gives a file's path and the sha256 of its bytes. `digest` is the sha256 of that
list in path order, written one file a line as `<sha256>`, two spaces, `<path>` and a
newline, which is the form `sha256sum` prints.

## Versions

The version follows SemVer, and a published version is never edited in place:

- A compatible fix takes a patch version.
- A compatible addition takes a minor version.
- An incompatible revision takes a new contract version with a written migration: a
  minor version before 1.0.0, a major one from 1.0.0.

Moving to 1.0.0 is a deliberate decision, never the consequence of a change.

## The operation declaration

Each operation carries one `x-scm-operation` object, written here at version `1` of the
extension. Every field is present in every declaration, so an absence is stated, never
left to be inferred. An unknown field, value or version is refused.

| Field | Value |
|---|---|
| `version` | The extension's version, `1`, which the manifest's `extension_profile` declares too |
| `signed_operation` | The operation name the request states in `Market-Operation` and its signature covers. It is not the `operationId`, which only names the operation in this document |
| `access` | `public` or `signed` ("Access modes") |
| `request_profile` | The profile of the request's bytes, by version |
| `response_profile` | The profile of the answer's signature, by version |
| `audience` | `registry-authority`: the request names, in `Market-Audience`, the registry principals its caller accepts an answer from. `null` for a public operation, which names none |
| `roles` | The roles admitted, one of which the request states in `Market-Role`. Empty for a public operation |
| `resource` | `{"parameter": "<name>"}`: the path parameter whose decoded value the request states in `Market-Resource`. `null` when the operation acts on no single object, and then the request carries no `Market-Resource` |
| `credential_policy` | The credential asked for beside the signature, by policy name, or `null` ("The read key") |
| `exact_retry` | How a repeated request is resolved ("Exact retries"). `null` for a public operation, which reserves nothing |

The four declarations:

| `signed_operation` | `access` | `audience` | `roles` | `resource` | `credential_policy` | `exact_retry` |
|---|---|---|---|---|---|---|
| `registry.descriptor.read` | `public` | `null` | none | `null` | `null` | `null` |
| `filter.get` | `signed` | `registry-authority` | `buyer`, `seller`, `service` | `null` | `registry.read-key` | `rerun` |
| `listing.list` | `signed` | `registry-authority` | `buyer`, `seller`, `service` | `null` | `registry.read-key` | `rerun` |
| `listing.get` | `signed` | `registry-authority` | `buyer`, `seller`, `service` | `listing_id` | `registry.read-key` | `rerun` |

The signed bytes, their encoding and their verification are not described here. They are
the marketplace identity profile's, which every declaration names by version:
`arkhai.market-request-signature.v3` for a request and
`arkhai.market-response-signature.v3` for an answer. The
[marketplace identity specification](../../../openspec/specs/marketplace-identity/spec.md)
defines both. A request signature covers the method and the raw query, and never the
base path or the host, so a proxy's path prefix changes no signed byte.

### Access modes

- **`signed`**: the request is signed under the request profile. A client verifies the
  answer's signature against the principals it named as the audience, before it reads
  the body.
- **`public`**: the request is unsigned and needs no key, whatever the registry's read
  gate. It carries `Market-Operation` and a fresh random `Market-Request-ID`, and no
  other field of the request profile. The answer is still signed, over that request
  identity. For the descriptor, a client that knows only the registry's URL verifies the
  answer against the principals the descriptor itself names.

### Exact retries

An exact retry is the same request sent again under its `Market-Request-ID`, as a client
does when it lost the answer.

- **`rerun`**: the registry answers it as things stand now. While the first attempt is
  still running it answers 409 `request_in_progress`.
- **`recorded`**: the registry answers it with the first attempt's recorded answer. No
  operation of this contract uses it.

A request ID used again for a different request is refused with 409.

### The read key

`registry.read-key` depends on the registry's read gate, which the descriptor's
`access.posture` states:

- `key-gated`: the gate is on. The request presents, as `Authorization: Bearer <key>`,
  any active key of the registry with read or write scope. `access.acquisitionPointer`
  says where to ask for one.
- `public`: the gate is off. The policy asks nothing.

The policy is not a role check. A registry's own code enforces it, once. Code generated
from this contract names the policy and never enforces it.

### The order of the checks

A registry judges a signed request in this order, so a request wrong in two ways gets the
earlier refusal:

1. the signature, then the operation and the resource, then the audience, then the
   request's freshness;
2. the role, then the account certificate of a request that carries one;
3. the request ID, refused with 409 when it was used for a different request or its
   first attempt is still running;
4. the read-key policy;
5. the operation's own inputs.

The registry decides admission whatever its client checked.

## Method names

`manifest.json` gives each `operationId` one public method name per client language,
under `methods`. The name is stable: it follows neither the server's handler names nor the
`operationId`.

A generator converts the name to its language's spelling. For Python:

1. Put a `_` between a lower-case letter or a digit and a capital that follows it.
2. Replace each run of characters that are not ASCII letters or digits with one `_`, and
   remove one at either end.
3. Write the result in lower case, and add a `_` to a Python keyword.

A name that this leaves empty, or starting with a digit, is refused. So are two
operations whose names become the same one. Nothing is then generated for that language.

## Searching listings

- **Status.** With `status` omitted, open listings are read. With `status` empty, sent as
  `status=`, listings of every status are.
- **Pages.** `count` is the number of listings on the page, and `total_after_filter` the
  number that match on every page. Neither stands for the other.
- **Filters.** The contract lists no filter. The selected registry's filter specification
  names them, and a client reads it at runtime. In `openapi.json` they are the `filters`
  parameter: each entry is a query parameter of its own. A client refuses an entry named
  as one of the operation's other parameters, which the registry would read as that
  parameter.
- **Filters that need another.** A filter whose declaration `requires` others is refused
  with 400 unless each of them is sent too.
- **Listings without a value.** A filter's declaration says, in `on_missing`, whether a
  listing without the value passes. `strict.<filter>`, sent as `true` or `false` among
  the filters, overrides that for one search: `true` fails such a listing, and `false`
  passes it.
- **The specification's ETag.** A client sends the specification's `etag` as
  `filter_spec_etag`, which the signature covers. The registry answers 412 with
  `current_etag` when it is not the current one, and refuses an `If-Match` header.

## Reading answers

- Every object may carry fields the contract does not name. A client keeps them.
- An integer has no upper bound. A client keeps every digit.
- An absent field and a null one are different values. A client never turns one into the
  other.

## What identifies a publication

Neither a registry's URL nor a listing's ID identifies a publication across
marketplaces. Two registries may each hold a listing under one ID, and one registry may
answer at two URLs. A client keeps, beside each listing, the authority that signed the
answer and the URL it read it from.
