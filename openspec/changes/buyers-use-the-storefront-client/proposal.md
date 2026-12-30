# Buyers call storefronts through the typed client

> **Owed before this design is settled: reverification against
> [`establish-shared-sdk-contract`](../establish-shared-sdk-contract/design.md)**,
> which on 2026-12-28 took part of this change. It moves production buyers onto generated
> storefront clients, deletes `core_buyer`'s transport, rewrites the tests bound to it, and
> gives the heartbeat, the fulfillment reads and the seller's lifecycle commands generated
> methods. That answers D1, D2, D3, D6 and D7 here, and Q1, Q2, Q4, Q5, Q6, Q7, Q9 and Q10.
> This change keeps the four buyer command behaviours (D9, Q8), the buyer command tests
> that replace a library's name rather than their module's factory (D8), and API credits'
> `chain_name` (Q3). `contract-driven-authenticated-routing`, which the text below names, was
> absorbed by that change and is removed.

## Why

A storefront's routes have a typed client, `StorefrontClient` and
`SyncStorefrontClient` in `arkhai-core-storefront-client`, and every integration and system
test of a storefront is required to call a route through it. A production buyer calls
most routes another way: `core_buyer` signs, sends and verifies storefront requests
with a transport of its own, and each buyer domain builds route strings and bodies on
top of it. A route's contract is therefore implemented twice on the calling side, and
only one of the two is tested against a storefront.

- **Seven kinds of request are built by hand.** Opening and continuing a negotiation,
  the Alkahest settle, API credits' Agreement settle, settle status, the VM deal
  heartbeat and bare metal's three fulfillment reads are each a URL, a body and a
  signed operation written in buyer code over `core_buyer`'s `urllib` transport
  (`core/buyer/src/core_buyer/negotiation_client.py`, `_authenticated_json`;
  `core/buyer/src/core_buyer/orchestration.py`). Two families are typed: the deal
  lifecycle routes and the introduction routes.
- **The two implementations have diverged on the wire.** A production buyer sends a
  selection-only opening with the selection inside the proposal, and the typed client
  sends it beside the proposal; the storefront accepts both. The typed client cannot
  send the `chain_name` API credits' Alkahest settle requires, cannot send a proposal
  its caller built, and does not name the delivery fields every buyer reads from a
  settle status. The buyer can send a continuation action the route's model does not
  admit. No test notices any of it, because no test runs a production buyer against a
  storefront in process.
- **A buyer command cannot be driven in process.** `urllib` takes no transport, so
  the buyers' tests replace names inside `core_buyer`, or `urlopen` itself, where the
  repository's rule is that a command module's factories are its one seam. Seventeen
  buyer test files are bound to the hand-built transport that way.
- **Two routes have no typed client at all.** The storefront test of the VM heartbeat
  signs its requests raw and records that as debt, and the bare-metal storefront's
  tests install the buyer package to reach the fulfillment reads.
- **A permanent requirement names a call production does not make.**
  `buyer-orchestration` says a buyer settles an API-credit payments deal with the
  typed client's `settle_agreement`; no production code calls it, and the API-credit
  buyer sends the equivalent request by hand.
- **The seller's typed lifecycle clients name one command.** They offer a notice, a
  read and a list and take no request ID, so the storefronts' and the deal-servicing
  kit's exact-retry tests send every other seller command through the storefront
  client's generic transport or sign it raw.
- **Four behaviours of the compute buyers' commands are owed and unbuilt.** A compute
  buyer can send a private SSH key to a seller. In the bare-metal buyer an invalid
  demand leaves a started run that nothing ends, `result` and `access` print a
  response body no model holds, and `buy` and `request-introduction` each repeat the
  start of a run.

The server-side counterpart is `contract-driven-authenticated-routing` and the
storefronts' share of it that `kit-owned-storefront-shell` took: every route declared
once and served from its declaration. This change is the calling side: every
production buyer's request is built by the client that declaration has.

## What Changes

- **Production buyers reach a storefront through typed clients alone.** Negotiation,
  the Alkahest settle, API credits' Agreement settle and settle status go through the
  storefront client's methods; the heartbeat and bare metal's fulfillment reads gain
  typed clients. `core_buyer`'s own signing transport and the helpers built on it are
  deleted (design D1, D2).
- **The typed client gains what production needs and it lacks**: publisher trust
  resolved for each request, a proposal its caller built, and the status fields
  buyers read. How each is done is open (Q1, Q2, Q4).
- **Each difference between what a buyer sends and what the typed client sends
  converges on one form**, listed with the form chosen (Q2, Q3, Q7).
- **The seller's typed lifecycle clients name every seller command and take a
  request ID**, and the tests that sign around them use them (D7).
- **Buyer command tests replace their module's own factories and nothing else**
  (D8).
- **Four buyer command behaviours are built** (D9): one SSH-key rule for both compute
  buyers and, in the bare-metal buyer, the demand validated before a run starts,
  `result` and `access` decoded against closed models, and one run shape for `buy`
  and `request-introduction`.
- **The change is filed with the route-contract work, not with Goal 4**, and waits
  for no change (D3, D4).

Where per-request trust lives, what an opening carries, what becomes of `chain_name`,
how errors and the retry predicate are read, where the two domain-contributed clients
live, the SSH-key rule's exact acceptance and what is owed to a release are open in
the design's "Open Questions".

## Capabilities

### Modified Capabilities

- `buyer-orchestration`: a production buyer reaches a storefront route through its
  typed client, and the four buyer command behaviours of D9. The design's Q12 names
  the requirements: those added, and "An approved payment deal is handed off by its
  domain's route", "EVM settlement is the typed client's separate call" and "The
  typed client settles Agreement deals apart from EVM deals", which are modified or
  come to describe production.
- `deal-lifecycle`: the seller's typed client names every seller command and takes a
  request ID. Whether that is a requirement or the companion's description alone is
  the design's Q12.

`.openspec.yaml` sets `skip_specs` until the design session settles the open
questions; the design's Q12 names the requirements to be modified and added.

### New Capabilities

None.

## Non-Goals

- The introduction routes' clients, which contact exchange owns and which are typed
  (D5).
- The payment hand-off of a VM or bare-metal deal, which is the lifecycle client's
  `commit` (D5).
- How an exact retry is identified, which the version 3 request profile and the
  storefront client settle (D5).
- Retiring the settle, settle-status and refund routes: `move-settle-out-of-core`
  (D2).
- Declaring a storefront's routes in a contract table and binding them from it:
  `kit-owned-storefront-shell` (D3).
- Which program serves bare metal's routes: `unify-vm-and-bare-metal-storefronts`
  (D10).
- A storefront's own refusal of private-key material in a provision payload. D9's
  SSH-key rule is the buyer's check and changes no wire model.
- The storefronts' operator command tests, which stay an unowned gap of the roadmap's
  Goal 4 (D8).
- Registry, account-issuer, payments and mediation calls, which are not storefront
  routes.
- Evidence from a real host or a GPU (D11).

## Dependencies and Related Changes

- **No dependency** (D4).
- **`kit-owned-storefront-shell`** declares every shared storefront route in one
  contract table and builds the typed client's requests from it. Either order works:
  this change's callers use the client's methods whichever form those are built from,
  and what this change adds to the client becomes rows of that table when it exists
  (D3). Whichever lands second reverifies against the other.
- **`contract-driven-authenticated-routing`** is the server-side counterpart for the
  registry and deal-servicing: a route served from its contract. The two share no
  code.
- **`move-settle-out-of-core`** retires the settle, settle-status and refund routes
  and `settle_agreement` in favour of the lifecycle routes. It is expected after this
  change's settle migration, and then replaces one typed call with another at each
  call site; neither waits on the other (D2).
- **`unify-vm-and-bare-metal-storefronts`** deletes bare metal's storefront program;
  the compute storefront serves the fulfillment reads for bare-metal records, at the
  same paths. A buyer changes nothing (D10).
- **Took from `bare-metal-and-credits-domain-stacks`** (archived 2026-12-11; its
  tasks 4b.6, 4b.8 and 4b.10) the four buyer command behaviours of D9. That change
  drafted two of them as requirements, "Bare-metal demand is exact and
  buyer-bounded" and "Bare-metal result and evidence decode strictly", which were
  never settled and are not in `buyer-orchestration`; this change writes the
  requirements it settles.
- **Took two unowned gaps of the roadmap's Goal 4**: the seller lifecycle clients,
  whole (D7), and the buyers' half of the command-test seam (D8), whose storefront
  half the roadmap still records as unowned.
- `discover-open-ended-compute-listings` edits the same buyer packages. Whichever
  lands second reverifies against the other.
- `align-package-paths-with-layers` moves `arkhai-core-storefront-client` to the path its
  layer gives it; nothing here depends on the path.
- **Builds on**, all archived: `settle-through-arkhai-payments` (the typed settle
  calls, and the first finding that the typed client could not express a request
  buyers sent), `redesign-authenticated-requests` (the version 3 profile, exact retry
  and the client's request memory), `unify-introduction-custody` (clients as typed
  methods over the storefront client's transport, built per command from resolved
  trust) and `agreed-evidence-and-early-termination` (the lifecycle routes and their
  client).

## Impact

`arkhai-core-storefront-client`; `core/buyer` (`negotiation_client.py`, `orchestration.py`
and the package's exports), which gains the storefront client as a dependency; the VM
buyer (`settlement_stages.py`, `arkhai_payments.py`, `buy_orchestrator.py`,
`service_cli.py`, `common.py`, `escrow_client.py`); the API-credit buyer
(`payments.py`, `settle_cli.py`, `escrow_client.py`), which gains the storefront
client as a dependency; the bare-metal buyer (`storefront_calls.py`, `cli.py`) and the
package that comes to hold its fulfillment client and response models (Q6);
`arkhai-kit-deal-lifecycle-client` (`seller.py`); the buyers' tests, the storefronts'
heartbeat and fulfillment-read tests and `kit/deal-servicing`'s route tests. Under
Q3's recommendation, the API-credit storefront's settle request model.

Compatibility is read against the release tags `marketplace-v0.4.0`, the newest, and
`market-cli-v0.5.0` to `market-cli-v0.5.3`, the last of the buyer CLI's earlier
series. A 0.4.0 buyer signs the version 2 request profile, which a storefront on this
branch refuses, and the reverse holds too; a CLI of the earlier series signs with
headers no storefront since has read. So no request form here is shared with a
released counterpart. What a released buyer holds, its run logs and evidence store,
stays readable. The detail, and the case of a later release tagged before this change
lands, is the design's Q11.

- **Packages.** Removing `core_buyer`'s exported helpers is an incompatible interface
  change: it takes a minor version of `arkhai-core-buyer` and moved lower bounds in
  the buyer domains, and no shim
  (`docs/guidance/repository/package-versions.md`, "Before 1.0.0").
- **Wire.** No storefront route's path, signed operation or response changes. What a
  buyer sends for a selection-only opening changes to a form storefronts already
  accept (Q2). Whether API credits' settle request stops carrying `chain_name` is Q3.
- **Buyer commands.** A key argument that is not one OpenSSH public-key line is
  refused where it was sent on; a `result` or `access` body carrying a property its
  model does not name is refused where it was printed; error text in a run log may
  differ (Q5).
- **State.** No record, run-log event or configuration key changes form.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification: `buyer-orchestration` and its companion;
  `deal-lifecycle`'s companion; with them
  `docs/guidance/repository/test-placement.md`.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/buyer-orchestration/spec.md`, a requirement that a production
  buyer reaches a storefront route through its typed client;
  `openspec/specs/buyer-orchestration/architecture.md`, "Identity-first execution".
- D2: `openspec/specs/buyer-orchestration/spec.md`, "An approved payment deal is
  handed off by its domain's route", "EVM settlement is the typed client's separate
  call" and "The typed client settles Agreement deals apart from EVM deals", whose
  scenarios come to describe production.
- D3: no permanent destination — the change index's campaign records where the change
  is filed, and `docs/guidance/engineering/implementation.md`, "Route contracts and
  their HTTP binding", already states that a route has one typed client.
- D4: no permanent destination — the change index's "Depends on" records it.
- D5: no permanent destination — each item is already stated where it is held:
  `openspec/specs/contact-exchange-settlement/spec.md`,
  `openspec/specs/buyer-orchestration/spec.md` and
  `openspec/specs/marketplace-identity/spec.md`.
- D6: no permanent destination — a convention of the buyer commands' code, which the
  introduction commands already follow.
- D7: `openspec/specs/deal-lifecycle/architecture.md`, "Package and counterpart
  boundaries".
- D8: `docs/guidance/repository/test-placement.md`, "Unit tests", whose paragraph on
  command modules names the buyer CLIs that have the shape.
- D9: `openspec/specs/buyer-orchestration/spec.md`, a requirement for each of the
  four behaviours.
- D10: no permanent destination — it says another change leaves the buyer alone,
  which that change's documents record.
- D11: no permanent destination — it says what evidence is not owed.
