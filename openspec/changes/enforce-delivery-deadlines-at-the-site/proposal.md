# Compute lease delivery deadlines

## Why

A storefront can stop between committing capacity at a site and delivering it. The site
then holds that capacity until the deal's agreed end, because no site enforces a
delivery deadline:

- Commit records a lease's window and nothing else, and the lease watchdog's due read
  selects a lease only by its end (`kit/site/src/market_site/ledger.py`, `commit` and
  `list_lease_due`).
- The storefront alone enforces the deadline a deal accepted. Its servicing journal
  records non-delivery at the earlier of the term end and the deadline, and for a deal
  that is not once-only it does so only after a payment read made at or after the
  deadline (`kit/deal-servicing/src/market_deal_servicing/journal.py`; `deal-lifecycle`'s
  "Non-delivery is established at the delivery deadline" and "Delivery authorization
  delegates payment interpretation"). A storefront that is down, whose loops are held,
  whose database is lost, or that cannot read the payment authority enforces nothing.
- The remedy marketplace 0.4.0 ships is manual. The operator handbook's "Leases the
  storefront has not delivered" has an operator find active leases with no
  `activated_at_utc` and end them at the site.

On-demand and spot VM are a supported configuration in 0.4.0, and such a deal's agreed
end is the seller's maximum horizon, which may be days or years away. A storefront lost
before delivery pins capacity for all of it.

The term the buyer reads already exists. A compute option publishes
`lifecycle.delivery_deadline_seconds`: the value the composition's
`delivery_deadline_for_pool` port gives for the pool, else the one the seller's payments
clause configures. Neither compute composition supplies the port, so every published
deadline is the clause's, and nothing ties it to what a site would refuse or enforce.

## What Changes

- **The site records an activation deadline at commit, on its own clock.** The first
  commit records the later of the site's commit instant and the lease start, plus the
  deal's accepted `delivery_deadline_seconds`, on every pool. A commit that carries none
  takes the value its pool resolves, and records none where the pool resolves none. A
  commit with no lease end records none. A first commit asking for more than a value its
  pool resolves is refused with a 409. Existing leases have none and behave as before
  (D1).
- **An unactivated lease is due at its deadline.** A lease with a deadline and no
  recorded activation is due at or after the earlier of the deadline and its agreed end.
  Every transition the lease lifecycle makes out of `leased` for a lease it read as due is
  conditioned on what the due read saw, so an activation recorded first defeats a stale
  claim and a claim recorded first is not undone (D2).
- **A pool states its delivery deadline.** The pool's `delivery_deadline_seconds` tag has
  three states: a number of seconds; nothing, which resolves the provider's declared
  default; or `none`. The resolved value is what the site contributes: the ceiling on a
  commit, the deadline of a commit that carries none, and the value publication caps and
  fills from. A pool that states none contributes none of these, and the site still
  enforces a deadline the deal accepted. No service setting turns enforcement on or off
  (D3).
- **Providers declare a default.** VM declares 1800 seconds and bare metal 7200; the
  API-credits provider declares none (D3).
- **The storefront sends the accepted deadline with the commit**, and nothing else new;
  the projected pool carries the resolved value for publication (D6).
- **A compute option publishes its clause's deadline, capped at its pool's.** Where the
  clause states none, it publishes the pool's value; a lowered clause value is reported.
  The once path refuses an option whose dispute window cannot cover the deadline alone,
  as the recurring path does, instead of the whole candidate (D7).
- **An activation lapse is reported.** The signed `lease_ended` report carries a cause for
  it, the deadline claimed and a phase naming that deadline. It is evidence of an
  intended end, not of completed teardown or of anything owed (D5).
- **The commit's answer and both lease views show the deadline**, beside
  `activated_at_utc` (D5).
- **The bare-metal storefront's commitment instant** for a deal not paid through payments
  comes from its process's time source rather than its database's clock (D9).
- **The operator handbook** gains an upgrade note on what existing pools and in-flight
  deals do, and its "Leases the storefront has not delivered" is rewritten: the site
  reclaims a lease with a recorded deadline, and the manual procedure remains for a lease
  with none (D8).

What the design leaves open is in its "Open Questions".

## Capabilities

### Modified Capabilities

- `site-capacity`: the activation deadline, the commit's refusal and decision
  transaction, the due instant, the expiry claim on every path out of `leased`, the pool
  fact the port gains, and the projected pool's resolved deadline.
- `resource-pool-management`: the tag's three states, provider defaults and the resolved
  value its reader reports.
- `physical-provisioning`: the watchdog releasing a lease at its deadline, and the lapse
  report.
- `compute-delivery`: the commit carrying the accepted deadline.
- `compute-provisioning-contract`: the lease view's deadline.
- `storefront-publication`: the published deadline capped at the pool's, its report, and
  the once path's single-option refusal.
- `deal-lifecycle`: the delivery deadline as the clause's term within the site's ceiling.

### New Capabilities

None.

## Non-Goals

- Any end of delivery calculated from what a deal has funded:
  `end-delivery-when-funding-runs-out`, which leaves the site untouched. Renewing a
  deadline on an active lease, and a policy for a lapsed one, are built by no change
  (D4).
- Retiring the clause-configured deadline (D7).
- A service-level or site-wide setting for enforcement or for a provider's default, a way
  for a pool to decline a deadline a deal accepted, and a way for a committer to opt a
  lease out (D3).
- A buyer's guarantee. The site's deadline is the seller's capacity safeguard; the
  buyer's deadline is judged by the dispute authority (D1).
- Measured provider defaults. The values are revised in Goal 8's release qualification
  (D3).
- A refund triggered by a site event. End service classifies a failed delivery and the
  seller files `delivery_end`; the site's report is evidence.
- Upgrade-order guidance between independently operated sites and storefronts (D8).
- The activation instant and transition, which `activate-compute-leases-at-the-site`
  landed.

## Dependencies and Related Changes

- **Nothing gates this change.** The site ledger reads pool facts through the
  `PoolFactsReader` port its composition injects, which the pool authority's
  `ResourcePoolFacts` answers in the caller's session
  (`kit/site/src/market_site/pool_facts.py`;
  `kit/resource-pools/src/market_resource_pools/pool_facts.py`). This change adds one
  fact to it: the pool's resolved delivery deadline, a member of `PoolFacts` and a field
  of `StoredPoolFacts`, resolved from the pool's tag and the provider defaults the
  composition hands the reader, and read in a decision transaction the commit opens.
- **Builds on**, all archived: `inject-site-pool-authority` (the pool-facts port),
  `activate-compute-leases-at-the-site` (the activation instant),
  `agreed-evidence-and-early-termination` (the `lease_ended` report with its claimed
  deadline and phase), `unify-compute-delivery-path` (one commit step, the refused-commit
  classification and the activation-lapse hand-off), `negotiate-open-ended-compute-terms`
  (the term, the port and the precedence), `drive-the-storefront-clock-in-lanes` (the site
  deciding by its process's time source) and `serve-running-rate-deals` (end service's
  deadline rule).
- `converge-ongoing-compute-leases` gave this change its late-anchor row (that change's
  design, D5). With the site anchoring at its own commit, what remains of it is one
  property this change proves in the delivery path under clock doubles: for one deal whose
  start has passed at commit, the site's deadline falls after the delivery record's in
  real time whatever the clocks' offset; for one whose start follows the commit, it falls
  before by no more than the stated clock bound, which the storefront covers (design, D1).
- `end-delivery-when-funding-runs-out` holds what D4 names. It does not depend on this
  change.
- `complete-real-provisioning-qualification` holds a real-host teardown after an
  interrupted create, which this change makes routine.
- No change depends on this one. Goal 8 waits for it: the roadmap's "Done when" names
  its closeout.
- `capacity-reservation-lifecycle-hardening` indexes hold expiry on the same table. The
  two coordinate migration order; neither depends on the other's behaviour.

## Impact

`kit/site` (schema, ledger, commit request, reservation view, the pool-facts port, the
authority port's wrappers, the projection's allowlist), `kit/site-client`,
`kit/capacity-publication`, `kit/resource-pools-contracts` and `kit/resource-pools` (the
tag, its validation, the reader's resolved value, the projection's reader), the VM and
bare-metal provisioning adapters (their declarations), `provisioning/compute` (the lease
lifecycle, the lease view, the service's composition and projection),
`domains/compute/delivery` (the commit), `domains/compute` (the classification of a
site's end), both compute storefronts' listing sources and settlement compositions, the
bare-metal storefront's commitment instant, `kit/settlement-runtime` and
`kit/arkhai-payments` (the shared publication rule, its report and the once path's
refusal), the VM lane, `docs/operator-handbook.md` and
`docs/development/DEPLOYMENT_AND_CONFIG.md`.

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag, which carries
every form below as it stands on the development branch. Sites and storefronts are
upgraded together (`docs/development/ARCHITECTURE.md`, "Operators"), so no ordering
between them is owed; D8 records where it would matter.

- **Persistence.** One nullable column is appended to the shared site schema, which the
  provisioning service and the API-credits service both apply. A lease a 0.4.0 site
  committed has none and is due only at its end.
- **The commit request.** One optional field.
- **The pool tag.** A pool written under 0.4.0 states nothing, so on upgrade it resolves
  its provider's default for new commits. A deal accepted under 0.4.0 with a clause value
  above that default and committed after the upgrade is refused at commit; the handbook's
  upgrade note has an operator with such clauses state a value at least as large, or
  `none`, before upgrading (D8).
- **The projection.** One optional pool-metadata field, absent where the pool resolves
  none and from a 0.4.0 site.
- **The `lease_ended` report.** Its version is unchanged; the cause and the phase are
  open strings.
- **The lease view.** One optional field on the compute contract's current major.
- **Configuration.** The payments clause's `delivery_deadline_seconds` keeps its meaning,
  and no setting is added.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md`: "Site authority", "Resource pools" and
  "Recovery workers".
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/site-capacity/spec.md` and its companion, in a section for the
  deadline, with the departure of the commit's repeat rule from
  `docs/guidance/engineering/adversarial-design.md`'s "A retry is the same request"
  recorded as an exception row in a guidance file beside it;
  `docs/development/ARCHITECTURE.md`, "Site authority".
- D2: `openspec/specs/site-capacity/spec.md` and its companion;
  `openspec/specs/physical-provisioning/spec.md` and its companion, "Proof-driven
  release"; `docs/development/ARCHITECTURE.md`, "Recovery workers".
- D3: `openspec/specs/resource-pool-management/spec.md`, its companion and its
  `configuration.md`, with the providers' defaults; the `site-capacity` companion,
  "Declared capacity and connection identity", which names the facts the port carries;
  `openspec/specs/site-capacity/testing.md`; `docs/development/ARCHITECTURE.md`,
  "Resource pools"; `docs/development/DEPLOYMENT_AND_CONFIG.md`;
  `docs/operator-handbook.md`, "Pool definitions" and "Leases the storefront has not
  delivered".
- D4: no permanent destination — a boundary between two changes.
- D5: `openspec/specs/physical-provisioning/spec.md` and its companion, "Lease-end report
  delivery"; `openspec/specs/compute-provisioning-contract/spec.md`;
  `openspec/specs/site-capacity/spec.md`, the commit's answer.
- D6: `openspec/specs/compute-delivery/spec.md` and its companion;
  `openspec/specs/site-capacity/spec.md`, "Resource-pool projection metadata";
  `openspec/specs/storefront-publication/architecture.md`.
- D7: `openspec/specs/storefront-publication/spec.md` and its companion;
  `openspec/specs/deal-lifecycle/spec.md`;
  `openspec/specs/settlement-configuration/configuration.md` and
  `docs/seller-quickstart.md`, which describe the clause deadline as what is published,
  capped at the pool's; `docs/development/ROADMAP.md`, Goal 8's row and accepted
  limitations.
- D8: `docs/operator-handbook.md`, the upgrade note; the release handbook's notes for the
  release that carries this change.
- D9: no permanent destination — a defect fix whose rule
  (`docs/guidance/engineering/implementation.md`, "One time source per process") is
  already written.
