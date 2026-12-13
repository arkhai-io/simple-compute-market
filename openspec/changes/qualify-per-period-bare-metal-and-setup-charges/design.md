# Design: qualify-per-period-bare-metal-and-setup-charges

## Context

**What a seller declares.** A seller offers on-demand and spot options by writing a
recurring publication clause and a table, `[Settlement.rate_servicing.<mechanism>]`,
naming the partial-period treatments its storefront services and whether it services a
setup charge (`kit/settlement-runtime/src/market_settlement_runtime/rate_servicing.py`).
The table is absent by default, and its `setup` is false when absent. Publication,
acceptance and materialization read it and refuse what it does not list
(`settlement-configuration`'s "Rate servicing is a composition capability"). Nothing
restricts it by domain or by what an authority has been shown to do: a bare-metal
storefront reads it as a VM storefront does. A bare-metal seller states its clauses in
`[pricing].settlements` or in a pool override
(`docs/bare-metal-seller-quickstart.md`), and the bare-metal lane publishes its
recurring option through a pool override over a lane declaration of `charged` and
`returned` (`domains/bare_metal/storefront/storefront.dev.toml`). This repository holds
no production composition of its own; it ships examples and documents.

**What is documented as supported.** On-demand and spot VM, with no setup charge. The
seller quickstart's "Offering on-demand and spot" describes it, the VM storefront
chart's production example declares it
(`helm/charts/storefront/examples/production-values.yaml`; `deployment-state`'s "The VM
storefront chart ships a production example offering on-demand and spot"), the buyer
quickstart says a seller "may offer a VM by the period", and the operator handbook's
"Serving rate deals" speaks of a VM storefront and lists leases with
`offering_mode=vm`. The bare-metal chart's production example settles through Alkahest
only (`helm/charts/bare-metal-storefront/examples/production-values.yaml`), its render
test asserts on the wallet Secret Alkahest needs, and
`docs/bare-metal-seller-quickstart.md` has no recurring section.

**Setup charges.** The payments kit derives a setup `once` part beside the rate part
when a recurring clause prices one (`recurring.setup_amount`). A buyer whose deal was
never delivered gets that charge back in one way only: the dispute authority rules a
`delivery_end` claim saying `delivered: false`, and payments reverses the setup part.
SCM sends no stop or reversal of its own and leaves setup's reversal to the authority
(`deal-lifecycle`'s "Setup returns by delivered for either cause";
`openspec/specs/deal-lifecycle/architecture.md`, "External authorities"). That
requirement also says setup-bearing presets "MUST remain disabled until a hosted
dispute authority is qualified on the vendored delivery_end revision". The sentence
began as a code gate: publication refuses a setup-priced preset unless the mechanism
reports `supports_setup_delivery_end`
(`kit/settlement-runtime/src/market_settlement_runtime/rate_publication.py`), which the
Arkhai payments helper now reports true
(`kit/arkhai-payments/src/market_arkhai_payments/presets.py`). Nothing else holds it
but the declaration's default. A hosted authority serving the vendored contract has
ruled `delivery_end` claims live, a seller's filing on 2026-11-23 and a payee's revision
on 2026-12-01; no live run has observed a `delivered: false` ruling returning a setup
part. The VM lane runs setup rows on a lane-only declaration of `setup = true`
(`domains/vms/storefront/storefront.bob.lane.toml`).

**The lanes.** Each compute lane delivers a recurring purchase ended by the buyer's own
stop, and runs funds running out, a spot preemption with notice, the maximum term, the
buyer's stop during a spot notice, an on-demand notice refused and the buyer watchdog's
cases, on lane time against both doubles. The VM lane also runs the maximum term after
a late start, the baseline's setup variant and three never-delivered rows. Both lanes
run rate-deal dispute rows — thirteen modules in the VM lane, six of them twinned in the
bare-metal lane — each asserting through a shared assertion in
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py`
(`e2e-tests/README.md`, "Rate servicing rows" and "Rate-deal disputes"). The rows'
shared stages live in `e2e-tests/tests/e2e/roles/helpers/`
(`rate_servicing_stages.py`, `rate_dispute_stages.py`), and each domain's module
declares them beside its own publication stages and conftest. Two lane assertions hold
the mediation double's own arithmetic, which no producer trace covers: the reversal
after a stop on a part the payer stopped first (the site's end before the buyer's
case, `test_site_end_unheard.py`), and the premature-stop penalty taking a delivered
deal's setup charge (`test_setup_alone_held.py`); both are unowned rows of
`openspec/changes/README.md` under converge's unowned work.

**Live verification.** A live verification scenario gives a hosted authority the input
its lane twin gave the double, produced by this repository's own client code, and holds
the authority's output to the twin's shared assertion. It runs no stage after that
output. It states in prose what a topology must provide and names no infrastructure
(`docs/guidance/engineering/system-tests.md`, "Locally verifiable and external-topology
scenarios"; `test-compatibility`'s "A live verification scenario compares a producer's
outputs with a lane's expectations" and "Each live verification scenario states its
topology requirements"). Seven VM modules exist under
`e2e-tests/tests/e2e/roles/scenarios/vms/live/`, their stages in that directory's
`stages.py`, their requirements in `e2e-tests/README.md`, "Live verification". No
bare-metal module exists. A module ends with its observation made, failed, or unproven
naming the requirement a topology did not meet.

**What has been observed live.** A coordinator's run of 2026-11-23
(`docs/attachments/switch-on-hosted-per-period-vm/live-verification.md`) made the
buyer's stop, funds running out, a spot preemption, the term end and a seller's filing
ruled without a person; the buyer's contested case was filed and contested, and its
ruling is unproven, since the topology applied no ruling policy. A coordinator's run of
2026-12-01 (`docs/attachments/converge-ongoing-compute-leases/live-verification.md`)
made the payee's revision. Each was the evidence of the change that required it.

**The dispute authority.** SCM files, appends, reads the respondent listing and reads
records; it calls nothing the authority's public client lacks, and how an operator's
decision reaches payments is the authority's side to qualify
(`docs/development/ARCHITECTURE.md`, "Authority boundaries"). The vendored
`arkhai.mediation.v1` description states, among its constants, how an authority treats
repeated and concurrent cases, when it dismisses one and how long its record key and
origin stay valid. Its `automatic_rulings` says which claims it rules without a person:
`delivery_end` present makes a payee-endorsed first claim mechanical, with optional
mechanical `revisions`, and absent leaves every `delivery_end` to an operator
(`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.schema.json`:
`AutomaticRulings`, `DeliveryEndAutomaticRuling`). The description states no time to
rule: its response and inactivity bounds are constant null. For the deals a production
seller's options name, Arkhai operators rule by hand.

**Released.** The newest release tag is `marketplace-v0.4.0`
(`docs/guidance/repository/package-versions.md`). Since it, the development branch has
changed the kits, the domains, the provisioning service and the end-to-end harness,
and the Ansible adapter itself (`provisioning/compute/ansible`, 20133cb6a, "Report
provisioning failures to operators through one eventing system"). A released client is
not owed compatibility with a later storefront (`package-versions.md`).

## Decisions

### D1 — The change qualifies and documents; it adds no gate, flips no switch and changes no default

This change makes per-period bare metal, and a setup charge, supported seller
configurations. Supported means what it means for on-demand and spot VM: a shipped
chart example that renders and passes the storefront's startup check, seller, buyer and
operator documents that describe it, and live evidence that the hosted authorities emit
what the lanes' doubles emit. One requirement's wording changes (D11). The change also
makes the live observations Goal 8 still lacks (D5), and its closeout gates on them
(D9).

No code gate is added, no default changes, and nothing is declared in production. A
seller can declare both configurations on a released storefront; what this change adds
is the repository saying so, and on what evidence. Withdrawal stays the seller removing
the table.

Rejected:

- A gate that refuses a treatment or a setup charge until a hosted authority has been
  shown to execute it. It would key behaviour to a deployment this repository does not
  know, and the same gate was rejected for VM.
- Moving the bare-metal documents and the setup requirement into sibling changes and
  keeping only a closing qualification. Each piece is small, they wait on one live run,
  and one topology preparation serves them together.
- Closing Goal 8 from the roadmap alone. Bare metal and the setup charge would stay
  undocumented and unobserved.

### D2 — The change declares the live evidence it gates on; a coordinator supplies it

Every live observation of this change is a live verification scenario: the twin of a
lane row, sharing that row's stages up to the input and its assertion on the output,
on wall time, with its topology requirements in prose beside it in
`e2e-tests/README.md`.

The change declares its evidence requirements and nothing more. The table under
"Evidence requirements" below names each required observation, the module that makes
it, and the minimum commit holding that module in the form it needs. For a module this
change writes or reshapes, that is this change's own commit giving the module its final
form, recorded in the table when it is implemented; no requirement names a commit of
another unmerged change. A coordinator prepares a topology meeting the requirements,
runs the modules, and writes its sanitized summary into the change, in a directory
named for the change under `docs/attachments/`, each observation
made, failed or unproven naming the requirement. Evidence from a run at the minimum
commit or a later one satisfies a requirement; the change takes the coordinator's
evidence in good faith and does not judge how current it is.

The coordinator supplies only what needs a live deployment. Everything the change's
own runs gather — the CI pipeline's lanes and chart render tests, unit tests, and local
runs, a local Helm deployment among them — is the change's own evidence, gathered in its
implementation and validation.

What the topology must provide, beyond what each scenario adds: Arkhai payments in test
mode executing rate parts; a hosted mediation authority serving the vendored
`arkhai.mediation.v1` contract against that payments target; this repository's
storefronts, provisioning service and registry on mock provisioning, for both compute
domains; and a ruling policy standing in for an operator's decision (D6).

The live run is a pause inside implementation (D16). Nothing external holds the design.

Rejected:

- This change preparing a hosted target, its personas, funding and readiness, or
  running the live modules from its own sessions. That needs a deployment the
  repository does not hold, and is the coordinator's.
- Re-running the VM observations already made as part of this change's evidence, so
  one summary states one revision for everything the goal claims. Those observations
  were the evidence of the changes that required them; this change requires only the
  functionality it adds proven.
- Complete deals run live, with restart and lost-response recovery exercised against
  the hosted authorities. What a storefront does after an authority's output is its
  lane twin's evidence, and the hosted authorities offer no fault control.
- Verifying the authorities' own arithmetic and their interaction with each other
  where a producer trace covers it. The lanes' doubles prove this repository's
  handling, and the rest is the authorities' own to qualify; where a lane assertion
  holds the double's own arithmetic, D9 says what a live difference does.

### D3 — The live scenarios run on mock provisioning; a real-host run is owed when the Ansible layer changes

The live scenarios run on mock provisioning in both domains. No observation of this
change needs a real host, and Goal 8's completion needs none: machine timing is not an
input to billing, stops, penalties, disputes, the payout hold or the funded end, the
lanes hold a provisioning job at a gate so every instant those depend on is one a
scenario sets, and nothing in Goal 8 reads a GPU result. Both compute domains deliver a
rate deal through the path they deliver a once-only deal through, so a real host shows
nothing particular to a deal paid by the period.

A real-host run verifies the Ansible layer and how each provisioning adapter executes
it, and is owed again when a change touches either, and not otherwise. The adapter has
changed since `marketplace-v0.4.0` (20133cb6a), so by that rule a real-host run is owed
for the release carrying it. That run needs a live deployment, a coordinator's, and is
`complete-real-provisioning-qualification`'s or the release's, not this change's. That
change states the same rule (its design, D1); whichever of the two lands first writes
it to `docs/guidance/repository/qualification-evidence.md`, and the other confirms the
text and adds nothing.

Rejected:

- One complete bare-metal rate deal on a real host as a completion criterion. It would
  make the goal wait on hardware to show nothing a per-period deal adds.
- This change owning the real-host run the Ansible change owes. Its observations need
  no host, and the run belongs with the release that carries the change.

### D4 — No change gates this one

This change depends on no other change. `converge-ongoing-compute-leases` gated its
design, since a live twin extends a lane row and this design is, at its core, the list
of which landed rows get one; it is archived and the dependency is dropped.

No other Goal 8 change gates it, because none adds a lane row that reaches an authority
with an output this change compares:

| Change | Why it does not gate this one |
|---|---|
| `end-delivery-when-funding-runs-out` | Archived. It changed how the storefront ends delivery, after the authority's output; a funded instant the authority cannot confirm cannot be made live |
| `enforce-delivery-deadlines-at-the-site` | Archived. The site is this repository's own service; no external party is involved |
| `discover-open-ended-compute-listings`, `filter-listings-by-capacity-bounds` | No live scenario reads a class or a bound |
| `offer-a-seller-chosen-payout-hold` | It makes its own live observation of its hold shape, once the dispute authority maps one |

Goal 8's order is the roadmap's: its "Done when" names each closeout the goal waits
for. Whichever of those changes closes out last records the goal complete in its
closeout's roadmap part.

Rejected:

- Every Goal 8 gap owner as a dependency, so that this change closes last. A dependency
  that gates nothing makes the goal's order a property of one index row, and every
  rewrite of a sibling then has to edit this change.
- Goal 8 completing without the payout hold. The goal waits for it; what its
  implementation waits on is a publication the dispute authority's side makes.
- This change verifying the payout hold's shape live. It would import that change's
  external wait into this one.

### D5 — A lane row gets a live twin only where the authority runs code no recorded observation has run

A lane row gets a live verification twin only where a prepared topology can produce the
authority output it compares and that output comes from authority code no recorded live
observation has run (`docs/guidance/engineering/system-tests.md`: a mode earns a
scenario of its own only where it makes the external party run different code). Goal
8's "Done when" clause on live evidence is reworded to that rule.

The rule gives these twins, each sharing its lane row's stages and assertion:

| Lane row | What the authority runs that no observation has |
|---|---|
| The buyer's stop during a spot notice (`test_notice_buyer_stop.py`) | A payer's stop and a pending payee stop competing at payments (`assert_payer_stop`) |
| The maximum term after a late start (`test_maximum_term_late_start.py`) | A term end falling inside a period under `returned` |
| Never delivered past the deadline (`test_undelivered.py`), on the setup-priced option | A payee's `delivery_end` with `delivered: false` at the Agreement's start, the setup charge returned whole (`assert_non_delivery_ruled`) |
| The setup charge alone held (`test_setup_alone_held.py`) | The premature-stop penalty on a delivered deal's filing taking the setup charge (`assert_payee_filing_ruled`) |
| The site's end before the buyer's case (`test_site_end_unheard.py`) | A payee-signed surrender ruling, then a payee's revision against it with its stop on a part the payer stopped, and the Agreement's first penalty (`assert_payer_surrender_ruled`, `assert_payee_revision_ruled`) |
| The contested case carrying both parties' evidence (`test_contested_evidence.py`) | Evidence envelopes stored and returned in a case's record, and an operator's ruling `[end_delivery, reverse]` on a part its payer stopped, with its extension (`assert_contested_evidence`, then the ruling's assertion) |
| A case over a paid-out part (`test_paid_out_case.py`) | A filing over a stopped part holding nothing, `not_held` for `paid_out`, dismissed with `nothing_held` (`assert_paid_out_case_dismissed`) |

with D6's ruling and D10's two bare-metal twins beside them. The never-delivered and
setup-alone twins buy a setup-priced option, as their lane twins do, so the topology's VM
storefront declares `setup = true` and publishes a setup-priced on-demand option beside
its setup-free ones, and the payer's balance covers its setup charge; the live
requirements in `e2e-tests/README.md` say so. The rest stay lane-double evidence:

- the baseline's setup variant: the undelivered row and the setup charge alone held
  already run a setup-bearing mandate at the authority;
- the buyer's end with the payment authority out of reach, and the deal activated but
  never available: a hosted authority cannot be made unreachable or made to drop an
  answer;
- a spot seller's filing: it differs from the on-demand filing made live only in the
  penalty the Agreement states, which is zero;
- the seller that never files (`test_seller_never_files.py`): at the authority it runs
  what the contested evidence row runs — the extension of a payer-stopped part, a ruling
  of `[end_delivery, reverse]` and the reverse from a stopped part; that nobody answered
  is the topology's policy, not code the authority runs on the money;
- a payer's stop sent again under its original operation key: the buyer resends only
  after an `Unknown` result
  (`kit/deal-lifecycle-buyer/src/market_deal_lifecycle_buyer/ending.py`), which needs
  the payment authority out of reach, and payments answers any stop on a stopped part
  with the stop it holds, so a replay, a fresh key and no resend look the same;
- a buyer's stop with the storefront stopped: the storefront's state is not an input to
  an authority, so that stop is, to the payment authority, the buyer's stop already
  observed.

The dispute authority's published policy is not a gate of this change: every
`arkhai.mediation.v1` description states its treatment of repeated and concurrent
cases, its dismissal policy and its record-key and origin retention. The payments
receipt key's retention stays an accepted limitation of the goal, stated in the
roadmap.

This restates two decisions recorded in this change's ledger (lines 5 and 6): that the
authority's published policy and key retention are gates, and that the buyer's
independent recovery is five live observations, each a blocker if unrun.

Rejected:

- Every producible row live, in both domains. About twenty modules, most re-running
  kit code a VM twin already ran at the authority.
- Only the contested case's ruling and the paid-out case. It leaves the setup charge's
  return unobserved and the double's arithmetic on two rows unqualified indefinitely.
- A twin of the seller that never files. It needs a third policy behaviour, ruling an
  unanswered case after a wait no authority's description states, and runs no
  authority code the contested evidence row does not.
- Keeping the same-key replay live. It cannot be produced, and would show nothing.

### D6 — An operator's ruling of a buyer's contested case is an acceptance criterion

This change owns the live observation that a buyer's contested `delivery_end` case on a
rate deal is ruled by an operator: the buyer files, the storefront contests, and the
ruling is read from the authority's signed record and the payment snapshot. The VM
module exists (`e2e_vm_live_dispute`'s `test_buyer_contested_case.py`); the ruling has
never been made live.

It is an acceptance criterion of Goal 8, and this change does not close out with it
unproven (D9). What it waits on is a topology that applies a ruling policy, deciding as
an operator would once the payee has answered, once. That is a capability the dispute
authority's side provides: SCM calls no operator interface. The policy has two
behaviours, which the requirement states:

- on a part still running, basis `operator`, effects in this order: a delivery end, a
  `stop` of the part returning its period, and a `reverse` of an amount it chooses (the
  contested case);
- on a part its payer has already stopped, basis `operator`, effects in this order: a
  delivery end and a `reverse` of an amount it chooses, with no `stop` (the contested
  case carrying both parties' evidence, D5).

Rejected: closing with the ruling recorded unproven, as the VM switch-on did. That was
right for an earliest form whose required observations were the other five; the goal's
completion claims a buyer's remedy against a seller that contests, which this
observation is the only live evidence of.

### D7 — Mechanical remedies stay a Goal 8 acceptance criterion, met on the coordinator's evidence

The full form of Goal 8 includes mechanical remedies: the hosted dispute authority
ruling a seller's `delivery_end` filing without a person, for the deals a production
seller's options name. Arkhai operators rule by hand today. A hosted authority on the
vendored contract has made that ruling on a topology prepared for live verification,
which shows that SCM's filing is one an authority can rule mechanically; it does not
show what the authority production options name does.

SCM builds nothing for this criterion. The storefront already files the claim the
authority may rule without a person, sends no stop or reversal of its own, and services
whatever the ruling does. The roadmap states the criterion and names the capability as
what blocks it, and says nothing of how or when the authority provides it.

The criterion sits in this change's row of the roadmap's gap table. It is met when a
coordinator writes evidence into the change that the authority production options name
rules a seller's filing without a person; the closeout gates on that evidence and takes
it in good faith (D2). No module of this repository reads deployed state for it.

Rejected:

- A read-only live module reading the production authority's description and holding
  its `automatic_rulings.delivery_end` to mechanical. Reading deployed state is the
  coordinator's, not the repository's harness's.
- The coordinator's summary asserting by alias that the topology's authority is
  production's. It states an identity, not the capability the criterion names.
- Dropping mechanical remedies from the goal because one topology has shown one.
- Stating the dispute authority's delivery plan in this repository. The roadmap states
  SCM's acceptance criteria and what blocks them, and is not a roadmap for another
  service.

### D8 — The servicing declaration gains no further role

This change adds nothing that reads `[Settlement.rate_servicing.<mechanism>]` or that
gives it a further meaning: no qualified-treatments gate, no key, no check beside the
three doors. The bare-metal example declares it as the VM example does, because that is
what a storefront requires in order to publish a recurring option.

The table is a second statement beside the recurring publication clause, and its
`setup` a second switch beside the clause's `setup_amount`. Retiring it, or moving what
genuinely varies to the resource pool, is recorded as unowned work under Goal 8 in the
roadmap. It is not this change's: the requirements of several capabilities rest on it.

Rejected: retiring the table here, which would put a configuration key's retirement
inside a change that otherwise alters no form; and recording nothing, which would leave
a seller-wide switch shipped absent unremarked.

### D9 — What must be observed before the change closes out

Every observation in the evidence requirements table must be made before this change
closes out, the contested case's ruling (D6) and the mechanical-remedy evidence (D7)
among them, with one exception: the case over a paid-out part may close unproven.

A part pays out at its `releaseAt`, its stop plus the Agreement's dispute window, which
is at least the authority's advertised minimum filing window plus the delivery deadline
(`e2e-tests/README.md`, DISPUTE_WINDOW_SECONDS). A run passes it only against an
authority advertising a short minimum filing window, a topology shaped unlike any
production authority. With that requirement unmet the observation is unproven, naming
it; the closeout records it so and the roadmap tables an unowned Goal 8 row: a case over
paid-out money observed live, when a topology's authority advertises a filing window a
run can pass. Every other observation needs only what the authorities document, an
optional capability the 2026-12-01 run showed advertised, the deployment's own
storefront configuration, or the ruling policy D6 already requires.

A failed observation holds the closeout. Where the lane assertion it shares holds the
mediation double's own arithmetic — the site's end before the buyer's case, and the
setup charge alone held — the double's rule and the shared assertion are corrected to
the authority's output in this change and the lane row runs again, which retires the two
unowned rows that arithmetic carries in `openspec/changes/README.md`. Any other failure
is a difference in code this repository computes and returns to the change that owns
it; where that change is archived, it is a defect found during this change, sized as the
workflow's guidance, "Defects found during a change", sizes one.

Rejected:

- Every observation required, the paid-out case included. The change would wait on a
  topology no production authority resembles.
- Only D6 and D7 required. The setup charge's return and the double's unqualified
  arithmetic could close unseen, undercutting D11.
- The double's corrections in another change. The double and its assertions are in
  `tools/mediation-lane-double` and `e2e-tests`, which this change already touches, and
  the unowned rows name this change to revisit them.

### D10 — Bare metal gets two live twins, through the bare-metal buyer

Two bare-metal live scenarios, each bought by a default buyer under the shipped
presets through `market bare-metal buy`:

- an on-demand deal on a setup-priced option, ended by the buyer's own `market
  bare-metal end`, the setup charge kept by the seller and the started period charged,
  the twin of a bare-metal setup baseline lane row (`assert_payer_stop` on the rate
  part, beside the setup part's assertion);
- a spot deal preempted by the bare-metal storefront's notice, the unstarted remainder
  returned, the twin of the bare-metal lane's `rate_servicing/test_preemption.py`
  (`assert_payee_stop_pending`, then `assert_payee_stop`).

The on-demand twin buys the kind of offer the payments example ships (D13): a
setup-priced on-demand option under the example's servicing declaration, priced at the
run's own period and amounts, which a default buyer approves as a two-part mandate
through the bare-metal buyer's own composition. The example's own clause is not run
live: its hour-long period, fifteen-day dispute window and USD 50 setup charge are not a
run's. Its lane
twin is a new row in `bare_metal/rate_servicing/`, the bare-metal setup baseline,
declaring the shared rate stages with setup-priced `RateTerms` as VM's
`test_setup_baseline.py` does; the bare-metal lane's declaration gains `setup = true`,
as VM's lane declaration states it, which admits nothing its setup-free rows publish.
The lane row proves the buyer's setup disclosure, which is SCM's own output; the live
twin holds only the authority's output for both parts, through D14's part-aware stages,
and its topology requirements name the setup charge among what the payer's balance
covers. `test_bare_metal_recurring_purchase.py` and the spot twin stay setup-free.

Under D5's rule bare metal earns no twin: both domains derive the mandate, stop and file
through the same kits. These rest on the "Done when"'s buyer-facing claim instead — a
buyer that has changed no acceptance setting has taken on-demand and spot live in both
domains — and on what bare metal brings to a hosted service: the bare-metal buyer's own
settlement composition and `bare_metal.arkhai_payments` table approving the mandate, and
the bare-metal storefront publishing its options and sending its notice through its own
composition. No dispute row is twinned in bare metal: its filings run the shared
mediation kit. The topology runs the bare-metal storefront on mock provisioning, with
the payments example's declaration (D13).

Rejected:

- Bare-metal twins of every live module. Most re-run kit code a VM twin ran at the
  authority.
- None, with the "Done when" reworded. The bare-metal buyer's shipped composition would
  never meet a hosted service, and the quickstart would describe what no run showed.
- The spot deal alone. It saves one module but not the bare-metal storefront in the
  topology, which is most of the cost.
- Both twins on setup-free offers (13 F1). A default bare-metal buyer would never be
  shown approving the two-part offer the example tells a bare-metal seller to ship.
- A third, setup-priced bare-metal twin (13 F1). A live run showing nothing the
  setup-priced on-demand twin does not.
- The bare-metal claim narrowed to setup-free offers, setup resting on the VM twins and
  the shared kits (13 F1). Defensible by D5, but the shipped example's own offer would
  stay unshown in bare metal.
- The buyer's setup disclosure asserted live (13 F1). A live twin holds the authority's
  output alone; the disclosure is the lane row's to prove.

### D11 — The sentence keeping setup-bearing presets disabled is deleted

"Setup returns by delivered for either cause" keeps its encoding and its leaving setup's
reversal to the authority, and loses the sentence "Setup-bearing presets MUST remain
disabled until a hosted dispute authority is qualified on the vendored delivery_end
revision". A seller offers a setup charge by declaring `setup = true` beside a clause
pricing `setup_amount`, as `settlement-configuration` already requires at its three
doors.

The sentence's one justification was that a buyer's only remedy for a never-delivered
deal's setup charge is the authority's `delivered: false` ruling. Its literal condition
has been met — a hosted authority on the vendored revision has ruled `delivery_end`
claims live — its code gate is open, and the remedy itself is the never-delivered twin
D5 lists and D9 requires before closeout. The requirement's remaining sentences and
`deal-lifecycle`'s architecture already state that the authority alone returns setup.

The bare-metal production example prices a setup charge on both its options, carrying
`spot-deals-through-arkhai-payments`' recommendation that a bare-metal seller price one,
since provisioning a host costs the seller whatever the deal's length; the VM example
keeps none.

Rejected:

- Replacing the sentence with a gate refusing a setup-bearing option whose dispute
  authority advertises no `automatic_rulings.delivery_end`. It contradicts D1, refuses
  authorities that return setup by an operator's ruling, which the contract admits, and
  withdraws options released storefronts publish.
- Replacing it with a statement that a setup-bearing option is published where the
  declaration states `setup`. It restates `settlement-configuration`'s requirement in a
  second capability.

### D12 — `prorated` is a non-goal

The declaration admits a third treatment, `prorated`, which no shipped preset, lane
declaration, lane row or example uses; a seller's stop and the term end default to
returning the period, and a default buyer refuses anything else at either. No lane row
exists for a live twin to extend. This change neither builds nor records it; it is
revisited when a shipped preset or a seller offers it, which nothing anticipates soon.

Rejected:

- A `prorated` lane row, a buyer setting admitting it and its live twin here. A second
  acceptance boundary for a treatment nobody offers.
- An unowned Goal 8 row in the roadmap. Nothing places `prorated` in the goal's
  horizon.

### D13 — The bare-metal chart gains a payments example beside its Alkahest one

The bare-metal storefront chart ships a second example values file,
`examples/payments-values.yaml`, beside its Alkahest `production-values.yaml`. Its
configuration block is the VM example's with a setup charge: `arkhai.payments.v1` in
live mode with its `service_identity`, rate servicing for `charged` and `returned` with
`setup: true`, a finite default listing horizon, and an on-demand and a spot clause in
`[pricing].settlements`, each pricing a `setup_amount` and setting
`delivery_deadline_seconds` and a dispute window covering that deadline plus the
authority's minimum filing window:

```yaml
Settlement:
  schema_version: 1
  priority: [arkhai.payments.v1]
  arkhai_payments:
    enabled: true
    service_url: https://payments.example.com
    service_identity: {scheme: ed25519, identifier: QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ}
    fee_bps: 250
    livemode: true
  rate_servicing:
    arkhai_payments: {treatments: [charged, returned], setup: true}
pricing:
  default_max_duration_seconds: 86400
  settlements:
    - mechanism: arkhai.payments.v1
      asset: USD/6
      rate: "4.00"
      per: hour
      recurring: {period: PT1H, reserve_ahead_seconds: 3600, setup_amount: "50000000"}
      mechanism_input: {payee_account: "00000000-0000-4000-8000-0000000000aa", asset: USD/6,
                        approval_window: PT10M, delivery_deadline_seconds: 3600,
                        dispute_window_seconds: 1296000}
    # the spot clause: the same, with payee_notice_seconds: 120 in recurring
```

The chart render tests render it, its rendered configuration passes the bare-metal
storefront's startup check and sets no injected time, and it publishes both recurring
options under a representative dispute authority advertisement, as the VM example's
render test checks (`docs/guidance/repository/chart-render-tests.md`). The Alkahest
example and its test stand unchanged.

`unify-vm-and-bare-metal-storefronts` retires the bare-metal storefront program and with
it this chart; a payments example shaped as VM's moves into the unified chart with the
least rework.

Rejected:

- One example carrying both mechanisms. A unified chart would have to untangle it.
- The Alkahest example replaced. The render test would lose its Alkahest coverage while
  Alkahest bare metal stays supported.

### D14 — The live stages are shared across domains, and requirements are stated per domain

The live stages move from `scenarios/vms/live/stages.py` to a module of their own,
`live_stages.py`, in `e2e-tests/tests/e2e/roles/helpers/`, where the lanes' shared rate
stages sit. VM live modules stay under `scenarios/vms/live/`, the bare-metal ones go
under `scenarios/bare_metal/live/`, and each declares the shared stages beside only its
domain's listing and purchase stages and its conftest. `e2e-tests/README.md`, "Live
verification", states the topology requirements per domain — a storefront serving the
bare-metal domain on mock provisioning — never per storefront program. When
`unify-vm-and-bare-metal-storefronts` makes one storefront serve both domains, only the
per-domain wiring moves.

The shared live stages identify a deal's parts as the lanes' shared stages do (13 F2):
the rate part is at the deal's `RateTerms.rate_part`, after a setup `once` part where
the option prices one, and a snapshot must hold exactly `rate_part + 1` parts, the rate
part carrying `rate` and a setup part grossing the option's `setup_amount`. A missing,
extra or wrong-kind part fails the stage's assertion. The same stages serve one-part and
two-part deals.

Rejected:

- Bare-metal modules copying the VM stages. Two copies to keep in step, and both to
  rework at unification.
- One module per scenario parametrized by domain. It fights the per-domain fixtures
  both lanes are built on.
- A rate-only shared core beside separate setup-aware stages (13 F2). It duplicates the
  polling the move exists to keep in one place.

### D15 — The advisory time to rule is corrected where it is claimed

Four places say an advisory expected time to rule is shown where the authority publishes
one: `openspec/specs/deal-lifecycle/architecture.md`, "External authorities" and
"Current limits"; Goal 8's "Accepted limitations" in `docs/development/ROADMAP.md`; and
`docs/operator-handbook.md`. No code shows one, and the vendored description has no field
for it. Each is corrected at promotion to say the authority's description states no time
to rule.

Rejected: building the display, which needs a contract field first; and tabling the
claim, which would leave four documents describing a display that does not exist.

### D16 — Implementation cadence

Two rounds:

1. **The local work, one session.** The bare-metal payments example and its render test
   (D13); the live stages moved to `helpers/` (D14); the bare-metal setup baseline lane
   row and its lane declaration's `setup = true` (D10); the new VM twins and the two
   bare-metal modules (D5, D10), with their requirements per domain in
   `e2e-tests/README.md`, the ruling policy's two behaviours (D6) and the paid-out
   case's short filing window (D9); the evidence requirements table filled with this
   round's commits; and the check of whether the live cleanup's release takes the path
   that parks a storefront's lease-end destination (Open Questions). Its review runs
   here, and the change then pauses for the coordinator's run.
2. **The closing round, once the coordinator's evidence has arrived.** The double and
   its assertions corrected where a row of D9's kind failed, and the lane rows run
   again; the outcomes recorded against the table; the roadmap row for the paid-out case
   where it stayed unproven.

The documents (D1, D11, D15) and the specification wording are promotion work at
closeout, once the evidence settles what they may claim.

## Evidence requirements

Each observation, the module that makes it, and the minimum commit holding the module
in the form it needs (D2): this change's commit giving the module its final form. A row
is one observation, named as its module logs it at its end
(`helpers/qualification.py`); a module making several observations has a row for each,
and each row's outcome is recorded on its own.

| Observation, as logged | Module | Lane twin | Minimum commit | At closeout (D9) |
|---|---|---|---|---|
| the buyer's stop during a spot notice | `scenarios/vms/live/test_notice_buyer_stop.py` | `vms/rate_servicing/test_notice_buyer_stop.py` | `3a5ce580a` | must be made |
| the term end after a late start | `scenarios/vms/live/test_maximum_term_late_start.py` | `vms/rate_servicing/test_maximum_term_late_start.py` | `3a5ce580a` | must be made |
| a never-delivered deal's setup charge returned | `scenarios/vms/live/test_undelivered.py` | `vms/rate_servicing/test_undelivered.py` | `ab2ad3e3e` | must be made |
| the setup charge alone held | `scenarios/vms/live/test_setup_alone_held.py` | `vms/rate_dispute/test_setup_alone_held.py` | `ab2ad3e3e` | must be made |
| the surrender ruling and the payee's revision after the site's unheard end | `scenarios/vms/live/test_site_end_unheard.py` | `vms/rate_dispute/test_site_end_unheard.py` | `8139d6f90` | must be made |
| both parties' evidence in a contested case | `scenarios/vms/live/test_contested_evidence.py` | `vms/rate_dispute/test_contested_evidence.py` | `8139d6f90` | must be made |
| the policy's ruling on a payer-stopped part | `scenarios/vms/live/test_contested_evidence.py` | `vms/rate_dispute/test_contested_evidence.py` | `8139d6f90` | must be made |
| a case over a paid-out part dismissed | `scenarios/vms/live/test_paid_out_case.py` | `vms/rate_dispute/test_paid_out_case.py` | `8139d6f90` | may close unproven, tabled |
| the buyer's filing | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `977ac2f20` (D14 reshapes it) | must be made |
| the storefront's contest | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `977ac2f20` | must be made |
| the policy's ruling | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `977ac2f20` | must be made, as an operator's ruling of the buyer's contested case (D6) |
| the bare-metal buyer's stop on a setup-priced option | `scenarios/bare_metal/live/test_buyer_stop.py` | `bare_metal/rate_servicing/test_setup_baseline.py` | `1415501c7` | must be made |
| the bare-metal spot preemption | `scenarios/bare_metal/live/test_preemption.py` | `bare_metal/rate_servicing/test_preemption.py` | `1415501c7` | must be made |
| The authority production options name rules a seller's filing without a person (D7) | none: the coordinator's evidence | — | — | must be made |

The earlier VM observations — the buyer's stop, funds running out, the preemption, the
term end and the seller's filing of 2026-11-23, and the payee's revision of 2026-12-01 —
are the evidence of the changes that required them, and Goal 8's record of them.

## Open Questions

- **The lease-end destination after a live module's cleanup.** Both compute storefronts
  answer a lease-end report for a reservation they do not hold with 404, and the
  provisioning service then parks that destination until an operator resumes it
  (`openspec/changes/README.md`, converge's unowned rows). The live cleanup delegates to
  the lane's cleanup, which releases the module's reserved resources
  (`e2e-tests/tests/e2e/roles/scenarios/vms/live/conftest.py`). Implementation checks
  whether that release takes this path; where it does, the README's "What the caller
  owes between runs" gains resuming the storefront's destination, or the cleanup
  releases through a route the storefront answers. Revisited in the first round.

  Closed in the first round: the release does not park it. Both storefronts acknowledge
  a lease-end report for a reservation outside any of their deals with `200 {"status":
  "no_deal"}`, never 404 (`domains/vms/storefront/src/market_storefront/controllers/lease_reports.py`,
  `lease_ended` in `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`),
  and a reservation a live module's deal committed is the storefront's own, its report
  recorded. "What the caller owes between runs" gains nothing.
