---
tags: [repository, configuration, deployment]
---

# Pool configuration

How the provisioning service is given the pools this capability declares, and what
it refuses of them at startup, as this repository's instance of
[`definition-documents.md`](../../../docs/guidance/engineering/definition-documents.md)
and [`deployment.md`](../../../docs/guidance/engineering/deployment.md). The method
the provisioning service's documents follow, and the order startup imports them in,
are
[`physical-provisioning`'s "Definition documents"](../physical-provisioning/configuration.md#definition-documents).

## A stored pool the service cannot serve refuses startup

A service refuses to start on its own incoherent state, never on a dependency
([`deployment.md`](../../../docs/guidance/engineering/deployment.md#a-service-refuses-to-start-on-its-own-incoherent-state-never-on-a-dependency)).
The provisioning service refuses to start while a
stored resource pool lacks valid advertisement and backing declarations, or names a
provider no handler in its build serves, naming each pool and provider: handlers are
fixed by the build and every write refuses an unknown provider, so such a row comes
from outside the service's write paths, and no pool document can repair it.

## Pool definitions

`pool_definitions_path` names the pool document, a top-level `pools` list; the
provisioning chart sets it from `definitions.pools`. A site that configures none
and stores no pool is seeded once from the document `pool_seed_path` names,
packaged as `seed/pools.yaml` beside the service's `settings.toml`; under Helm
another seed is supplied through `configFiles`. The contract is
[resource-pool management](spec.md);
the format, the seed, and the steps for moving a pool's members to another
provider are in the operator handbook's
["Pool definitions"](../../../docs/operator-handbook.md#pool-definitions).

A pool absent from the document is **disabled**: the document declares what the
deployment offers, and a pool it does not name should not be scheduled
([`definition-documents.md`, "What a document does to entries it stops naming"](../../../docs/guidance/engineering/definition-documents.md#what-a-document-does-to-entries-it-stops-naming)).

A pool's `policy_tags` may state `delivery_deadline_seconds`, in a pool document or
through the pool API alike: a positive whole number of seconds, or the word `none`.
Any other value refuses the write with the stored pool unchanged, a document entry
reporting `invalid_delivery_deadline` at the tag's path. A pool stating nothing
resolves its provider's declared default — 1800 seconds for `vm.ansible`, 7200 for
`bare_metal.ansible`, none for a provider declaring none, as the API-credits provider
does — and a pool stating `none` resolves none. The defaults are each provisioning
adapter's data, not a service setting, and no setting turns the resolved value on or
off ([architecture](architecture.md#capacity-bounds-and-listing-terms)). What the
resolved value bounds, and what a change to the tag does to leases already committed,
are the operator handbook's
["Pool definitions"](../../../docs/operator-handbook.md#pool-definitions).

A pool's `policy_tags` may also state `unconfirmed_funding_seconds`, how long a rate
deal served from the pool outlasts a funded instant no verified payment read confirms:
a positive whole number of seconds, or the word `none`. It is validated through the
same shared check on every write surface, `validate_unconfirmed_funding` in
`kit/resource-pools-contracts`, refusing zero, negatives, fractions, null, booleans and
any other string with the stored pool unchanged, a document entry reporting
`invalid_unconfirmed_funding` at the tag's path. A pool stating nothing, or `none`,
projects no bound: no provider declares a default, since a pool written before the tag
existed would otherwise gain an end on its running deals, and no service-level or
site-wide setting turns a pool's bound on or off. The site projects the tag verbatim in
the pool's `policy_tags`. A storefront reads it from its projection when it first
registers a deal, from the pool the deal's listing binding names, and keeps it for the
deal's life; a projection it cannot yet read leaves the deal's bound unresolved and read
again each servicing cycle
([deal lifecycle, "One end instant, transactional admission"](../deal-lifecycle/architecture.md#one-end-instant-transactional-admission)).
How an operator chooses the value is the operator handbook's
["Pool definitions"](../../../docs/operator-handbook.md#pool-definitions).
