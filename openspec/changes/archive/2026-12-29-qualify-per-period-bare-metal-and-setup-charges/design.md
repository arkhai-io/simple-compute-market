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
made the payee's revision. Each was the evidence of the change that required it. Both
runs met an authority without rule systems, so its mechanical rulings came from code it
has since replaced.

**The dispute authority.** SCM files, appends, reads the respondent listing and reads
records; it calls nothing the authority's public client lacks, and how an operator's
decision reaches payments is the authority's side to qualify
(`docs/development/ARCHITECTURE.md`, "Authority boundaries"). Its description states,
among its constants, how an authority treats repeated and concurrent cases, when it
dismisses one and how long its record key and origin stay valid. It states no time to
rule: its response and inactivity bounds are constant null. For the deals a production
seller's options name, Arkhai operators rule by hand.

**Rule systems.** The authority has republished `arkhai.mediation.v1` in place. A case
now takes a *rule system*: a named chain of adjudicators, each of which rules the case or
declines it in order, and the dispute types the chain takes. A case none of them rules
waits for the authority's operator. The publication differs from the one this repository
vendors (`kit/arkhai-mediation/src/market_arkhai_mediation/contract_data/mediation.schema.json`)
in these ways:

- An Agreement may name a rule system, at `settlement.lifecycle.adjudication.rule_system`.
  The authority refuses no name: a case whose Agreement names none, or names one the
  authority does not hold, takes its default. A case of a type its rule system does not
  take transfers to the default too.
- The description loses `automatic_rulings` and gains `default_rule_system` and
  `rule_systems`, each entry its id, its accepted dispute types and its chain. The
  mechanical rules `automatic_rulings` stated are the `rules` of a chain's `mechanical`
  link, so an authority can hold rule systems that rule a seller's filing without a
  person beside ones that do not. The packaged default's chain is empty: every case waits
  for the operator.
- A signed ruling's basis gains `adjudicator`, beside `payee_filed`, `payee_signed` and
  `operator`, and an entry with it names the adjudicator's id and key.

Two things the authority documents outside the publication. In test and mock modes alone
it offers an adjudicator, `contested-payer-end`, which rules a payer's contested
`delivery_end`; and it reads an evidence item of kind `arkhai.payments.signed-snapshot.v1`,
a payments-signed snapshot, as a cross-check on what it reads from payments itself.

**Where dispute terms are configured.** A role's `[[Dispute]]` entry names an authority
and copies its advertisement (`DisputeEntry` in
`kit/deal-lifecycle/src/market_deal_lifecycle/configuration.py`). A registry recommends
authorities as the same entries, its descriptor validating them through that model, and a
storefront offers them by default. The dispute window and the case hold are stated apart
from it, in each payments publication clause, whose `dispute_window_seconds` is required
(`ArkhaiPaymentsPublicationInput` in
`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`). A clause persists
as state: in pool overrides, in listings and in pools' pricing hints. The entry model, the
adjudication term and the published option all refuse a key they do not know.

**Released.** The newest release tag is `marketplace-v0.5.0`
(`docs/guidance/repository/package-versions.md`). It carries the Ansible adapter's
eventing change and registry work this branch does not hold yet. A released client is not
owed compatibility with a later storefront, and no interface owes it before 1.0.0; state
owes roll-forward migration (`package-versions.md`).

## Decisions

### D1 — The change qualifies, documents and takes up rule systems; it adds no gate and changes no default

This change makes per-period bare metal, and a setup charge, supported seller
configurations. Supported means what it means for on-demand and spot VM: a shipped
chart example that renders and passes the storefront's startup check, seller, buyer and
operator documents that describe it, and live evidence that the hosted authorities emit
what the lanes' doubles emit. One requirement's wording changes (D11). The change also
makes the live observations Goal 8 still lacks (D5), and its closeout gates on them
(D9).

It also takes up the dispute authority's rule systems (D17 to D23), because the evidence
cannot be made without them: an authority rules a seller's filing or a contested case
without a person only under a rule system that does, and the deal's Agreement is where the
parties ask for one. That part changes service code, configuration keys and the published
option.

No code gate keyed to what an authority has been shown to do is added, no default changes,
and nothing is declared in production. A seller that states no rule system publishes the
options it publishes today, and a buyer that states none accepts what it accepts today. A
seller can declare both configurations on a released storefront; what this change adds is
the repository saying so, and on what evidence. Withdrawal stays the seller removing the
table.

Rejected:

- A gate that refuses a treatment or a setup charge until a hosted authority has been
  shown to execute it. It would key behaviour to a deployment this repository does not
  know, and the same gate was rejected for VM.
- Moving the bare-metal documents and the setup requirement into sibling changes and
  keeping only a closing qualification. Each piece is small, they wait on one live run,
  and one topology preparation serves them together.
- Taking up rule systems in a change of its own. The live run needs both parts in one
  commit, and the separate change's only live evidence would be this change's run.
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
`arkhai.mediation.v1` contract against that payments target, in test mode; this
repository's storefronts, provisioning service and registry on mock provisioning, for both
compute domains; and a rule system the authority holds and the deals name, whose chain
holds the mechanical rules, then the `contested-payer-end` adjudicator (D6, D23).

The live run is a pause inside implementation (D16). Nothing external holds the design.

Rejected:

- This change preparing a hosted target, its personas, funding and readiness, or
  running the live modules from its own sessions. That needs a deployment the
  repository does not hold, and is the coordinator's.
- Re-running the VM observations already made as part of this change's evidence, so
  one summary states one revision for everything the goal claims. Those observations
  were the evidence of the changes that required them. The two whose authority code has
  since been replaced are required again (D5); the payment-only ones are not.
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
it, and is owed again when a change touches either, and not otherwise. The adapter's
eventing change (20133cb6a) shipped in `marketplace-v0.5.0`, and this change touches
neither, so it owes no real-host run. A run owed for the adapter needs a live deployment, a
coordinator's, and is `complete-real-provisioning-qualification`'s or its release's. That
change states the same rule (its design, D1); whichever of the two lands first writes
it to `docs/guidance/repository/qualification-evidence.md`, and the other confirms the
text and adds nothing.

Rejected:

- One complete bare-metal rate deal on a real host as a completion criterion. It would
  make the goal wait on hardware to show nothing a per-period deal adds.
- This change owning a real-host run the Ansible change owes. Its observations need
  no host, and the run belongs with the release that carries the adapter's change.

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
| The contested case carrying both parties' evidence (`test_contested_evidence.py`) | Evidence envelopes stored and returned in a case's record, and an adjudicator's ruling `[end_delivery, reverse]` on a part its payer stopped, with its extension (`assert_contested_evidence`, then the ruling's assertion) |
| A case over a paid-out part (`test_paid_out_case.py`) | A filing over a stopped part holding nothing, `not_held` for `paid_out`, dismissed with `nothing_held` (`assert_paid_out_case_dismissed`) |

with D6's ruling and D10's two bare-metal twins beside them.

The rule also asks for two observations made before the authority had rule systems, since
its mechanical rulings now come from a rule system's chain:

| Lane row | What the authority runs that no observation has |
|---|---|
| The seller's filing | The mechanical rules ruling a payee's filing under a rule system the Agreement names (`assert_payee_filing_ruled`), which is also what D7 is about |
| The earlier evidence after a filed end | The same chain ruling the payee's revision, netted against that ruling (`assert_payee_revision_ruled`) |

Both modules exist. The payment-only observations of 2026-11-23 — the buyer's stop, funds
running out, the preemption and the term end — are not repeated: they file no
case, so no rule system had a part in them.

The never-delivered and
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
- the seller that never files (`test_seller_never_files.py`): the adjudicator rules only
  once the payee has added a record, so an unanswered case waits for a person, whom no
  topology stands in for. On the money, the ruling runs what the contested evidence row
  runs: the extension of a payer-stopped part, `[end_delivery, reverse]` and the reverse
  from a stopped part;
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
- A twin of the seller that never files. It needs an adjudicator that rules an unanswered
  case after a wait no authority's description states, and moves money by no authority
  code the contested evidence row does not run.
- Resting the seller's filing and the revision on their earlier evidence. The other
  mechanical modules share some of the code, but none shows a seller's plain filing ruled
  under a named rule system.
- Keeping the same-key replay live. It cannot be produced, and would show nothing.

### D6 — A buyer's contested case ruled live by an adjudicator is an acceptance criterion

This change owns the live observation that a buyer's contested `delivery_end` case on a
rate deal is ruled against the seller that contests it: the buyer files, the storefront
contests, and the ruling is read from the authority's signed record and the payment
snapshot. The VM module exists (`e2e_vm_live_dispute`'s `test_buyer_contested_case.py`);
the ruling has never been made live.

The ruling is made by an adjudicator of the deal's rule system, `contested-payer-end`,
standing in for the person who rules such a case in production. It is an acceptance
criterion of Goal 8, whose "Done when" is reworded to say so, and this change does not
close out with it unproven (D9). The adjudicator exists only in the authority's test and
mock modes. Once the payee has answered it rules in one of two ways, which the requirement
states:

- on a part still running, effects in this order: a delivery end, a `stop` of the part
  returning its period, and a `reverse` (the contested case);
- on a part its payer has already stopped, effects in this order: a delivery end and a
  `reverse`, with no `stop` (the contested case carrying both parties' evidence, D5).

It declines when its reverse would be of nothing, and the case then waits for a person. The
contested case's module already waits until the first period's earnings are held before its
buyer files, and its claimed end falls after them.

A live observation counts only with basis `adjudicator` and the adjudicator id
`contested-payer-end`. A case that reached a person, or fell to the authority's default
because the name was not held, does not count. Everything SCM does — filing, contesting,
and servicing what the ruling's effects left at payments — is the same whoever rules.

A person's ruling of a contested case stays unobserved live, and Goal 8 completes without
it (51 F1). The roadmap states this under Goal 8's "Accepted limitations": in production a
person at the dispute authority rules such a case, SCM's handling of that ruling rests on
lane rows, whose double answers with basis `operator`, and the operator route itself is
qualified by the payments service's own live tests
(`openspec/specs/deal-lifecycle/architecture.md`, "External authorities").

Rejected:

- Closing with the ruling recorded unproven, as the VM switch-on did. That was right for an
  earliest form whose required observations were the other five; the goal's completion
  claims a buyer's remedy against a seller that contests, which this observation is the
  only live evidence of.
- A person ruling during the run, alone or beside the adjudicator (51 F1). A person cannot
  be part of an automated, repeatable live verification test: they would have to rule within
  a module's polling bound with exactly the listed effects, and what it adds is evidence
  about the authority's own operator route. A topology policy ruling as an operator is no
  such evidence either, since it is a double for that person
  (`docs/guidance/engineering/system-tests.md`, "Locally verifiable and external-topology
  scenarios").
- Accepting either basis. The evidence would no longer say who ruled, and a case that
  reached the wrong judge would pass.

### D7 — Mechanical remedies are met by an authority's live rulings in test mode, never by evidence from production

The full form of Goal 8 includes mechanical remedies: a seller's `delivery_end` filing
ruled without a person. The criterion is that a hosted dispute authority, in test mode,
rules such a filing mechanically, live, under a rule system the deal names. Two rows of the
evidence requirements observe it: the seller's filing, and the payee's revision, each ruled
with basis `payee_filed`. Goal 8's "Done when" says so in place of its condition on the
deals a production seller's options name.

The capability belongs to a rule system, not to an authority as a whole. SCM's part is a
filing an authority can rule mechanically, which the test-mode rulings show, and the servicing
of whatever the ruling does, which the lane rows show and no live module runs. SCM builds nothing further for the criterion: the storefront
already files the claim the authority may rule without a person and sends no stop or reversal
of its own, and D17 lets its offers name the rule system.

Which rules a deployed authority holds is its deployment's configuration. A deal that names
no rule system takes the authority's default, every deal made under `marketplace-v0.5.0`
among them, so an authority moving to a release with rule systems keeps those deals'
mechanical rulings only if its default holds the mechanical rules. The operator handbook says
so where it gives the upgrade order (D18), and Goal 8's "Accepted limitations" state it as the
bound of what the test-mode rulings show (86 F1).

Rejected:

- Requiring evidence that the rule system production's options take holds the mechanical
  rules, the coordinator reporting it and the closeout waiting on it. The owner's reason: a
  change in development is not gated on evidence from production. No commit of this change
  could make that evidence pass or fail, and it would hold the closeout until another
  service's deployment is upgraded.
- Closing this change on the test-mode rulings and keeping the condition on production
  sellers' deals open in Goal 8, owned by the authority's deployment (86 F1). No change here
  could ever close it, and the rest of the goal stops short of production, whose opening is the
  payments service's own go-live. What it would have told a reader, the accepted limitation says.
- Requiring production's options to name such a rule system. They cannot before a release
  carries this change, and a change cuts no release.
- A read-only live module reading the production authority's description and holding its
  rule systems to the mechanical rules. Reading deployed state is not the harness's.
- Dropping mechanical remedies from the goal. The rulings that meet them have been made.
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

Rejected: retiring the table here, a configuration key's retirement that neither the
evidence nor rule systems needs; and recording nothing, which would leave a seller-wide
switch shipped absent unremarked.

### D9 — What must be observed before the change closes out

Every observation in the evidence requirements table must be made before this change
closes out, the contested case's ruling (D6) and the mechanical rulings that meet Goal 8's
mechanical remedies (D7) among them, with one exception: the case over a paid-out part may close unproven.

A part pays out at its `releaseAt`, its stop plus the Agreement's dispute window, which
is at least the authority's advertised minimum filing window plus the delivery deadline
(`e2e-tests/README.md`, DISPUTE_WINDOW_SECONDS). A run passes it only against an
authority advertising a short minimum filing window, a topology shaped unlike any
production authority. With that requirement unmet the observation is unproven, naming
it; the closeout records it so and the roadmap tables an unowned Goal 8 row: a case over
paid-out money observed live, when a topology's authority advertises a filing window a
run can pass. Every other observation needs only what the authorities document, the
deployment's own storefront and registry configuration, or the rule system D2 requires.

A failed observation holds the closeout. Where the lane assertion it shares holds the
mediation double's own arithmetic — the site's end before the buyer's case, and the
setup charge alone held — the double's rule and the shared assertion are corrected to
the authority's output in this change and the lane row runs again, which retires what the live outputs cover of the two
unowned rows that arithmetic carries in `openspec/changes/README.md`; the reversal past a buyer's
surrender, which no live twin reaches (D5), stays there. A failure in what
D17 to D24 add is this change's own defect. Any other failure
is a difference in code this repository computes and returns to the change that owns
it; where that change is archived, it is a defect found during this change, sized as the
workflow's guidance, "Defects found during a change", sizes one.

Rejected:

- Every observation required, the paid-out case included. The change would wait on a
  topology no production authority resembles.
- Only D6's and D7's observations required. The setup charge's return and the double's unqualified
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

- Replacing the sentence with a gate refusing a setup-bearing option whose rule system
  holds no mechanical rules. It contradicts D1, refuses authorities that return setup by
  an operator's ruling, which the contract admits, and withdraws options released
  storefronts publish.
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

Neither this example nor the VM one names a rule system or carries a `[[Dispute]]` entry,
since no template ships an authority, and each keeps the dispute window in its clauses,
since it cannot assume its registry recommends one (D18).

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
for it; nor has the republished one, where an answer time is a term of the authority's own
settings. Each is corrected at promotion to say the authority's description states no time
to rule.

Rejected: building the display, which needs a contract field first; and tabling the
claim, which would leave four documents describing a display that does not exist.

### D16 — Implementation cadence

Three rounds, the live run a pause between the second and the third:

1. **The local work, one session.** Implemented and reviewed: the bare-metal payments
   example and its render test (D13); the live stages moved to `helpers/` (D14); the
   bare-metal setup baseline lane row and its lane declaration's `setup = true` (D10); the
   VM twins and the two bare-metal modules (D5, D10), with their requirements per domain in
   `e2e-tests/README.md`.
2. **Rule systems, two sessions in order, one review over both.** `dev` is merged into the
   branch before the round starts, outside the workflow's usual order: `dev` holds registry
   work this round edits beside, and a topology whose databases have run
   `marketplace-v0.5.0` needs its migrations.
   1. *The product*: the republished contract taken, with its declared exception (D22); the
      `[[Dispute]]` keys and the option's term (D17, D18); the registry's recommendation
      (D18); the buyers' matching and display (D20); `check-mediation` on the three
      storefronts (D19); the one packaging function and append's producer (D21).
   2. *The tests*: the double's adjudicator basis, the lanes' recommended rule system, the
      shared assertions' expected basis, and the live modules' prerequisites, snapshot and
      requirements (D5, D6, D21, D23); the evidence table's minimum commits.

   The review runs before the live run, which deploys this round's code. The change then
   pauses for the coordinator's run.
3. **The closing round, one session, once the coordinator's evidence has arrived.** The
   double and its assertions corrected where a live output differs from them (D9), and the
   lane rows run again; the outcomes recorded against the table; the roadmap row for the
   paid-out case where it stayed unproven.

The documents (D1, D11, D15) and the specification wording are promotion work at
closeout, once the evidence settles what they may claim.

Rejected:

- Merging `dev` only after the pre-closeout review. The registry edits would be reconciled
  late, and the live run would deploy code older than the newest release.
- Round 2 as one session. The product's interfaces settle before the tests that use them.

### D17 — A seller's offers may name a rule system of their dispute authority

An option's adjudication terms gain an optional `rule_system`, the name of a rule system of
the authority the option names, and the Agreement carries it to the authority with the
option:

```json
"adjudication": {
  "version": 1,
  "dispute": {"interface": "arkhai.mediation.v1", "origin": "https://mediation.example",
              "account": "…", "record_key": "…", "params": {}},
  "dispute_window_seconds": 1296000,
  "case_hold_max_seconds": null,
  "rule_system": "mechanical-only"
}
```

It sits beside `dispute`, where the authority's contract puts it; the contract closes the
`dispute` object. An option naming none omits the key, never carrying a null, so its bytes
and its option id are what they are without the feature. The name is part of the option's
identity as every adjudication term is, so an accepted deal's rule system never moves with
later configuration.

SCM names the rule system and does nothing else with it. The storefront still files,
contests and services by what the authority records, whichever link of the chain ruled.

Rejected:

- Naming none and relying on the authority's default. The live run would then prove the
  default, a setting of the deployment, rather than what a deal's terms ask for; and a
  seller could not choose mechanical rulings at an authority whose default waits for a
  person.
- A null for "none named". It would change the bytes, and so the option id, of every option
  a seller publishes today, and the contract admits no null there.

### D18 — A `[[Dispute]]` entry states its rule system, dispute window and case hold; a clause may state its own window

A deal has one dispute authority, so the dispute facts of a seller's offers are stated with
it. A `[[Dispute]]` entry gains three optional keys beside its identity and its
advertisement:

```toml
[[Dispute]]
interface = "arkhai.mediation.v1"
origin = "https://mediation.example"
account = "…"
record_key = "…"
params = {}
rule_system = "mechanical-only"
dispute_window_seconds = 1296000
# case_hold_max_seconds omitted: the hold is unbounded

[Dispute.advertisement]
mechanisms = ["arkhai.payments.v1"]
minimum_dispute_window_seconds = 1209600
```

**The window and the case hold are one pair.** A payments clause's `dispute_window_seconds`
becomes optional. A clause stating a window uses its own pair, its case hold unbounded
where it states none; a clause stating no window takes both values from its authority's
entry. A clause stating a case hold and no window is refused, since the two would come from
different places, and so is an entry, whose case hold would belong to no window. Where neither the clause nor the entry states a window the option is
refused, naming both places. The checks against the advertised minimums and the delivery
deadline apply to the resulting pair, wherever it came from.

**The rule system has no clause override.** It is revisited when a seller needs two rule
systems at one authority.

**The registry's recommendation carries the keys.** It is the same entry, so a registry
operator states them where it states the authority, and a seller relying on recommendations,
as a storefront does by default, takes the recommended rule system, and the recommended
window where its clause states none. A seller that wants another writes its own entry, which
wins whole over the recommendation, as today.

**Recommendations that differ cancel, and that is reported.** A listing is one set of
options for every registry the storefront publishes through, so an authority is offered only
where every registry's resolved entry for it is equal. Two registries recommending one
authority with any difference therefore leave the seller offering neither, today silently.
More keys make that likelier, so the storefront warns, naming the authority and the
registries. A local entry resolves it.

**What was deployed keeps its meaning.** Every payments clause `marketplace-v0.5.0` stored
states a window, since that release requires one, so each keeps the pair it has and nothing
migrates. A stored clause written by this release may hold an explicit null for an unstated
window, which means unstated.

**The upgrade order is documented.** A 0.5.0 registry, storefront or buyer refuses an entry
with a key it does not know, and a storefront reading such a recommendation fails to start.
The operator handbook says: upgrade the registry, the storefronts and the buyers, then add
the keys. No compatibility path is built: before 1.0.0 no interface owes one
(`docs/guidance/repository/package-versions.md`). A storefront holding deals that name a
rule system does not go back to 0.5.0, whose terms model refuses the key.

Rejected:

- The rule system in each payments clause, beside the window. It names a rule system of an
  authority the clause does not name, it is repeated in every clause, and it leaves a deal's
  dispute facts in two places.
- One storefront-wide setting. It is another seller-wide switch beside the clauses (D8).
- The window left in the clause alone. The dispute facts stay split, and moving them later
  costs a second bump of the registry and its clients.
- The window on the entry alone, a clause stating one refused. Every stored clause would
  need migrating and every seller's configuration file editing by hand, and all offers under
  an authority would share one window, though an offer's window must cover that offer's own
  delivery deadline.

### D19 — A rule system's name is checked by its form at load, and against the authority by `check-mediation`

The authority refuses no name, so a misspelled one publishes, is accepted and is signed; the
case it governs then takes the authority's default, waiting for a person where that holds no
mechanical rules, and the Agreement cannot be corrected. Two checks can find a wrong name,
and only the first always runs:

- **Form, when configuration loads.** The entry model holds `rule_system` to the contract's
  pattern, `^[a-z0-9][a-z0-9_-]{0,63}$`, in a storefront's, a buyer's and a registry's
  configuration alike.
- **The authority itself, when an operator asks.** `check-mediation --origin <authority>`
  goes on, once its authenticated read has succeeded, to read the authority's public
  description and report the rule system the storefront's options under that authority name.
  A name the authority does not hold fails the check at a step of its own:

  ```json
  {"check": "mediation", "outcome": "failed", "origin": "https://mediation.example",
   "step": "rule_system",
   "detail": "the authority does not hold rule system mechanical-ony; its cases would take default"}
  ```

  A name it holds, and no name at all, pass, the outcome stating the rule system a case would
  take — the named one or the default — and whether it holds the mechanical rules. A rule
  system without them is a seller's legitimate choice, so its absence is reported, not
  failed. A description of another authority than the entry names, its `params` included,
  fails at `configuration`: the options then name an authority that is not there.

Where the name comes from a registry's recommendation, the command reads that registry as
the running storefront does; a registry it cannot read fails the check at a step of its own,
since the name is then unknown. An authority the storefront holds a credential for and does
not offer, kept for the deals it still has there, has no name to check: the check passes and
says so.

The command gains a home in the bare-metal and API-credits storefronts, each a thin command
over the function in `kit/arkhai-mediation` that the VM storefront's already calls: all three
take the same `[[Dispute]]` entries. The Helm test stays the VM chart's.

Publication makes no network call to the authority, before or after this, so an authority's
outage never stops a seller publishing. The two checks therefore leave two gaps (51 F2): a
well-formed name the authority does not hold, published and signed because nobody ran the
command, and a rule system the authority drops while a seller is live, found when the command
is run again. Nothing enforces the command. A storefront's status reading the authority as it
runs is revisited if authorities drop rule systems while sellers are live.

**The documents give an order that keeps a wrong name out of a deal.** A name takes effect
when the storefront restarts, and a restarted storefront publishes and trades at once, so in
a chart deployment the Helm test and a command run in the pod both report after offers are
open. The step that comes first needs no command:

1. Whoever writes a name, a seller in its own entry or a registry operator in a
   recommendation, copies it from `rule_systems` in the authority's public description.
2. The seller runs `check-mediation` as soon as the storefront has restarted with the name,
   its own or a recommended one. A seller that starts its storefront by hand runs it before,
   since the command needs no running server.

Rejected:

- The advertisement copy listing the authority's rule systems, with or without their chains,
  and publication checking against it. The person who writes the name writes the list beside
  it, so the entry would mostly be checked against itself.
- Publication reading the live description and refusing a name it lacks. It would find every
  wrong name before a deal, and makes publishing depend on the authority being reachable, which
  a mistake that delays a ruling does not justify.

### D20 — A buyer that states a rule system holds an option to it; a buyer that states none is shown it

A buyer's `[[Dispute]]` entry is what it accepts. Where the entry an option's authority
matches, the buyer's own or one it accepts from its registry, states a `rule_system`, the
option names the same one or is refused; an option naming another, or none, is refused with
both named, none being the authority's default, which the buyer cannot tell is the one it
stated. Where the entry states none, any is accepted.

| The option names | The buyer's entry states `mechanical-only` | The buyer's entry states none |
|---|---|---|
| `mechanical-only` | accepted | accepted, shown |
| another | refused | accepted, shown |
| none | refused | accepted, shown |

The check runs where the authority match runs: when the buyer selects an option, and again
on the terms it is about to approve. A mandate the payments service already holds as
approved is not about to be approved: a resumed purchase replays it whatever the entry says
now, as an accepted payment deal is resumed, and where the service does not say whether it
holds one the buyer approves nothing. The approval display always carries a "Rule system"
row, the name or "none named; the authority's default applies".

A buyer ignores its entry's `dispute_window_seconds` and `case_hold_max_seconds`, which are
what a seller offers, and keeps enforcing the advertised minimums.

A rule system decides who rules, and a chain can hold adjudicators the buyer has never heard
of; that is what a buyer may insist on. What bounds the risk for one that does not: a seller
can name only a rule system the buyer's accepted authority chose to run, a case of a type it
does not take goes to the authority's default, and the mechanical rules rule only what the
seller endorsed.

A 0.5.0 buyer refuses an option naming a rule system, whose key it does not know. The seller
quickstart says to name one once the seller's buyers have upgraded.

Rejected:

- Showing it and accepting any. A key in the buyer's entry would do nothing, and an
  unattended buyer could not refuse.
- Always matching, silence meaning "none named". Every buyer would edit its configuration
  before buying from a seller that names one.
- A default refusal with a waiver. Those cover terms bad for any buyer, and a rule system is
  not.

### D21 — The harness attaches the buyer's stop snapshot; one function packages every evidence item

When a buyer files over its own stop, the authority asks for the stop's payments-signed
snapshot as an evidence item of kind `arkhai.payments.signed-snapshot.v1`. The contested
evidence case attaches it, in the live module and its lane twin, whose buyer filing the
harness makes. The item's bytes are the JCS of the whole signed object,
`{"snapshot": …, "proof": …}`, as the payments client verified it, with no field added,
dropped or retyped; its producer is the payments service's identity and its time the
snapshot's `observedAt`.

The adjudicator rules from a snapshot the authority takes itself, and reads the attached one
only as a cross-check whose result appears in the case's proceedings alone. The observation
therefore claims nothing from the item but that it was filed and is on the record: the
contested evidence assertion expects the buyer's entry to hold it beside the watchdog's
observation.

`kit/arkhai-mediation` gains one function packaging an evidence item from its kind, its
producer, its time and its bytes. The adapter's `build_append` and the harness's buyer
filing both use it, which retires the harness's second copy of the envelope
(`market_evidence` in `e2e-tests/tests/e2e/roles/helpers/mediation.py`). `build_append` and
the protocol that declares it in `kit/deal-lifecycle` take the producer from their caller,
which corrects a defect: today every item an append carries names the Agreement's seller,
a buyer's included.

No buyer command files a contested case carrying evidence, or appends any. That stays an
unowned gap in `openspec/changes/README.md`, open as to whether such a command belongs in
`market` or with the payments service's own tools; whichever carries it attaches the stop's
snapshot.

Rejected:

- `market end --end-now-regardless` attaching the snapshot. The seller's receipt normally
  carries its concurrence, which the mechanical rules rule on; the buyer's lifecycle kit
  would need an interface to payments and a rule for filing while the stop's outcome is
  unknown.
- A buyer command filing a contested case here. It is a product feature with its own design.
- Leaving the snapshot out, since the ruling is the same without it. The authority asks for
  it, and attaching it costs little.

### D22 — The republished contract is taken in place, the adjudication terms staying version 1

`kit/arkhai-mediation` vendors the authority's republished `arkhai.mediation.v1` schema and
vectors, by the digests its `contract_data/publication.json` records, as its
`schema/SOURCE.md` says, and its models are regenerated from them. The publication this
change takes is identified by its SHA-256 digests:

| File | SHA-256 |
|---|---|
| `mediation.schema.json` | `13a8fdb2341543d1c26c31cfbf204fe779d38ed082170c516c2aecba8b4e287c` |
| `mediation.vectors.json` | `3ac836e682b5610d9e29dcb7b388483ff96a66f6a6bc68712debed219bea8260` |

The option's `adjudication` stays `"version": 1`, the only value the contract admits.

That is an exception to `docs/guidance/engineering/versioning.md`, "A versioned contract is
never changed in place", and is declared as one, with its reason, in a guidance file beside
the `deal-lifecycle` specification: the dispute authority owns the contract and, before
1.0.0, republishes it in place under recorded digests, so SCM can neither version it nor
refuse the version its counterpart serves. The declaration lands with the refresh.

A reader of the earlier form refuses the new description, the new record forms and terms
naming a rule system, and never misreads them: those schemas and the terms model are closed.
The Agreement a filing carries is open in the contract, so an authority on the earlier
publication accepts one naming a rule system without reading the name.

Rejected:

- Asking the authority for `arkhai.mediation.v2`. It follows the rule, and costs a second
  publication and a change at every place naming the interface, for parties that all upgrade
  together. It is the answer once a party outside this release runs against the interface.
- Version 2 for SCM's adjudication terms alone. The authority reads them and accepts only 1.

### D23 — Every ruling assertion states who ruled, and every live module establishes its rule system before it buys

**Who ruled.** The shared ruling assertions of the two contested cases
(`assert_contested_case_ruled`, `assert_payer_stopped_case_ruled` in
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py`) take the expected basis from
their caller, with the adjudicator's id where the basis is `adjudicator`. The live contested
cases and their lane twins expect `adjudicator` and `contested-payer-end`. The rows modelling
a person's decision, the seller that never files among them, keep `operator`.

**The double.** A programmed ruling with basis `adjudicator` states the adjudicator's id and
key, and the double records them on the ruled entry, as the contract requires; it refuses a
ruling whose basis and adjudicator do not agree. It also serves the authority's public
description at its root, with the rule systems its configuration states: it serves none
today, and the local Helm release's mediation check runs against it, which D19's step would
otherwise fail.

**The lanes name a rule system.** Each lane's registries recommend the double's authority
with a `rule_system`, so every hosted deal a lane makes carries the term through the
registry, the storefront, the listing, the buyer's check and the Agreement.

**The live modules' prerequisites.** Before its holds and anything it buys, each module that
files reads the rule system the buyer's registry recommends for the run's authority, and the
authority's description, and is a blocked skip naming what is missing unless the authority
holds that rule system with what the module needs:

| Module | Its rule system holds |
|---|---|
| the seller's filing; the never-delivered deal; the setup charge alone held | the mechanical rules |
| the payee's revision; the site's end before the buyer's case | the mechanical rules, with revisions |
| the buyer's contested case; the contested evidence | the `contested-payer-end` adjudicator |
| the case over a paid-out part | nothing: the authority dismisses it before any chain sees it |

Once the deal is bought, each asserts that its Agreement names that rule system, so no run
passes on the authority's default by accident. One rule system whose chain holds the
mechanical rules, then the adjudicator, and which takes `delivery_end` and `effects`, serves
every module.

Rejected: changing the live modules alone. Their lane twins would stop matching them, and
the new term would first run in a live run.

### D24 — A claimed end is judged on the authority's clock, and resent until that clock reaches it

A `delivery_end` claim states when delivery ended, on its filer's clock. Whether that instant
has come is the dispute authority's decision, made on the authority's own clock when the filing
arrives. A filer whose clock runs ahead can send an honest claim the authority has not reached:
it answers `400 invalid_request`, records nothing under the key, and accepts the identical
request once its clock passes the claimed end. That refusal is the one a malformed filing gets.
No party can guarantee how the two clocks stand to each other, so the design rests on neither
being ahead.

- **The adapter sends what it is given.** `kit/arkhai-mediation` refuses no `delivery_end` claim
  on the filer's clock, which decides nothing at the authority. The free-form `effects` ruling
  request, which is no claim of an end and which nothing in production files, keeps its check.
- **A refusal close to the claimed end is pending.** Where the authority refuses a `delivery_end`
  claim `400 invalid_request` while the filer's clock is within five minutes of the claimed end,
  the adapter answers pending, and the caller sends the identical request again under the same
  key, as it does any pending filing: the storefront's servicing cycle, or an operator's or
  buyer's repeated command. Five minutes is the tolerance signed exchanges already allow
  between two parties' clocks; it bounds how long a refused claim is sent again and orders no
  two clocks. Further from the end the refusal is final, as the authority's other 4xx refusals
  are at once.
- **The storefront's own checks stay.** Its journal refuses an end or a filing later than its
  own clock, which made both.
- **The mediation double refuses the same**, on its own time, so a lane and a unit test can meet
  the refusal.
- **The live stages resend.** Each stage that files an end just passed sends its request again
  under the same key while it is pending, within POLL_BOUND_SECONDS. The stages filing an end
  well past, at the delivery deadline or at the site's end, take one servicing step. No stage
  or README requirement needs one party's clock ahead of another's: the contested evidence's
  claimed end and the payer's need only differ, since the storefront contests any end but the
  one it recorded, and its availability is not compared with the buyer's claimed end.

The five minutes leave one claim lost: where the authority's clock trails the filer's by that
much or more and the filing is sent again after them, the refusal is final and the deal shows
repair required. A distinct refusal code removes that limit too. A refused claim holds its
order slot, as any refused claim does, so a claim of an end far in the future, which the
storefront's journal refuses and no buyer command makes, would hold back its filer's later ones.

A second cost is that a filing the authority refuses as malformed, close to its claimed end, shows
pending for up to five minutes before it shows repair required. The kit validates every filing
against the contract before it sends it, so that is a defect in this repository or a contract
that differs, not an ordinary outcome.

Rejected:

- An allowance the filer waits or subtracts, or a requirement that the clocks agree within a
  bound. Either rests on an order between two clocks that nobody can guarantee.
- A distinct refusal code, or an authority that accepts the claim and holds it until its clock
  arrives. Either is the better interface, and is the contract's to change: it is recorded as
  unowned work for the contract's next version, which replaces the five-minute inference.
- Resending in the live stages alone. A storefront or a buyer meets the same refusal in
  production, where the claim was lost to a final rejection.

## Evidence requirements

Each observation, the module that makes it, and the minimum commit holding the module
in the form it needs (D2), with the shared stages it runs and the product code it
exercises. A row is one observation, named as its module logs it at its end
(`helpers/qualification.py`); a module making several observations has a row for each,
and each row's outcome is recorded on its own.

A row's minimum commit is the first that holds its module, the shared stages it runs and the
product code it exercises in the form the row needs. For twelve rows it is `8cf1ea0e0`: from it the
filing modules hold the authority and their deal to the rule system the buyer's registry
recommends, expect the adjudicator's rulings, and send a claim again until the authority's
clock reaches its end (D24), as the storefront and buyer they run against do. For the three
rows of `test_site_end_unheard.py` and `test_contested_evidence.py` it is `4ef03c3ae`: from it
the first takes the earlier of a surrender and the payer's stop as the recorded end, and the
second expects the authority's own mapping item on a filed entry. The topology's options name a
rule system, which a buyer from before this change refuses.

`4ef03c3ae` and the commits after it change no product code, and leave the other twelve rows
the form they had. Nine run no stage or assertion those commits change. The three of
`test_buyer_contested_case.py` share a contest check that `4ef03c3ae` relaxed, to admit a ruling
made before the storefront's read that follows the contest; the run that made them passed the
stricter check. Beyond that, only how long the harness's clients keep an idle connection
changed. A later commit changing a module, a stage or product code moves the rows that
run what it changes, and that commit or the next records it.

| Observation, as logged | Module | Lane twin | Minimum commit | At closeout (D9) | Outcome |
|---|---|---|---|---|---|
| the buyer's stop during a spot notice | `scenarios/vms/live/test_notice_buyer_stop.py` | `vms/rate_servicing/test_notice_buyer_stop.py` | `8cf1ea0e0` | must be made | made |
| the term end after a late start | `scenarios/vms/live/test_maximum_term_late_start.py` | `vms/rate_servicing/test_maximum_term_late_start.py` | `8cf1ea0e0` | must be made | made |
| the seller's filing | `scenarios/vms/live/test_seller_filing.py` | `vms/rate_dispute/test_seller_filing.py` | `8cf1ea0e0` | must be made, under a named rule system (D5) | made |
| the payee's revision | `scenarios/vms/live/test_earlier_evidence.py` | `vms/rate_dispute/test_earlier_evidence.py` | `8cf1ea0e0` | must be made, under a named rule system (D5) | made |
| a never-delivered deal's setup charge returned | `scenarios/vms/live/test_undelivered.py` | `vms/rate_servicing/test_undelivered.py` | `8cf1ea0e0` | must be made | made |
| the setup charge alone held | `scenarios/vms/live/test_setup_alone_held.py` | `vms/rate_dispute/test_setup_alone_held.py` | `8cf1ea0e0` | must be made | made |
| the surrender ruling and the payee's revision after the site's unheard end | `scenarios/vms/live/test_site_end_unheard.py` | `vms/rate_dispute/test_site_end_unheard.py` | `4ef03c3ae` | must be made | made, at `fab70fa3f` |
| both parties' evidence in a contested case | `scenarios/vms/live/test_contested_evidence.py` | `vms/rate_dispute/test_contested_evidence.py` | `4ef03c3ae` | must be made | made, at `fab70fa3f` |
| the adjudicator's ruling on a payer-stopped part | `scenarios/vms/live/test_contested_evidence.py` | `vms/rate_dispute/test_contested_evidence.py` | `4ef03c3ae` | must be made, by the adjudicator (D6) | made, at `fab70fa3f`, `adjudicator`, `contested-payer-end` |
| a case over a paid-out part dismissed | `scenarios/vms/live/test_paid_out_case.py` | `vms/rate_dispute/test_paid_out_case.py` | `8cf1ea0e0` | may close unproven, tabled | made |
| the buyer's filing | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `8cf1ea0e0` | must be made | made |
| the storefront's contest | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `8cf1ea0e0` | must be made | made |
| the adjudicator's ruling | `scenarios/vms/live/test_buyer_contested_case.py` | `vms/rate_dispute/test_buyer_contested_case.py` | `8cf1ea0e0` | must be made, by the adjudicator (D6) | made, `adjudicator`, `contested-payer-end` |
| the bare-metal buyer's stop on a setup-priced option | `scenarios/bare_metal/live/test_buyer_stop.py` | `bare_metal/rate_servicing/test_setup_baseline.py` | `8cf1ea0e0` | must be made | made |
| the bare-metal spot preemption | `scenarios/bare_metal/live/test_preemption.py` | `bare_metal/rate_servicing/test_preemption.py` | `8cf1ea0e0` | must be made | made |

The outcomes are those of the coordinator's runs of 2026-12-29, in
[`live-verification.md`](../../../../docs/attachments/qualify-per-period-bare-metal-and-setup-charges/live-verification.md);
an observation failed in one run and made in another is made. A row naming no commit was made
at `b9ec3c642`, which differs from `8cf1ea0e0` in this change's documents alone. The three
naming `fab70fa3f` were made there, the payer-stopped part's ruling at `b9ec3c642` too. So every
row was made at its minimum commit or a later one, as the owner's decision that the rows made at
`b9ec3c642` stand has it. A ruling's basis and adjudicator are those
its module's shared assertion requires.

The earlier observations not repeated — the buyer's stop, funds running out, the
preemption and the term end of 2026-11-23 — are the evidence of the change that required
them, and Goal 8's record of them.

## Open Questions

None. Each deferral is stated, with what would revisit it, in the decision it belongs to:
a rule system per clause (D18), a storefront's status reading the authority as it runs
(D19), a version 2 of the dispute contract (D22), and `prorated` (D12).

The first round closed one: the live cleanup's release of a module's reserved resources does
not park a storefront's lease-end destination. Both storefronts acknowledge a lease-end
report for a reservation outside any of their deals with `200 {"status": "no_deal"}`, never
404 (`domains/vms/storefront/src/market_storefront/controllers/lease_reports.py`,
`lease_ended` in `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`),
and a reservation a live module's deal committed is the storefront's own, its report
recorded.

## What implementation found

What the sections learned beyond the decisions above, with why each was settled as it was.
The task notes give each one's final behaviour and evidence.

**Defects outside the plan, fixed here because each was understood and small.**

- *An escrow opening could never be retried exactly* (7.5). The storefront client's
  `negotiate_new` defaults the opening's expiry to its clock's now plus an hour, so two calls
  a second apart send different content under one `request_id`, which the storefront's
  exact-retry check refuses. A VM storefront test relied on both calls falling in one second
  and failed intermittently under load. The client refuses an opening that names a
  `request_id` and states no expiry, before sending anything.
- *A refused option named no cause* (5.5). The VM storefront refused a listing whose
  setup-priced option its declaration does not admit without saying why, so a live topology
  missing `setup = true` failed a stage where it should have left the observation unproven.
  The refusal names the publication diagnostics it recorded.
- *A refresh drifted internal packages to a package index* (8.2). `scripts/uv_project.py`
  named each internal package to `--upgrade-package` bare, so once a marketplace release was
  published its higher versions won over the wheelhouse's. Each is held to its declared version.
- *A chart's examples shipped in its package* (1.4). No deployment reads them from there, and
  each edit of one moved chart versions, so `helm/.helmignore` leaves them out.
- *A resumed VM settlement lost its run's policy* (8d.2). It resolved the policy with neither
  the run's waivers nor its registries' recommendations, so a resumed waived run was refused at
  approval. It resolves both.
- *The kit's EIP-191 proof check admitted more than the contract does* (8a.1): the republished
  vectors hold a proof whose last byte is outside 0, 1, 27 and 28. The mediation kit's
  `verify_claim` holds that rule. The market's shared verifier in `kit/identity` is laxer for
  every envelope, and some 25 packages pin that kit exactly, so its own fix is an unowned row in
  [the change index](../../README.md).
- *Kept connections raced their server's idle close* (9.2, 10.3). `httpx` keeps an idle
  connection five seconds and `uvicorn` closes one after five, so a request sent about then goes
  unanswered. The harness's kept clients drop an idle connection after two, which settles every
  route rather than retrying one. It is read from the two defaults, not reproduced.
- *A test drew a port Docker could not publish* (8j.2). Windows reserves ranges of ports under
  WSL. `scripts/tests/test_pack_chart.py` draws another, and carries Docker's message when a
  command fails. Its remaining failure is WSL's credential program, an unowned row.

**Where a live run differs from its lane twin**, each seen or reasoned on wall time and each a
difference in this change's own stages, assertions or double, so corrected here (D9):

- The recorded end after a surrender is the earlier of the surrender and the payer's stop. The
  buyer sends its stop first, so live the stop usually wins; in a lane the two share one instant.
- The adjudicator may rule before the storefront's read that follows its contest, so the stages
  expect the end that same read's record gives.
- The authority's filed entry holds an `arkhai.mediation.mapping.v1` item of its own, as every
  filed entry of the contract's ruling traces does. The double adds one, mapping the Agreement's
  terms and comparing no part with them, and the shared assertion requires exactly one.
- The delivery deadline counts from the receipt's `approvedAt` where that is later than the
  Agreement's start, since on wall time the buyer approves after it accepts.
- A late start is made by holding the fulfillment's convergence, which every live module holds,
  not the mock create gate, and is bounded so the term still ends inside a period.
- Instants two parties' clocks recorded are never ordered against each other (D24).

**The live double's arithmetic matched.** The revision after the site's end reversed what the
double's stop rule and penalty give, and the setup charge alone held gave its penalty up, so the
double's effects changed nowhere (section 10). Two things stay unobserved live: a reversal past a
buyer's surrender, and one penalty taking two parts.

**Interface choices settled in implementation.**

- `DisputeWindowUnstated` is a type of its own, in `kit/settlement-runtime` beside the refusal's
  code, because a plain `ValueError` on the once path refuses the whole candidate where D18
  refuses the option alone.
- `check-mediation` counts a registry as unread only where it decides the answer: a registry read
  that does not recommend the authority, or two that differ, settle it as not offered. A registry
  whose recommendation the storefront cannot read is unread too, since it refuses startup.
- An append's producer is keyword-only and has no default, so no caller leaves it unsaid. The
  buyer kit took a patch version for refusing a deal that names no buyer: that corrects a defect,
  and the incompatible interface is `DisputeAdapter`'s, whose package took a minor one.
- The ruling assertions' `basis` has no default, for the same reason.

## Design promotion record

`openspec/specs/` below is written from the repository's root, and a `spec.md` is written by the
archive from this change's deltas.

| Accepted decision | Permanent location |
|---|---|
| D1 — the change adds no gate and changes no default; what a seller may offer in both domains | `docs/bare-metal-seller-quickstart.md`, "Offering on-demand and spot"; `docs/buyer-quickstart.md`, "7. On-demand and spot"; `docs/operator-handbook.md`, "Serving rate deals"; `openspec/specs/settlement-configuration/configuration.md`, "Settlement consumer configuration and cutover" |
| D2 — live evidence is declared by the change and supplied by a coordinator | `docs/guidance/repository/qualification-evidence.md`, "A change that gates on live evidence"; `docs/development/TESTING.md`, "Live verification" |
| D3 — when a real-host run is owed | `docs/guidance/repository/qualification-evidence.md`, "When a real-host run is owed" |
| D4 — no change gates this one | `docs/development/ROADMAP.md`, Goal 8; `openspec/changes/README.md`, this change's row |
| D5 — which rows get a live twin | `openspec/specs/test-compatibility/architecture.md`, "Payment evidence ownership"; `openspec/specs/test-compatibility/spec.md`, "Rate deals and dispute filings are verified live against a prepared topology" |
| D6 — a contested case ruled live by an adjudicator | the same requirement; `docs/development/ROADMAP.md`, Goal 8 and its "Accepted limitations" |
| D7 — mechanical remedies met by live rulings in test mode | `docs/development/ROADMAP.md`, Goal 8; `openspec/specs/deal-lifecycle/architecture.md`, "External authorities" and "Current limits"; `docs/operator-handbook.md`, "Naming a rule system" |
| D8 — the servicing declaration gains no role | `docs/development/ROADMAP.md`, Goal 8, "Accepted limitations" |
| D9 — what is observed and what stays a lane row | `openspec/specs/test-compatibility/architecture.md`, "Payment evidence ownership" and "The in-lane mediation double"; `openspec/specs/test-compatibility/spec.md`, "The remaining rate rows are qualified on lane time"; `docs/development/TESTING.md`, "The canonical compute deal"; `openspec/changes/README.md`, the setup-penalty row removed and the reversal row cut to the buyer's surrender |
| D10 — bare metal's two live twins | `openspec/specs/test-compatibility/spec.md`, as D5's; `e2e-tests/README.md`, "Live verification" |
| D11 — a setup-priced offer is supported | `openspec/specs/deal-lifecycle/spec.md`, "Setup returns by delivered for either cause"; the seller quickstarts and settlement configuration as D1's |
| D12 — `prorated` is a non-goal | None: a scope decision, with no statement about the system |
| D13 — the bare-metal chart's payments example | `openspec/specs/deployment-state/spec.md`, "The bare-metal storefront chart ships a payments example offering on-demand and spot"; `docs/guidance/repository/chart-render-tests.md`, "Where they live and how they run" |
| D14 — live stages shared, requirements per domain | `openspec/specs/test-compatibility/spec.md`, as D5's; `e2e-tests/README.md`, "Live verification" |
| D15 — no time to rule is claimed | `openspec/specs/deal-lifecycle/architecture.md`, "External authorities"; `docs/operator-handbook.md`, "What each dispute outcome shows"; `docs/development/ROADMAP.md`, Goal 8, "Accepted limitations" |
| D16 — implementation cadence | None: how this change was worked |
| D17 — a seller's offers may name a rule system | `openspec/specs/deal-lifecycle/spec.md`, "An option may name its authority's rule system"; `openspec/specs/deal-lifecycle/architecture.md`, "External authorities" |
| D18 — the `[[Dispute]]` entry's three keys and a clause's own window | `openspec/specs/settlement-configuration/spec.md`, "An option's dispute window comes from its clause or its authority's entry", "Registries whose recommendations for one authority differ are reported" and "Dispute authorities are configured as preferences"; `openspec/specs/registry-discovery/spec.md`, "A registry may recommend dispute authorities"; `openspec/specs/storefront-publication/spec.md`, "A compute option's delivery deadline is its clause's, capped at its pool's", and its companion, "One per-clause step for both compute domains"; the two capabilities' `configuration.md`; both seller quickstarts; `docs/operator-handbook.md`, "Naming a rule system" |
| D19 — a name is checked by form at load and against the authority by `check-mediation` | `openspec/specs/deployment-state/spec.md`, "A storefront checks its mediation configuration from its own container", and its companion, "Arkhai payment consumers"; `docs/operator-handbook.md`, "Payments access"; `docs/development/TESTING.md`; `openspec/specs/registry-discovery/configuration.md`, "Registry descriptor configuration" |
| D20 — the buyer's match and display | `openspec/specs/deal-lifecycle/spec.md`, "A buyer accepts an authority only on an exact identity match"; `openspec/specs/buyer-orchestration/spec.md`, "Buyers approve explicit compute price and end terms" and "Payment approval applies the run's terms policy", and its companion, "Compute terms before approval"; `docs/buyer-quickstart.md`, "7. On-demand and spot"; `docs/seller-quickstart.md`, "Offering on-demand and spot" |
| D21 — one packaging of an evidence item, naming its producer | `openspec/specs/deal-lifecycle/spec.md`, "An evidence item names the party that produced it", and its companion, "Buyer surrender and cases"; the gap left, a buyer's command filing a contested case, in `openspec/changes/README.md` |
| D22 — the republished contract taken in place | `openspec/specs/deal-lifecycle/spec.md`, "Mechanical claims require payee agreement and guards"; `openspec/specs/deal-lifecycle/contracts.md`; `kit/arkhai-mediation/schema/SOURCE.md` |
| D23 — every ruling assertion states who ruled; live modules establish their rule system | `openspec/specs/test-compatibility/spec.md`, "Lanes run a mediation double that answers from programmed rules" and "A dispute on a running rate deal is qualified in both compute lanes", and its companion, "The in-lane mediation double"; `docs/development/TESTING.md`, "The canonical compute deal", "Private Service Dependencies" and "Live verification" |
| D24 — a claimed end is judged on the authority's clock and resent | `openspec/specs/deal-lifecycle/spec.md`, "Delivery end is one claim for either party" and "Filing identities and revised requests are safe across callers", and its companion, "Buyer surrender and cases"; `docs/operator-handbook.md`, "What each dispute outcome shows"; `docs/buyer-quickstart.md`, "7. On-demand and spot"; `openspec/specs/test-compatibility/architecture.md`, "The in-lane mediation double" |
| Roadmap currency | `docs/development/ROADMAP.md`, Goal 8: this change's gap row removed, the current state, "Done when" and accepted limitations restated |
| Campaign index currency | `openspec/changes/README.md`: this change's row and Goal 8's introduction, and the unowned rows D9 names |

Four statements no delta carries were behind the code this change ships, or named what the
documents do not define, and are corrected in the permanent specifications: `deal-lifecycle`'s
list of an option's `adjudication` terms gains `rule_system`; its scenario "A repeated
mechanical end" says a changed claim is filed as a new case under its own key, as "Filing
identities and revised requests are safe across callers" does; and `test-compatibility`'s "Each
live verification scenario states its topology requirements" asks for the rule system and
adjudicator a ruling needs, not a ruling policy, while the live revision is compared with its
own lane twin.
