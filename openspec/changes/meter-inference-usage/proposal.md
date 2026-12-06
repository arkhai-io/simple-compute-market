## Why

`compose-inference-domain-stack` charges one credit per admitted request. That
proves the market, not the product: a five-token greeting and a
forty-thousand-token summarization cost the same, which no seller will price
and no buyer should accept. The request path that charges it is a reverse
proxy, the gateway, bound to one listing per process, which a deployment
cannot run behind its own gateway or ingress.

An inference request's cost is unknown until it finishes, and the provider,
not the storefront, is on the request path. So the provider must admit
synchronously against something it holds, and the storefront, which sells and
keeps the commercial account, must price what the provider reports.

## What Changes

- **A metering service any ingress can call.** It runs in the provider's
  cloud. Before a model server sees a request, it checks the key against its
  grant; it resolves the route and model from the inventory; it measures
  tokens from the response, streams included, forcing
  `stream_options.include_usage` and draining on a client's disconnect. There
  is no reverse proxy in the marketplace.
- **The ledger split.** The provider's authority keeps the key and its grant:
  a spending allowance, synchronously enforced, equal in version 1 to the full
  purchase. The storefront keeps a commercial ledger fed by the provider's
  signed usage reports and prices usage into it. The storefront is never on
  the request path.
- **Usage both ways.** The provider sends signed usage reports, which the
  storefront prices; the storefront renews or revokes grants; the provider
  stops admitting under a spent or revoked grant. Usage admitted beyond a grant
  is the provider's loss.
- **Evidence.** Every admitted request yields a signed usage report kept as
  dispute evidence; an open-weight model's count can be recounted with its
  public tokenizer. A failed upstream request costs nothing.
- **A thin meter, written here**, rather than an imported metering product.
- **The gateway goes.** `domains/api/gateway` is removed; the OpenAI request
  and usage parsing moves under `domains/inference`; the family keeps an
  ingress-neutral gate.

## Capabilities

### Modified Capabilities

- `inference`: admission against a grant before the model server; per-token
  charging from measured usage; streaming, disconnect and failure follow the
  charge derivation; signed usage reports.
- `api-family`: the grant is a spending allowance; the gateway distribution is
  removed; the gate is ingress-neutral.
- `market-composition`: the storefront keeps a commercial ledger of priced
  usage, fed by the provider's reports.
- `test-compatibility`: cross-language conformance covers metered admission.

## Non-Goals

- No dependency on a gateway product.
- No zero-knowledge or trusted-execution proofs of usage (version 2).
- No postpaid invoicing.
- No embeddings, image, or audio metering.

## Dependencies and Related Changes

- **Depends on** `inventory-api-family-routes`: the meter resolves the route
  and model from it.
- `add-inference-domain-contract` (archived) owns the charge derivation this
  enforces.
- `report-api-family-balances-to-buyers` reads the ledger this change places
  on the storefront.
- `market-composition` says a storefront stores no balance; whether the
  commercial ledger needs that requirement changed is settled in design.

## Impact

- Touched: the api family's authority (grant allowance), gate and gateway
  (removed); a metering service; the inference domain (request and usage
  parsing); the storefronts (the ledger, pricing of usage reports); the
  inference stack, scenarios and conformance fixture.
- Wire: grant renewal and revocation, signed usage reports. Database: the
  authority's grants; the storefront's ledger. Deployment: the metering
  service replaces the gateway.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `market-composition`, `test-compatibility`.
- [x] `docs/development/ARCHITECTURE.md` — the authority for a key's allowance
      and for the commercial ledger; the inference request flow.
- [x] `docs/development/TESTING.md` — the metered conformance cases.

## Decisions for design

The owner's positions on the maintainers' review, to be stated as proposed
decisions: the grant is a spending allowance, not a time window; the meter is
written here rather than imported (the review leans towards importing
LiteLLM's core, so this is raised with the maintainers). Still open: the
source of the pre-flight token estimate.

## Status

Design phase. Reworked from its earlier starter proposal (holds on the
authority, behind the gateway) to the maintainers' design review of the
inference fork (2026-11-11). The delta under `specs/` predates the rework;
design replaces it.
