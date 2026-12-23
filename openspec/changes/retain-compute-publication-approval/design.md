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

The design review `09-design` was triaged against the settled design, and its findings
amended it; each amendment names its finding.
- 09 F1 settles pre-shape successors (D2) and the baseline (D3). It was settled by the
  owner's answer, supplied by the coordinator acting as the owner's delegate.
- 09 F3 settles the terms document and the routes' outcomes (D2, D10).
- 09 F4 settles the withdrawal of ruled-out settlement options (D4).
- 09 F5 settles #427's role (D5).
- 09 F2 brings the delta's existing requirements into line with the mode.

09 F2 to F5 were settled as recommended, on the owner's word relayed by the
coordinator, which applies the owner's rule for routine reviewer recommendations
(workflow log seq 22–35).

The design review `18-design` was triaged against the amended design, and its
findings amended it in turn, each settled as recommended on the owner's word relayed
by the coordinator under the same rule (workflow log seq 41–51):
- 18 F1 settles how the approve route answers an unmatched key while a site's
  derivation fails (D10).
- 18 F2 scopes approvals to a key's withdrawal epoch, so a withdrawn option or a
  listing closed for having none returns only on a fresh approval (D3, D4, D8).
- 18 F4 settles the domain hook's per-mechanism classification of approved options
  (D4).
- 18 F3 brings the delta's general gate clauses and rate removal into line with D4's
  withdrawal (D1).

The design review `26-design` was triaged against the amended design, and its findings
amended it again, each settled as recommended on the owner's word relayed by the
coordinator under the same rule (workflow log seq 60–79):
- 26 F1 names the gate's call sites in each domain, the domain operations it needs and
  the epoch's ordering against the listing write (D3, D6).
- 26 F3 classifies each approved option, not only its mechanism (D4).
- 26 F2 holds a listing or candidate while a mechanism is unknown, so no approval
  depends on reachability (D2, D4).
- 26 F4 keeps a cycle from publishing a paused listing no registry holds (D2, D7).
- 26 F5 configures the approval record's retention (D3).
- 26 F6 qualifies the delta's unchanged scenarios by mode.

The design review `36-design` was triaged against the amended design, and its findings
amended it again, each settled as recommended on the owner's word relayed by the
coordinator under the same rule (workflow log seq 86–96):
- 36 F1 extends the hold to an unread registry whose recommended dispute authorities a
  listing's options carry (D2, D4).
- 36 F2 refuses an approval of a held candidate and lists it as held (D10).
- 36 F3 measures an earlier-epoch approval's age from its key's latest withdrawal (D3).
- 36 F4 states the paused VM listing's local refresh as a requirement of its own,
  covering a listing created paused (D2, D7).

### D1 — Publication approval is a storefront setting, automatic by default

Each VM and bare-metal storefront reads `[capacity].publication_approval`, `automatic`
or `operator`. Absent, it is `automatic`: publication runs as the released storefronts
run it. In `operator` mode no new listing is published, and no changed term of sale
is applied to a published listing, until an operator has approved its exact terms
(D2–D4), except the withdrawal of a settlement option the storefront rules out, which
needs no approval (D4; 18 F3). A value other than the two refuses startup, as the storefront's other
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
# publication_approval_retention_seconds = 31536000   # absent: no limit (D3; 26 F5)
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
reports, with two exceptions, both D4's: the withdrawal of a ruled-out settlement
option, which needs no approval, and the reopening of a listing closed for having no
option, which does:

| Change | Comparison | Approval |
|---|---|---|
| A new derivation key, a new shape included | no listing under the key | required |
| A term of sale changes, such as the asking rate | `terms_differ` | required for the new digest |
| A backed listing is leased, freed and reopens with the same terms | reopen, unchanged terms | none |
| A withdrawn option's mechanism returns, or a listing closed for having no option reopens | `terms_differ`, or reopen | required, of the key's current withdrawal epoch (D3, D4) |
| A listing is refreshed only to disclose its binding's backing | `backing_undisclosed` | none |
| The publisher principal rotates | unchanged | none |
| An identity change under an existing key, or a backing change | closes | none (D8) |

An approval whose digest is not the candidate's current digest is refused, naming the
current one. `rate_structure` is bound though it is never published, because it prices
revised shapes.

Each domain supplies the identity-and-terms document and its digest through a hook the
kit calls, so the kit stays schema-opaque and one definition of a term of sale serves
both refresh and approval.

**The terms document and its digest (09 F3).**
- The document is a JSON object holding `"terms_document": 1` beside the domain's
  identity and term fields.
- It is encoded as RFC 8785 canonical JSON through `market_identity`'s
  `canonical_json` (`kit/identity/src/market_identity/canonical.py`), the repository's
  one RFC 8785 implementation.
- The digest is written `sha256:` followed by 64 lowercase hexadecimal digits.

A change to the fields a domain's comparison names, or to their encoding, raises the
document's version. An approval recorded under an earlier version then matches
nothing. Its candidate is reported awaiting approval at its new digest, and status
says the document's version changed. The operator recovers by the ordinary preview
and a fresh approval, so no translation of old digests is built. Published listings
are unaffected, because their baseline is the stored listing (D3), not an approval
row.

**Pre-shape successors (09 F1).** VM's shape-bearing keys give a pre-shape listing two
kinds of successor:

- *An open, unpaused pre-shape listing.* It closes as stale, and its equivalent
  default shape derives under a new derivation key that no listing holds. In operator
  mode that successor awaits approval like any other new candidate. Automatic mode,
  the released default, behaves as before: only a storefront switched to operator mode
  before its first upgraded cycle sees those successors wait. The setting's
  configuration notes say so, and no machinery carries an approval to them (Open
  Questions, Q2).
- *A paused or seller-closed pre-shape listing.* The carry-over
  (`domains/vms/storefront/src/market_storefront/services/listing_identity_carryover.py`)
  binds a successor before any loop runs: paused and withheld from registries, or
  closed by its seller and unpublished. It copies its predecessor's published terms
  exactly, and those are its approved terms (D3).
  - It is published only on its seller's explicit resume or reopen, and never by a
    cycle. A cycle that refreshes any paused VM listing no registry holds — a carried
    successor or a listing its seller created paused — to approved terms or by D4's
    withdrawal, writes the listing locally and publishes nothing; the seller's resume
    publishes its stored terms (26 F4; 36 F4). That holds in either mode: a cycle in
    automatic mode publishing such a listing breaks the released requirement that it
    stays withheld until its seller resumes it, a defect predating this change that the
    same check corrects, outside its stated scope.
  - A term of its source that differs from them is a `terms_differ` change like any
    other: in operator mode it awaits a fresh approval of its own (D4).
  - Tests cover both carried states, before and after the seller's resume or reopen,
    and a carried successor whose source's terms changed.

Rationale. The comparison already separates identity from terms; binding to it means
approval and refresh cannot disagree about what a change is. One compared field moves
without a seller's decision: `settlement_options` carries only what each mechanism's
readiness admits at the cycle, and, where `use_registry_dispute_authorities` is on, the
authorities a registry recommends. D4 therefore holds a listing or candidate while any
of its mechanisms is unknown (26 F2), and while a registry whose recommendations its
options carry is unread (36 F1), so no digest an operator is asked to approve depends
on whether a dependency answered.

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
  epoch          INTEGER NOT NULL,
  approved_by    TEXT NOT NULL,
  approved_at    TEXT NOT NULL,
  PRIMARY KEY (derivation_key, terms_digest, epoch)
);
CREATE TABLE publication_withdrawals (
  derivation_key TEXT PRIMARY KEY,
  epoch          INTEGER NOT NULL,
  closed         INTEGER NOT NULL,  -- 1 while a no-option close awaits a fresh approval
  withdrawn_at   TEXT NOT NULL
);
```

**Approvals are scoped to a withdrawal epoch (18 F2).** Each derivation key has a
withdrawal epoch, 0 while `publication_withdrawals` holds no row for it.
- In operator mode, each withdrawal of a ruled-out settlement option (D4) raises the
  key's epoch: a refresh to the approved terms less the ruled-out options, and a close
  as `no_settlement_option`, which also sets `closed`. The raise, and the mark, are
  committed before the listing write they accompany, or in the same transaction where
  the kit's store and the domain's listing write share one; planning chooses (26 F1).
  Planning chose the first: the kit's store commits the raise, and the mark, in its own
  transaction before the domain's listing write begins, since the domain writes listings
  through core storefront's repository and shares no transaction with the kit's store.
  A crash between the two leaves the epoch raised and the listing unwritten, which
  fails closed: the next cycle withdraws again, and only a current-epoch approval of a
  still-pending change must be given again. The reverse order is refused, since a
  listing narrowed under an unraised epoch would let an earlier approval re-add the
  option.
- An approval records the epoch it was made in, and the gate honours only approvals of
  the key's current epoch. Earlier rows stay as the record of who approved what.
- So a withdrawn option that returns, whose digest is one approved before the
  withdrawal, needs a fresh approval, recorded as a new row.
- A listing whose key is marked `closed` reopens only on an approval of the current
  epoch, and the mark clears when it reopens. A listing reconciliation closed for
  availability is not marked, and reopens at unchanged terms without approval, as D2's
  table says.
- Automatic mode never raises an epoch.

Pending candidates are not stored: each cycle derives them, reports them (D11) and
holds them back. Approving is an idempotent insert within an epoch; repeating it
changes nothing. The
approve route refuses a digest that differs from the candidate's latest derivation,
and the cycle's own check at publish, refresh and reopen is the guard, so an approval
that races a terms change still publishes nothing stale. A failed publication consumes
no approval. The row remains the record of who approved which terms and when.

**The approval record is retained by time (26 F5).** An approval row of an earlier
epoch than its key's current one authorizes nothing and is kept only as the record of
who approved what, so `publication_approvals` is retained as `persistence.md`, "State
kept for notification or audit is retained by time", requires:
`[capacity].publication_approval_retention_seconds`, a positive whole number of
seconds, absent meaning no limit.
- With a limit, the publication cycle prunes only rows whose epoch is earlier than
  their key's current one, once their key's latest withdrawal, its `withdrawn_at`, is
  older than the limit (36 F3). An earlier-epoch row stops authorizing when the raise
  supersedes it, and a narrowed listing goes on advertising the rest of the terms it
  approved, so its age is measured from that raise, never from `approved_at`, which
  would prune an old approval the moment it was superseded. The key's latest
  withdrawal is never earlier than the raise that superseded any of its earlier rows,
  so the clock is conservative and needs no column. A current-epoch approval is never
  pruned, since it may authorize a candidate still waiting to publish.
- `publication_withdrawals` is not retained by time: it is operational state, and
  pruning a row would return its key to epoch 0, letting an approval made before a
  withdrawal authorize publication again.
- Absent is the default because a storefront records a handful of approvals, and the
  record is the evidence of who approved what a listing advertised.

A stored listing is its own approved baseline, because of how a row comes to be stored
(09 F1). A listing is stored only in these ways, and each approves its stored terms:

- a publication automatic mode admitted;
- a publication an operator's approval admitted;
- a refresh to approved terms, or D4's withdrawal of a ruled-out option;
- a seller's own create (D8);
- VM's pre-shape carry-over, which copies a published predecessor's terms exactly (D2).

A never-approved candidate is therefore one with no listing under its key. A stored
listing's terms are its baseline, but a listing closed for having no settlement option
returns only on a fresh approval, as the withdrawal epoch above requires. The
migration adds the two tables only, with no backfill, and
switching a storefront from `automatic` to `operator` needs none either. Which
migration chain carries the table — core's, or each storefront's until
`unify-vm-and-bare-metal-storefronts` merges them — is planning's. Planning chose a
migration the publication kit owns (`market_capacity_publication.migrations`), appended
to the VM and bare-metal storefronts' chains, as the pool-override and contact-exchange
kits' tables are composed; core's chain, which the API-credit storefront also runs,
carries nothing, since API-credit publication is out of scope (D13).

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
- *Revoking a key's approvals on a withdrawal (18 F2).* A listing stored by automatic
  mode or a seller's create has no row to revoke, so a no-option close still needs the
  epoch's `closed` mark, and re-approving a revoked digest either loses the first
  approval's record or needs the epoch's key anyway.
- *Letting a withdrawn option return at a digest approved before (18 F2).* It needs no
  state, but reverses the owner's condition on 09 F4 that a re-added option needs
  approval.

### D4 — An approved listing keeps its approved terms while a change waits

In operator mode, while a published listing's changed terms await approval, the
listing keeps its stored, approved terms: it stays open and negotiates on them, and a
listing reconciliation closed reopens at them when its source supports it. Once an
approval for the new digest exists, the next cycle refreshes the listing in place as
it does today. Status reports the listing, its approved and pending digests, the
fields that differ and the pending terms. Withdrawals still close (D8). New terms are
never approved automatically.

**A ruled-out settlement option is withdrawn without approval (09 F4).** Some
settlement options of a listing's approved terms may be ruled out: by the storefront's
configuration, or by a mechanism's readiness. The cycle withdraws those options without
approval, as D8 withdraws a source.

- The listing is refreshed in place to its approved terms less those options. It keeps
  every other approved term and every other option, and any other pending change still
  waits for its own approval.
- When no option remains, the listing closes as `no_settlement_option`, as today.
- Each withdrawal raises the key's withdrawal epoch (D3; 18 F2).
- Adding an option is a new term and needs approval. That includes re-adding one whose
  mechanism became ready again, and reopening a listing closed for having no option,
  even at a digest approved before the withdrawal (18 F2).
- A mechanism that is only unknown, because its chain or service could not be reached,
  rules nothing out: its option is kept, and with no option ruled out the listing is
  held at its last terms, as today.
- Accepted deals and their obligations are serviced under the terms they were accepted
  on.

**An unknown mechanism holds the change (26 F2).** A fresh derivation drops an unknown
mechanism's option whenever a peer is ready, so its digest moves with reachability, and
an operator approving it would drop an option no one chose to drop. While any option of
a published listing's approved terms has an unknown mechanism, the listing is held at
its last terms less any ruled-out options: no change is reported awaiting approval, no
approval of a pending change is applied, and its site's derivation reports the hold as
`settlement_mechanism_unknown`, as the storefront reports a held payload today. A new
candidate one of whose admissible mechanisms is unknown is held and reported the same
way, never offered for approval. Once every mechanism answers, the change is reported
awaiting approval at a digest no outage shaped.

**An unread registry holds the change too (36 F1).** Where
`use_registry_dispute_authorities` is on, a registry whose descriptor read failed
contributes no recommended authorities, and its mechanism's readiness reports it as
`dispute_authorities_unread` without a blocker
(`kit/alkahest/src/market_alkahest/settlement_config.py`), so the mechanism stays
ready while a fresh derivation's options carry the seller's local entries alone.
Because a shared listing offers only the authorities every destination allows
(`RegistryDisputePolicy.for_publication`,
`kit/storefront/src/market_storefront_kit/dispute_configuration.py`), any unread
registry the storefront publishes through moves every option that carries dispute
authorities. While the setting is on and such a registry is unread, a published
listing or new candidate any of whose approved or admissible options carries dispute
authorities is held as the unknown mechanism holds it, ruled-out options still
withdrawn, and reported as `dispute_authorities_unread`. A successful read is kept until
the storefront restarts, and an unread registry is read again until a read succeeds,
so the hold arises when a storefront starts during a registry outage and lifts with
the re-read.

**The domain hook classifies each approved option (18 F4; 26 F3).** A fresh derivation
cannot tell a ruled-out option from an unknown one: the payload builder drops both
whenever a peer is ready (`publication_artifacts` compiles only ready mechanisms), and
`RefusedCandidates` sees a candidate only once no option remains. So each domain's hook
takes the listing's stored approved terms with the current configuration and each
mechanism's `MechanismReadiness`, and classifies every approved option on its own. Its
mechanism comes first:

- **ruled out** — not composed, not configured or not enabled, or unready with any
  blocker other than a reachability one: a configuration or authority blocker rules a
  mechanism out, since reaching a dependency would not clear it;
- **unknown** — unready with only reachability blockers (`MechanismReadiness.unknown`);
- **kept** — ready.

An option whose mechanism is kept or unknown is then ruled out when a per-option check
the publication door applies from the storefront's configuration refuses it: today the
composition's rate servicing declaration (`RateServicing.require_option`), which drops
an option naming a treatment the declaration no longer services while its mechanism
stays ready (`kit/settlement-runtime/src/market_settlement_runtime/rate_publication.py`).
Configuration does not change when a dependency answers, so such an option is withdrawn
even beside an unknown mechanism. Every other option is kept.

Each option is judged on its own: an unknown mechanism's option is kept while a
separately ruled-out one is withdrawn. The hook returns the approved terms less the
ruled-out options, as a terms document with its digest, so the kit stays schema-opaque.
The refreshed listing is its own baseline (D3).

```json
{"action": "awaiting_approval", "site_id": "california-1", "pool_id": "gpu-west",
 "listing_id": "lst_8c1e…", "derivation_key": "vm:california-1:gpu-west:shape:sha256:41ab…",
 "approved_digest": "sha256:9f2c…", "pending_digest": "sha256:b07d…",
 "fields": ["asking_rate"],
 "terms": {"asking_rate": {"amount": "2.40", "asset": "USDC", "per": "hour"}, "…": "…"}}
```

Rationale. The storefront's rule for holding or closing holds a listing whose
last-published terms are still ones the storefront made; the last approved terms are.
It keeps previously approved listings maintained and served, and keeps D2's single
definition of a change. The same rule closes a listing that advertises what the
storefront's policy now excludes. Automatic mode drops a ruled-out option on its next
cycle, so operator mode withdraws it too, rather than advertising an option the
storefront refuses at acceptance or settlement (09 F4).

Alternatives rejected:

- *Close the listing until the new terms are approved.* Every price edit would delist
  the listing until confirmed.
- *Apply any change that only removes settlement options without approval.* It needs a
  second rule beside D2's definition of a change, and lets a seller's narrowing of an
  offer bypass approval. Only options the storefront can no longer settle are
  withdrawn.
- *Keep advertising a ruled-out option until approval (D4 as first settled).* The
  settlement recheck keeps settlement state safe, but buyers would meet refusals for
  an option automatic mode would already have withdrawn. Replaced on 09 F4.
- *Refresh changed terms without approval.* D2 requires approval for `terms_differ`.
- *Classify the mechanisms in the payload builder's result (18 F4).* It reuses one
  derivation, but widens the runner's result every cycle reads, and must still be
  matched against the stored approved options the narrowing applies to.
- *Classify whole mechanisms only (26 F3).* A simpler hook, but a treatment withdrawn
  from the rate servicing declaration would stay advertised and refused at acceptance
  and materialization until an approval, the outcome 09 F4 excluded.
- *Report the pending change during an outage, at the fresh derivation's digest
  (26 F2).* It needs no rule, but leaves an approval able to drop an option nobody
  chose to drop, and makes each reachability change stale any approval in flight.
- *Report it at the fresh derivation plus the unknown mechanisms' approved options
  (26 F2).* Precise, but it digests terms no derivation produced, a second definition
  of a change beside the comparison.
- *Leave registry-recommended authorities out of the terms document (36 F1).* The
  digest stays stable, but an approval would not bind the dispute authorities a buyer
  is offered, unbinding a field the comparison names.
- *Narrow D2's rationale to mechanism readiness and document the registry case
  (36 F1).* No machinery, but an approval could drop an authority during a registry
  outage.

### D5 — The seller quickstarts change in the last round, after #427

This change edits both seller quickstarts, `docs/seller-quickstart.md` and
`docs/bare-metal-seller-quickstart.md`: their storefront configuration sets
`publication_approval = "operator"`, and their pause-based recipe — pause every loop,
step the projections, dry run, resume, pause again after every restart — becomes
preview and approve, with the commands as implemented. It does so in its last
implementation round, after merging the landing branch once #427 has landed there. If
#427 has not landed when that round starts, the round stops and asks the owner whether
to wait or to edit the guides as they stand. #427 stays documentation only, and the
rest of the implementation does not wait for it. #427 is a pull request, not a change,
and gates nothing. It orders only the last round's guide edits, and whether to wait
for it is the owner's choice when that round starts (09 F5).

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

The approval store and its withdrawal epochs, the gate's decision, the routes, and the
status entries are `kit/capacity-publication`'s. What a cycle derives, writes, closes
and reopens stays the domain's, as "Kit-owned capacity and publication lifecycle"
leaves candidate reconciliation policy with it, so the gate is a kit operation the
domain's own paths call (26 F1):

- **Where the domain calls the gate.** Its new-listing path, before it persists a
  candidate no listing holds (VM's `_publish_listing`, bare metal's equivalent); its
  reconcile path, `_reconcile_existing`, after the comparison and before it writes
  fresh terms, refreshes or reopens; and its refusal path, the kit's
  `RefusedCandidates`, which the domain's payload builder already hands every refused
  candidate, so a listing left with no derivable option can still be narrowed or
  closed. `core_storefront`'s runner is unchanged unless planning finds that refusal
  path short. Planning found it sufficient: both domains' payload builders hand every
  refused candidate to `RefusedCandidates.refuse`, an unknown mechanism's included,
  before the runner sees the refusal, so the kit reaches every candidate left with no
  derivable option and the runner stays as it is.
- **What the gate answers.** *Apply* the fresh terms (automatic mode, or an approval of
  the current epoch names their digest); *hold* at the approved terms, reporting the
  change awaiting approval or the hold's reason; or *narrow*, handing back the approved
  terms less the ruled-out options as the hook built them (D4).
- **What the domain contributes.** The hook building a candidate's identity-and-terms
  document and digest from its own comparison, and the narrowed document from the
  stored approved terms with each option classified (D4); a write of the narrowed
  terms; and a reopen at the stored terms, which no path makes today, since every
  reopen writes the fresh derivation first.
- **The epoch's seam.** The kit's store raises a key's epoch, and marks a no-option
  close, before the domain's listing write commits, or in the same transaction (D3).

No domain keeps an approval record, an epoch, a gate decision or a route of its own.
Both compute cycles call the same kit gate.

Rationale. A consequence of `market-composition`'s "Kit-owned capacity and publication
lifecycle" and "An extracted concern leaves no domain-local implementation"; a gate in
the kit also survives `unify-vm-and-bare-metal-storefronts`' merging of the two
storefronts and its choice of one publication loop or one per registration.

Alternatives rejected (26 F1):

- *Move the comparison and the listing write into the kit behind domain codecs.* One
  gate with no domain-side calls, but a large refactor that overlaps
  `unify-vm-and-bare-metal-storefronts`.
- *Wrap the runtime's publish and reopen in the kit.* No domain edit for the decision,
  but the narrowed write and the reopen at stored terms still need domain operations,
  and the decision would come after the domain had already written fresh terms.
- *A domain contributes only the digest hook (D6 as first settled).* No implementation
  can meet it, since every write the gate governs is the domain's.

### D7 — The lifecycle pause and the listing pause stay as they are

The lifecycle pause stays process-local and holds every loop; the listing `paused`
flag keeps its meaning. `market-composition`'s loop requirements are unchanged.
Approval is a record of its own (D3), so neither pause carries it. The one new read of
the flag is VM's reconcile path, which refreshes a paused listing no registry holds
locally without publishing it, so the flag's existing meaning, withheld until its
seller resumes it, holds on that path too (D2; 26 F4). That rule governs every paused
VM listing no registry holds, a listing its seller created paused as much as a carried
successor, so the delta states it as a requirement of its own, "A cycle never
publishes a paused VM listing no registry holds", not inside the shape requirement
(36 F4).

### D8 — Closes need no approval; a seller's own create approves its terms

A close never needs approval, and neither does the withdrawal of a settlement option
the storefront rules out (D4): a withdrawn source, no settlement option the
configuration admits, an identity or backing change, reconciliation's availability
close, the `retire_unheld` sweep, and a seller's close all happen as they do today. A
seller's own listing create approves the terms it states, because the seller submits
them explicitly. A seller's reopen of a listing they closed reopens it at its stored,
approved terms; a pending change of its terms still waits for its own approval. A
listing closed for having no settlement option is not reopened at unchanged terms as
an availability close is: it needs a fresh approval (D3, D4; 18 F2).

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
- **The approve route's outcomes (09 F3).** The route derives the candidate's current
  terms before it answers. Each refusal carries a stable code:

  | Request | Outcome |
  |---|---|
  | The candidate's current digest | Recorded, or already recorded; both succeed, and repeating changes nothing |
  | A derivation key no candidate derives and no listing holds | Refused, `candidate_unknown` |
  | A key whose candidate cannot be derived now: its site's projection not held, its declaration unreadable, or its payload unbuildable | Refused as retryable, `candidate_unavailable`, naming the hold's reason; nothing is recorded against terms the route could not check |
  | A key whose candidate or listing the gate holds, `settlement_mechanism_unknown` or `dispute_authorities_unread` (D4), whatever digest the request gives | Refused as retryable, `candidate_unavailable`, naming the hold's reason; nothing is recorded, and no outage-shaped digest is named as current (36 F2) |
  | A digest not of the form `sha256:` and 64 lowercase hexadecimal digits | Refused, `terms_digest_malformed` |
  | A well-formed digest that is not the current one, including one under an earlier document version | Refused, `terms_digest_stale`, naming the current digest |

  **An unmatched key while a site fails (18 F1).** A derivation key is a fixed-size
  hash of its site and source (`build_storefront_derivation_key`), so the route cannot
  tell which site an unmatched key would come from. A key a listing holds is judged
  against that listing's site alone. A key that no derived candidate and no listing
  matches is refused as the retryable `candidate_unavailable`, naming every site whose
  derivation failed and its reason, whenever any configured site's derivation failed in
  that request; it is `candidate_unknown` only when every site derived. A mistyped key
  during an outage therefore reads as retryable, and becomes `candidate_unknown` once
  the site recovers. The rejected alternative, a site locator on the request, would be
  more precise but enlarges the route and both CLIs; revisit it if storefronts run for
  long with a site whose projection stays unheld.

- **The list route's outcomes.** It reports, per site, the approvals and the candidates
  awaiting one, and each candidate or listing the gate holds as held, with its hold's
  reason (36 F2). A site whose derivation failed is reported as failed, with its
  reason, never as an empty list.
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
  unavailable or unbuildable candidate is held, not withdrawn; an upgrade keeps
  captured listings and signed terms; a carried paused successor and a carried
  seller-closed successor publish at their carried terms only on their seller's resume
  or reopen, and a changed term of either awaits approval (09 F1); a ruled-out
  settlement option is withdrawn without approval while another pending change waits
  (09 F4); and the approve route returns each of its refusal codes (09 F3), an
  unmatched key while a site's derivation fails included (18 F1); a withdrawn option
  whose mechanism becomes ready again, and a listing closed for having no option whose
  mechanism returns, each publish only on a fresh approval, even of a digest approved
  before the withdrawal, while an availability close reopens at unchanged terms without
  one (18 F2); a listing with one unknown mechanism and one ruled-out mechanism keeps
  the first option and loses the second (18 F4); a seller's removal of a declared
  rate or option awaits approval while the configuration's ruling out of the same
  option withdraws it (18 F3); a treatment withdrawn from the rate servicing
  declaration withdraws its rate options without approval and keeps the listing's
  other options while a pending change still waits (26 F3); a listing with one ready
  and one unknown mechanism and a rate change pending reports the hold and no awaiting
  entry until the unknown mechanism answers, and a new candidate with an unknown
  admissible mechanism is held, not offered for approval (26 F2); with
  `use_registry_dispute_authorities` on, a registry read failing while a rate change is
  pending reports the hold as `dispute_authorities_unread` and no awaiting entry until
  the registry is read (36 F1); approving a held candidate is refused as retryable
  `candidate_unavailable` naming its hold, records nothing, and the list route reports
  it held (36 F2); a carried paused successor, and a listing its seller created paused,
  whose changed terms are approved, or whose option is withdrawn, is refreshed locally
  and published only on its seller's resume, at the refreshed terms, in either mode
  (26 F4; 36 F4); the epoch raised before a withdrawal's listing write leaves, after a
  crash between them, no earlier approval able to re-add the option (26 F1); and with a
  retention limit set, an earlier epoch's approval is pruned once its key's latest
  withdrawal is past the limit, an old earlier-epoch approval behind a recent
  withdrawal is kept, and a current-epoch one is always kept (26 F5; 36 F3).
- **Round 2, one session.** The charts' seller examples, the operator handbook, the
  configuration and companion text, then, after merging the landing branch once #427
  has landed, the seller quickstarts (D5).

The risk-bearing gate and its proof come before any documentation, so round 1's
review judges the behaviour alone.

## Settled at the implementation triage

The owner settled these while the first implementation round was triaged. Each amends
the decisions above and the delta, which do not yet carry them.

- **The previewed epoch is part of an approval (amends D2, D3, D10).** The preview and
  list report each candidate's withdrawal epoch; the approve request and both CLIs'
  `publish approve` carry it; the store compares it with the key's current epoch in the
  transaction that inserts. A missing epoch is refused, with no default and no fallback,
  and a different one records nothing and is refused `candidate_unavailable`, reason
  `withdrawn_during_approval`. A request first run after a withdrawal is therefore
  refused. The terms digest is unchanged. No tagged release carries these routes. A
  signed timestamp is not used: it proves no order between machines. Rejected: the
  epoch inside the digest, which changes what a digest means; recording the gap, which
  contradicts D3.
- **Convergence compares terms in `operator` mode (amends D9).** For the VM and
  bare-metal storefronts, an open listing not held locally also diverges at a registry
  whose last accepted payload differs, in canonical commercial content and without
  signature or timing metadata, from what its stored listing would publish; a missing
  payload differs. Sends of one listing are serialized across building, sending and
  recording, and the record reads `failed`, an existing status, before the network
  call. No approval or acknowledgement is inferred from a prior response; closes and
  availability reconciliation are unchanged; `automatic` mode and API credits are
  unchanged. The registry orders no publications, so a timed-out request it applies
  after a later one is not detected. It needs a modified convergence requirement.
  Rejected: marking records before a separate listing write, which convergence can
  consume between the two.
- **Removing every clause closes the listing (amends D4, D8).** When a seller
  deliberately removes all of a listing's settlement choices, a cycle closes it without
  approval through the existing no-option close, marked so that it reopens only on a
  fresh approval. A removal of only some still awaits approval, unless the storefront
  rules the option out. Unreadable, temporary or unknown input is no removal and holds
  the listing. Accepted deals are serviced on their terms. How a deliberate removal is
  told from input that cannot be read is the design's to state.

## Open Questions

### Q1 — A per-pool approval mode

The mode is storefront-wide. Revisit when one storefront must publish one pool
autonomously and another only on approval, for example a storefront publishing both a
seller's own pool and a partner site's.

### Q2 — Carrying an approval to an open pre-shape listing's successor

An open, unpaused pre-shape listing's successor derives under a key no listing holds,
so in operator mode it awaits approval (D2). The paused and seller-closed successors
the carry-over binds already carry their predecessor's approved terms (09 F1). Revisit
if a storefront bound before listing shapes needs operator mode before its first
upgraded cycle.

## Principles to promote

- A new configuration key defaults to the behaviour of the last release:
  `docs/guidance/engineering/configuration.md`.
- A stored listing is its own approved baseline, and approval and refresh share one
  definition of a term of sale: `openspec/specs/storefront-publication/architecture.md`.
