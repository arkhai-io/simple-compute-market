---
tags: [repository, implementation]
---

# Production code

How this repository's production code applies
[`implementation.md`](../engineering/implementation.md): its services' layering, where
each piece of a service's HTTP surface lives, how shared code calls a service, when the
hooks a domain supplies a kit stay separate, and the libraries it chose.

## Services

Within a service, controllers stay thin ([`implementation.md`, "Thin controllers"](../engineering/implementation.md#thin-controllers)). A per-service breakdown of its own layers belongs in that subsystem's `architecture.md`, not in the architecture document.

## A service's API specification and its handlers

A service's API contract is its specification, and its HTTP surface has the pieces of [`implementation.md`, "A service's specification is its API contract"](../engineering/implementation.md#a-services-specification-is-its-api-contract). Here each piece has one place, whose design is [`service-api-contracts`'s architecture](../../../openspec/specs/service-api-contracts/architecture.md):

| Piece | Where |
|---|---|
| The specification, `openapi.json`, with its class mapping, `api-classes.toml`, and its `examples.json` where it has one | The service's Python package |
| The wire classes | `generated/` in the same package, which the build writes and Git ignores; a class the mapping names, where its owner keeps it |
| The client | A client package of its own, generated, with the forms a schema cannot state written beside the generated folder |
| The handlers | The service's controllers, and a factory in each kit or domain package whose operations it serves |
| The route services | The package that owns the capability |

**Each service owns its whole specification.** It describes every operation the service serves, those a kit gives to several services included. Two services' descriptions of a like operation may differ, and nothing compares them: the end-to-end tests prove that the services work together. A change to an operation several services serve is made in each one's specification.

**A handler is named for its operation.** A service names the modules that hold its handlers (`handlers_named`), and states nothing else about a route in code. A kit or a domain package that serves operations in a service it does not compose supplies a factory, such as `market_site.handlers.capacity_handlers` or `vm_provisioning_adapter.handlers.vm_handlers`: it takes accessors for its collaborators, called for each request, and returns its handlers by their operations' names. No handler reaches into the composing service's module state, and no kit declares a path, a role or a retry. No service builds a FastAPI router.

**A member a caller may leave out is compared with `MISSING` before it is read**, since `MISSING` is true in a condition and has no length ([`service-api-contracts`, "Classes"](../../../openspec/specs/service-api-contracts/architecture.md#classes)). A handler that reads one has a test that leaves it out.

`kit/pool-overrides` is the reference instance of a kit's handlers over a route service. The resource-pool capability is the worked instance of the order in which a request is checked, a document and an individual write sharing one comparison of stored and proposed state; see its [administrative reconciliation](../../../openspec/specs/resource-pool-management/architecture.md#administrative-reconciliation).

## Shared code states the calls it needs

Code that serves several markets imports no market's client. It declares the calls it makes as a protocol, and each buyer or storefront passes an object that makes them from its own client ([`dependencies.md`, "A port is satisfied structurally"](../engineering/dependencies.md#a-port-is-satisfied-structurally)):

| Shared code | Its calls | Supplied by |
|---|---|---|
| `core_buyer` | `StorefrontCalls`: open and continue a negotiation, settle, read a settlement | Each market's buyer |
| `kit/capacity-publication` | `SiteCapacityCalls`: a site's reservations, leases and capacity events | Each storefront, from provisioning's client or the API-credit service's |
| `kit/contact-exchange` | `BuyerIntroductionCalls`, `SellerIntroductionCalls` and `OperatorIntroductionCalls` | The compute buyers and storefront commands |
| `kit/deal-lifecycle-buyer` | `LifecycleCalls`: commit, hint, end a delivery, read | The compute buyers |

A protocol names only the calls its code makes, in the client's own method names where they agree, so most callers pass their client as it is. Shared code catches the signing kit's refusal error, `RefusalError`, which every client raises, and no client's own.

## Domain hooks

Two of the hooks a domain supplies a kit stay separate when core-owned machinery or a typed invariant sits between them; they may be merged when the core does nothing between them and the split would expose only implementation detail. Why a typed boundary stays is [`market-composition`'s architecture, "Typed phase boundaries"](../../../openspec/specs/market-composition/architecture.md#typed-phase-boundaries), and the storefront kit's injected contract, the instance, is [`ARCHITECTURE.md`, "Composition from above and below"](../../development/ARCHITECTURE.md#composition-from-above-and-below).

## Libraries

Production code follows [`implementation.md`](../engineering/implementation.md), among its rules no speculative guard code and preferring an existing library. The relay's grant-admission plugin ([`frp-grant-admission`](../../../openspec/specs/frp-grant-admission/spec.md)) is the repository's own because no library met its requirements; the secret scan uses gitleaks rather than a scanner of our own. Data encrypted at rest under a rotatable key is encrypted with Tink, reached through the keyed-encryption component [`tools/keyset-aead`](../../../tools/keyset-aead/README.md), which adds only what Tink's Python package leaves to its user — a ciphertext's key id, the keysets admitted, a verified re-encryption — and its keysets are generated, added to and promoted with Tinkey, Tink's own tool, rather than a keyring, key-file format or keyset command of our own ([`keyset-aead`'s architecture](../../../openspec/specs/keyset-aead/architecture.md)).
