# Qualify per-period bare metal and setup charges

## Why

On-demand and spot VM are a supported seller configuration, released in marketplace
0.4.0: a shipped chart example, seller, buyer and operator documents, and live evidence
that the hosted payment and dispute authorities emit what the lanes' doubles emit
(`docs/attachments/switch-on-hosted-per-period-vm/live-verification.md`). Three things
Goal 8 promises are not yet in that state.

**Per-period bare metal.** Both compute storefronts deliver and service a rate deal, and
the bare-metal lane runs the recurring purchase, the rate rows, the buyer's watchdog and
six dispute rows. Nothing a seller, buyer or operator reads says so. The bare-metal
chart's production example settles through Alkahest only
(`helm/charts/bare-metal-storefront/examples/production-values.yaml`),
`docs/bare-metal-seller-quickstart.md` has no recurring section, the buyer quickstart
speaks of a VM by the period, the operator handbook's "Serving rate deals" speaks of a
VM storefront, and no live scenario runs the bare-metal buyer's commands against a
hosted authority.

**A setup charge.** The payments kit derives a setup part beside the rate, and a
bare-metal seller is recommended to price one, since provisioning a host costs the
seller whatever the deal's length. `deal-lifecycle`'s "Setup returns by delivered for
either cause" keeps setup-bearing presets disabled "until a hosted dispute authority is
qualified on the vendored delivery_end revision", though no code holds them but the
declaration's default. The VM lane runs setup rows on a lane-only declaration, no
shipped example prices one, and no live observation has seen a setup part returned.

**Live observations still unmade.** An operator's ruling of a buyer's contested case has
never been observed live: the topology of the VM run applied no ruling policy. Several
lane rows run authority code no live run has exercised — a setup charge returned on a
deal never delivered, a penalty taking a setup charge, a ruling on a part its payer
stopped first, evidence carried in a case, a case over money already paid out — and two
of them assert the mediation double's own arithmetic, which no producer trace covers.

Nothing here is switched on. A seller can declare per-period bare metal and a setup
charge on a released storefront today, since the declaration is the seller's own table
and nothing restricts it by domain. What is missing is the repository saying these are
supported, and the evidence for saying it.

## What Changes

- **Per-period bare metal becomes a supported seller configuration** (design D1, D13):
  the bare-metal chart gains a payments example offering on-demand and spot with a setup
  charge, beside its Alkahest example, rendered and checked as the VM example is; the
  bare-metal seller quickstart gains a section on offering them; the buyer quickstart and
  the operator handbook speak of both domains.
- **A setup charge becomes a supported seller configuration** (D11): the sentence
  keeping setup-bearing presets disabled is deleted, and the documents say how a seller
  prices one and what a buyer is returned.
- **The live observations Goal 8 still lacks are declared as evidence requirements and
  made** (D2, D5, D10): live twins of the lane rows whose authority code no observation
  has run, and two bare-metal twins through the bare-metal buyer, on mock provisioning
  (D3). The change declares each required module with its minimum commit; a coordinator
  supplies the evidence that needs a live deployment.
- **An operator's ruling of a buyer's contested case is observed live**, on a running
  part and on a part its payer stopped, and this change does not close out without it
  (D6, D9). Mechanical remedies stay an acceptance criterion, met on the coordinator's
  evidence (D7).
- **The live stages are shared across the compute domains** (D14), and the mediation
  double is corrected where a live output shows its unqualified arithmetic wrong (D9).
- **The advisory time to rule is corrected** where four documents claim it (D15).
- **No code gate is added, no switch is flipped and no default changes.** The servicing
  declaration gains no further role (D8).

## Capabilities

### Modified Capabilities

- `deployment-state`: a requirement for the bare-metal storefront chart's payments
  example offering on-demand and spot.
- `deal-lifecycle`: "Setup returns by delivered for either cause", its sentence keeping
  setup-bearing presets disabled deleted.
- `test-compatibility`: "Rate deals and dispute filings are verified live against a
  prepared topology", for the new twins, the bare-metal scenarios, the ruling policy's
  two behaviours, the paid-out case's requirement, stages shared across domains and the
  declared evidence requirements.

### New Capabilities

None.

## Non-Goals

- A gate keyed to what a hosted authority has been shown to do, a default declaration,
  or anything declared in production (D1).
- Naming or preparing a hosted target, or running the live modules from this change's
  sessions. A coordinator prepares the topology and supplies the evidence (D2).
- Re-running the VM observations already made; they are the evidence of the changes that
  required them (D2).
- A real bare-metal host. The real-host run the Ansible adapter's change owes is
  `complete-real-provisioning-qualification`'s or the release's (D3).
- Live verification of a payout hold's shape, which
  `offer-a-seller-chosen-payout-hold` makes itself (D4).
- Live observations a hosted authority cannot be made to produce: a storefront stopped,
  a payment authority out of reach, an answer dropped, a stop replayed under its key, a
  funded instant it cannot confirm. Those are lane rows (D5).
- The dispute authority's policy and procedures, and any statement of how or when it
  provides a capability (D5, D7).
- `prorated`, revisited when a shipped preset or a seller offers it (D12).
- Retiring the servicing declaration, tabled under Goal 8's unowned work (D8).
- Product terms, servicing, the mandate codec and payment arithmetic. A difference
  between a hosted authority's output and a lane twin's fails the observation; outside
  the double's own unqualified arithmetic it returns to the change that owns the code
  (D9).

## Dependencies and Related Changes

- **No change gates this one** (D4). `converge-ongoing-compute-leases` gated its design
  and is archived.
- Goal 8 waits for `discover-open-ended-compute-listings`,
  `filter-listings-by-capacity-bounds` and `offer-a-seller-chosen-payout-hold` as
  closeouts the roadmap's "Done when" names, not through this change.
- `complete-real-provisioning-qualification` states the same rule for when a real-host
  run is owed (its design, D1). Whichever of the two lands first writes the rule to
  `docs/guidance/repository/qualification-evidence.md`; the other confirms the text and
  adds nothing.
- `unify-vm-and-bare-metal-storefronts` retires the bare-metal storefront program and its
  chart; this change's live stages and requirements are shaped per domain, and its
  payments example as VM's, so that change moves them with the least rework (D13, D14).
- **External needs, at live verification, not at design** (D2, D6, D7, D9): a topology
  with Arkhai payments in test mode, a hosted mediation authority serving the vendored
  contract, both compute domains on mock provisioning, a ruling policy with its two
  behaviours, optionally a short minimum filing window, and the coordinator's evidence
  that the authority production options name rules a seller's filing without a person.
- **Builds on**, all archived: `switch-on-hosted-per-period-vm` (the live verification
  form, the VM scenarios and their shared assertions, the VM example),
  `converge-ongoing-compute-leases` (the lane rows twinned here and the lane-only setup
  declaration), `serve-running-rate-deals` (rate servicing in both compute storefronts),
  `spot-deals-through-arkhai-payments` (the setup part and the recommendation that
  bare-metal sellers price one), `negotiate-open-ended-compute-terms` (the servicing
  declaration and its three doors), `agreed-evidence-and-early-termination` (the
  `delivery_end` claim and setup's return by delivery) and
  `add-arkhai-payments-lane-double` (both doubles).
- This change was `activate-per-period-compute-servicing` until 2026-11-26.

## Impact

`helm/charts/bare-metal-storefront` (the payments example and its render test),
`e2e-tests` (the live stages moved to `helpers/` and identifying a setup part, new VM
and bare-metal live modules, a bare-metal setup baseline lane row, the README's topology
requirements per domain), the bare-metal lane's declaration
(`domains/bare_metal/storefront/storefront.dev.toml`, `setup = true`, D10), `tools/mediation-lane-double` and the
shared assertions where D9 corrects them, `docs/bare-metal-seller-quickstart.md`,
`docs/buyer-quickstart.md`, `docs/operator-handbook.md`, `docs/development/TESTING.md`,
`docs/development/ROADMAP.md`, and the companions of `settlement-configuration`,
`deal-lifecycle` and `test-compatibility`. No service code is expected to change.

Compatibility, read against `marketplace-v0.4.0`, the newest release tag:

- **Configuration.** No key is added, removed or given a new meaning. Each example must
  be accepted by the storefront release it ships with, which its render test's startup
  check proves.
- **Wire and persistence.** Nothing changes form.
- **Behaviour.** None changes. A requirement's sentence about setup-bearing presets is
  deleted; released storefronts already admit what it described as disabled.
- **Clients.** A released client is not owed compatibility with a later storefront
  (`docs/guidance/repository/package-versions.md`).

## New paths

The paths this change creates:

- `helm/charts/bare-metal-storefront/examples/payments-values.yaml`
- `e2e-tests/tests/e2e/roles/scenarios/bare_metal/live/`
- `docs/attachments/qualify-per-period-bare-metal-and-setup-charges/`

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `docs/bare-metal-seller-quickstart.md`, `docs/buyer-quickstart.md` and
  `docs/operator-handbook.md`, "Serving rate deals", for the supported configurations;
  `openspec/specs/settlement-configuration/configuration.md`, "Settlement consumer
  configuration and cutover".
- D2: `docs/guidance/repository/qualification-evidence.md`, for how a change gates on
  live evidence, as the owner stated it in design, its wording to be confirmed there: a change declares each observation it
  gates on, the live verification module that makes it, and the minimum commit holding
  that module in the form it needs — its own commit for a module it writes or reshapes,
  never a commit of another unmerged change; a coordinator supplies only the evidence
  that needs a live deployment, and everything the change's own runs gather — the CI
  pipeline's lanes and render tests, unit tests and local runs, a local Helm deployment
  among them — is the change's own; the coordinator writes its evidence into the change,
  which takes it in good faith without judging how current it is. Also
  `e2e-tests/README.md`, "Live verification", `docs/development/TESTING.md`, "Live
  verification", and `openspec/specs/test-compatibility/spec.md`.
- D3: `docs/guidance/repository/qualification-evidence.md`, for when a real-host run is
  owed.
- D4: `docs/development/ROADMAP.md`, Goal 8's "Done when", which carries the goal's
  order.
- D5: `openspec/specs/test-compatibility/architecture.md`, "Payment evidence
  ownership", for which observations are live and which are lane rows; Goal 8's "Done
  when" in `docs/development/ROADMAP.md`, its live-evidence clause reworded to the rule.
- D6: `docs/development/ROADMAP.md`, Goal 8; `openspec/specs/test-compatibility/spec.md`
  and `e2e-tests/README.md`, for the ruling policy's two behaviours.
- D7: `docs/development/ROADMAP.md`, Goal 8; `openspec/specs/deal-lifecycle/architecture.md`,
  "External authorities" and "Current limits".
- D8: `docs/development/ROADMAP.md`, Goal 8's unowned work, where the row is recorded
  now.
- D9: `docs/development/ROADMAP.md`, Goal 8's unowned work, for the paid-out case where it
  closes unproven; `openspec/changes/README.md`, the two unowned rows on the double's
  arithmetic, removed where the live outputs retire them.
- D10: `e2e-tests/README.md`, "Live verification", and `docs/development/TESTING.md`, for
  the bare-metal scenarios; `docs/development/ROADMAP.md`, Goal 8, for the "Done when"'s
  bare-metal claim.
- D11: `openspec/specs/deal-lifecycle/spec.md`, through this change's delta; the
  bare-metal seller quickstart, for the setup-charge recommendation.
- D12: no permanent destination — `prorated` stays as the declaration already admits it,
  and nothing records a plan for it.
- D13: `openspec/specs/deployment-state/spec.md`, through this change's delta; the
  bare-metal chart's payments example itself.
- D14: `e2e-tests/README.md`, "Live verification", for the shared stages and the
  per-domain requirements.
- D15: `openspec/specs/deal-lifecycle/architecture.md`, "External authorities" and
  "Current limits"; Goal 8's "Accepted limitations" in `docs/development/ROADMAP.md`;
  `docs/operator-handbook.md`.
- D16: no permanent destination — the cadence orders this change's own implementation.
