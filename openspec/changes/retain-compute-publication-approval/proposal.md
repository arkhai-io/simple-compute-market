## Why

New compute sellers need to approve the exact terms of a listing before their
storefront publishes it, including through a restart. Today the only way to keep a
publication candidate private is the lifecycle pause, which is process-local, holds
every loop — deal servicing and site-projection loads among them — and clears on
restart. The preview (`publish --dry-run`) is a read: it records nothing and shows a
new listing's derivation key, not its terms. An eligible new or changed candidate
therefore enters automatic publication as soon as the loops run, before any operator
has confirmed its terms. Listings already approved must still be maintained, and
existing deals serviced.

## What Changes

- **Publication approval is a storefront setting.** Each VM and bare-metal storefront
  reads `[capacity].publication_approval`, `automatic` (the default, as released
  storefronts publish) or `operator`. New self-service storefronts — the seller
  quickstarts and the charts' seller production examples — set `operator` (design
  D1).
- **In operator mode an approval binds exact terms.** A new listing, or a change to a
  published listing's terms of sale, is published only once an operator has approved
  its derivation key at a digest of the identity and term fields the domain's own
  listing comparison names, a versioned document in RFC 8785 canonical JSON. A stale
  approval is refused; a reopen with unchanged terms, a disclosure-only refresh and a
  principal rotation need none. A paused or seller-closed pre-shape VM listing's
  carried successor keeps its predecessor's approved terms and publishes only on its
  seller's resume or reopen; a cycle refreshes any paused VM listing no registry holds,
  one its seller created paused included, without publishing it, in either mode, which
  also corrects a cycle publishing it in automatic mode today; a paused listing some
  registry accepted keeps closing, reopening and republishing with its source (D2, D7).
- **Approvals are durable and separate from listings.** An approval is a row keyed by
  derivation key, terms digest and withdrawal epoch, recording who approved and when; a stored listing
  is its own approved baseline, because every way a row comes to be stored approves its
  terms, so the migration adds tables and backfills nothing. Approvals are scoped to a
  key's withdrawal epoch, so a withdrawn settlement option, or a listing closed for
  having none, returns only on a fresh approval; an approval of an earlier epoch is
  retained as `[capacity].publication_approval_retention_seconds` configures, its age
  measured from its key's latest withdrawal, with no limit by default. An approval names
  the epoch its operator previewed, compared as it is recorded, so none carries across a
  withdrawal, and no path outside the publication cycle reopens a listing closed for
  having no option (D3). A repeated approval publishes nothing twice, through the
  existing local-record-first rule (D9).
- **Registries end up with the approved terms, whatever interrupts a send.** In operator
  mode, convergence compares what each registry last accepted with what the stored listing
  would publish, built by the builder the send itself uses, and resends where they
  differ; one listing's sends take turns, each recorded as failed until its registry
  answers, and a separate short lock keeps local checks and writes atomic without ever
  waiting on a send. A paused listing whose first publication got no answer is the one
  exception: a registry may show older terms until its seller resumes it. A legacy
  acceptance is retained by an additive migration. Automatic mode and API credits
  converge as released (D7, D9).
- **Acceptance and resume respect current permissions.** In operator mode no
  negotiation, one already open included, is accepted on a closed listing or withdrawn
  terms, and a resume sends none; accepted rentals continue. Automatic mode's acceptance
  gains one check alone: bare metal refuses a negotiation whose accepted escrow entry was
  removed, as VM refuses a removed option (D15).
- **A rate-only change treats an open negotiation alike on VM and bare metal.** In either
  mode, when only the numbers of a published listing's rates change, an open negotiation
  continues at the rates it opened on and a new one is priced at the new rates. A
  deliberate counter is agreed as named: an amount on a flat price, a multiplier with its
  derived payment on a family-priced listing. VM, which refuses such a negotiation today,
  records the listing each opens on, and matches a repriced option only one to one. No
  support is kept for negotiations opened before the upgrade: a VM storefront is upgraded
  only with no unfinished negotiation, checked on a backup taken after it stops (D16).
- **Approved listings keep serving.** While changed terms await approval, a listing
  keeps its approved terms and reopens at them on availability. A settlement option
  the storefront's configuration or a mechanism's readiness rules out is withdrawn
  without approval, as withdrawals and seller closes are, while adding an option needs
  approval; each domain classifies every approved option on its own, by its mechanism
  and by the configuration's per-option checks such as the rate servicing declaration,
  so an unreachable mechanism's option is kept while a ruled-out one is withdrawn; while
  a mechanism is unknown, or a registry whose recommended dispute authorities the
  options carry is unread, a change or a new candidate is held rather than offered for
  approval. A seller who removes every settlement choice closes the listing at the next
  cycle, and only a fresh approval reopens it; input that cannot be read is never taken
  for a removal. Deal servicing is untouched (D4, D8).
- **The operator previews, then approves.** The preview reports each candidate
  awaiting approval with its identity, terms, digest and withdrawal epoch; `publish
  approve <derivation-key> --terms <digest> --epoch <n>`, signed with the operator's
  existing administrator credential, records the approval and wakes the publication loop,
  and refuses an unknown key, an underivable or held candidate, an epoch a withdrawal has
  passed, a malformed digest and a stale one each with its own code or reason, an unmatched key being retryable while any site's
  derivation fails;
  system status reports the mode and every candidate awaiting approval (D10, D11).
- **The gate is the publication kit's.** `kit/capacity-publication` owns the store,
  the gate's decision, the routes and the status entries; each domain's publish,
  reconcile and refusal paths call the gate, and each domain supplies its
  identity-and-terms hook, a write of narrowed terms, a reopen at stored terms, and
  whether a seller removed every choice or a listing is withheld. A bare-metal refresh
  writes only what was approved, in automatic mode too, where the permanent identity
  requirement already asks it (D6). The lifecycle pause and the listing pause are
  unchanged (D7).
- **The seller quickstarts replace their pause recipe** with preview and approve, in
  the last implementation round, after the documentation-only #427 lands (D5).

## Capabilities

### Modified Capabilities

- `storefront-publication`: the publication approval mode, what an approval binds, its
  durable record, approved listings while a change waits, the preview and status
  entries; the publication loop's, registry convergence's and the no-settlement-option
  requirements qualified by the mode.
- `market-composition`: the kit owns publication approval, and the order and repair of a
  listing's registry sends, beside the capacity and publication lifecycle; the
  negotiation runtime gains an optional acceptance guard.
- `negotiation-protocol`: a rate-only change no longer refuses an open VM negotiation, over
  a flat or a family-priced listing, and a negotiation with no recorded opening is refused.

### New Capabilities

None.

## Acceptance

All against disposable local registries and synthetic provisioning fixtures, through
the normal CLI path, for both VM and bare-metal storefronts in operator mode:

- New eligible inventory is previewed and the storefront restarted before approval:
  nothing reaches a registry. Approving the exact preview publishes one listing, read
  back with the buyer's normal client after another restart.
- Terms changed after the preview refuse the stale approval; a second, already
  approved pool stays current; a withdrawal and existing deal servicing continue while
  an approval is pending.
- A repeated approval, a lost publication response, and an interruption at any point of a
  send publish no duplicate, and each registry ends holding the listing's stored terms, read
  back from the registry itself, a withheld listing excepted until its seller resumes it; an unavailable or unbuildable candidate is held, distinct from a
  deliberate withdrawal.
- An upgrade keeps previously published listings, compared by captured identity and
  signed terms; a storefront in automatic mode publishes as before.
- A VM storefront's carried paused and seller-closed pre-shape successors publish at
  their carried terms only on their seller's resume or reopen, and a changed term of
  either awaits approval.
- A settlement option the configuration rules out is withdrawn without approval while
  the listing's other pending change still waits; a seller's own removal of an option
  or a rate awaits approval.
- An approval previewed before a withdrawal records nothing after it, however late it
  arrives.
- A seller's removal of every settlement choice closes the listing at the next cycle while
  an accepted rental runs to its end, and only a fresh approval reopens it; an outage, a
  malformed declaration or a disabled mechanism closes nothing on that ground.
- A negotiation open before a close or withdrawal is not accepted on what was withdrawn,
  and a resume sends no withdrawn term.
- After a rate-only change, the same cases end the same way on VM and bare metal: an open
  negotiation is priced at its opening rate, a new one at the new rate, and a deliberate
  counter is agreed as named; a removed option or accepted escrow entry still refuses, in
  either mode.
- A withdrawn option whose mechanism returns, and a listing closed for having no option,
  publish again only on a fresh approval, while an availability close reopens without
  one.
- A treatment withdrawn from the rate servicing declaration withdraws its options
  without approval; a change, or a new candidate, waits out an unreachable mechanism or
  an unread registry without being offered for approval, and its approval is refused
  while it is held; a carried paused successor, and a VM listing created paused, are
  refreshed locally and published only on their seller's resume, while a published listing
  paused since returns with its source.

## Non-Goals

- Approval by marketplace staff, a seller application, new hosts, inventory, rate
  editing or billing policy.
- Any live registry publication, real rental or provider action.
- Comparing accepted terms, or ordering sends, in automatic mode or for API credits, and
  any change to the registry's protocol, which orders no publications of one listing. Both
  are unowned gaps in the change index.
- API-credit publication (D13), a per-pool approval mode, and carrying an approval to
  the successor of an open, unpaused pre-shape listing (design, Open Questions).
- Seller guide improvements other than the approval recipe, and the account and
  credential connection, which remain their own work.

## New paths

The paths this change creates, as its plan names them:

- `kit/capacity-publication/src/market_capacity_publication/approvals.py`
- `kit/capacity-publication/src/market_capacity_publication/migrations.py`
- `kit/capacity-publication/src/market_capacity_publication/approval_contract.py`
- `kit/capacity-publication/src/market_capacity_publication/approval_routes.py`
- `kit/capacity-publication/src/market_capacity_publication/approval_client.py`
- `kit/capacity-publication/src/market_capacity_publication/approval_derivation.py`
- `kit/capacity-publication/tests/unit/test_approval_derivation.py`
- `kit/capacity-publication/tests/unit/test_publication_gate.py`
- `kit/capacity-publication/tests/unit/test_approval_routes.py`
- `kit/capacity-publication/tests/integration`
- `kit/capacity-publication/tests/integration/test_approval_store.py`
- `kit/settlement-runtime/src/market_settlement_runtime/option_classification.py`
- `kit/settlement-runtime/tests/unit/test_option_classification.py`
- `domains/vms/storefront/src/market_storefront/services/publication_approval.py`
- `domains/vms/storefront/tests/unit/test_publication_approval_hook.py`
- `domains/vms/storefront/tests/integration/test_publication_approval.py`
- `domains/vms/storefront/tests/integration/test_publication_approval_routes.py`
- `domains/vms/storefront/tests/integration/test_publication_approval_journeys.py`
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_approval.py`
- `domains/bare_metal/storefront/tests/test_publication_approval_hook.py`
- `domains/bare_metal/storefront/tests/test_publication_approval.py`
- `domains/bare_metal/storefront/tests/integration/test_http_publication_approval.py`
- `domains/bare_metal/storefront/tests/integration/test_publication_approval_journeys.py`
- `kit/capacity-publication/src/market_capacity_publication/listing_locks.py`
- `kit/capacity-publication/src/market_capacity_publication/permissions.py`
- `kit/capacity-publication/tests/unit/test_listing_locks.py`
- `kit/capacity-publication/tests/unit/test_permissions.py`
- `kit/capacity-publication/tests/integration/test_registry_sends.py`
- `kit/capacity-publication/tests/integration/test_registry_acceptances.py`
- `kit/negotiation-runtime/tests/unit/test_acceptance_guard.py`
- `kit/policy/tests/unit/test_settlement_option_counterpart.py`
- `domains/vms/storefront/src/market_storefront/services/publication_permissions.py`
- `domains/vms/storefront/tests/registry_app.py`
- `domains/vms/storefront/tests/integration/test_publication_permissions.py`
- `domains/vms/storefront/tests/integration/test_publication_approval_startup.py`
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication_permissions.py`
- `domains/bare_metal/storefront/tests/registry_app.py`
- `domains/bare_metal/storefront/tests/integration/test_publication_permissions.py`
- `domains/bare_metal/storefront/tests/unit/test_publication_permissions_match.py`

## Dependencies and Related Changes

- No change gates this one.
- `unify-vm-and-bare-metal-storefronts` and `kit-owned-storefront-shell` move and merge
  the storefronts this change touches; the gate sits in `kit/capacity-publication` so
  it carries through both (D6).
- The quickstart round follows the documentation-only pull request #427 onto the
  landing branch (D5). #427 is a pull request, not a change, and gates nothing: if it
  has not landed when that round starts, the owner chooses then between waiting and
  editing the guides as they stand.

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification: `storefront-publication` (spec, companion and
  `configuration.md`), `market-composition` (spec and companion) and
  `negotiation-protocol` (spec and companion).
- [ ] New subsystem specification
- [ ] No permanent documentation change

Beside them: the operator handbook, both seller quickstarts, the charts' seller
production examples, the engineering guidance's `configuration.md`, the migrations listed
in `docs/development/DEPLOYMENT_AND_CONFIG.md`, and the release handbook's pending
retirements.

### Knowledge to promote

- D1: the setting, its default and its startup refusal, to
  `openspec/specs/storefront-publication/spec.md` and its `configuration.md`, a new
  section "Publication approval"; why the default stays automatic (the hosted
  topology) to `openspec/specs/storefront-publication/architecture.md`, "Autonomous
  publication"; the operator mode to the charts' seller production examples and both
  seller quickstarts; the principle that a new configuration key defaults to the
  behaviour of the last release to `docs/guidance/engineering/configuration.md`.
- D2: what an approval binds and what a material change is, to
  `openspec/specs/storefront-publication/spec.md`, and the shared definition of a term
  of sale to its companion, "Listing identity".
- D3: the durable approval record and the stored listing as its approved baseline, to
  `openspec/specs/storefront-publication/spec.md` and its companion, a new section
  "Publication approval"; the approval record's retention setting to the
  storefront-publication `configuration.md`'s "Publication approval"; the previewed epoch
  an approval names, and why it is no part of the digest, to the companion's same section.
- D4: approved terms kept while a change waits, and what proves a seller removed every
  settlement choice, to `openspec/specs/storefront-publication/spec.md` and the
  companion's "Holding or closing a listing the storefront cannot fully derive".
- D5: the approval recipe, to `docs/seller-quickstart.md` and
  `docs/bare-metal-seller-quickstart.md`.
- D6: the kit's ownership, to `openspec/specs/market-composition/spec.md` and
  `openspec/specs/market-composition/architecture.md`, "Storefront composition kit".
- D7: the reconcile path's local refresh of a paused VM listing no registry holds, and
  which paused listings those are, to
  `openspec/specs/storefront-publication/spec.md`, "A cycle never publishes a paused VM
  listing no registry holds", and the companion's "Autonomous publication"; the
  lifecycle pause keeps its recorded requirements unchanged. The kit's two migrations (D3,
  D7) to `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", and the
  legacy acceptance's retirement to `docs/release-handbook.md`, "Compatibility to retire".
- D8: closes needing no approval, and what a seller's create and reopen approve, to
  `openspec/specs/storefront-publication/spec.md` and the companion's "Durable seller
  close".
- D9: the comparison of accepted terms and the serialized, recorded sends, to
  `openspec/specs/storefront-publication/spec.md`, "Registries converge on each listing's
  local status", and the companion's "Registry convergence", with the limit that a registry
  orders no publications.
- D10: the preview and approve commands and routes, to
  `openspec/specs/storefront-publication/spec.md` and `docs/operator-handbook.md`,
  "Administering a storefront from an operator's machine".
- D11: the `awaiting_approval` entries, to
  `openspec/specs/storefront-publication/spec.md` and the companion's "Autonomous
  publication".
- D15: what acceptance and resume recheck, to `openspec/specs/storefront-publication/spec.md` and the companion's
  "Publication approval"; the runtime's guard to `openspec/specs/market-composition/spec.md` and its
  architecture's "Negotiation runtime composition".
- D16: what a rate-only change does to an open negotiation, to
  `openspec/specs/negotiation-protocol/spec.md` and its companion's "The rates a
  negotiation is held to", "Current limits" and "Persistence, continuation, and recovery"; the
  runtime's word on an opening to `openspec/specs/market-composition/spec.md` and its
  architecture's "Negotiation runtime composition"; and to
  `openspec/specs/storefront-publication/spec.md`; the VM opening record's migration to
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"; that a VM
  storefront is upgraded only with no unfinished negotiation, and how to check it, to
  `docs/operator-handbook.md`, "Upgrading from marketplace 0.5.0"; and the gap it closes, removed from
  `docs/development/ROADMAP.md`.
- D12: "publication approval" named in the storefront-publication companion's new
  section; no shared-vocabulary row, since the term is one capability's.
- D13: no permanent destination — the requirements name the VM and bare-metal
  storefronts only.
- D14: no permanent destination — the implementation cadence is this change's.
