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
(`core/storefront/src/core_storefront/migrations.py`), and keeps, per listing and
registry, the payload the registry last accepted
(`publications.published_payload_json`). It carries no approval route, command, table
or key, so every form this change gives them is revised with no compatibility path.

The landing branch, read at `813a6d17` for compatibility and not merged, changes no
requirement of `storefront-publication` or `market-composition` and no source of the
publication kit, the core storefront or either publication cycle. Merging it conflicts
in the change index alone. Two versions collide without a textual conflict: it takes
the umbrella chart to 0.10.0 and the bare-metal chart to 0.7.0 with other contents than
this change does, so the merge bumps both again.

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

The first implementation round, sections 1–6, was triaged (`59-implementation`, with the
owner's reading `57-implementation-owner` and the validation `61-validation`), and the
change returned to design. Each amendment below names its finding, and
"Settled at the implementation triage" says where each accepted finding landed.
- 59 F9 is the owner's own decision, relayed by the coordinator (workflow log seq
  194–196): a seller who removes every settlement choice closes the listing, and only a
  fresh approval reopens it (D4, D8).
- 59 F1 to F8 were settled as the triage records, on the owner's word relayed by the
  coordinator under the same standing rule: 59 F4 binds the previewed epoch (D3, D10),
  59 F5 has `operator`-mode convergence compare terms (D9), 59 F3 defines a withheld
  listing (D2, D7), 59 F2 judges readiness per listing (D4), 59 F1 keeps reopens outside
  the cycle behind the mark (D3), 59 F6 writes only what was approved (D6), and 59 F7 and
  F8 correct what the routes name (D10). 59 F10 to F13 are tests and a typed client
  field (D11, D14).
- What those settlements left the design to state — how a deliberate removal is proven,
  what a payload comparison reads, how sends are serialized and recorded, and that a
  configured registry holding no record of a listing counts as behind — is this
  design's, for its review to weigh, and is marked "stated here".

The design review `81-design` was triaged against the design as returned from
implementation, and its findings amended it, each on the owner's standing rule relayed
by the coordinator (workflow log seq 209–225):
- 81 F1 separates the state lock from the send turn (D3, D9).
- 81 F2 keeps a legacy acceptance in a record of the kit's own (D7).
- 81 F3 excepts withheld listings from status convergence (D9).
- 81 F4 names the core builder the comparison and the send share (D9).
- 81 F5 bounds the convergence promise for withheld listings (D7).
- 81 F6 narrows the pause gap in the change index at closeout.
- Checking those dispositions, the triage added that acceptance and resume respect the
  storefront's current permissions (D15) and that a wrong-shaped `pricing` container
  proves no removal (D4).

The second implementation round's sections 6a–6j returned the change to design to state
what prices an open negotiation after its listing's rate changes. The owner first kept
the basis each storefront had (workflow log seq 270–273), then decided that VM and bare
metal behave alike on a rate-only change (seq 277–279), family-priced VM listings
included, with refusals kept for removed options and other substantive changes (the
answer to seq 281), each relayed by the coordinator. D16 is that decision. It changes
VM's behaviour, and D14 gives it a session of round 2.

The design review `112-design` amended D14 to D16: bare metal refuses a removed escrow
entry in either mode (F1), a repriced option is matched only when the match is certain
(F2), a family-priced counter keeps its multiplier (F3), and a rollout condition takes
the place of support for negotiations with no recorded opening (F4). "Settled at design
review 112" says on whose word.

The design review `120-design` refined D14 to D16; "Settled at design review 120" lists
what was settled and on whose word.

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
current one. An approval binds the published family rate structure
(`pricing.rate_structure`), which prices revised shapes.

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
    same check corrects, outside its stated scope. D7 defines which paused listings no
    registry holds.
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
- An approval records the epoch its operator previewed, and the gate honours only
  approvals of the key's current epoch. Earlier rows stay as the record of who approved
  what.
- **An approval names the previewed epoch (59 F4).** The approve request states the
  epoch the preview or the list reported beside the digest (D10), and the store compares
  it with the key's current epoch in the transaction that inserts the row. A different
  one inserts nothing. So neither a withdrawal that commits while the route derives, nor
  a request signed before a withdrawal and first run after it, can put an approval into
  an epoch its operator never saw.
- So a withdrawn option that returns, whose digest is one approved before the
  withdrawal, needs a fresh approval, recorded as a new row.
- A listing whose key is marked `closed` reopens only on an approval of the current
  epoch, and the mark clears when it reopens. A listing reconciliation closed for
  availability is not marked, and reopens at unchanged terms without approval, as D2's
  table says.
- Automatic mode never raises an epoch.
- **Every reopen outside the cycle honours the mark (59 F1).** VM reopens a listing in
  three places the gate is not asked: a capacity event
  (`services/publication_service.py`), the capacity-released route
  (`controllers/admin_controller.py`) and a failed deal's release
  (`failure_actions.py`). In operator mode each leaves a key marked `closed` alone,
  through one storefront helper, so only the gated cycle reopens it, on a current-epoch
  approval. Reading the mark and committing the listing's reopen happen under the
  listing's state lock (D9), as raising the epoch with the mark and the listing write
  it accompanies do, so no withdrawal falls between the check and the write (81 F1).
  A cycle that finds an open listing whose key is marked `closed`, left by a stop
  between the mark and the close, completes the close, whatever its source then states.
  Ordinary availability reopens, and automatic mode, are unchanged. Bare metal reopens nowhere but in its cycle and on its
  seller's resume.

Pending candidates are not stored: each cycle derives them, reports them (D11) and
holds them back. Approving is an idempotent insert within an epoch; repeating it
changes nothing. The
approve route refuses a digest that differs from the candidate's latest derivation and
an epoch that differs from the key's, and the cycle's own check at publish, refresh and reopen is the guard, so an approval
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
migration adds these two tables, with no backfill into them, and the acceptance record
of D7, and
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
- *Reading the epoch when the row is inserted (D3 as first implemented; 59 F4).* An
  approval derived before a withdrawal lands in the epoch after it and re-adds what the
  withdrawal removed.
- *The route reading the epoch before it derives, with no epoch in the request (59 F4).*
  It covers a withdrawal during the derivation, but not a request delayed past one,
  which then names nothing that says what its operator saw.
- *Refusing a request whose signed time is not later than the latest withdrawal
  (59 F4).* A signer's timestamp is its own clock's claim and orders nothing against the
  storefront's (`docs/guidance/engineering/adversarial-design.md`, "A timestamp is its
  source's claim").
- *The epoch inside the terms document (59 F4).* It would make a digest name when it was
  approved, not what, and change every digest at a withdrawal that changed no term.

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

**Removing every settlement choice closes the listing (59 F9).** A seller who removes
all of a listing's settlement choices leaves nothing a digest could name, so the change
could never be approved, and the listing would go on being bought on terms its seller
has withdrawn. Decided by the owner, relayed by the coordinator: the next cycle closes
it, without approval, through the no-option close above — the epoch raised and the key
marked `closed` first, then reconciliation's close as `no_settlement_option` — so it
returns only on a fresh approval. Accepted rentals are serviced on their terms.

Only a proven removal closes. What proves one is stated here, and it is always
something the storefront read, never something it could not:

- The candidate was derived in this cycle: its site's resource-pool projection is held,
  the pool's declarations resolve, nothing else holds the pool, and any stored override
  was read. A held generation is what the site declared, whether or not its latest poll
  succeeded, as it is when it withdraws a source.
- Every tier that may state the listing's settlement clauses or accepted escrows
  (`kit/resource-pools-contracts/src/market_resource_pools_contracts/listing_terms.py`)
  was read, and together they state none: the highest tier stating a list states an
  empty one, or no tier states any. A pool's declaration is written whole, so a clause
  list its seller deleted is as deliberate as one its seller emptied, and the storefront
  closes on either today (`openspec/specs/storefront-publication/spec.md`, "A storefront
  that cannot publish refuses to start").
- The mechanisms' readiness and the registries' answers do not enter into it. A proven
  removal closes a listing whose stored option's mechanism is unknown, and neither hold
  above delays it.

Everything else is no removal, and closes nothing on this ground:

| What the cycle meets | What it does in operator mode |
|---|---|
| The site's projection is not held, or the pool or its override cannot be read | Holds the listing under that condition's own reason, as today |
| A tier states a settlement field of the wrong shape, or a `pricing` container that would hold one is not a mapping, which resolution falls through, and what is left states no choice | Holds the listing at its approved terms, reported as `settlement_clauses_unreadable`: the empty result rests on input nobody could read |
| A clause that cannot be compiled | Refuses the payload as `payload_unbuildable` and leaves the listing, as today |
| Some choices are removed and others stay | Awaits approval of the new digest, like any narrowing by the seller |
| Clauses are stated, but none can be published: each names a mechanism the storefront rules out, or one the pool's backing does not admit | Judges the stored options as before: a ruled-out one is withdrawn, and while one is still admitted the listing is held at its approved terms, reported as `no_settlement_option` |

A wrong-shaped container is unreadable, not absent: a pool write accepts `pricing`,
`pricing.gpu` or `pricing.gpu.<model>` that is not a mapping, and resolution reads past
it as if nothing were there. A level that could not hold this candidate's terms, such
as a model path for a candidate that names no model, is no source of it. Every level
absent, or a stated empty list, is as much a removal as before.

The one shared resolver both storefronts call answers whether a candidate's settlement
choices are stated, absent, or resting on an unreadable tier, so VM and bare metal
cannot tell a removal apart differently, and the refusal carries that answer to the
gate (D6). Automatic mode closes on an empty resolution as it does today.

**The domain hook classifies each approved option (18 F4; 26 F3).** A fresh derivation
cannot tell a ruled-out option from an unknown one: the payload builder drops both
whenever a peer is ready (`publication_artifacts` compiles only ready mechanisms), and
`RefusedCandidates` sees a candidate only once no option remains. So each domain's hook
takes the listing's stored approved terms with the current configuration and each
mechanism's `MechanismReadiness`, and classifies every approved option on its own.

Readiness is judged per listing, by the calculation publication uses (59 F2): over the
clauses the candidate derived, or over a stored listing's own clauses, or, for one that
stores none, the exact chains its stored escrows name. A fault on a chain none of them
selects neither holds nor withdraws anything. A selection that cannot be determined, or
that contradicts the stored options, is unknown: it is never taken for ready, and it
withdraws nothing. The readiness deal servicing and status read is unchanged.

An option's mechanism comes first:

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
 "approved_digest": "sha256:9f2c…", "pending_digest": "sha256:b07d…", "epoch": 2,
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
- *Keep a listing open when its seller removes every choice (59 F9).* The owner chose the
  close: there is no digest to approve, so the listing would sell withdrawn terms until
  someone closed it by hand.
- *Close whenever no option can be derived (59 F9).* It reads an outage, a malformed
  hint or a disabled mechanism as the seller's decision.
- *Require an explicit empty list as proof (59 F9).* A seller who deletes the clause
  list has removed every choice just as deliberately, and the listing would stay open on
  them.
- *Judge every configured chain (D4 as first implemented; 59 F2).* An unrelated chain's
  fault would withdraw an option publication still offers.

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
  terms; a reopen at the stored terms, which no path makes today, since every
  reopen writes the fresh derivation first; whether a refused candidate's seller is
  proven to have removed every settlement choice (D4; 59 F9); and whether a stored
  listing is withheld from registries (D7; 59 F3), which only VM ever answers yes; and
  the removal proof for one stored listing from held state (D15; 90 F1).
- **What is written is what was approved (59 F6).** A refresh or reopen stores and
  publishes the approved document's terms and no identity field beyond those the listing
  already published. Bare metal's refresh wrote the whole fresh resource, which could add
  one no approval named; it writes the approved shape, keeping the disclosure of its
  binding's backing and the refusal of a changed identity. The correction holds in
  automatic mode too, only to meet the permanent requirement that reconciliation adds no
  identity field a listing did not publish, outside this change's stated scope.
- **The epoch's seam.** The kit's store raises a key's epoch, and marks a no-option
  close, before the domain's listing write commits, or in the same transaction (D3).
- **Sends and convergence.** Comparing accepted payloads, serializing a listing's sends
  and recording them (D9) are the kit's publication runtime's, which each compute
  storefront asks for in operator mode only.
- **Locks, acceptance and resume.** The state lock and send turn (D9), the legacy
  acceptance record (D7) and the judgement acceptance and resume ask for (D15) are the
  kit's. Each domain wires the judgement into the negotiation runtime's guard and its
  resume and reopen paths.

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

**Which paused listings no registry holds (59 F3).** The rule above first read it as
"no registry's record is `published`". A close leaves every record `unpublished`, so a
listing that was published, then paused, then closed by reconciliation passed for one
its seller had withheld, and neither the cycle nor its seller could bring it back. A
paused VM listing is *withheld* when no registry is recorded as having accepted a
publication of it. A record shows an acceptance by the accepted payload it keeps
(`publications.published_payload_json`), or by reading `published`, which is all a record
written before those payloads were kept has; one that reads `unpublished` or `failed`
shows nothing by itself. In either mode:

- A paused listing some registry accepted is not withheld. It is refreshed, closed and
  reopened with its source, and republished, as a released storefront does; its pause
  goes on refusing negotiations, and in operator mode its reopen still passes the gate.
- A withheld listing is refreshed, narrowed, closed and reopened locally, no registry
  told. A local reopen leaves no record that would read as a registry behind it, so
  convergence does not publish it either; its seller's resume does.
- A paused listing whose only publication has an unknown outcome is withheld: a registry
  may hold it, but nothing shows that one does, so nothing is sent until its seller
  resumes it. A close is still sent to each registry, since closing is always safe.
- No listing its seller closed is reopened, and a cycle reports a reopen only when one
  happened.

**A legacy acceptance outlives a failed send (81 F2).** A record written before
accepted payloads were kept shows acceptance only by reading `published`, and a failed
send or close rewrites that. The publication kit's migration therefore also creates an
acceptance record of its own, keyed by listing ID and registry URL, and copies into it
exactly the publication records that read `published` and keep no payload. A listing
with an entry is not withheld.
- The migration is additive and runs again without effect. It follows core's migration
  that added the payload column, changes no publication record, so what convergence
  retries is unchanged in either mode, and records no publication approval.
- A record that already read `failed` or `unpublished` when the migration ran shows no
  acceptance. Its listing, if paused, stays withheld until its seller resumes it.
- Rolling back past the migration is restoring the backup taken before the upgrade, as
  for the approval tables.
- Planning chose a second migration of the kit's, after the approval tables', which stays
  unedited, so a database that already ran the first gains the record by an ordinary
  upgrade.

Alternatives rejected: leaving such a record `published` after a failed send, which
ends the retry `automatic` mode makes; the same in `operator` mode only, which leaves
`automatic` mode and a failed close losing the evidence; and documenting the loss alone.

**What a withheld listing may leave at a registry (81 F5).** A first publication whose
response was lost may have reached the registry. While its listing stays paused,
nothing is sent, so a registry may show terms since narrowed or refreshed until the
seller's resume, which sends the terms then permitted (D15). No new negotiation or
acceptance rests on them. This limit is the withheld listing's alone: a listing with a
known acceptance follows its source, and an explicit close, a removal's included, is
sent to every registry. Sending a close on each withdrawal instead would let a lost
response decide what a pause does to publication.

The automatic-mode half restores released behaviour this change's first round broke, and
extends the correction D2 records.

### D8 — Closes need no approval; a seller's own create approves its terms

A close never needs approval, and neither does the withdrawal of a settlement option
the storefront rules out (D4): a withdrawn source, every approved option ruled out, a
seller's proven removal of every settlement choice (59 F9), an identity or backing
change, reconciliation's availability close, the `retire_unheld` sweep, and a seller's
close all happen as they do today. A
seller's own listing create approves the terms it states, because the seller submits
them explicitly. A seller's reopen of a listing they closed reopens it at its stored,
approved terms; a pending change of its terms still waits for its own approval. A
listing closed for having no settlement option, a seller's removal of every choice
included, is not reopened at unchanged terms as an availability close is: it needs a
fresh approval (D3, D4; 18 F2, 59 F9).

Rationale. Withdrawal must never wait on an operator, and the storefront's durable
seller close is unchanged. A reopen does not show the seller any changed terms, so it
does not approve them (restated from "a seller's create or reopen is an approval",
confirmed by the owner).

### D9 — Recovery reuses local-record-first, and operator-mode convergence compares terms

An approval does not publish: the cycle does, and a new listing is recorded locally
before any registry is told, so a repeated approval is an idempotent insert, the
derivation key binds one listing per candidate, and a restart re-derives pending
candidates and finds approvals in the database. Repair stays where it is, in the
publication runtime's convergence at every pass's end
(`kit/capacity-publication/src/market_capacity_publication/publication.py`). What
changes is what it can see.

**Convergence compares accepted terms (59 F5).** Today it compares each registry record's
status with the listing's. A storefront stopped between writing a listing's narrowed or
approved terms and republishing them leaves each record `published` and the next cycle's
comparison `unchanged`, so registries go on advertising an option the storefront has
withdrawn. In operator mode, for the VM and bare-metal storefronts, an open listing that
is not withheld (D7) is therefore also diverged at each configured registry whose last
accepted payload is not what its stored listing would publish now. A withheld listing is
also outside status convergence's republish and reopen, in either mode, though its
records read `failed`; a close is still sent (81 F3).

- *What is compared, stated here.* The listing document a publication sends, which the
  domain's publication candidate builds from the stored listing — its resource,
  accepted escrows, settlement options, demands, bounds and published prices — against
  the document the registry last accepted
  (`publications.published_payload_json`), as JSON values, member order aside and
  integers exactly. The kit reads no term of either.
- *One builder (81 F4).* `core_storefront.registry_publication` gains a public builder
  returning the request exactly as a send records it, without sending.
  `publish_listing_to_registries` sends what it builds and the kit compares what it
  builds, so the two cannot drift. `arkhai-core-storefront` takes a minor version and
  its dependents their bounds, pins and locks, reconciled with any other pending
  version of it when the landing branch is merged; nothing is published. A second copy
  of the field selection in the kit is rejected: a drift would resend everything, or
  never notice a stale registry. Neither carries a signature, a
  request identity or a time: the registry client adds those as it sends, and a test
  holds that no recorded payload gains one. So a later signature is no difference, and a
  changed term always is.
- *What a missing payload means, stated here.* It differs. That covers a publication
  whose outcome is unknown, a record written before accepted payloads were kept, and a
  configured registry with no record of the listing at all, which is what a stop between
  storing a new listing and its first send leaves. A registry the operator adds to the
  configuration therefore receives the open listings at the next pass, which is what
  configuring it asks for; an approval names terms, not registries.
- *What is sent.* The stored terms as they stand, freshly built and freshly signed, to
  the registries that are behind and to no other. A stored listing is its own approved
  baseline (D3), so a resend needs no approval and grants none. An earlier request is
  never replayed.

**Two locks per listing (59 F5; 81 F1).** A storefront is one process over one
single-writer database (`docs/guidance/repository/service-databases.md`), so a lock held
in the process is the whole scope, and both rest on that premise. The kit holds each,
shared by every runtime the storefront builds.

- The **send turn** orders a listing's requests to registries, so the cycle,
  convergence, the sweep's closes, a capacity event, and a seller's create, resume,
  reopen or close take turns.
- The **state lock** makes a local check and the write that rests on it one step. It
  covers every local write of a listing's status or terms in `operator` mode, a close,
  a narrowing and a reopen with their epoch raise and mark, the three reopens outside
  the cycle (D3), and acceptance and resume (D15). It covers local reads and writes
  only: it is never held across a request to a registry, site, chain or payment
  service, nor while waiting for a send turn.
- The only order between them is send turn then state lock: a turn takes the state lock
  to read the listing it builds from and releases it before its first request. Nothing
  holding the state lock waits for a turn, so neither can deadlock.
- Both die with the process. Recovery rests on what is durable and in what order it was
  written: epoch and mark before the listing write (D3), the local write before any
  send, and each record `failed` before its request.

A lock shared by both, with a close waiting for sends, would let a slow registry delay a
withdrawal. One conditional database write for the reopen guard would put the kit's
table into core's listing write.

A turn covers building, sending to every target registry and recording each outcome:

- A turn builds what it sends once it holds the turn, from the listing as then stored:
  its close once it is closed, nothing while it is open and withheld, and otherwise its
  terms.
  A sender that waited therefore never sends terms stored before the turn it waited for.
- Before the first network call of a publication or a reopen, each target's record is
  written `failed`, an existing status, its last accepted payload kept. A stop anywhere
  after that leaves a record convergence resends, whether or not the registry took the
  request. A send whose record cannot be written first is not made.
- An acceptance is recorded with the payload that was sent, never with terms stored
  since, so a late answer acknowledges only what it accepted and the next pass sends the
  rest.
- A reopen is two requests, the listing and then its open status. Its record reads
  `published` only once the registry has taken both, the accepted payload being kept
  from the first (stated here).
- A local close commits before its turn, so a withdrawal and a seller's close never wait
  on a registry; only telling the registries does. A late answer to an earlier publish
  is recorded before the close's turn, so it cannot erase the close still owed.

**What stays as it is.** The rules of explicit closes, availability reconciliation and
the sweep are unchanged, and automatic mode and API credits compare no payloads and take
neither lock. Convergence adds no status, column or migration, so an image rolled back to one that knows only today's
statuses reads every record. A deployment that turns operator mode on resends each
listing whose recorded payload an earlier release built differently, or never kept, once,
at its stored terms under its own listing ID.

**The limit.** The registry replaces a listing's document in the order it applies
requests and offers no way to order them, so a timed-out publication it applies after a
later accepted one replaces newer terms, and the storefront cannot tell. Nothing here
claims otherwise. That limit, and automatic mode's window, are unowned gaps in the change
index.

Rationale. Comparing facts after the write leaves no marker to lose: a stop at any point
leaves either a payload that differs or a record that says `failed`.

Alternatives rejected (59 F5):

- *Mark the records behind before the listing write.* Convergence can consume the mark
  between the two commits and leave the gap it was meant to close.
- *One transaction over the listing write and the records.* It closes the stop after the
  write, but not an older send still in flight that then acknowledges the newer terms.
- *Record the gap and keep status convergence alone (D9 as first settled).* "A ruled-out
  option is withdrawn" would hold at the storefront and not where buyers read it.
- *A new status for a send in progress.* `failed` already means "resend", and a new one is
  unknown to an image rolled back over the database.
- *Compare in automatic mode too.* It is the released behaviour, outside this change.

### D10 — The operator previews, then approves by key and digest

- The preview (`market-storefront publish --dry-run`, `bare-metal-storefront publish
  --dry-run`, and the administrator dry-run route) reports, for each candidate that
  awaits approval, its site, pool or Physical Resource, derivation key, identity,
  terms, terms digest and withdrawal epoch, and for a published listing with a pending
  change, its approved and pending digests, its epoch and the fields that differ.
- An administrator route in `kit/capacity-publication` records an approval of one
  derivation key at one digest in one epoch, and another lists approvals and the
  candidates awaiting one. Each storefront's CLI gains `publish approve <derivation-key>
  --terms <digest> --epoch <n>`, signed with the operator's existing administrator
  credential and profile, as the storefront's other administrator commands are.
- **The previewed epoch travels with the digest (59 F4).** It is bound at every step from
  what the operator reads to what is recorded:

  | Step | How the epoch is carried |
  |---|---|
  | The preview, the list route and system status | Each awaiting entry carries `epoch`, read before the terms beside it are derived, or the epoch the reporting cycle's own withdrawal raised. Read after them, it could pair terms derived before a withdrawal with the epoch after it. A held entry carries none: nothing about it can be approved |
  | The approve request | `epoch`, required, a non-negative whole number. The request's signature covers its body, so it covers the epoch |
  | The typed client, async and sync | A required argument with no default |
  | Both CLIs | `--epoch`, required; the preview prints the whole command to run |
  | The store | Compared with the key's current epoch and inserted in one transaction (D3) |

  ```json
  {"derivation_key": "storefront-derivation.v1:41ab…",
   "terms_digest": "sha256:b07d…", "epoch": 2}
  ```

  A request with no epoch, or one of any other kind, is refused HTTP 422 before anything
  is derived, never read as the current one. No release carries the route (Context), so
  no request without an epoch is owed a reading, and the administrator role it needs is
  the one it needed before.
- **The approve route's outcomes (09 F3).** The route derives the candidate's current
  terms before it answers. Each refusal carries a stable code:

  | Request | Outcome |
  |---|---|
  | The candidate's current digest, in the key's current epoch | Recorded, or already recorded; both succeed, and repeating changes nothing |
  | The candidate's current digest, in any other epoch | Refused as retryable, `candidate_unavailable`, reason `withdrawn_during_approval`; nothing is recorded, and the current epoch is not named (59 F4) |
  | A derivation key no candidate derives and no listing holds | Refused, `candidate_unknown` |
  | A key whose candidate cannot be derived now: its site's projection not held, its declaration unreadable, or its payload unbuildable | Refused as retryable, `candidate_unavailable`, naming the hold's reason; nothing is recorded against terms the route could not check |
  | A key a listing holds, whose site derives but yields no candidate for it: its source withdrawn, or its capacity taken | Refused as retryable, `candidate_unavailable`, reason `no_candidate_derived`; nothing is recorded (59 F8) |
  | A key whose candidate or listing the gate holds, `settlement_mechanism_unknown` or `dispute_authorities_unread` (D4), whatever digest the request gives | Refused as retryable, `candidate_unavailable`, naming the hold's reason; nothing is recorded, and no outage-shaped digest is named as current (36 F2) |
  | A digest not of the form `sha256:` and 64 lowercase hexadecimal digits | Refused, `terms_digest_malformed` |
  | A well-formed digest that is not the current one, including one under an earlier document version | Refused, `terms_digest_stale`, naming the current digest |

  Retryable means an operator may approve once the reason has cleared, after a fresh
  preview; no command resends an approval on its own. After `withdrawn_during_approval`
  the same request can never succeed, since an epoch only rises: the operator previews
  again and approves what that shows. An exact retry of a request that ran is answered
  its recorded outcome, a refusal included, and never runs again.

  **The gate's hold is the reason named (59 F7).** Where the gate holds the listing bound
  under a key, both routes name that hold, as the cycle and status do, and not the reason
  the key's payload could not be built: a storefront that restarts with no registry read
  can derive no option at all, and `no_settlement_option` would send its operator to the
  wrong repair. The kit decides it once for both storefronts.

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
`publication_derivation`, through `SiteDerivationLog`, beside the reported mode (D1). The
entry carries the epoch the preview's does (D10). The canonical storefront client
declares the mode as an optional typed field, absent for a storefront that reports none,
which says nothing about approval (59 F13).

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

Three rounds:

- **Round 1, two sessions, implemented and triaged.** Session one: the kit's approval store and its migration,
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
- **Round 2, three sessions: the corrections the first round's triage accepted, then
  D16.** Session
  one: the kit — the epoch in the contract, routes, client and store, the lock, the
  recording and the payload comparison, the removal's proof and the hold's precedence —
  and the VM side with its CLI, its withheld listings, its per-listing readiness and its
  reopens outside the cycle. Session two: bare metal with its CLI, then the acceptance
  suite across both domains, whose publish, restart, lost-response and upgrade journeys
  read a disposable in-process registry through the buyer's client (59 F10). It proves,
  beside round 1's list:
  - *the epoch (59 F4):* a withdrawal during the route's derivation; two writers, a
    withdrawal and an approval, on independent connections, in each order; a request
    signed before a withdrawal and first run after it, its option returned and its digest
    current again; an exact retry across epochs; a missing and a malformed epoch; the
    epoch printed by both CLIs' previews and required by both approve commands;
  - *convergence (59 F5):* a stop after the narrowed write, and one after a registry's
    acceptance before its record; a new listing stopped before its first send; an older
    send in flight while newer terms are stored; a lost first response, paused and not;
    one of two registries behind; no accepted payload; a payload an earlier release
    built; a close racing a publication; and nothing sent for a listing whose payloads
    match, that is closed, held or withheld, or in automatic mode;
  - *removal (59 F9):* an emptied and a deleted clause list each closing at once, with an
    unknown mechanism beside it too, and reopening only on a fresh approval, a digest
    approved before included; a partial removal waiting; a projection not held, an
    unreadable override, a malformed hint field over an empty configuration, a clause
    that cannot be compiled and clauses naming a disabled mechanism closing nothing on
    that ground; and an accepted rental serviced and ended on its terms after the close;
  - *the rest:* each VM reopen path after a no-option close and beside a concurrent
    withdrawal, with the ordinary availability reopen as its control (59 F1); an unused
    and a used chain failing (59 F2); a published-then-paused, a never-published and an
    uncertain listing through close and return, in both modes (59 F3); the stored row and
    both registries after a bare-metal refresh that meets a newly stated identity field,
    in both modes (59 F6); both routes under an unread registry with a real no-option
    control (59 F7); a held key with no candidate beside an unknown key and a failed site
    (59 F8); one journey per storefront, over one site double, accepting under an option,
    withdrawing it, refusing a new selection of it independently of availability while
    the other option works, and ending the deal on its terms (59 F11); a VM start refused
    on a database lacking the approval migration, then started once migrated (59 F12);
    and the typed mode in both storefronts and both modes (59 F13).
  Session three, after those two and before the round's validation and review: VM's
  opening record and its migration, the rate-only comparison, the guard's match, bare
  metal's removed-entry check (D15), and the matching tests in both storefronts (D16).
- **Round 3, one session.** The charts' seller examples, the operator handbook, the
  configuration and companion text, then, after merging the landing branch once #427
  has landed, the seller quickstarts (D5).

Planning chose, within round 2, that both storefronts' approve commands take the epoch in
the commit that makes it required, since a required argument leaves no caller behind; the
rest of bare metal's operator surface stays with the second session.

Round 2 also proves what the design review `81-design` settled, in both domains unless
one is named:
- a close, and a removal, commit while a send is held open, and the close reaches the
  registries afterwards; each of the three VM reopen paths racing a withdrawal in each
  order; no lock held across a request or a wait for a turn; and recovery from a stop
  after the mark and before the close (81 F1);
- the migration over databases holding each legacy record state, run twice; no
  publication record or approval changed; a paused legacy listing whose resend gets no
  answer is sent to again, in both modes; a record already `failed` stays withheld; and
  the upgraded database refused by the earlier image (81 F2);
- a withheld listing sent no republish or reopen by status convergence, in both modes
  (81 F3);
- a payload just recorded by a real publish comparing equal to the built one, and a
  changed rate or option comparing different (81 F4);
- a paused listing with an unknown first outcome, beside one with a known acceptance
  and one explicitly closed; its resume sending the permitted terms only (81 F5);
- every acceptance path refused after a close, a narrowing and a removal not yet
  applied, on a thread opened before it, each order of a concurrent withdrawal; a held
  listing and a pending change accepting at approved terms with another gate still
  refusing; an accepted rental unaffected; and resume and reopen sending no withdrawn
  terms (D15);
- a wrong-shaped `pricing`, `pricing.gpu` and `pricing.gpu.<model>` over an empty
  configuration closing nothing, beside an emptied list that closes (D4).

It proves what `90-design` settled too, in both domains:
- the stored-listing removal proof and a cycle agreeing over the same held state on an
  emptied, a deleted, a wrong-shaped and an unreadable source, the proof making no site
  or registry call (90 F1);
- on each of the four acceptance paths, a changed token or release condition refused, and
  an escrow entry's rate change alone accepting at the countered amount and pinned rate;
  an option repriced while its opening is decided refused; each refusal final, and an
  existing check's refusal reason unchanged (90 F2);
- a stop after the mark and before the close, completed by the next cycle, and the mark
  cleared by each reopen, a local reopen of a withheld listing included (90 F3).

It proves D16 last, with the same named cases in both storefronts, in both modes, each
listing's rate changed by its ordinary publication (application integration):
- an open negotiation's later round priced at its opening rate; a new negotiation priced
  at the new one once it has taken effect on the listing, and, in `operator` mode,
  still at the old one while the loops are held after its approval, then at the new
  one after a cycle (120 F2); the new rate's amount, named by the buyer and taken by the seller, and
  an amount an administrator force-accepts, each the amount agreed; and the buyer's
  accept of the seller's last counter agreed at that counter;
- the rate changed twice, and changed with a restart between, still priced at the
  opening's;
- beside a rate change, refused in both modes: VM's selected option removed, or bare
  metal's accepted escrow entry removed, its token replaced included, at the next round,
  buyer's accept or force-accept. Refused in `operator` mode alone: an option ruled out
  and not yet republished, a changed release condition on bare metal, and the listing
  closed. Where the selected option keeps a certain counterpart,
  by its ID or one to one, withdrawing an option with other terms refuses nothing;
  withdrawing the sibling that differs from a repriced selected option in rate alone
  refuses (120 F3);
- the entry-level escrow match (D15): a repriced entry and a release-condition-only
  change still match, and a changed token or an absent or malformed entry does not
  (120 F4);
- an accepted rental unchanged by a later rate change, and, in `operator` mode, an
  option repriced while its opening is decided refused.

VM proves besides: the same over a family-priced listing, where a counter and a
force-accept name a multiplier and the recorded multiplier and the derived payment are
each asserted, a shape revised after the change being priced at the opening's rates, and
a family added or removed refused; the selected option removed beside one differing from
it in rate alone, and two such options both repriced, each refused; a rate
option's setup amount, payee, asset, unit or lifecycle change refused; a repriced option
then ruled out refused at acceptance; two registries whose rates differ in number alone,
and in structure; the accepted reply verified by the buyer against its opening's
publication; a negotiation with no recorded opening refused; and the migration through the VM chain's tests. Which changes are
rate-only is covered exhaustively by unit tests of the two comparisons. The committed
tests that assert VM's refusal of a repriced option are replaced, not kept beside these.

The risk-bearing gate and its proof come before any documentation, so the reviews of
rounds 1 and 2 judge the behaviour alone. The corrections are a round of their own, with
their own review and full validation, because they change the approval's contract and
how every compute publication is sent; its first two sessions follow round 1's split, and
the third is D16's.

### D15 — Acceptance and resume respect what the storefront permits now

In `operator` mode the gate also judges a listing before a negotiation on it is accepted
and before a seller's resume or reopen publishes it. A cycle applies a withdrawal only
when it next runs, and a negotiation opened earlier carries terms from then. An opening
alone checks that the listing is open: the released acceptance of a thread already open
runs the listing-source check, which compares neither status nor settlement options,
and a resume publishes the stored terms as they are.

**The judgement** is the gate's, from what the storefront holds: the stored listing,
the key's mark, the site projections held, stored overrides, configuration and each
mechanism's last known readiness. It makes no network call. It applies three grounds to
close or narrow, and no other: no settlement option left, a proven removal of every
settlement choice, and a ruled-out option. A withdrawn source, an identity or backing
change and lack of capacity stay with the listing-source check and the site's acceptance
hold, as released.

**Proving a removal for one stored listing (90 F1).** A cycle proves one from the
candidate it derived (D4). The judgement derives none: each compute domain contributes
an operation that answers the proof for one stored listing from its binding's site and
pool. It requires what D4 requires of held state — the site's resource-pool projection
held, the pool's declarations resolved and unheld, any stored override read — and asks
the one shared clause resolver over every tier that may state the listing's clauses or
accepted escrows. It reads no availability and no registry. Anything it cannot read, a
wrong-shaped container included, proves nothing: the judgement does not refuse on this
ground, and every other check applies as before. The cycle and this operation call the
same resolver, so in both domains they agree on a removal over the same held state.
Classifying options needs no new operation: the terms hook already takes a listing's
stored terms (D4).

**Acceptance.** Every acceptance passes it at the negotiation runtime's one acceptance
chokepoint — an opening the seller accepts, a counter the seller's policy accepts, a
buyer's accept and an administrator's force-accept — under the state lock, held from the
check until the agreed terms are recorded, so no withdrawal falls between them. Any
acceptance hold at the site is placed after the lock is released. It refuses when:
- the listing is not open, or its key is marked `closed`;
- the pinned proposal no longer matches what the stored listing offers, as below;
- the judgement would close the listing, a proven removal included, or withdraw the
  option or escrow the acceptance would commit, though no cycle has applied it yet.

**What a proposal matches (90 F2).** The match is the one the released checks make:
- a settlement selection, by its option ID and mechanism when the acceptance is of the
  opening itself, and otherwise by D16's match, which looks past a rate's number alone;
- an escrow proposal, by what a round's escrow-shape check holds it to: a stored
  accepted escrow on its chain at its contract, with that entry's literal fields, the
  token included, and a release condition the listing authorizes on that chain.

An accepted escrow entry has no identity for a proposal to name, so the match compares
what the proposal itself carries, which is not the entry's rate. So a change to an
entry's rate alone refuses nothing here: a buyer's accept takes the counter the seller
already made, at the rate the proposal pinned, as released. No agreement exists before
acceptance, so no recorded obligation changes, and every other price check applies as
before.

Both matches are made against the listing as it is stored when the acceptance is recorded,
never the copy a thread keeps of the listing it opened on, which bare metal's continuations
negotiate from. Planning chose `kit/policy` as the home of one public form of the
escrow-shape comparison, which the round's own guard calls too, so neither storefront
judges a proposal by a comparison of its own.

The guard sets no price. What prices a negotiation open across a rate change is D16's.

Every refusal of the guard is final: it refuses only on something the storefront read,
and a hold refuses nothing. The guard runs after the acceptance's existing checks,
replaces none of their outcomes, and names a mismatch or a closed listing by the reason
the existing check of it gives. A thread whose buyer message was recorded before a
refusal can only be exited.

A held listing, or one with a change awaiting approval, is refused on neither ground: its
approved terms stand. This check only refuses. Every other gate, the source check,
settlement's recheck, payment readiness and payout among them, applies as before, so a
hold here opens nothing another gate forbids. An agreement already recorded is never
rechecked: accepted rentals are delivered, serviced and ended on their terms.

**Resume and reopen.** A seller's resume or reopen applies, under the state lock, any
close or narrowing the judgement finds due, epoch and mark included, and then publishes
only what remains. A listing it closes is refused as any reconciliation close is.

The negotiation runtime takes the guard as an optional hook each compute domain supplies
in `operator` mode, so the kit names no domain. `automatic` mode and API credits supply none. That leaves `automatic` mode accepting a
thread opened before a close, an unowned gap in the change index, which closeout narrows
for bare metal's removed entry.

**Bare metal's removed entry, in either mode (112 F1).** A VM continuation resolves the
current listing, so a removed option refuses its next round or acceptance in both modes.
A bare-metal continuation prices from its opening record, so nothing but the guard above
reads the listing as it now stands. Bare metal's continuation check therefore also holds
the thread's pinned escrow proposal to the stored listing's accepted escrows: the entry
on its chain at its contract, with that entry's literal fields. Where none matches, the
round, the buyer's accept or the force-accept is refused `pinned_option_withdrawn`; an
exit is not. The check reads neither the rate, which stays the opening's, nor the
release condition, the listing's status or a ruling-out not yet republished, so no other
`automatic`-mode behaviour changes. An exact selection is decided at its opening and has
no continuation. Outside the guard's lock, a removal stored between this check and the
record of the agreement is not seen, as for VM in `automatic` mode. An agreement already
recorded is not rechecked.

That comparison is one public entry-level match of `kit/policy` (120 F4): a named
escrow contract, the listing's entry on the proposal's chain at that address, and that
entry's literal fields. `match_escrow_shape` calls it and then applies its release
condition checks, keeping its refusal reasons; bare metal's continuation check calls it
alone. An absent or malformed entry is no match; malformed is an entry that is no
mapping, or that states literal fields which are no mapping, so `match_escrow_shape`
refuses it as an entry not in the accepted set. It selects the first entry on the
chain and address, as the released match does. A matcher taking a mode was rejected:
each caller would have to choose, and a wrong choice silently changes what is refused.

Alternatives rejected: the listing-source check alone, which is not atomic with the
write; refusing only in the cycle, which leaves the window between a removal and the
next cycle; applying it in `automatic` mode, which changes released behaviour outside
this change; judging stored options and the mark alone, leaving a removal to the next
cycle, which keeps a removed choice buyable (90 F1); having each cycle record what it
would close, which misses a change made since (90 F1); matching an escrow by chain and
contract alone, which admits a changed token or release condition (90 F2); keeping a
copy of the priced entry on each thread, so a rate change ends an open escrow thread,
which adds a column and a migration in core storefront for no recorded obligation
(90 F2).

### D16 — A rate-only change leaves an open negotiation on its opening rates, in both storefronts

Decided by the owner, relayed by the coordinator (workflow log seq 277–279, the answer
to seq 281, and for design review 112 seq 290 and 297). When a published listing changes only in the numbers of its rates:

- a negotiation already open continues, each round priced at the rates it opened on;
- a negotiation opened afterwards is priced at the listing's current rates, which in
  `operator` mode are the approved ones;
- what a counter deliberately names is agreed as named once the other party takes it or
  an administrator force-accepts it: on a flat price the amount, the new rate's among
  them; on a family-priced VM listing the multiplier, the agreement recording the payment
  derived from it, the opening's rates and the agreed shape (112 F3). A counter below
  what the seller's policy takes is countered or refused as before.

A family-priced listing takes no counter in money: that would be a new kind of counter
on the wire, and not every amount is a multiplier's payment, since a multiplier moves in
basis points and the payment is rounded up.

VM and bare metal do this alike, in `automatic` mode as in `operator` mode, for flat and
family-priced listings. Bare metal already does. VM refuses today, a flat option as
`pinned_option_withdrawn`, since an option's ID digests its rate, and a family-priced
listing as `rate_structure_changed_reopen`. A listing's `asking_rate` prices no
negotiation, so its change never mattered here.

**What is rate-only.** The opening's terms and the current ones are equal once each
rate's number is set aside:

| Compared | Set aside | Everything else must be equal, for example |
|---|---|---|
| The selected settlement option | `price.rates[].value`, and the same rates' `value` where the option repeats them in its `accepted_escrow` | mechanism, asset, each rate's field and unit, the release condition, the payee, a setup amount, the period, lifecycle terms |
| A family-priced listing's rate structure | each entry's `rate` | the families, and each entry's asset and unit |

```json
{"opened": {"price": {"asset": "USD/6", "rates": [{"field": "amount", "per": "hour", "value": "2400000"}]}, "settlement": {"schema": "arkhai.payments.v1", "payee_account": "acct_1", "window": "PT15M"}},
 "rate_only": {"price": {"asset": "USD/6", "rates": [{"field": "amount", "per": "hour", "value": "3000000"}]}, "settlement": {"schema": "arkhai.payments.v1", "payee_account": "acct_1", "window": "PT15M"}},
 "refused": {"price": {"asset": "USD/6", "rates": [{"field": "amount", "per": "hour", "value": "3000000"}]}, "settlement": {"schema": "arkhai.payments.v1", "payee_account": "acct_2", "window": "PT15M"}}}
```

A setup amount is a charge of its own and no rate, so changing it refuses. So does adding
or removing a rate, a family or an entry, and moving a listing between flat and family
prices. A listing changed several times is compared with the opening each time, never
with the change before.

**Which option is the counterpart (112 F2).** Where the current listing offers the
opening option's ID, that option is the counterpart. Otherwise options are compared with
their ID and rate numbers set aside, and a current option is the counterpart only where
exactly one option of the opening listing and exactly one of the current listing have
those terms. No match, several on either side, or terms that cannot be read leave no
counterpart, and the buyer negotiates again. A seller who publishes options differing in
rate alone and reprices them therefore ends the negotiations open on them. A stable
option identity would tell them apart, at the cost of new published data and a
migration.

**What stays refused.** An option with no such counterpart is refused as today, `pinned_option_withdrawn`, and a structure changed beyond its numbers
as `rate_structure_changed_reopen`. A closed listing, a ruled-out option, a proven
removal, a changed token or release condition, the source check and payment readiness are
judged by the checks and in the modes that judge them now, and bare metal's removed
entry is refused in either mode (D15). A rate-only rule adds no other refusal.

**How VM does it.** VM records the listing its opening was priced against, with the rate
structure its registries had accepted, as bare metal records its own, in a table of the
VM storefront's written once with the opening's other records. A migration appended to
the VM chain creates it empty. A continuation then resolves the current listing, finds
the opening option's counterpart in it, and puts the opening's rates back: the option as
opened, and the opening's rate structure. For an escrow proposal naming no selection, it
puts back the matched entry's rates. Every other term is the current listing's, so VM
relaxes nothing but the price. All of a continuation's readers, force-accept included,
take that one resolved listing.

- The accepted Agreement therefore names the option the buyer selected, and the seller's
  replies carry the opening's rate-structure digest. Both are what a buyer checks against
  the signed publication it opened on, so the wire and the buyer are unchanged.
- *A negotiation with no such record* is refused, as `pinned_option_withdrawn`, or for a
  family-priced listing `rate_structure_changed_reopen`, and the buyer opens again. No
  support is kept for negotiations opened before the upgrade (112 F4): the owner
  confirmed there are none unfinished at rollout (seq 297). That is a rollout condition,
  which the operator verifies for every VM storefront database being upgraded (120 F1):
  pause new negotiations, let the open ones end, stop the storefront, take a consistent
  backup, and query it for negotiations with no terminal state. The upgrade goes ahead
  only on a successful result of zero. Any such row, an unreadable database or a failed
  query holds that storefront's rollout, and the old image is started again. The check
  follows the stop because an opening admitted before the pause may record its thread
  after a read of the running storefront. No migration, startup refusal or interface
  is added; a migration that refuses, and a drain barrier, were rejected as permanent
  surface for a condition met at one upgrade. `marketplace-v0.5.0`, the latest release tag, records no opening, so nothing
  could be backfilled.
- *Registries holding different structures.* An opening is still refused until they
  converge. An open negotiation continues where each registry's accepted structure
  differs from the opening's in its numbers alone, since no registry's rate prices it. A
  registry whose accepted structure is not known still refuses it, as today.
- *One comparison.* The option comparison is one public function of `kit/policy`, beside
  the escrow-shape match (D15); the rate-structure comparison is the VM negotiation
  package's, which alone knows families.

**At acceptance, in `operator` mode.** The guard matches the opening's option to its
counterpart in the listing as then stored, and the judgement asks whether *that*
counterpart is ruled out. The ruled-out answer names options by current ID, so asking it
about the opening's ID would let a repriced and then ruled-out option through. The
judgement therefore takes what the acceptance commits as a function of the stored
listing, read under the state lock, and not as a name fixed before it.

An opening is not yet an open negotiation. One accepted outright must still match its
selection by ID, so in `operator` mode an option repriced while its opening is being
decided is refused in both storefronts. The negotiation runtime tells the guard whether an acceptance
is its thread's opening. An escrow opening names its amount and no option, and is judged
as D15 says.

**Callers.** The option comparison is called by VM's continuation and both storefronts'
guards. The opening record is written by VM's opening and read by its continuation. The
judgement's changed argument has the two guards as its callers, and no release carries
it. API credits supplies no guard and compares nothing.

**The limit.** A seller who raises a rate can be held to the old one by a buyer already
negotiating, until that negotiation ends. Closing the listing ends it in `operator` mode.
Bare metal carries this today.

A change of a rate's *unit* is not rate-only. VM refuses it. Bare metal, whose escrow
match reads no rate, continues on the opening's rate and unit as released; no refusal is
added there.

Rationale. A seller's price edit should not mean one thing for a virtual machine and
another for a whole one, nor depend on how a VM listing is priced (`family-kits.md`,
"Sibling domains behave alike"). Continuing is the outcome that keeps a deliberate
counter possible, and neither party's price moves without its naming one. It binds a
seller to withdrawn rates only within negotiations it had already opened.

Alternatives rejected:

- *Refuse in both.* It matches, but a refused negotiation can take no counter, and it
  takes from bare-metal buyers what they have.
- *Price later rounds at the new rate in both.* A buyer already negotiating would be
  repriced because the seller republished.
- *Flat VM listings only, or family-priced ones in a later change.* One price edit would
  end some VM negotiations and not others.
- *Continue on the whole opening listing in VM.* It is what bare metal does, but in VM it
  would also set aside changes of duration, availability and release condition that refuse
  or bind a negotiation today.
- *Take the rate out of an option's ID.* It changes a published identity every buyer
  checks.
- *Store only the opening's option, or its structure's digest.* A digest cannot say
  whether only numbers changed, and a second shape of opening record would diverge from
  bare metal's.

## Settled at the implementation triage

Where each finding the triage of the first implementation round accepted is carried. The
conditions its disposition set are in the decision named; the plan carries its work and
tests (D14).

| Finding | Settled as | Carried by |
|---|---|---|
| 59 F1 (57 O1) | A reopen outside the cycle leaves a key marked `closed` alone | D3 |
| 59 F2 (57 O4) | Readiness is judged per listing, by publication's calculation | D4 |
| 59 F3 | A paused listing is withheld only while no registry ever accepted it | D2, D7 |
| 59 F4 (57 O2) | An approval names the previewed epoch, compared as it is inserted | D3, D10 |
| 59 F5 (57 O5) | Operator-mode convergence compares accepted terms; sends are serialized | D9 |
| 59 F6 (57 O3) | A bare-metal refresh writes only the approved shape | D6 |
| 59 F7 (57 O6) | The routes name the gate's hold | D10 |
| 59 F8 | A held key with no candidate is `candidate_unavailable`, `no_candidate_derived` | D10 |
| 59 F9 | Removing every settlement choice closes the listing (the owner's decision) | D4, D8 |
| 59 F10 (57 O8) | The journeys read a real in-process registry | D14 |
| 59 F11 (57 O9) | One journey joins an accepted deal and its option's withdrawal | D14 |
| 59 F12 (57 O7) | A VM start is refused on an unmigrated database, then succeeds | D14 |
| 59 F13 | The typed client declares the mode | D11 |
| 61 N1 | The task notes state the end-to-end coverage that ran | the plan |

No finding was waived, and no other policy moved.

## Settled at design review 81

| Finding | Settled as | Carried by |
|---|---|---|
| 81 F1 | A state lock apart from the send turn | D3, D9 |
| 81 F2 | A legacy acceptance record the kit's migration backfills | D7 |
| 81 F3 | Status convergence excepts withheld listings | D9, delta |
| 81 F4 | One core builder for the send and the comparison | D9 |
| 81 F5 | The convergence promise excludes withheld listings | D7, proposal |
| 81 F6 | The pause gap row is narrowed at closeout | the plan |

The triage's own additions are D15 and D4's container rule. No finding was waived.

## Settled at design review 90

| Finding | Settled as | Carried by |
|---|---|---|
| 90 F1 | A domain operation proving removal for one stored listing from held state | D15, D6 |
| 90 F2 | A selection matched by option ID, an escrow by the round's shape check; every guard refusal final; D16 later has a selection's match look past a rate's number | D15, D16 |
| 90 F3 | The delta states that a cycle completes an interrupted close and a reopen clears the mark | delta; the plan supersedes task 2.4's kept mark |

No finding was waived.

## Settled at design review 112

| Finding | Settled as | On whose word | Carried by |
|---|---|---|---|
| 112 F1 | Bare metal refuses a removed escrow entry in either mode | the owner, relayed by the coordinator (seq 287) | D14, D15, delta |
| 112 F2 | Exact ID, else a one-to-one match, else a fresh negotiation | the owner, relayed by the coordinator (seq 290) | D16, delta |
| 112 F3 | A flat counter keeps its amount, a family-priced one its multiplier | accepted under the policy (seq 282) | D16, delta |
| 112 F4 | No support for negotiations with no recorded opening; a rollout condition | the owner, relayed by the coordinator (seq 297) | D16, delta, proposal |

## Settled at design review 120

| Finding | Settled as | On whose word | Carried by |
|---|---|---|---|
| 120 F1 | The rollout condition is checked on a backup of each stopped VM storefront database, failing closed | the owner, relayed by the coordinator (seq 307) | D16, delta, proposal, task 7.2 |
| 120 F2 | Scenarios name their storefront, mode and when a rate takes effect | accepted under the policy (seq 282) | D14, delta |
| 120 F3 | The unrelated-withdrawal scenario requires a certain counterpart | accepted under the policy (seq 282) | D14, delta |
| 120 F4 | One public entry-level escrow match, used by the full match and bare metal's check | the owner, relayed by the coordinator (seq 314) | D14, D15 |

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
