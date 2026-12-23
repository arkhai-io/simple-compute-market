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
  also corrects a cycle publishing it in automatic mode today (D2, D7).
- **Approvals are durable and separate from listings.** An approval is a row keyed by
  derivation key and terms digest, recording who approved and when; a stored listing
  is its own approved baseline, because every way a row comes to be stored approves its
  terms, so the migration adds tables and backfills nothing. Approvals are scoped to a
  key's withdrawal epoch, so a withdrawn settlement option, or a listing closed for
  having none, returns only on a fresh approval; an approval of an earlier epoch is
  retained as `[capacity].publication_approval_retention_seconds` configures, its age
  measured from its key's latest withdrawal, with no limit by default (D3). A repeated approval or a lost publication response publishes nothing twice,
  through the existing local-record-first rule and registry convergence (D9).
- **Approved listings keep serving.** While changed terms await approval, a listing
  keeps its approved terms and reopens at them on availability. A settlement option
  the storefront's configuration or a mechanism's readiness rules out is withdrawn
  without approval, as withdrawals and seller closes are, while adding an option needs
  approval; each domain classifies every approved option on its own, by its mechanism
  and by the configuration's per-option checks such as the rate servicing declaration,
  so an unreachable mechanism's option is kept while a ruled-out one is withdrawn; while
  a mechanism is unknown, or a registry whose recommended dispute authorities the
  options carry is unread, a change or a new candidate is held rather than offered for
  approval; deal servicing is untouched (D4, D8).
- **The operator previews, then approves.** The preview reports each candidate
  awaiting approval with its identity, terms and digest; `publish approve
  <derivation-key> --terms <digest>`, signed with the operator's existing
  administrator credential, records the approval and wakes the publication loop, and
  refuses an unknown key, an underivable or held candidate, a malformed digest and a
  stale one each with its own code, an unmatched key being retryable while any site's
  derivation fails;
  system status reports the mode and every candidate awaiting approval (D10, D11).
- **The gate is the publication kit's.** `kit/capacity-publication` owns the store,
  the gate's decision, the routes and the status entries; each domain's publish,
  reconcile and refusal paths call the gate, and each domain supplies its
  identity-and-terms hook, a write of narrowed terms and a reopen at stored terms
  (D6). The lifecycle pause and the listing pause are
  unchanged (D7).
- **The seller quickstarts replace their pause recipe** with preview and approve, in
  the last implementation round, after the documentation-only #427 lands (D5).

## Capabilities

### Modified Capabilities

- `storefront-publication`: the publication approval mode, what an approval binds, its
  durable record, approved listings while a change waits, the preview and status
  entries; the publication loop's requirement qualified by the mode.
- `market-composition`: the kit owns publication approval beside the capacity and
  publication lifecycle.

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
- A repeated approval, a lost publication response, and an interruption publish no
  duplicate; an unavailable or unbuildable candidate is held, distinct from a
  deliberate withdrawal.
- An upgrade keeps previously published listings, compared by captured identity and
  signed terms; a storefront in automatic mode publishes as before.
- A VM storefront's carried paused and seller-closed pre-shape successors publish at
  their carried terms only on their seller's resume or reopen, and a changed term of
  either awaits approval.
- A settlement option the configuration rules out is withdrawn without approval while
  the listing's other pending change still waits; a seller's own removal of an option
  or a rate awaits approval.
- A withdrawn option whose mechanism returns, and a listing closed for having no option,
  publish again only on a fresh approval, while an availability close reopens without
  one.
- A treatment withdrawn from the rate servicing declaration withdraws its options
  without approval; a change, or a new candidate, waits out an unreachable mechanism or
  an unread registry without being offered for approval, and its approval is refused
  while it is held; a carried paused successor, and a VM listing created paused, are
  refreshed locally and published only on their seller's resume.

## Non-Goals

- Approval by marketplace staff, a seller application, new hosts, inventory, rate
  editing or billing policy.
- Any live registry publication, real rental or provider action.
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
  `configuration.md`) and `market-composition` (spec and companion).
- [ ] New subsystem specification
- [ ] No permanent documentation change

Beside them: the operator handbook, both seller quickstarts, the charts' seller
production examples, and the engineering guidance's `configuration.md`.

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
  storefront-publication `configuration.md`'s "Publication approval".
- D4: approved terms kept while a change waits, to
  `openspec/specs/storefront-publication/spec.md` and the companion's "Holding or
  closing a listing the storefront cannot fully derive".
- D5: the approval recipe, to `docs/seller-quickstart.md` and
  `docs/bare-metal-seller-quickstart.md`.
- D6: the kit's ownership, to `openspec/specs/market-composition/spec.md` and
  `openspec/specs/market-composition/architecture.md`, "Storefront composition kit".
- D7: the reconcile path's local refresh of a paused VM listing no registry holds, to
  `openspec/specs/storefront-publication/spec.md`, "A cycle never publishes a paused VM
  listing no registry holds", and the companion's "Autonomous publication"; the
  lifecycle pause keeps its recorded requirements unchanged.
- D8: closes needing no approval, and what a seller's create and reopen approve, to
  `openspec/specs/storefront-publication/spec.md` and the companion's "Durable seller
  close".
- D9: no permanent destination — recovery is the existing "Registries converge on each
  listing's local status", which a scenario of the delta exercises.
- D10: the preview and approve commands and routes, to
  `openspec/specs/storefront-publication/spec.md` and `docs/operator-handbook.md`,
  "Administering a storefront from an operator's machine".
- D11: the `awaiting_approval` entries, to
  `openspec/specs/storefront-publication/spec.md` and the companion's "Autonomous
  publication".
- D12: "publication approval" named in the storefront-publication companion's new
  section; no shared-vocabulary row, since the term is one capability's.
- D13: no permanent destination — the requirements name the VM and bare-metal
  storefronts only.
- D14: no permanent destination — the implementation cadence is this change's.
