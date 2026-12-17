# Compose one Alkahest fulfillment step

## Why

Once an Alkahest escrow is verified, its seller delivers, publishes a fulfillment
statement on chain against the escrow, and binds the attestation as the obligation's
fulfillment, after which the settlement worker checks the condition and collects. The
chain does not deduplicate that submission, so a retry after an unknown outcome can
create a second attestation. Kit code makes the step safe:
`kit/alkahest`'s `AlkahestFulfillmentPublisher` reports each attempt as published, not
submitted, rejected or outcome unknown, and `kit/settlement-runtime`'s journal records
the submission's intent before it is sent and its reference before the fulfillment
completes, parks an obligation whose outcome is unknown, and counts the parked ones.

One storefront uses that code. The three storefronts take the step three ways:

| | Start | Submission safety | What goes on chain |
|---|---|---|---|
| Bare metal | The settlement worker's ready step (`runtime.py`, `on_ready`; `alkahest_lifecycle.py`, `BareMetalAlkahestLifecycle.ready`), stepped once by settle verify and retried by the worker alone | The kit's journal and publisher: intent, publication, reference, completion; an unknown outcome, or an intent with no reference, parks the obligation | The digest of the deal's lease-ready evidence |
| VM | `SettlementJobCoordinator`, an in-process task the settle route starts (`settlement_composition.py`, `build_vm_settlement_composition`; `kit/settlement-runtime`, `jobs.py`); its worker has no ready step; the `delivery-recovery` loop finishes an interrupted task | A checkpoint of its own on its delivery row, `fulfillment_phase = "onchain_submission_started"`, and a helper of its own (`settlement_stages.py`, `continue_delivery`; `domains/vms/settlement`, `fulfillment.py`); with no chain client the helper returns a simulated reference | The deal's connection details as JSON |
| API credits | The same coordinator (`server.py`; `settlement_stages.py`, `_start`); its worker has no ready step; after a restart only the buyer's status read drives it again (`settlement_stages.py`, `status`) | None: it submits with no recorded intent, and any failure rolls the issuance back and reports an error (`settlement_stages.py`, `continue_delivery`) | Its signed issuance evidence |

Each storefront's files are under its own package:
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/`,
`domains/vms/storefront/src/market_storefront/` and
`domains/apicredits/storefront/src/apicredits_storefront/`.

What follows from the three ways:

- **An extracted concern has two domain-local alternatives beside it.** The publisher
  and the journal's submission operations are kit code, and VM and API credits each
  keep their own instead, which `market-composition`'s "An extracted concern leaves no
  domain-local implementation" rules out.
- **API credits records no intent.** `settlement-servicing`'s "A fulfillment submission
  with an unknown outcome is never repeated" requires a publication without a stable
  operation identity to record its intent before submitting.
- **Two of three storefronts start an escrow deal's delivery from an in-process task.**
  VM's recovery loop finishes what a restart interrupts; API credits waits for its
  buyer to ask again.
- **Only bare metal's status counts parked obligations**
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`).
- **Two declarations of a publisher port have no implementer**
  (`domains/vms/settlement/src/arkhai_vms_settlement/fulfillment.py` and
  `domains/apicredits/storefront/src/apicredits_storefront/services/issuance_evidence.py`,
  `FulfillmentPublisher`).
- **VM and API credits build no client for a configured but disabled mechanism**, which
  leaves the deals accepted under it without servicing; bare metal builds servicing for
  every configured section.

What this change was first written to extract is built. Compute delivery converges
through one family-kit path with one re-drive, a terminal settlement reaches end
service through one step, and the kit owns a seller's close and reopen of a listing
(design D3). No open change owns the step above.

## What Changes

- **One fulfillment step in `kit/alkahest`.** It reserves the obligation's fulfillment,
  asks the storefront to deliver, records the submission's intent, publishes through
  the kit's publisher, records the reference and completes, and it parks the
  obligation where the outcome is unknown. It is generalised from bare metal's step,
  and every storefront's Alkahest seller stage calls it with a delivery hook of its own
  (design D1).
- **VM and API credits take it.** `SettlementJobCoordinator`'s start of an Alkahest
  fulfillment, VM's submission checkpoint and helper, API credits' unjournaled
  submission, and both unimplemented port declarations go. Bare metal's step becomes
  its delivery hook and the evidence it publishes (D1, D8).
- **A compute storefront reports the deals its configuration cannot service, and
  starts** (D4).
- **No evidence envelope and no second publisher** (D5).
- **Nothing gates this change** (D6).

Where the step sits in the compute delivery order, what each domain puts on chain,
what API credits does under an unconfigured mechanism, on an unknown submission
outcome and after a restart, how VM deals in flight cross the change, and what a
marketplace 0.4.0 deployment is owed are open in the design's "Open Questions".

## Capabilities

### Modified Capabilities

- `settlement-servicing`: every storefront's Alkahest fulfillment starts, records its
  submission and is retried through one step.
- `vm-storefront-fulfillment`: the VM storefront's on-chain submission and its
  recovery are the shared step's.
- `api-credits`: issuance for an escrow deal starts from the settlement worker, and a
  submission is journaled.
- `storefront-publication`: bare metal's Alkahest step is the shared one.
- `market-composition`: `kit/alkahest` owns the step, and the storefronts compose it.

`.openspec.yaml` sets `skip_specs` until the design session settles the open
questions. The requirements a design would modify, by title:

- `settlement-servicing`: "A fulfillment submission with an unknown outcome is never
  repeated" and "A fulfillment attempt may be deferred to its domain's convergence".
- `vm-storefront-fulfillment`: "Ambiguous on-chain submission safety", "Foreground and
  restart convergence", "Full settlement convergence ownership" and "A step after
  physical fulfillment defers a VM deal, never fails it".
- `api-credits`: "Verified settlement fulfillment" and "API-credit settlement evidence
  has independent persistence".
- `storefront-publication`: "Complete bare-metal seller lifecycle".
- `market-composition`: "A storefront reports deals its configuration cannot service",
  if the design extends it to API credits (Q3).

### New Capabilities

None.

## Non-Goals

- A route service for a listing's close, pause and resume, and API credits taking the
  compute storefronts' behaviour on those routes. That is
  `kit-owned-storefront-shell`'s (D2).
- VM's carry-over of a seller's close or pause onto the listing that succeeds a
  pre-shape listing. It is a compatibility path of the VM storefront, recorded as
  unowned (D2).
- Compute delivery convergence, the access check, verification against the accepted
  plan, the ready step's cadence, and a seller's close and reopen. Each is built (D3).
- A mechanism-neutral start path, a publisher port in `kit/settlement-runtime`, or a
  verification contribution on the mechanism registration (D1).
- An evidence envelope (D5).
- The buyer's settle status resolving a reference through the kit, one settlement
  evidence store, and what a storefront keeps of a delivery (D7).
- Moving the obligation journal and the servicing worker inside Alkahest, and the
  escrow fields out of the shared carriers. That is `move-escrow-into-alkahest`'s (D6).
- Arkhai payments deals, which adopt no obligation and converge through the payments
  kit's reconciliation pass, and contact-exchange deals, whose reveal binds their own
  obligation.
- Looking up an attestation whose submission outcome is unknown. That is
  `add-alkahest-attestation-reference-query`'s.
- Evidence from a real host or a GPU (D10).

## Dependencies and Related Changes

- **No change gates this one** (D6). The step is settlement code and touches no route,
  so it does not wait for `kit-owned-storefront-shell`.
- **Named `compose-one-alkahest-fulfillment-step`.** Archived changes cite it as
  `kit-owned-listing-and-fulfillment-lifecycles`, its name until 2026-12-11.
- **`move-escrow-into-alkahest`** makes the obligation journal and the servicing jobs
  a library used inside Alkahest and contact exchange, and takes `settlement_verifier`
  off the registration. With this change landed first it moves one fulfillment step
  where it would have moved three. Either order works; that change's design is
  written against whichever state it finds (D6).
- **`add-alkahest-attestation-reference-query`** (blocked on an upstream release)
  plugs its lookup into the publisher's unknown outcome. After this change there is one
  place to inject it, for every storefront.
- **`unify-vm-and-bare-metal-storefronts`** has one settlement worker dispatch each
  record to its registration's hooks. One ready step for both compute registrations
  removes a per-domain branch there (design Q1). Neither change waits for the other.
- **`kit-owned-storefront-shell`** owns the listing route service (D2) and the buyer's
  settle status gap (D7).
- **`hold-the-api-credit-lane-timers`** decides which transitions the API-credit lane
  steps; an escrow deal started from the settlement worker is one more (Q5).
- **Builds on**, all archived: `bare-metal-mock-provisioned-deal` (the publisher, the
  journal's submission operations, the parked state, and bare metal's step),
  `unify-compute-delivery-path` and `serve-running-rate-deals` (one delivery path and
  one re-drive for both compute storefronts), `unbacked-bare-metal-listings`
  (settlement verified against the accepted plan), `resolve-compute-family-findings`
  (the ready step's cadence while delivery is awaited) and
  `end-delivery-when-funding-runs-out` (a terminal settlement reaching end service).

## Impact

`kit/alkahest` (the step); `kit/settlement-runtime` (`jobs.py`, whose coordinator only
the VM and API-credit storefronts call); the VM storefront's `settlement_stages.py`,
`settlement_composition.py` and `delivery_ports.py`, and `domains/vms/settlement`'s
`fulfillment.py`; the API-credit storefront's `settlement_stages.py`,
`settlement_composition.py`, `server.py` and `services/issuance_evidence.py`; the
bare-metal storefront's `alkahest_lifecycle.py`; each storefront's system status;
`docs/operator-handbook.md`; `openspec/specs/settlement-servicing/architecture.md` and
`openspec/specs/compute-delivery/architecture.md`. The provisioning service, the site
authority, the registry and the buyers are not changed.

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag.

- **Deals in flight.** A 0.4.0 VM storefront's database may hold an escrow deal at any
  point of VM's own submission checkpoint, and a 0.4.0 API-credit storefront's an
  escrow deal whose issuance is unfinished or failed. Each keeps its outcome: none is
  submitted twice, and none that failed is issued again. How is the design's Q6 and
  Q7.
- **On chain.** What a 0.4.0 storefront published stays as published. What a new deal
  publishes is the design's Q2.
- **Wire.** No route's path, model or authentication is settled to change. A settle
  response keeps its fields.
- **Packages.** `arkhai-kit-settlement-runtime` loses `SettlementJobCoordinator`,
  `PreparedSettlement` and `FulfillmentOutcome` once no storefront calls the
  coordinator, an incompatible change to that package.
- **Configuration.** No key is added or removed. A section configured and disabled
  comes to be serviced in every storefront (Q3).

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/settlement-servicing/spec.md` and `architecture.md`, "Servicing
  lifecycle"; `openspec/specs/market-composition/spec.md` and `architecture.md`,
  "Package ownership".
- D2: no permanent destination — it says which change owns work, which the change index
  records while both are open.
- D3: no permanent destination — the requirements it names already state it.
- D4: no permanent destination — `market-composition`'s "A storefront reports deals its
  configuration cannot service" already states it.
- D5: no permanent destination — nothing is built.
- D6: no permanent destination — the change index's "Depends on" records it.
- D7: no permanent destination — the roadmap's gap table records who owns each.
- D8: `openspec/specs/storefront-publication/spec.md`, "Complete bare-metal seller
  lifecycle"; `openspec/specs/compute-delivery/architecture.md`, "Domain compositions".
- D9: `docs/development/ROADMAP.md`, Goal 4.
- D10: no permanent destination — `docs/development/TESTING.md` already describes the
  lanes' mock provisioning.
