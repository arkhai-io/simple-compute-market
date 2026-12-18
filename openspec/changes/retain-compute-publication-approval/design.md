# Design: retain-compute-publication-approval

## Context

A VM or bare-metal storefront publishes on its own. Each storefront runs its domain's
publication as a timer-driven lifecycle loop, and every cycle publishes the listings
its site projections, pool overrides and configuration now derive
(`openspec/specs/storefront-publication/spec.md`, "Publication runs as a controllable
storefront lifecycle loop"). The only way a seller keeps a newly eligible publication
candidate private today is the lifecycle pause:

- it is process-local by requirement, and a restarted storefront resumes its loops
  (`openspec/specs/market-composition/spec.md`, "Storefront timer loops are held and
  stepped through one kit controller";
  `kit/storefront/src/market_storefront_kit/lifecycle.py`);
- it holds every loop, not publication alone: deal servicing, delivery recovery,
  payment reconciliation, settlement servicing, site-projection loads and capacity
  events, which is why the seller guides step the site-projection loop by hand while
  paused;
- the preview it pairs with, `publish --dry-run`, applies nothing and records
  nothing, so it is no evidence that anyone approved anything.

A seller following the seller quickstarts therefore keeps new supply private only by
keeping the whole storefront paused, and one restart lets the next cycle publish
whatever is eligible. The product requirement this change meets: a new self-service
compute seller approves the exact terms the CLI preview shows before a new or
materially changed listing is published; that approval survives a restart; listings
already approved go on being maintained, and accepted deals serviced, while a change
waits.

What exists to build on:

- **Local record first, registries follow.** A new listing is recorded locally with
  its durable binding before any registry is told; each registry's outcome is
  recorded; every pass resends to a registry whose outcome disagrees with the local
  status; and a sweep retires registry listings the storefront does not hold open
  (`storefront-publication`, "Registries converge on each listing's local status" and
  "A storefront retires registry listings it does not hold open"). A derivation key
  binds one listing per candidate.
- **One comparison of a stored listing with its source.** Each domain compares a
  stored listing with a fresh derivation of its own source and names the fields that
  differ: VM in `domains/vms/listings/src/arkhai_vms_listings/listing_comparison.py`
  (identity fields; term fields `sla`, `interruptible`, `settlement_model`,
  `asking_rate`, `accepted_escrows`, `settlement_options`, `demands`,
  `max_duration_seconds`, `available_until_utc`, `rate_structure`), bare metal in
  `domains/bare_metal/src/arkhai_bare_metal/storefront_publication.py`. A `terms_differ`
  outcome refreshes an open listing in place; an identity change is a new derivation
  key or a close.
- **Negotiation reads the stored listing's terms.** VM pins the stored listing's
  `rate_structure` digest, for example
  (`domains/vms/storefront/src/market_storefront/negotiation_runtime.py`); settlement
  rechecks the storefront's configuration when a deal settles.
- **The shared publication kit.** `kit/capacity-publication` owns the cycle driver,
  `PublicationRuntime`, `SiteDerivationLog`, convergence and `retire_unheld`, and both
  compute cycles drive their cycles through it
  (`kit/capacity-publication/src/market_capacity_publication/cycle.py`,
  `publication.py`, `admin_routes.py`).

What the current system does not give:

- **The preview does not show what would be approved.** VM's preview entry for a new
  listing names its `derivation_key` and `capacity_backing` only
  (`domains/vms/storefront/src/market_storefront/services/publication_loop.py`);
  bare metal's names a listing, source and status
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/publication.py`);
  a `refresh` entry names the fields that differ, not their values. No entry carries
  a price, a settlement option, a maximum duration or the listing resource.
- **The listing `paused` flag cannot mean "not yet approved".** On bare metal,
  pausing keeps a listing published and refuses new negotiations
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/listing_controls.py`);
  on VM, a listing created paused is withheld from registries
  (`domains/vms/storefront/src/market_storefront/services/listing_service.py`) and the
  shape carry-over binds a paused successor withheld from registries
  (`domains/vms/storefront/src/market_storefront/services/listing_identity_carryover.py`).
  Nothing in the publication cycle reads the flag.

The release record read is the repository's release tags: `marketplace-v0.5.0`,
tagged 2026-12-13, carries autonomous publication, the process-local lifecycle pause,
shape-bearing VM derivation keys, and the core `listings` table with
`closed_by CHECK IN ('seller','reconciliation')`
(`core/storefront/src/core_storefront/migrations.py`).

Related work:

- `unify-vm-and-bare-metal-storefronts` (ready for design) deletes bare metal's own
  runtime and routes and decides whether one publication loop serves every
  registration; `kit-owned-storefront-shell` (ready for design) moves shared routes
  into the kit. Neither has built machinery this change can use; a gate placed in
  `kit/capacity-publication` carries through both (D6).
- The seller-guide pull request #427, documentation only, rewrites both seller
  quickstarts around the lifecycle pause; this change replaces that recipe after it
  lands (D5).

## Decisions

Decided by the owner. D1 and D2 were relayed by the coordinator; D6–D13 were approved
as recommended by the owner's word relayed by the coordinator; D3, D4, D5, D8's
restatement and D14 were the owner's answers, supplied by the coordinator acting as
the owner's delegate.

### D1 — Publication approval is a storefront setting, automatic by default

Each VM and bare-metal storefront reads `[capacity].publication_approval`, `automatic`
or `operator`. Absent, it is `automatic`: publication runs as the released storefronts
run it. In `operator` mode no new listing is published, and no changed term of sale
is applied to a published listing, until an operator has approved its exact terms
(D2–D4). A value other than the two refuses startup, as the storefront's other
unpublishable configuration does. System status reports the mode in force.

New self-service storefronts set `operator` explicitly: the seller quickstarts and the
charts' seller production examples
(`helm/charts/storefront/examples/production-values.yaml`,
`helm/charts/bare-metal-storefront/examples/production-values.yaml`). A test proves
that a storefront in operator mode never publishes a candidate before its approval,
across a restart.

```toml
[capacity]
publication_interval_seconds = 60
publication_approval = "operator"   # "automatic" (default) | "operator"
```

Rationale. Autonomous publication is deliberate: one storefront may publish for
several seller sites whose sellers hold no storefront credential, and there the
storefront's operator is not the seller, so requiring that operator's approval would
be the marketplace-staff approval this change excludes. The released storefronts, the
end-to-end lanes and the hosted topology rely on it. A new key defaulting to the
behaviour the last release shipped follows `market-composition`'s "Both compute
storefronts run one loop layout", whose new interval keys default to the interval
their job ran at before.

Alternatives rejected:

- *Always required, no setting.* It breaks the hosted topology and every lane, and an
  upgraded `marketplace-v0.5.0` storefront would stop publishing new supply with no
  configuration change.
- *A setting defaulting to `operator`.* It fails closed for a new seller who omits the
  key, at the cost of changing what an absent key means for every upgraded storefront
  and requiring the lanes and hosted values to opt out.
- *A per-pool setting in the pool-override store.* In the hosted topology the seller
  cannot approve at a storefront they hold no credential for, so granularity buys
  nothing now; the storefront-wide key does not preclude it (Open Questions, Q1).

### D2 — An approval binds a candidate's identity and its terms of sale

A publication approval names a candidate's derivation key and a terms digest: a
SHA-256 digest over the canonical JSON of the identity and term fields the domain's
own listing comparison names. A material change is exactly what that comparison
reports:

| Change | Comparison | Approval |
|---|---|---|
| A new derivation key, a new shape included | no listing under the key | required |
| A term of sale changes, such as the asking rate | `terms_differ` | required for the new digest |
| A backed listing is leased, freed and reopens with the same terms | reopen, unchanged terms | none |
| A listing is refreshed only to disclose its binding's backing | `backing_undisclosed` | none |
| The publisher principal rotates | unchanged | none |
| An identity change under an existing key, or a backing change | closes | none (D8) |

An approval whose digest is not the candidate's current digest is refused, naming the
current one. `rate_structure` is bound though it is never published, because it prices
revised shapes.

Each domain supplies the identity-and-terms document and its digest through a hook the
kit calls, so the kit stays schema-opaque and one definition of a term of sale serves
both refresh and approval.

A successor VM's pre-shape carry-over binds is a new derivation key, so in operator
mode it awaits approval like any other. Automatic mode, the released default, behaves
as before; only a storefront switched to operator mode before its first upgraded cycle
sees those successors wait. The setting's configuration notes say so, and no machinery
carries an approval to a successor (Open Questions, Q2).

Rationale. The comparison already separates identity from terms and leaves out fields
that move without a seller's decision; binding to it means approval and refresh cannot
disagree about what a change is.

Alternatives rejected:

- *The whole document a registry receives.* It also binds fields no seller decides,
  such as the storefront URL and the publisher principal, so a rotation would make
  every pending approval stale.
- *A hand-picked list of material terms.* A second list of terms drifts from the
  comparison, and a term added later goes unbound.
- *The comparison's fields plus the projection generation.* A generation changes on
  any write at the site, so approvals would go stale on unrelated changes; the terms a
  projection change alters are already bound.
- *The derivation key alone.* It cannot refuse superseded terms.

### D3 — Approvals are a separate durable record

An approval is a row in the storefront's database, keyed by derivation key and terms
digest, recording the administrator subject that approved it and when:

```sql
CREATE TABLE publication_approvals (
  derivation_key TEXT NOT NULL,
  terms_digest   TEXT NOT NULL,
  approved_by    TEXT NOT NULL,
  approved_at    TEXT NOT NULL,
  PRIMARY KEY (derivation_key, terms_digest)
);
```

Pending candidates are not stored: each cycle derives them, reports them (D11) and
holds them back. Approving is an idempotent insert; repeating it changes nothing. The
approve route refuses a digest that differs from the candidate's latest derivation,
and the cycle's own check at publish, refresh and reopen is the guard, so an approval
that races a terms change still publishes nothing stale. A failed publication consumes
no approval. The row remains the record of who approved which terms and when.

A stored listing is its own approved baseline: its terms are those last published,
approved by an operator or by automatic mode. A never-approved candidate is one with no
listing under its key. The migration adds the table only, with no backfill, and
switching a storefront from `automatic` to `operator` needs none either. Which
migration chain carries the table — core's, or each storefront's until
`unify-vm-and-bare-metal-storefronts` merges them — is planning's.

Rationale. An approval is a decision about terms, separate from a listing's
publication state, so the released listing schema and every reader of `listings` stay
as they are, and new listings and changed terms (D4) share one mechanism.

Alternatives rejected:

- *A staged listing status.* It gives a listing ID before publication, but every
  reader of `listings` — negotiation opening, the seller's list, the `retire_unheld`
  held set, the carry-overs, the API-credit storefront sharing the core table — would
  have to handle it, its terms would be rewritten each cycle while it waits, and a
  changed term on a published listing would still need a second record.
- *`closed_by = 'approval'` on a never-published listing.* It has the staged status's
  costs, changes a released `CHECK` and its triggers, and stretches "closed" to mean
  "never opened".
- *Approvals in configuration or the pool-override store.* Overrides are per pool and
  are terms; an approval is a decision with an actor and a time, and an override write
  would come to publish.
- *The listing `paused` flag.* It has two meanings today and publication does not read
  it (Context).

### D4 — An approved listing keeps its approved terms while a change waits

In operator mode, while a published listing's changed terms await approval, the
listing keeps its stored, approved terms: it stays open and negotiates on them, and a
listing reconciliation closed reopens at them when its source supports it. Once an
approval for the new digest exists, the next cycle refreshes the listing in place as
it does today. Status reports the listing, its approved and pending digests, the
fields that differ and the pending terms. Withdrawals still close (D8), and settlement
still rechecks the storefront's configuration, so a mechanism configuration removed is
refused at settlement while the listing still advertises it. New terms are never
approved automatically.

```json
{"action": "awaiting_approval", "site_id": "california-1", "pool_id": "gpu-west",
 "listing_id": "lst_8c1e…", "derivation_key": "vm:california-1:gpu-west:shape:sha256:41ab…",
 "approved_digest": "sha256:9f2c…", "pending_digest": "sha256:b07d…",
 "fields": ["asking_rate"],
 "terms": {"asking_rate": {"amount": "2.40", "asset": "USDC", "per": "hour"}, "…": "…"}}
```

Rationale. The storefront's rule for holding or closing holds a listing whose
last-published terms are still ones the storefront made; the last approved terms are.
It keeps previously approved listings maintained and served, keeps D2's single
definition of a change, and the settlement recheck already refuses the one unsafe
case.

Alternatives rejected:

- *Close the listing until the new terms are approved.* Every price edit would delist
  the listing until confirmed.
- *Apply a change that only removes settlement options without approval.* It needs a
  second rule beside D2's definition of a change.
- *Refresh changed terms without approval.* D2 requires approval for `terms_differ`.

### D5 — The seller quickstarts change in the last round, after #427

This change edits both seller quickstarts, `docs/seller-quickstart.md` and
`docs/bare-metal-seller-quickstart.md`: their storefront configuration sets
`publication_approval = "operator"`, and their pause-based recipe — pause every loop,
step the projections, dry run, resume, pause again after every restart — becomes
preview and approve, with the commands as implemented. It does so in its last
implementation round, after merging the landing branch once #427 has landed there. If
#427 has not landed when that round starts, the round stops and asks the owner whether
to wait or to edit the guides as they stand. #427 stays documentation only, and the
rest of the implementation does not wait for it.

Rationale. D1 puts the quickstarts in scope; editing #427's sections once, after it
lands, avoids reworking a 1,327-line rewrite in two places.

Alternatives rejected:

- *Edit the guides as they stand whenever implementation reaches them.* It conflicts
  with #427 in the very sections this change replaces.
- *Leave the quickstarts to a follow-up change.* It departs from D1, leaving new
  sellers on automatic mode until the follow-up lands.
- *Fold the approval recipe into #427.* It would describe commands that do not exist
  and mix the product requirement into a documentation-only change.

### D6 — The gate lives in the publication kit

The approval store, the gate at publish, refresh and reopen, the routes, and the
status entries are `kit/capacity-publication`'s. Each domain contributes only the hook
returning a candidate's identity-and-terms document and digest from its own
comparison. Both compute cycles call the gate through the kit.

Rationale. A consequence of `market-composition`'s "Kit-owned capacity and publication
lifecycle" and "An extracted concern leaves no domain-local implementation"; a gate in
the kit also survives `unify-vm-and-bare-metal-storefronts`' merging of the two
storefronts and its choice of one publication loop or one per registration.

### D7 — The lifecycle pause and the listing pause stay as they are

The lifecycle pause stays process-local and holds every loop; the listing `paused`
flag keeps its meaning. `market-composition`'s loop requirements are unchanged.
Approval is a record of its own (D3), so neither pause carries it.

### D8 — Closes need no approval; a seller's own create approves its terms

A close never needs approval: a withdrawn source, no settlement option the
configuration admits, an identity or backing change, reconciliation's availability
close, the `retire_unheld` sweep, and a seller's close all happen as they do today. A
seller's own listing create approves the terms it states, because the seller submits
them explicitly. A seller's reopen of a listing they closed reopens it at its stored,
approved terms; a pending change of its terms still waits for its own approval.

Rationale. Withdrawal must never wait on an operator, and the storefront's durable
seller close is unchanged. A reopen does not show the seller any changed terms, so it
does not approve them (restated from "a seller's create or reopen is an approval",
confirmed by the owner).

### D9 — Recovery reuses local-record-first and convergence

No new recovery machinery. An approval does not publish: the cycle does, and a new
listing is recorded locally before any registry is told, so a lost registry response
is repaired by convergence, a repeated approval is an idempotent insert, the
derivation key binds one listing per candidate, and a restart re-derives pending
candidates and finds approvals in the database.

### D10 — The operator previews, then approves by key and digest

- The preview (`market-storefront publish --dry-run`, `bare-metal-storefront publish
  --dry-run`, and the administrator dry-run route) reports, for each candidate that
  awaits approval, its site, pool or Physical Resource, derivation key, identity,
  terms and terms digest, and for a published listing with a pending change, its
  approved and pending digests and the fields that differ.
- An administrator route in `kit/capacity-publication` records an approval of one
  derivation key at one digest, and another lists approvals and the candidates
  awaiting one. Each storefront's CLI gains `publish approve <derivation-key> --terms
  <digest>`, signed with the operator's existing administrator credential and
  profile, as the storefront's other administrator commands are.
- Recording an approval wakes the publication loop, as a projection change does; while
  the lifecycle loops are held, the approval waits for a stepped cycle or a resume.

Convention: the existing `publish` commands, the kit's administrator routes, and
"A compute storefront's administrator commands sign with an operator's credential".

### D11 — Candidates awaiting approval are reported in the site's derivation

System status reports each candidate awaiting approval, and each published listing
with a pending change, as an `awaiting_approval` entry in its site's
`publication_derivation`, through `SiteDerivationLog`, beside the reported mode (D1).

Convention: the derivation log's holds, refusals and reports.

### D12 — "Publication approval" is the name

The concept is named **publication approval** wherever it appears; "approval" alone
is not used for it, because the buyer's payments approval already uses that word. The
published thing is a **listing**, and before publication a **publication candidate**;
`offer` names a negotiation message (`docs/development/ARCHITECTURE.md`, "One name per
concept").

### D13 — API-credit publication is out of scope

The setting, the gate and the commands apply to the VM and bare-metal storefronts.
The API-credit storefront publishes from quota through its capacity reconciliation,
not from site projections, and no self-service quickstart covers it.

### D14 — Implementation cadence

Two rounds:

- **Round 1, two sessions.** Session one: the kit's approval store and its migration,
  the configuration key, the gate, the preview's identity, terms and digest, the
  routes, the status entries, and the VM side with its CLI. Session two: bare metal
  with its CLI, then the acceptance suite across both domains against disposable local
  registries and synthetic provisioning, with no live registry or provider: a restart
  before approval publishes nothing; one approval publishes once and reads back after a
  restart; changed terms refuse the stale approval; a second, approved pool stays
  current; withdrawal and existing deal servicing continue while an approval is
  pending; a repeated approval and a lost publication response publish no duplicate; an
  unavailable or unbuildable candidate is held, not withdrawn; and an upgrade keeps
  captured listings and signed terms.
- **Round 2, one session.** The charts' seller examples, the operator handbook, the
  configuration and companion text, then, after merging the landing branch once #427
  has landed, the seller quickstarts (D5).

The risk-bearing gate and its proof come before any documentation, so round 1's
review judges the behaviour alone.

## Open Questions

### Q1 — A per-pool approval mode

The mode is storefront-wide. Revisit when one storefront must publish one pool
autonomously and another only on approval, for example a storefront publishing both a
seller's own pool and a partner site's.

### Q2 — Carrying an approval to a carry-over successor

Revisit if a storefront bound before listing shapes needs operator mode before its
first upgraded cycle.

## Principles to promote

- A new configuration key defaults to the behaviour of the last release:
  `docs/guidance/engineering/configuration.md`.
- A stored listing is its own approved baseline, and approval and refresh share one
  definition of a term of sale: `openspec/specs/storefront-publication/architecture.md`.
