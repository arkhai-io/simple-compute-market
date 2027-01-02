# Capability Documentation Index

This directory describes the implemented system by capability, as [`openspec/README.md`, "What a capability is"](../README.md#what-a-capability-is) defines one.

- `spec.md` is the normative, machine-validated contract: observable behavior, invariants, ownership, and acceptance scenarios.
- `architecture.md` is optional durable explanatory context: conceptual models, design motivation, trade-offs, relationships, and current limits.
- A capability organized by an index keeps that context in its `README.md` instead, its human-readable description with its diagrams, and has no `architecture.md`; its `index.md` lists its requirements by id under the parts and groups of its table of contents, with the ids it retired (the pattern is `arkhai-change-workflow`'s guidance, "A capability organized by an index").
- [`docs/development/ARCHITECTURE.md`](../../docs/development/ARCHITECTURE.md) is the repository-wide map connecting the capabilities.
- [`openspec/changes/`](../changes/) contains proposed transitions and temporary implementation plans.

An architecture companion does not replace a normative requirement. When explanatory prose states behavior implementations must satisfy, the owning `spec.md` must also express that invariant. OpenSpec currently validates and synchronizes only `spec.md`; changes that accept durable rationale must name the companion-file promotion explicitly, and so must changes to an indexed capability's requirements, for its `index.md`.

## Capabilities

| Capability | Normative contract | Architecture and rationale |
|---|---|---|
| API credits | [Spec](api-credits/spec.md) | [Architecture](api-credits/architecture.md) |
| Build inventory (`build-inventory`) | [Spec](build-inventory/spec.md) | — |
| OpenAPI build (`openapi-build`) | [Spec](openapi-build/spec.md) | — |
| Buyer orchestration | [Spec](buyer-orchestration/spec.md) | [Architecture](buyer-orchestration/architecture.md) |
| Buyer compute RFQs | [Spec](buyer-compute-rfqs/spec.md) | [Architecture](buyer-compute-rfqs/architecture.md) |
| CLI query language | [Spec](cli-query-language/spec.md) | [Architecture](cli-query-language/architecture.md) |
| Compute delivery | [Spec](compute-delivery/spec.md) | [Architecture](compute-delivery/architecture.md) |
| Compute provisioning contract | [Spec](compute-provisioning-contract/spec.md) | — |
| Contact-exchange settlement | [Spec](contact-exchange-settlement/spec.md) | — |
| Deal lifecycle | [Spec](deal-lifecycle/spec.md) | [Architecture](deal-lifecycle/architecture.md) |
| Deployment and state | [Spec](deployment-state/spec.md) | [Architecture](deployment-state/architecture.md) |
| frp grant admission | [Spec](frp-grant-admission/spec.md) | [Architecture](frp-grant-admission/architecture.md) |
| Eventing | [Spec](eventing/spec.md) | [Architecture](eventing/architecture.md) |
| Fulfillment | [Spec](fulfillment/spec.md) | [Architecture](fulfillment/architecture.md) |
| Injected time | [Spec](injected-time/spec.md) | [Architecture](injected-time/architecture.md) |
| Introduction custody | [Spec](introduction-custody/spec.md) | [Architecture](introduction-custody/architecture.md) |
| Introduction delivery | [Spec](introduction-delivery/spec.md) | [Architecture](introduction-delivery/architecture.md) |
| Keyed encryption (`keyset-aead`) | [Spec](keyset-aead/spec.md) | [Architecture](keyset-aead/architecture.md) |
| Market change workflow | [Spec](market-change-workflow/spec.md) | [README](market-change-workflow/README.md), [index](market-change-workflow/index.md) |
| Market composition | [Spec](market-composition/spec.md) | [Architecture](market-composition/architecture.md) |
| Marketplace identity | [Spec](marketplace-identity/spec.md) | [Architecture](marketplace-identity/architecture.md) |
| Negotiation protocol | [Spec](negotiation-protocol/spec.md) | [Architecture](negotiation-protocol/architecture.md) |
| Physical provisioning | [Spec](physical-provisioning/spec.md) | [Architecture](physical-provisioning/architecture.md) |
| Planning governance | [Spec](planning-governance/spec.md) | — |
| Registry discovery | [Spec](registry-discovery/spec.md) | [Architecture](registry-discovery/architecture.md) |
| Resource-pool management | [Spec](resource-pool-management/spec.md) | [Architecture](resource-pool-management/architecture.md) |
| Review artifacts | [Spec](review-artifacts/spec.md) | [Architecture](review-artifacts/architecture.md) |
| Service API contracts | [Spec](service-api-contracts/spec.md) | [Architecture](service-api-contracts/architecture.md) |
| Settlement configuration | [Spec](settlement-configuration/spec.md) | [Architecture](settlement-configuration/architecture.md) |
| Settlement servicing | [Spec](settlement-servicing/spec.md) | [Architecture](settlement-servicing/architecture.md) |
| Site capacity | [Spec](site-capacity/spec.md) | [Architecture](site-capacity/architecture.md) |
| Storefront publication | [Spec](storefront-publication/spec.md) | [Architecture](storefront-publication/architecture.md) |
| Testing and compatibility | [Spec](test-compatibility/spec.md) | [Architecture](test-compatibility/architecture.md) |
| VM storefront fulfillment | [Spec](vm-storefront-fulfillment/spec.md) | [Architecture](vm-storefront-fulfillment/architecture.md) |


## Settlement documentation ownership

| Current contract | Permanent home |
|---|---|
| Peer mechanism registration, typed configuration, readiness, and account/credential separation | [Settlement configuration](settlement-configuration/spec.md) and [architecture](settlement-configuration/architecture.md) |
| Exact Agreement bytes and shared opaque `settlement_data` persistence | [Negotiation protocol](negotiation-protocol/spec.md) |
| Post-commitment counterparts, lifecycle terms, end/admission journals, seller notice, the rate buyer end, evidence, cases and current limits | [Deal lifecycle architecture](deal-lifecycle/architecture.md) |
| Mandate derivation, rate and setup parts, the composed payments transaction adapter, transaction identity, signed receipts/snapshots, retry, and refund authority | [Settlement servicing](settlement-servicing/spec.md) and [architecture](settlement-servicing/architecture.md) |
| Recurring payments presets and the servicing declaration's doors | [Storefront publication](storefront-publication/spec.md) and [architecture](storefront-publication/architecture.md) |
| The buyer's watchdog | [Buyer orchestration architecture](buyer-orchestration/architecture.md#the-buyers-watchdog) |
| Negotiate → settle → provision composition and external payments authority | [Market composition](market-composition/spec.md) and [repository architecture](../../docs/development/ARCHITECTURE.md) |
| Receipt-gated selected-site execution and idempotent credit issuance | [Physical provisioning](physical-provisioning/spec.md) and [API credits](api-credits/spec.md) |
| Compute delivery order after verified settlement: Agreement window, authorization, activation before billing start, the undelivered hand-off and live credential reads | [Compute delivery](compute-delivery/spec.md) and [architecture](compute-delivery/architecture.md) |
| Package/deployment ownership and scoped validation evidence | [Deployment](deployment-state/spec.md) and [testing](test-compatibility/spec.md) |

## Reading order

For a cross-cutting change:

1. Start with the repository-wide architecture map.
2. Read the owning capability's companion for design intent and limits: its `README.md` where it has an `index.md`, otherwise its `architecture.md`.
3. Read its `spec.md` for the enforceable current contract.
4. Inspect active changes for proposed deltas before editing either permanent document.
