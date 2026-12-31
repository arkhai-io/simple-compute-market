---
tags: [repository, testing]
---

# Testing Strategy

This document describes this repository's tests: where each level runs, its
end-to-end lanes, the canonical compute deal they run, and the doubles they run
against. The levels, what each may prove, and the rules for writing tests are the
engineering guidance: [`test-levels.md`](../guidance/engineering/test-levels.md),
[`testing.md`](../guidance/engineering/testing.md), and the files beside them in
[`docs/guidance/engineering/`](../guidance/engineering/README.md); what a test here
must hold — its placement, its determinism, what a deal scenario proves, its
doubles, its gates and render tests — is the testing guidance under
[`docs/guidance/repository/`](../guidance/repository/README.md).
How one capability's tests divide its behaviour between the levels is that
capability's `testing.md`, beside its specification under `openspec/specs/`
([`openspec/README.md`, "Documentation placement"](../../openspec/README.md#documentation-placement)).

Read this alongside `docs/development/ARCHITECTURE.md` (system shape)
and `openspec/README.md` (documentation placement).

## Four-Level Hierarchy

The four levels and their jurisdiction are
[`test-levels.md`](../guidance/engineering/test-levels.md). Below, each level's
tests as this repository places and writes them.

### 1. Unit Tests

Where a package's unit tests sit, and the seams they take their doubles through,
are [`test-placement.md`](../guidance/repository/test-placement.md#unit-tests).

### 2. Integration Tests

What a service's and a kit library's integration tests drive, and where they sit,
are [`test-placement.md`](../guidance/repository/test-placement.md#integration-tests);
the seams they synchronize on, and the pause and step controls of the services' timer
loops, are [`deterministic-tests.md`](../guidance/repository/deterministic-tests.md).
The `e2e-tests` package's own helpers have an integration level too,
`e2e-tests/tests/integration/`, beside its unit tests and run with them: the harness
account browser's exchanges with real loopback HTTP and TLS servers, with no stack
([`test-placement.md`, "Test file layout"](../guidance/repository/test-placement.md#test-file-layout)).

A suite calls its service through the client generated from the service's API
specification, and every answer it receives, to that client or to a raw request, is held to
the specification by one check beneath both, `AnswerCheck` in `kit/signed-http`'s fixtures
([`integration-tests.md`](../guidance/engineering/integration-tests.md#every-answer-is-held-to-the-specification)).
A test in each service's unit suite holds the classes it maps by hand to their schemas, and
the generated clients' asynchronous and synchronous forms are compared once, in the build
tool's own suite.

The build tool, `tools/openapi-build`, has its unit tests and, against the real pinned
generators, oasdiff and the TypeScript compiler, its external-process integration tests;
`make test-openapi-build` runs both, and `make test` runs it. A test that needs one of
those programs skips where it cannot be had, and fails under `API_GENERATORS_REQUIRED=1`,
which `tests.yml` sets for that target. The specifications themselves are judged by the
`check · api specifications` job
([the runbook, "Code-Level Tests"](VALIDATION_RUNBOOK.md#4-code-level-tests)).

The registry's integration suite and introduction custody's store tests run on SQLite and
on PostgreSQL: each test reaching a database is parametrized over both, its PostgreSQL
variant marked `postgresql` and run against the server `ARKHAI_TEST_POSTGRES_URL` names,
skipped when the URL is unset and failing instead under `POSTGRES_REQUIRED=1`, and a case
reading what only SQLite has is marked `sqlite_only` with its reason. `make
test-registry-postgres` runs every PostgreSQL variant of both under `POSTGRES_REQUIRED=1`,
against the URL when it is set and otherwise against a disposable `postgres:16-alpine`
container it starts on a loopback port and removes
(`scripts/with-disposable-postgres.sh`), saying it skipped, or failing under the flag, when
neither a URL nor Docker is available; `make test` runs it, and the `tests.yml` matrix's
`test-registry-postgres` job runs it against a PostgreSQL service container
([buyer compute RFQs' testing, "Races on both databases"](../../openspec/specs/buyer-compute-rfqs/testing.md#races-on-both-databases)).

### 3. Smoke Tests (Deployment Validation)

**Current location:** `e2e-tests/tests/smoke/`, run as Helm test hooks
in Kubernetes (`helm/templates/tests/`, per-chart `templates/tests/`
directories).

The provisioning smoke checks carry two markers: `provisioning_readonly` for
reads of health, system status, hosts, and host connectivity, and
`provisioning_security` for authentication enforcement, which sends an
unsigned read to a protected route and expects it refused with 400
`unsupported_protocol`, so it needs no administrator credential. The
provisioning chart's test hook selects `provisioning_readonly or
provisioning_security`, and its render test holds the hook to that expression.

### 4. System Integration Tests (End-to-End)

**Current location:** `e2e-tests/tests/e2e/`. How a scenario is written is
[`system-tests.md`](../guidance/engineering/system-tests.md); what every scenario
here must hold — a complete deal per domain, the discipline each follows, the two
kinds of scenario — is [`deal-scenarios.md`](../guidance/repository/deal-scenarios.md).

Three diagrams carry the scenarios. The first, beside the rule it draws in
[`deal-scenarios.md`, "The discipline every scenario follows"](../guidance/repository/deal-scenarios.md#the-discipline-every-scenario-follows),
draws the discipline every complete-deal scenario follows, whatever its domain. The
two below apply that discipline to the compute family's canonical deal, part by part,
as the worked example, and zoom into one of those parts to show the discipline
inside a single box. Each diagram's source is the `.drawio` file named under it
in [`diagrams/`](diagrams/); the SVG beside each is its export and also opens
in draw.io.

#### The canonical compute deal

The compute family's canonical deal settles through Alkahest on the dev chain.
The pipeline's lanes deliver it through the provisioning mock profile; the
[real-provisioning lane](#the-real-provisioning-lane) delivers it through a real
KVM host. The diagram draws it part by part, from holding the loops to resuming
them. Each box is one part of the deal, its preview, advance, and measurement
folded into a sentence or two, and the tag at its right is the deal stage the
shared state records for it. The bare-metal lane runs a second deal on the freed
host before its loops resume.

![The canonical compute deal, part by part, from holding the loops to resuming them](diagrams/e2e-compute-deal.svg)

Source: [`diagrams/e2e-compute-deal.drawio`](diagrams/e2e-compute-deal.drawio).

Every stage the compute domains run identically comes from one definition, in
`e2e-tests/tests/e2e/roles/helpers/compute_deal_stages.py`. Those stages are
not named `Test*`, so pytest collects them only where a domain's scenario
module subclasses them, with an empty body, in its run order. A shared stage's
body is therefore defined once and runs in every compute lane; a stage whose
body would differ stays each domain's own, inserted between the shared ones
(VM's listing creation and claim, bare metal's publication, evidence, and
second-deal stages). What differs reaches a shared stage two ways: fixtures
every compute conftest provides under one set of names supply who is calling,
and each domain's `ComputeDealDriver`
(`e2e-tests/tests/e2e/roles/scenarios/vms/compute_deal_driver.py`,
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/compute_deal_driver.py`)
supplies supply seeding, provision terms, the settlement preview's expectations,
the settlement's dispatch, the delivery assertions, the lease view, and the
re-reservation of released supply.
Negotiation has no driver hook: a compute domain that negotiates differently is
resolved in its storefront composition.

A shared stage never depends on the mock profile. Holding a provisioning job at
a mock rule's gate, releasing it, evaluating the rule, and confirming the mock
profile are mock gates: each is a mock-lane stage of its own (`MockLaneStage`),
which only a lane delivering through the mock profile declares, between the
shared stages it surrounds. A mock driver supplies the gates through a second
part, `MockGates`, which a real driver does not implement. A stage that would
both advance the deal and touch a gate is split at the gate, so its gate-free
part stays shared: the escrow apart from arming the create gate, the advance to
`active` apart from releasing and draining the create job, the lease expiry
apart from arming the teardown gate, and teardown's completion apart from
releasing and draining the teardown job, as
[`test-doubles.md`, "Shared stages never depend on a double"](../guidance/engineering/test-doubles.md#shared-stages-never-depend-on-a-double)
requires. Settlement submits only once the
lane's last check before it has passed: the mock rule's evaluation in a mock
lane, the check of the previewed host in the real lane.

`e2e-tests/tests/unit/test_compute_deal_stages.py` checks the stage set from
source: a mock lane subclasses every stage once, in definition order, with an
empty body; the real lane runs every shared stage in that order and no mock-lane
stage; no shared stage names a mock gate or the mock test client; and every
state field has one producer that runs before any stage reads it.

A compute buyer purchase — a deal bought through the shipped buyer CLI,
`market buy` or `market bare-metal buy`, in `arkhai.payments.v1` — runs the same
stages from fulfillment onwards. Convergence to active, settlement readiness,
the lease record, the lease's ending, and teardown completion are keyed on the
deal's settlement reference, which an earlier stage writes: the Alkahest escrow,
written by the canonical deal's settlement, or the payments negotiation, written
by the purchase. Every storefront's settle wait resolves a deal by either
([settlement servicing](../../openspec/specs/settlement-servicing/spec.md)), so
settlement readiness keeps one body. Each shared stage reads the inputs it
checks from state an earlier stage wrote independently of the lease it checks:
the expected host from the Alkahest settlement preview or from the purchase
driver's declared host — the one host the scenario registered enabled for its
resource, or a real target's host — and the teardown's fulfillment from
whichever ending ran. How a lease ends is shared only among scenarios that end
the same way. The expiry stages back-date the lease, step one lease-watchdog
cycle, and advance convergence to tearing down; the Alkahest set and the VM
purchase run them. The bare-metal purchases end by the buyer's
`market bare-metal end` in a stage of their own, which ends in the state
teardown completion starts from.

The purchase's own stages are defined once, in
`e2e-tests/tests/e2e/roles/helpers/buyer_purchase_stages.py`, and declared by
each purchase module in order as the canonical deal's are. They read the payer's
balance, discover the listing and its payments option, buy through the CLI,
correlate the run's events to one paid deal, and check the payment records: the
transaction is bound to its Agreement, its receipt covers that mandate, its
snapshot names the configured payer and payee with gross equal to the
Agreement's price, and the payer's available balance, read through the payments
kit with the buyer's own token, fell by exactly the scenario's own debits. The
purchase command runs in the background from the buy on, because `market buy`
polls its settlement until delivery while fulfillment convergence is held and
later stages step it. Each domain's purchase driver
(`e2e-tests/tests/e2e/roles/scenarios/vms/purchase_driver.py`,
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/purchase_driver.py`) supplies its
command and arguments, its declared host, and its teardown.
`e2e-tests/tests/unit/test_buyer_purchase_stages.py` holds every purchase module
to the stage order.

Each compute lane runs one buyer purchase against its payments double. VM's
`e2e_vm_payment_purchase` lists a resource, host, and pool of its own, since a
listing's binding to its resource outlives the listing, and ends its lease by
expiry. Bare metal's is `e2e_bare_metal_payment_deal`, which inserts its own
re-drive and seller refund between the shared stages.

Each compute lane also runs one recurring purchase, VM's
`e2e_vm_recurring_purchase` and bare metal's `e2e_bare_metal_recurring_purchase`,
as lane-double evidence, and delivers it. A default buyer buys a recurring
on-demand option through the shipped `buy` and approves its one-rate-part
mandate; the lane's storefront configuration alone declares rate servicing for
`charged` and `returned`. The modules run the purchase stages through the buy,
the canonical deal's delivery and teardown stages with their mock gates, and
those of `e2e-tests/tests/e2e/roles/helpers/recurring_purchase_stages.py`,
reaching every instant by setting lane time: the approved mandate and the payer's
reservation; a `delivery-recovery` step once lane time holds the Agreement's
start; the site's activation of the lease, then the payments double's record of
the rate part's start, no earlier than that activation, and the deal available,
active in the storefront's lifecycle read; the per-period price, setup charge,
initial reserve and maximum end the buy's stderr shows (that the buyer prints
them before its settlement stage approves is each buyer's own test, not the
lane's); then, with lane time a minute into the first period, the buyer's own
`end`, whose payer's stop charges the started period and which the storefront
records as the deal's end with no filing; the teardown, once a `deal-servicing`
step has carried that end out at the site; the payer's balance down by exactly
one period's price; and the seller's list showing the deal `ended`. Neither
waits for the delivery deadline.

Each compute lane runs the rate rows on lane time, each on a deal of its own,
under a shipped preset with a default buyer and the lane's `charged` and
`returned` declaration, as lane-double evidence. The rows divide between the
lanes by the code on their path: each runs in the VM lane, which proves the code
the domains share, and in the bare-metal lane too where bare-metal code is on its
path — the site's report and its recovery, the physical end, the bare-metal
buyer's commands and the bare-metal storefront's refusal of a notice. The
recurring purchase is the on-demand baseline, ended by the buyer's stop. VM's
`e2e_vm_rate_servicing` and bare metal's `e2e_bare_metal_rate_servicing`,
modules under `e2e-tests/tests/e2e/roles/scenarios/<domain>/rate_servicing/`,
share its stages through the accepted money
(`e2e-tests/tests/e2e/roles/helpers/rate_servicing_stages.py`), and three of
each lane's end their deals the other three ways: funds running
out, where a payer funded one period beyond the rate part's first reservation is
stopped with cause `terms` at the funded boundary the payments double reports,
and the buyer's `delivery` read says a top-up cannot revive the deal; a spot
seller's preemption, the seller's notice held at the double as a pending stop
until the request's time plus the Agreement's seller notice, when the seller's
stop takes effect and the unstarted period is returned; and the maximum term,
where the rate part ends at the Agreement's end with `returned` and the buyer's
read names no funding stop. The baseline and those three rows reach their
instants by setting lane time through the shared lane-time helper,
[lane time](#lane-time)'s `LaneTime` — the baseline the Agreement's start and
its stop, funds running out the funded boundary, the preemption the notice's
effect, the maximum term the Agreement's end — then steps the loop that acts,
`delivery-recovery` at the start and `deal-servicing` at an end, and observes the end the storefront recorded, with
no filing, and its teardown. The
payments service's scheduler keeps a started rate part reserved ahead; the
payments double reserves further only when its reservation control is called
([Private Service Dependencies](#private-service-dependencies)), so a row setting
lane time past its deal's first reservation — funds running out and the maximum
term — first reserves the part through the Agreement's end, in a stage of its
own that only the rows declare.

Three more rows in each lane run funds running out with the payment authority out
of reach, in `test_funding_unconfirmed_exhausted.py`,
`test_funding_unconfirmed_funded.py` and `test_funding_unconfirmed_none.py` beside
the other rate rows, each on a deal from a pool of its own whose
`unconfirmed_funding_seconds` the row writes before the deal is registered. A
servicing step saves the funded instant the storefront's read verifies, and the
payments double's unavailable rule then answers no call. On a pool stating 900
seconds, lane time set to that instant plus 900 has the storefront record the end
there, cause `funding_unconfirmed` from the pool, its classification pending, and
dispatch the teardown; with the unavailable rule removed, one more step resolves
it. Where the payer funded the first reservation alone, the authority's `terms`
stop at the funded instant is recorded and governs, nothing filed; where the row
reserved the part through the Agreement's end after the storefront's read, the end
resolves as the seller's failure, and its `delivery_end(cause=payee)` filing
reaches the mediation double. On a pool stating `none`, the same outage past the
instant ends nothing, and the deal runs to its maximum term once the authority is
read again. A VM row's purchase lists its resource under its pool, so the listing's
binding names the pool; a bare-metal listing is derived from its pool. No route
reads a classification, so only the seller-failure row's filing shows the end was
pending, and the `none` row cannot tell `none` from a bound never captured. These
rows are lane-double evidence: no hosted run can make a funded instant the payment
authority cannot confirm.

The other servicing rows, in both lanes: the buyer's own stop during a spot
seller's notice, which the payments double holds as a pending stop, charging the
started period and still standing once the notice's instant passes; and a
seller's notice on an on-demand deal, as `deals preempt` sends it, refused by the
storefront, whose refusal names `delivery_end`, before the buyer's own stop;
and the baseline's setup variant, ended by the buyer's stop with the setup charge
kept for the seller. In the VM lane alone: the maximum term after a late start,
the site activating past the Agreement's start inside the delivery deadline, so
the Agreement's end falls inside a period of the late part and is returned; and
non-delivery past the delivery deadline in three rows — undelivered, its create
job held at its gate; activated with no billing start sent; and activated and
billed but never available — each filed by the storefront with
`delivered: false` for the Agreement's start and ruled through the mediation
double, returning the setup charge where the option prices one and what the rate
part earned.

A setup row runs on a lane option whose clause prices a setup amount
(`SETUP_AMOUNT` in `rate_servicing_stages.py`), its mandate a once part of the
setup charge beside the rate part. Each lane's storefront admits the option
through its lane configuration, `setup = true` beside `charged` and `returned`
in `storefront.bob.lane.toml` and the bare-metal `storefront.dev.toml`, a lane
fixture as the treatments' declaration is, and every other row's option prices
none. The setup rows are the baseline's setup variant, in both lanes, and in the
VM lane the undelivered row, the never-available row whose billing started, and
two rate disputes, the penalty above every holding and the setup charge alone
held.

Each compute lane also runs the buyer watchdog's delivered-deal cases, VM's
`e2e_vm_rate_watchdog` and bare metal's `e2e_bare_metal_rate_watchdog`, one
module each under `e2e-tests/tests/e2e/roles/scenarios/<domain>/rate_watchdog/`,
on one delivered rate deal that shares the recurring purchase's stages through
the rate part's start (`e2e-tests/tests/e2e/roles/helpers/rate_watchdog_stages.py`).
The cases run in the one order a deal allows, since once the watchdog journals
its stop the buyer's read shows `stopped`. The buyer's `buy --watchdog` waits for
delivery parked at its wait clock's gate while delivery is stepped; released, the
same command finds the deal available and enters its watchdog, its probe built
for the endpoint the storefront disclosed, and the buyer's read shows
`monitored`. An interrupt at the gate ends the command, and once lane time passes
its last probe's staleness bound the read shows `unmonitored`, with no stop sent.
`buy --from` resumes the run, and the read shows `monitored`. Then, with the
storefront's loops paused, the probe answers unreachable for the threshold of
stepped intervals, the watchdog sends one payer stop, which the payments double
accepts, its events for the transaction the storefront's `start` and that stop
with nothing between, and `buy` exits `stopped`. The storefront acts on the
buyer's hint through its API while its loops are paused, recording the payer's
end with no filing, and a `deal-servicing` step shows the teardown begun. These
cases run the shipped
`buy`, its resume and the buyer's read in the harness's process, through the
`market` app's own entry under Typer's `CliRunner`
(`e2e-tests/tests/e2e/roles/helpers/in_process_buyer.py`), where every other
scenario runs `market` as a subprocess: mock provisioning's endpoint reaches no
machine, and the watchdog paces its probes on a monotonic clock no lane control
moves. So the harness replaces each buyer CLI's `watchdog_probe` factory with a
probe it programs, reachable or not, and its `wait_clock` factory with a clock
whose `now` is lane time and whose sleeps park at a gate a stage releases one
interval at a time, which paces every wait `buy` makes. The factories are
replaced in the harness's process, so nothing test-only ships with the CLI.

The recurring purchase's buyer end and the rate rows' endings assert on the
payments snapshot through one assertion per output in
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py`, which names the fields
it compares exactly, by relation, or not at all; the
[live verification](#live-verification) scenarios share them.

Each compute lane also runs disputes on running rate deals, VM's
`e2e_vm_rate_dispute` and bare metal's `e2e_bare_metal_rate_dispute`, modules under
`e2e-tests/tests/e2e/roles/scenarios/<domain>/rate_dispute/`, each on a rate deal
of its own sharing the recurring purchase's stages through its accepted money
(`e2e-tests/tests/e2e/roles/helpers/rate_dispute_stages.py`); each bare-metal
module is the twin of the VM module of the same name, on the same stages. A
mediation-double rule ruling as the authority rules mechanically carries the
basis, delivery end and effects the producer's published trace for the row's
state gives; one ruling a contested case, those the authority documents for its
`contested-payer-end` adjudicator, on basis `adjudicator`; and an operator decision
the ruling the row has the authority's operator make. Two rows run with lane time a minute into the second period, so
the first period's earnings are held. In the seller's filing the storefront's
administrator ends delivery as a failure, and the storefront files `delivery_end`
as the payee; a
mediation-double rule rules it as the dispute authority documents a mechanical
ruling — a delivery end, a `stop` returning its period, whose reversal of the
earnings since the end follows it, and the premature-stop `penalty`, with no
`reverse` of its own. In the buyer's contested case the buyer files through the
mediation kit's dispute adapter in the harness, the storefront contests, and the
adjudicator's programmed ruling gives a `stop` returning its period and a `reverse`.
Each reads
the dispute authority's signed record and the payments snapshot and asserts on
both through its row's assertion in the same module, and shows the storefront
recording the authority's stop as an end classified `ruling` with no filing of its
own, the payer's returns, the teardown and, once the case closes, the seller's
list reading the deal `ended` with no open extension.

The other dispute rows, in both lanes: the buyer's end with the payment authority
unreachable (`test_buyer_end_unreachable.py`), the buyer's `end
--end-now-regardless` keeping the storefront's signed receipt, its stop landing
once under one key and its `delivery_end(cause=payer)` filed once, billing
running until the stop lands; the site's end of a lease the storefront has not
heard of (`test_site_end_unheard.py`), the site's report held by event delivery
while the buyer's `end --end-now-regardless` files its case, then one
event-delivery step and one servicing step recording the site's earlier end and
filing the payee's revision, ruled from the producer's
`payee-revision-after-payee-signed-ruling` trace with the Agreement's first
penalty, and the teardown proving the release apart from the cases; a seller that
never files (`test_seller_never_files.py`), its storefront's loops held from the
rate part's start until the remedy is shown: the buyer's stop and its case, filed
through the mediation kit's dispute adapter and ruled by an operator decision,
are the whole remedy; and a contested case carrying both parties' evidence
(`test_contested_evidence.py`), the buyer's watchdog observation, the
payments-signed snapshot of its stop and the storefront's `available` record all in
the case record, ruled as the adjudicator rules a part its payer has stopped, with a
`reverse` and no `stop`. In the VM lane alone: a
lost filing answer (`test_lost_filing_answer.py`), the seller's list naming it
`filing_unanswered` until a servicing step adopts the case the authority's record
holds; a held ruling's resend (`test_held_ruling_resend.py`), payments' answer
to the authority's stop dropped and the ruling completed once; earlier evidence
after a filed end (`test_earlier_evidence.py`), on a spot deal, the site's end
held unheard while the seller's later filing is ruled and closed, then revised
as the producer's `payee-revision-after-payee-ruling` trace rules; a spot
seller's emergency filing (`test_spot_seller_filing.py`), ruled with no penalty,
as a spot option states none; the penalty's cap, the penalty above every holding
(`test_penalty_above_holdings.py`) and the setup charge alone held
(`test_setup_alone_held.py`), on the setup-priced option; and a case over a rate
part already paid out (`test_paid_out_case.py`), the filing accepted with the
part `not_held`, `paid_out`, and no money moved. Where no published trace rules
an effect in the state a row reaches, the row's netted amounts are the mediation
double's execution of the programmed effects. [Live verification](#live-verification)
has qualified two of them against the dispute authority: the penalty on a delivered
deal's setup charge, by the setup charge alone held, and the reversal the payee's
revision makes on a part the payer stopped first, by the site's end of an unheard
lease. The reversal past the surrender, in the buyer's end with the payment authority
unreachable, and one penalty taking both parts, in the penalty above every holding,
are unqualified
([test-compatibility's companion, "The in-lane mediation double"](../../openspec/specs/test-compatibility/architecture.md#the-in-lane-mediation-double)).

The rate rows, the watchdog cases and the rate-deal disputes are Compose-lane
evidence against the lane doubles, labelled lane-double evidence, never live
evidence: they set injected lane time and call the doubles' controls, so off a
Compose lane's injected lane time and doubles they are blocked skips.
`e2e-tests/tests/unit/test_recurring_purchase_stages.py` holds the recurring
purchases, the rate rows and the watchdog modules to their stage orders, and a
row setting lane time past its part's first reservation to reserving first.

Settlement by introduction is defined once the same way, in
`e2e-tests/tests/e2e/roles/helpers/introduction_stages.py`: disclosure of the
retention window before any contact is given, backed and unbacked supply
discovered together under one rate bound, the reveal into the buyer's own sink,
and seller-side delivery read back from the lane's Mailpit. VM's
`e2e_vm_introduction` and bare metal's `e2e_bare_metal_unbacked_introduction`
subclass those stages in order and insert their own between them; each
domain's `IntroductionDriver`
(`e2e-tests/tests/e2e/roles/scenarios/vms/introduction_driver.py`,
`e2e-tests/tests/e2e/roles/scenarios/bare_metal/introduction_driver.py`) seeds
the supply and speaks its CLI verbs, and only stages write the shared
`IntroductionState`. `e2e-tests/tests/unit/test_introduction_stages.py` holds
each domain to the shared stages and fields.

#### One part, zoomed in

Settle has the fullest shape of any part, so it is the one drawn open, as a
mock lane runs it. It previews twice, through the storefront's evaluate-settle
and, in a mock-lane stage, the provisioning service's evaluate-job, advances
with one settle call, and measures a fulfillment dispatched and not yet
converged. The real lane previews the same settlement and checks, in place of
evaluate-job, that the previewed host is its target. What the part reads from
and writes to the shared deal state is what ties it to the parts before and
after: `require_state` on the escrow, listing, negotiation, and the passed
preflight on the way in, and the placed host and fulfillment ids on the way
out, the latter read next by the deliver part. Every other box in the deal
diagram opens the same way, with its own previews, advance, and measurement.

![One part of the compute deal, settle, zoomed in: its two previews, one advance, and measurement](diagrams/e2e-settle-zoom.svg)

Source: [`diagrams/e2e-settle-zoom.drawio`](diagrams/e2e-settle-zoom.drawio).

The pipeline runs one lane per market domain, each as its own job, so each
failure's logs stand alone and one domain's failure never hides another's
evidence. The native Ansible gate is a pipeline job beside the lanes, not a
lane, since it composes no stack
([`ansible-gates.md`](../guidance/repository/ansible-gates.md#syntax-and-native-checks)). Each lane builds only the images its stack runs
(`make build-e2e-<lane>`) and brings up only its own services, as a compose
project of its own:

- **VM lane** (`make -C e2e-tests test-e2e-vm`): Bob's and Alice's storefronts
  and provisioning authorities, the two VM registries, and the dev chain. After
  the canonical deal and a buyer's surrender, its typed-client deal runs two
  deals on the freed capacity: one whose Agreement starts later, committed at
  settlement and dispatched only by a step of the storefront's
  `delivery-recovery` loop once its start is reached, and one whose lapsed hold
  leaves its settlement placement no
  capacity, which ends as the seller's failure with nothing dispatched. Its
  `e2e_vm_activation_lapse` commits a hosted deal starting later and, its
  storefront's loops held so nothing is dispatched, sets lane time to the lease's
  activation deadline, where one stepped lease-watchdog cycle has the site reclaim
  the lease and report the lapse, which reaches the storefront as the deal's end
  and is filed once.
- **Bare-metal lane** (`make -C e2e-tests test-e2e-bare-metal`): one site
  trusting the bare-metal storefront, a bare-metal registry, and the dev chain.
  Its publication scenario declares pools and whole-host capacity through the
  site's operator clients, steps publication, and follows one listing through
  discovery, withdrawal, and reinstatement at the registry. Its mock-provisioned
  deal runs the canonical compute deal for one whole host, stage for stage with
  VM's, stepping the storefront's `delivery-recovery` cycle after dispatch and
  after readiness, as a restart would; then a second deal on the freed host
  whose buyer teardown, sent twice, returns one operation and releases capacity
  once; then a third whose machine is taken before settlement, which ends as
  the seller's failure with nothing reserved. Its separate
  `e2e_bare_metal_payment_deal` scenario is the lane's
  [buyer purchase](#the-canonical-compute-deal): a wallet-free profiled buyer
  buys one fixed-term USD/6 purchase through `market bare-metal buy` on the
  shared purchase stages, then receipt-gated mock access, readiness read through
  the storefront's settle wait on the negotiation, same-transaction and
  same-fulfillment re-drive through the canonical lifecycle `commit`, the
  buyer's `market bare-metal end`, then the seller's separate refund of the
  still-held payment and restored whole-host capacity. Unless the last stage
  recorded the deal ended, the module's cleanup opens any mock gate still
  closed, finds the purchase in the buyer's run log, refunds it if the log
  records the payment approved — retrying for a bounded time while the seller
  has not yet verified it or a service is unavailable — then releases a host it
  finds after the refund, reporting one it cannot read or tear down; a refund
  that still fails fails the run with the negotiation and transaction for an
  operator. Each cleanup step is attempted even after an earlier one fails, and
  the module's holds are released last.
  It settles against the lane's payments double; no real SSH claim is made. Its `e2e_bare_metal_unbacked_introduction` scenario is the compute
  family's introduction scenario on bare metal: the site's operator declares a
  whole machine in a capacity-backed pool naming its host, one in an unbacked
  pool naming none, each at an asking rate, and one in a backed pool stating no
  rate, and a storefront pool override offers the unbacked pool by
  introduction alone. A rate-bounded `market bare-metal list` returns the backed
  and unbacked listings together and leaves out the rateless one, a
  `capacity_backing=unbacked` query returns only the unbacked one, and the
  unbacked listing publishes `capacity_backing: unbacked`, no host fields, no
  `access_methods`, and only `contact-exchange.v1`. The buyer reveals the
  introduction through the CLI into its own file sink, the storefront mails the
  buyer's contact to the seller through the lane's Mailpit, and the deal's
  fulfillment status route answers 404. Its `e2e_bare_metal_introduction`
  scenario discloses the retention window before commitment, reveals
  introductions through the production buyer transport, and ends with the
  operator's deletion of one. No stage waits for the window to pass: the held
  retention sweep is proven where its clock can be driven, by the storefronts'
  integration tests (`domains/bare_metal/storefront/tests/test_http_introductions.py`,
  `domains/vms/storefront/tests/integration/test_introduction_retention.py`).
- **API-credit lane** (`make -C e2e-tests test-e2e-apicredits`): the credits
  registry, service, storefront, and gated sample app, a compute-schema registry
  of the lane's own that the credits deal's discovery is routed away from, and
  the dev chain. The lane's overlay (`compose.apicredits-lane.yml`) runs the
  sample app with no verify cache, so every request re-verifies its key and a
  top-up is visible to the next request; the cache's own behaviour, including no
  service call on a key known to be exhausted, is proven by the middleware
  conformance trace.

Each lane also runs the payments double and the mediation double
(`compose.payments-double.yml`): its payment storefront — Bob, the bare-metal
storefront, the credits storefront — settles against the first, and the lane's
registries recommend the second as the dispute authority every payment deal
names; see [Private Service Dependencies](#private-service-dependencies). The
VM lane also runs six dispute controls scenarios, each on its own deal, that
program both doubles through their controls
([`e2e-tests/README.md`, "VM dispute controls"](../../e2e-tests/README.md#vm-dispute-controls)),
and runs the account lane double, through which its account-login scenario,
`e2e_account_login`, signs a buyer in ([Private Service Dependencies](#private-service-dependencies)).
What a lane target names, and where every value its stack reads comes from, is
[`compose-stacks.md`](../guidance/repository/compose-stacks.md#a-lane-target-names-only-its-files-its-project-and-its-mode).

The compute lanes' provisioning services run their mock profile because the
run selects it: `PROVISIONING_MODE` (`mock` or `real`, default `mock`) is
checked and exported to Compose by each lane target in `e2e-tests/Makefile`, and
each overlay places it last in the provisioning service's profiles
(`docker,<site>,${PROVISIONING_MODE:-mock}`); no storefront reads it. Under the `mock` profile each compute adapter
runs its jobs through a mock executor of its own, resolved by the same
`(offering_mode, action)` table as its real one, and the playbook output the
mock returns is parsed by the adapter's real result path. The rule and gate
mechanism is shared
(`provisioning/compute/src/compute_provisioning/jobs/executor_mock.py`); each
adapter mounts its rules and job dry run under its own prefix, VM's at
`/test/mock-rules` and `/test/evaluate-job` and bare metal's at
`/test/bare-metal/mock-rules` and `/test/bare-metal/evaluate-job`, beside the
shared `/test/jobs/*` routes. None of them is mounted outside the mock profile.
What a mock prints by default is
[`lane-doubles.md`, "A mock's default output"](../guidance/repository/lane-doubles.md#a-mocks-default-output).

`make -C e2e-tests test-e2e` runs the three in turn, taking each stack down
before the next, because every stack names its chain container `anvil` and
publishes fixed host ports.

Pre-review validation also runs the scenarios the default Helm charts can serve
(`HELM_SCENARIOS` in `scripts/validate_slice.py`) against a Helm release, in the
change's own namespace
([`market-change-workflow`'s "The change's namespace"](../../openspec/specs/market-change-workflow/README.md#the-changes-namespace)).
They run as a pod inside that
namespace, the e2e-tests chart's `<release>-e2e-tests-e2e-scenarios` Helm test
hook, rendered when `scenarios.markers` is set: it runs the change's own
`e2e-tests` image with the release's `<release>-helm-profile` ConfigMap under the
`helm` profile and the e2e-tests chart's own `e2e-tests` profile over it, the deal test
pod's environment and mounts, and reaches every service by
its in-cluster name, as a lane's scenarios do on their compose network, so no local
port is involved. Validation runs it alone (`helm test --filter name=<pod>`) and
counts it as passed only on the pod's own exit status of 0, since `helm test`
passes when its filter matches no test. A scenario on that list reads only what the
`e2e-tests` image copies — `src`, `tests`, `config`, `conftest.py`, and
`settings.toml` — never a file from the checkout. Every other pipeline scenario is
reported as not run against Helm.

After the scenario pod, validation runs every storefront payments-check test pod
the release's hooks render (`helm get hooks`, each pod named
`<release>-…-payments-check`), then every mediation-check test pod
(`<release>-…-mediation-check`), then every smoke test pod
(`<release>-…-smoke-test`), each as its own step and likewise counted as
passed only on its own exit status of 0; a pod with no exit status is stopped.
Each pod's log is kept as evidence beside the scenario pod's, and a release
that renders no check pod of a kind is warned, never passed. The payments-check
pod runs the storefront's `check-payments` against the release's payments
double, so it shows the storefront's CA mount, derived `ca_bundle_path`, overlay
key and service URL working together. The mediation-check pod runs the VM
storefront's `check-mediation --origin` against the release's mediation double,
so it shows the dispute credential copied into the runtime overlay, its
rewritten `ca_bundle_path`, the Service name and the token working together, and
the double holding the rule system the release's registry recommends, which the
storefront's options name; it asserts nothing about the listing it reads. The smoke
test pods, one each for the registry, the storefront and the provisioning service, run
the smoke tests ([Smoke Tests](#3-smoke-tests-deployment-validation)), which no
pipeline lane selects; the provisioning pod has no administrator credential here, so
its `provisioning_readonly` cases skip. The release serves no payment or dispute
scenario.

A mock-provisioned deal proves the services compose into a working deal, not
that a real resource was delivered. Bare metal's release-qualified deal
(`e2e_bare_metal_deal`) needs a real whole host to grant and revoke access on,
which the pipeline never has, so no lane selects it: real access and its
revocation remain a separate protected lane's evidence. It uses the shared
SSH helper with the operator's read-only known-hosts file; each access probe is
one fresh process, and only public-key authentication refusal proves revocation.
Transport failure is an unsuccessful observation. VM's real delivery is
proven the same way, outside every lane, by
[the real-provisioning lane](#the-real-provisioning-lane).

The VM multi-registry scenario seeds Bob's and Alice's separate provisioning
authorities through typed administration clients and refreshes both site
projections before listing creation. It checks Bob's publication to two
registries, Alice's publication to one, production buyer discovery retaining
one record per independent registry authority, ordinary discovery with an
unavailable endpoint, and independent negotiations. Registry footprint checks
use the typed registry client; the scenario does not establish that multiple
storefronts can share a site authority. Resource-query and explain preparation
have separate fail-closed behavior.

`make run-e2e` dispatches the lanes in GitHub Actions on the current branch
through an authenticated `gh` CLI, and `make fetch-e2e-logs` waits for the run and
downloads its diagnostics
([`e2e-tests/README.md`, "End-to-end lanes"](../../e2e-tests/README.md#end-to-end-lanes)
gives the steps). Without `E2E_RUN_ID`, `make fetch-e2e-logs` selects the newest
run on the current branch whose head commit is local `HEAD` (or `E2E_COMMIT`),
among the 100 most recent workflow runs, and waits up to three minutes for a
just-dispatched run to be listed. Matching the commit is what makes it safe
straight after `make run-e2e`: the new run may not be listed yet, and the branch's
previous run tested a different commit. `E2E_COMMIT` may be a short ID or a ref.
With `E2E_AFTER_RUN` naming a run ID, it takes only a later run, so a commit's
earlier run is not taken while its new one is still unlisted. Logs live under `.artifacts/e2e-logs/<run-id>/`:
`actions.log`, `e2e-vm-logs/compose-logs.txt`,
`e2e-bare-metal-logs/compose-logs.txt`, and
`e2e-apicredits-logs/compose-logs.txt`. `E2E_LOG_DIR` overrides the root
directory.
Each successful fetch also creates `<run-id>.zip` beside the run directory,
containing that directory and its logs. Repeated fetches replace the ZIP.
An unavailable artifact is reported without discarding other logs. A successful
fetch means diagnostics were retrieved; it does not mean the tests passed.
With `COMMIT=<commit>`, as validation's pipeline evidence kind collects it, the
fetch keeps the commit's run as that commit's evidence instead: the same logs and a
`summary.json` naming the run and its conclusion under
`.artifacts/evidence/<commit>/pipeline/<attempt>/`, the attempt named by the UTC
time it started, with no ZIP; it then fails unless the run concluded `success`.

#### Lane time

Every party of a lane perceives one time, which the scenario sets: the
storefronts, the provisioning services and the sites they host, the registries,
the API-credits service and the site ledger it hosts, the sample app and the
metering middleware it hosts, the lane doubles, the chain, the buyer and the
harness's own signing clients. Each service's time source is configuration
(`[Time] source`, `time.source` or `TIME_SOURCE`, `"wall"` by default), and every
Compose lane states `"injected"` for each of its parties in configuration only the
lanes load: the registries' lane profile (`dev-env/registry/config-payments-lane.env`),
the provisioning services' (`dev-env/provisioning/config-lane-time.yml`, layered
through `ACTIVE_PROFILES`), the credits service's
(`dev-env/apicredits/config-lane-time.yml`, layered the same way), each storefront's
lane configuration (`storefront.*.lane.toml`, and the bare-metal lane's
`storefront.dev.toml`), and the environment of the services configured by it — the
sample app and the doubles — in the lanes' own overlays. A local run
outside the lanes stays on wall time, as does the local Helm release.

The lane's runner profile (`e2e-tests/config/config-<lane>-lane.yml`, its
`lane_time` section) names the run's mode and every party, each with what reaches
it: its typed client and administrator credential, a double's or the sample app's
control token, the chain's RPC endpoint, and the buyer's lane-time file. The
session fixture `lane_time` (`e2e-tests/tests/e2e/roles/helpers/lane_time.py`)
fails the setup naming a party it cannot reach. In an injected run it installs an
injected source in the harness's own process, so every client the harness builds
signs at lane time, and sets every party to the wall instant of the session's
start, or to the latest instant a party already holds when a run before it on
the same stack left lane time ahead. It reads first the parties it reaches with
no signed timestamp — the registries' administrator route, the controls, the
chain and the buyer's file, which every set moves too — and moves its own source
to the latest instant they hold before any signed status read, so a stack left
ahead past the signing skew neither refuses its requests nor has its answers
refused. A signed service still more than the skew from that instant holds no
instant the start can read: the start's set moves one restarted behind the rest
forward, and one a run stopped partway through a set left ahead refuses it, and
the start fails naming it. `LaneTime.set(T)` moves, in order, the
harness's source, each service through its typed client's `set_time`, the
doubles and the sample app through `lane-double-controls`' client, the chain
(its block time frozen with `anvil_setBlockTimestampInterval(0)`, then
`evm_setNextBlockTimestamp` and a mined block, so every block until the next set
carries T), and the buyer's file through the time component's writer, then
reads every party's status and fails naming any not at T, a status with no time
section among them. Lane time only moves forward and is never reset: a module
continues from the instant the one before left, and a set earlier than the
harness's instant fails naming both instants. The buyer, started afresh for each
stage, reads its time from that file on every read, as the `[time]` table of the
configuration the harness generates for it names; a buyer run in the harness's
process — the watchdog cases', and each lane's rate-dispute row's whose buyer
watches its deal — has no `[time]` table and reads the harness's own source.

A run is on injected or wall time throughout, and the session reads the status of
every party its profile names and fails naming one on the other. The local Helm
release's validation names its storefront, provisioning service and registry, on
wall time (not the doubles, whose control token no Secret its pods mount carries):
`helm/local-values.yaml` states a `lane_time` section under `e2e-tests.config`,
which the e2e-tests chart passes through whole as the `e2e-tests` profile its deal
and scenarios pods layer, its parties keyed by name. A party field written
`<field>_setting` names the setting the harness reads its value from, in any
profile: each party's URL and pins are named by the shared `helm` profile's
settings the chart derives (`url_setting: seller.api_url`, for one), and, that
profile being a ConfigMap, each credential by the key of the `e2e-secret` profile
that holds it (`admin_credential_setting: seller.admin_credential`). A run whose
profile has no `lane_time` section, a hosted target's, reads no status and has no
lane time. A stage reaches an instant through `LaneTime.reach`: an injected run
sets lane time there; a wall run — the real-provisioning lane, a run against hosted
authorities, or the local Helm release — waits, bounded, only for an instant the
scenario's own data fixes, such as the Agreement's start or that start plus an
offset the scenario chose (`reach_agreement_instant` in `compute_deal_stages.py`,
and `reach_lane_instant` in `recurring_purchase_stages.py` with
`fixed_by_agreement`), as the live buyer's stop waits a minute into its deal's
first period, or for one an authority recorded, in a signed record the stage read,
as the effect of the scenario's own request (`recorded_by_authority`), such as a
preemption's effective instant or the funded boundary. A wall run also polls a live
producer for an effect of the scenario's own request, bounded by the producer's own
schedule plus the run's poll bound, as the live dispute scenarios wait for the
payments authority to hold the first period's earnings through that period's end
and the poll bound after it. A stage needing any other instant is a blocked skip
naming the wall-time target, or that the run has no lane time where its profile
names none. The
hold-passed dispute module is the one that sets lane time days ahead, past a once
part's hold.

#### Live verification

The live verification scenarios are external-topology scenarios in the live
verification form
([`system-tests.md`, "Locally verifiable and external-topology scenarios"](../guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)):
each extends a lane row, runs its shared stages against a hosted authority on wall
time until the input its lane twin gives the double, gives the live authority that
input through the same client code, polls the authority's signed output, bounded,
and asserts on it through the lane twin's shared assertion in
`e2e-tests/tests/e2e/roles/helpers/producer_assertions.py`; a different output fails
the observation, and no stage runs after it. They run on mock provisioning, since they
prove the payment and dispute authorities, not delivery. Which lane rows have a live
twin, and why the rest do not, is
[test-compatibility's companion, "Payment evidence ownership"](../../openspec/specs/test-compatibility/architecture.md#payment-evidence-ownership).

| Marker | Modules, under `e2e-tests/tests/e2e/roles/scenarios/` | What they observe |
|---|---|---|
| `e2e_vm_live_rate_servicing` | six in `vms/live/` | the payment authority's buyer's stop, funds running out, spot preemption, term end, buyer's stop during a spot notice, and term end after a late start |
| `e2e_vm_live_dispute` | eight in `vms/live/` | the dispute authority's mechanical rulings — the seller's filing, the payee's revision, a deal never delivered, the setup charge alone held, and the site's end before the buyer's case — its adjudicator's rulings of the buyer's contested case and of the contested case carrying both parties' evidence, and its dismissal of a case over a paid-out part |
| `e2e_bare_metal_live_rate_servicing` | two in `bare_metal/live/` | the payment authority's stop by the bare-metal buyer on a setup-priced on-demand deal, and a spot preemption by the bare-metal storefront's notice |

The compute domains share the scenarios' stages and prerequisites, in
`e2e-tests/tests/e2e/roles/helpers/live_stages.py`; each domain's module adds its
listing and purchase stages, and its conftest the buyer, purchase driver and cleanup. A
stage finds the rate part by the deal's terms, after a setup part where the option
prices one.

A ruling is the authority's own, made under the rule system the deal names. Before its
holds and anything it buys, each dispute module reads the rule system the buyer's
registry recommends and the authority's public description, and is a blocked skip naming
the requirement unless the authority holds that rule system with what the module needs:
the mechanical rules, with revisions for the two modules that file one, or the
`contested-payer-end` adjudicator, which exists only in the authority's test and mock
modes and stands in for the person who rules a contested case in production. Once the
deal is bought, an Agreement naming another rule system, or none, fails the module, so no
run passes on the authority's default. A contested case ruled on another basis, an
operator's among them, fails its observation.

Two bounds of the revisions: the earlier-evidence module's spot option states no
premature-stop penalty, and in the site's end before the buyer's case the revision takes
the Agreement's first, so that the authority takes the penalty at most once across two
payee rulings rests on the producer's `payee-revision-after-payee-ruling` trace and on
the shared assertion's unit cases with a penalty
(`e2e-tests/tests/unit/test_producer_dispute_assertions.py`), not on a system-level run.

The account login's is `e2e_account_login_live`, in
`e2e-tests/tests/e2e/roles/scenarios/account/`, outside `vms/`, which extends the VM
lane's `e2e_account_login` against the hosted account service. It runs no registry
stage and buys nothing: a registry's admission of a certificate is the market's own
code, which the lane proves, and whether a deployment's registry pins the right key is
that deployment's configuration. Through the stages the two share, in the twin's order
(`e2e-tests/tests/e2e/roles/helpers/account_login_stages.py`), it observes four
outputs of the account service. The code-grant login and the device-grant login each
hold the account-bound profile and the exact sign-in grant certificate, read from the
cache that login wrote, to the shared login assertion: `typ`, `alg`, `iss`, `aud` and
`sub` compared exactly, `cnf.jkt` and `exp − iat` by relation, `kid`, `jti` and
`client_id` ignored, and the certificate verifying under the issuer entry the
deployment's registries pin. Rotation, on the code-grant login's session, stores a new
refresh token, refreshes again with it, and, once the reuse grace and the clock bound
the topology states have passed after the `iat` of the rotating refresh's certificate,
shows the superseded token and then the session's current token refused
`invalid_grant`. Logout, on the device-grant login's session, which no reuse probe has
touched, shows its revoked token refused. The fifth observation has no twin, since no
lane has a double of the hosted web client: a version 3 request that client signed for
the test account verifies offline under exactly the CLI's written-back principal, with
no `account`, and the authority the run names answered it with a signed 2xx, which the
topology pairs with it. The module approves no login: the topology's approval policy
signs the test account in for a dedicated test client by both grants, and a login it
does not approve within the run's bound is a blocked skip naming that policy. Its
evidence is the coordinator's sanitized summary, linked from
[`ROADMAP.md`, Goal 9](ROADMAP.md#goal-9--let-buyers-request-compute-and-be-introduced-to-sellers-who-can-supply-it).

Their markers are in no lane: the pipeline proves their lane twins, and a deployment
runs them through `make -C e2e-tests test-module` against a topology it prepares.
Each module's topology requirements are prose beside its description in
[`e2e-tests/README.md`, "Live verification"](../../e2e-tests/README.md#live-verification),
naming no infrastructure and stated per compute domain: what it proves, its
provisioning mode, the authorities and their modes, its accounts and starting balances,
the rule system its deals name, the run settings
it reads, and the cleanup and balance reset its caller owes between runs. A mode
gets a scenario of its own only where it makes the authority run different code, so
the payments service's live and test payout delays share one. A requirement the
harness can read is checked before a module buys anything, and one only the deal
shows where the deal shows it; each unmet requirement is a blocked skip naming it,
leaving the observations needing it unproven. Each module labels its evidence live
with its provenance. A live run uses whatever revision of this repository the
deployment puts in the development environment, a branch's included, one revision
across the deployed services, the `market` under test, installed from that revision's
wheels, and anything a hosted party generates from its kits; it is labelled as the
run's source revision, and no release candidate is named. The coordinator that deployed
the topology and ran the modules supplies a sanitized summary, each observation made,
failed or unproven, with raw logs and records kept in its own storage
([`qualification-evidence.md`, "A change that gates on live evidence"](../guidance/repository/qualification-evidence.md#a-change-that-gates-on-live-evidence));
the summaries of the per-period scenarios are linked from
[`ROADMAP.md`, Goal 8](ROADMAP.md#goal-8--sell-compute-by-the-period-until-either-party-stops).

#### Release-image mode

A locally verifiable scenario also runs on a release candidate's images, as part of
the deployment's release validation, which runs every lane this way. Images do not
rebuild to the same digest, so a lane that built its own release images would test
other bytes. With `RELEASE_IMAGES=1` and `IMAGE_SUFFIX=-<rev9>`, a lane target runs the
release images `make -C e2e-tests pull-release-images` pulled and tagged
`arkhai:<local><IMAGE_SUFFIX>`, and builds only the wheels, dev-env, the test image and
its non-release images. Each lane's Compose files name a release image
`arkhai:<local>${IMAGE_SUFFIX:-}`, so one set of files serves both modes; in the
pipeline's build mode the suffix is empty and they name the bare tags. In this mode a
lane target, through `scripts/release_images.py`:

1. **checks**, before it tears down or builds anything, that each declared release image
   its Compose files run is present under the suffix, naming every missing one; it
   refuses an empty suffix, and a release image its Compose files run bare, which would
   run whatever holds the bare tag;
2. builds, then brings the stack up;
3. **records**, once the stack is up, each release image its running containers run in
   `.artifacts/e2e-release-images-<lane>.json`, by published name and manifest digest,
   read from the image's repo digest from a registry (one in the local `arkhai`
   repository names no registry and is not counted). It writes no record, and fails
   the lane, for an image with no such repo digest or two different ones, for a release
   image its Compose files run that no running container runs, and for a lane running
   none of the release candidate's images;
4. runs its scenarios.

Each lane records only the release images it runs; no lane runs
`frp-grant-admission`, which only the deployment's live tests run. The recorded value is
the image's own manifest digest under a registry's name, which shows neither a pull nor
that the registry holds it: the deployer's comparison of the records with the
manifest digests the build's inventory names is what ties a lane to the release
candidate
([the release handbook, "Running the lanes on a release candidate's images"](../release-handbook.md#running-the-lanes-on-a-release-candidates-images)).
What a lane target names in this mode is
[`compose-stacks.md`](../guidance/repository/compose-stacks.md#a-lane-target-names-only-its-files-its-project-and-its-mode).

#### The real-provisioning lane

`e2e_vm_real_provisioning`
(`e2e-tests/tests/e2e/roles/scenarios/vms/test_real_provisioning_deal.py`) runs
the canonical compute deal against a provisioning service outside its mock
profile and a real KVM host, and proves what a mock-provisioned deal cannot: the
service's VM execution is not mocked; the create and teardown jobs ran on the
target host and succeeded; the buyer, with a key generated for the run and
negotiated in the deal, reaches the guest at the delivered access as the
delivered user and finds the negotiated vCPUs, memory within a stated tolerance,
and at least the negotiated disk; an unrelated key is refused for that user; and
once the lease expires and its capacity is released, a VM list job on the host
no longer names the guest and the delivered access no longer connects. It claims
nothing about the guest's other credentials, which a batch-mode SSH client never
tries. The guest's host key is trusted on first use for the run only, and a
later connection presenting another fails the run. Direct access uses forwarded
guest ports; relay access checks the relay address and the reservation's leased
port against the delivered endpoint. Released holdings retain their grant expiry;
the scenario does not require immediate port reuse during quarantine.

It is in no lane, because the pipeline has no host to provision on. It runs from
an operator's machine against a deployed stack's forwarded services, signing as
the `local` profile's principals, with `ACTIVE_PROFILES=local,real-provisioning-target`:
[`e2e-tests/README.md`](../../e2e-tests/README.md#real-provisioning-target-and-vm-lane) gives the
steps, and [`VALIDATION_RUNBOOK.md`](VALIDATION_RUNBOOK.md#21-provide-real-compute-hosts)
the operator procedure around them. Its target is the `REAL_PROVISIONING_TARGET` section
of `config-real-provisioning-target.yml`, which an environment owner renders into
`e2e-tests/config/` beside the committed example, `config-real-provisioning-target.yml.example`,
and which Git ignores.
`e2e-tests/src/e2e_harness/real_provisioning_target.py` validates it before anything else.
Version 2 describes at most one host per domain, each with a connection,
access and sellable capacity. A VM host adds a listing shape fitting twice within
capacity; a bare-metal host adds its physical identity and verified SSH public
host key. Direct access names a public host, while relay access names only its
relay identifier. Unknown or foreign fields fail by name; version 1 is refused
with conversion instructions. A relayed run requires an enabled relay with a
configured token and active grant key before taking holds or registering supply.
The target contains no private key or relay secret.
A VM host may state its management SSH public key, which the lane registers as
the host's pin; without it the host must already hold a pin, and the lane
refuses one with neither before declaring capacity, naming the field. It never
captures the key a host presents
([test-compatibility architecture](../../openspec/specs/test-compatibility/architecture.md#ordinary-arkhai-purchase-evidence)).
Without the profile every stage skips naming it, and nothing is written to the
stack.

The lane registers its own supply from the target — a pool stating a GPU-less
shape, the host with its connection, and one declaration selling the whole
capacity — and publishes the target's smaller listing shape. It checks before
its holds are taken that the service reports its VM executor real. It runs every shared stage and no mock-lane stage, and
inserts its own: a check that the settlement preview chose the target host,
before settlement; a create-job poll after it; SSH access stages once the lease
is recorded; a teardown-job poll; and the VM-list and access-ended checks after
release. Where a mock lane releases a gate, the real lane waits for the real job
instead, found through the fulfillment's capacity reservation in the operator
job list and read by its status within a named bound. That poll is the one wait
the lane adds to the stage discipline, which otherwise waits only on a request a
stage made or for an instant the Agreement fixes; a failed or timed-out job
fails the stage with its logs. The shared stages compare the runner's clock
with the stack's — settlement is timed against the Agreement start, and the
lease's start and activation against settlement — so the operator's machine
keeps its clock synchronized with the stack's to within a second.

A rerun against the same stack reconciles rather than duplicates. The host's
connection is replaced where it differs and the declaration rewritten, and the
sole open listing on the scenario's resource is adopted, paused, rather than
created. Closed historical listings retain their bindings and are preserved.
Closed listings with no open one, several open listings, a listing of unknown
status, or an open listing of another shape fail naming them, for an operator to
recover; a closed binding does not authorize creating a replacement. The settle
stage waits for
the deal's own `job_submitted` event, filtered by its negotiation and counted
from a mark taken before settling, because an adopted listing's event log holds
earlier deals' events.

The lane keeps one SSH process printing a timestamp each second, with a five-second
maximum observed gap, while a second deal creates a guest and then expires it.
It requires the original session alive across both operations and checks management
connectivity before and after each create and teardown. Each guest uses its own
delivered port. A temporary reservation proves the second guest's shape is available
again while the first guest remains active. The first deal then follows ordinary
lease expiry and proves the whole host capacity is available again.

A run that fails after an accepted settlement is recovered by a module finaliser.
It tries both deals even if one recovery fails, expiring only their own leases
through the site, and advances the held workers, so the
provisioning service tears the guest down through its own lease lifecycle; it
then confirms the teardown job and the guest's absence. It takes any settlement
the storefront records, or whose dispatch it logs within a bound, as having
dispatched a fulfillment, unless the settlement's status shows a refund begun
before delivery. Where it cannot find the fulfillment or confirm the removal, it
fails naming the escrow, negotiation, fulfillment, reservation, jobs, guest, and
host. It never releases reservations fleet-wide, which would return the host's
capacity to the market while its guest may still run.

The opt-in `e2e_bare_metal_real_provisioning` scenario
(`e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_real_provisioning_deal.py`)
uses the same canonical shared stages with a gate-free bare-metal driver. It
registers a backed relay-bound pool, the target's management connection and one
whole-machine declaration. Publication creates or reuses the open listing for
that machine and declared shape; the scenario never creates a listing directly.
The target's host key is validated and pinned before first SSH contact. Actual
grant/reclaim jobs, management continuity, negotiated-key access, unrelated-key
refusal, ordinary expiry/release, closed access and released/quarantined relay
holdings require a configured real host. The module belongs to no pipeline lane;
without its target it skips before any holds or supply writes. Unit and mock
pipeline results do not substitute for this physical qualification.

`e2e_vm_guest_isolation`
(`e2e-tests/tests/e2e/roles/scenarios/vms/test_vm_guest_isolation.py`), also in
no lane, proves VM guest isolation on the same VM target. It subclasses
`e2e_vm_real_provisioning`'s stages and fixtures, so it makes the same two deals
and shares their recovery and teardown, and adds fourteen stages while both
guests run and the first holds its heartbeat. Its guest probes run in each guest
as its buyer; its host-side stages restart libvirtd, reload UFW, read the guest
policy's counters, plant the first guest unconverged and run the host kit's
convergence command through an operator route the target's optional
`guest_isolation` section names, skipping naming it without one. It reports each
of its observations, O1 to O9, as made, failed or unproven through the
qualification modules' helper
([test-compatibility, "The real-host proof of guest isolation"](../../openspec/specs/test-compatibility/architecture.md#the-real-host-proof-of-guest-isolation)).
Its unit tests run its judgements over sample host output and pytest over the
module, collected and blocked without a target; no lane runs its probes against a
real kernel.

The real-provisioning modules and the qualification modules below share the
target's resource and adopt its sole compatible open listing, retaining closed
historical bindings. That listing offers a settlement option for each deal
mechanism the storefront composes and reports ready, Alkahest and Arkhai
payments. On VM
every module creates or adopts it through one helper
(`e2e-tests/tests/e2e/roles/scenarios/vms/composed_listing.py`); bare metal's
published options already are the composed mechanisms. Contact exchange settles
no deal and is stated on no compute listing. A module adopting the listing
requires it to offer the module's own mechanism, and otherwise fails naming the
listing and its options before any deal.

Three external-topology modules, also in no lane, make the runbook's
[owed observations](VALIDATION_RUNBOOK.md#observations-the-qualification-owes)
2, 4, 5, and 6 against the target and a payments target. Two extend the lanes'
buyer purchases; the third, observation 6's, makes no deal and runs after them on
the stack their purchases populated. The payments target is the runner's
`PAYMENTS` section, with `LANE_OWNED` unset so an unready target is a blocked skip. Without
either target they report a blocked skip before any hold or write.

VM payments listings take their declared delivery allowance from
`PAYMENTS.VM_DELIVERY_DEADLINE_SECONDS`, a positive integer number of seconds
(or a decimal integer string), defaulting to 300. Listing composition and the
purchase's option check use the same value; the buyer CLI waits at least that
long. The dispute window, `PAYMENTS.DISPUTE_WINDOW_SECONDS`, covers the allowance
plus the authority's minimum filing window
([`e2e-tests/README.md`, "Real-provisioning qualification"](../../e2e-tests/README.md#real-provisioning-qualification)
gives setting both). Existing immutable terms must match the run's inputs. This does not
extend an accepted Agreement, move a clock, or accept late delivery.

- `e2e_vm_qualification` (observation 2) buys two CPU-only guests through
  `market buy`, keeps an SSH heartbeat on the first across the second's create
  and teardown, reads the host's diagnostics before, during, and after through
  the VM operator job (`diagnose_host`, read through `HostDiagnostics`), and
  ends both leases by back-dating and stepped watchdog cycles.
- `e2e_bare_metal_qualification` (observations 4 and 5) runs the normal cycle,
  then the successor and refusal cycle, which needs the first cycle's consumed
  UID, each lease ended by the buyer's `market bare-metal end`. It checks no
  GPU.
- `e2e_real_provisioning_reapply` (observation 6) reapplies both hosts'
  canonical registrations, steps a publication cycle, and reads the consumed-UID
  history through the working-data operator route before and after. It holds the
  storefronts' loops and the VM site's timers and steps no bare-metal timer,
  since the service's state guards keep that site's convergence and watchdog
  from restoring anything a faulty reapply removed. Relay-port reconciliation
  runs ungated on both sites, so it compares each quarantined relay lease's whole
  record, release time included. The listing baseline includes closed history:
  every identity, state and pause must remain exactly as before, with no added
  or removed listing, rather than requiring that history contain only one row.

A module failing after the buyer approved a payment refunds it as the seller,
unless the module had begun ending that purchase, ends a delivered guest or host
through its lease's own expiry or reclaim, and names by negotiation and
transaction whatever it cannot refund or end.
[`e2e-tests/README.md`](../../e2e-tests/README.md#real-provisioning-qualification)
gives the steps.

Target version 2 accepts two optional inputs these modules read. A VM host's
`management_unit` names the operator's management client, a systemd service
unit, which the diagnostics report beside libvirtd and the buyer tunnel client.
Observation 2 requires that the management unit keep one invocation, stay
active, and add no restarts across the reads, and that libvirtd add no
restarts, report no failed result, and keep one invocation across the reads
taken while the first guest runs; libvirtd is socket-activated and may exit when
idle. A relay access's `admission_log` is an absolute harness-local path to a
copy of the relay's admission plugin log
([the log](../../tools/frp-grant-admission/README.md#the-log)), which the
deployment keeps current. For each delivered relayed lease the module requires a
verified `admit` line whose `jti` is the reservation and whose remote port and
`kid` are those the relay's lease record names
(`GET /api/v1/relays/{relay_id}/leases`). The key compared is the one that signed
the lease's latest grant, not the relay's active key, since a rotation keeps a
retired key's grants valid. Without either field the stage that needs it skips
naming the field, and each observation requiring that stage is unproven: the
management reads by observation 2, the admission check by observations 2, 4,
and 5.

## Private Service Dependencies

The tests keep a private service out, testing its client against a double, and the
doubles mirror their producers, as
[`lane-doubles.md`](../guidance/repository/lane-doubles.md) requires. Every lane runs
two, the payments double and the mediation double, and the VM lane a third, the
account double.

**The lane doubles' controls.** The lane doubles serve one typed control
contract, `tools/lane-double-controls`, which the doubles, the API-credit sample
app's time control and the end-to-end harness import; its
[README](../../tools/lane-double-controls/README.md) lists
the rules, routes and refusals. Its controls are deterministic steps
([`test-doubles.md`, "Controls are deterministic steps"](../guidance/engineering/test-doubles.md#controls-are-deterministic-steps)).
A transport fault abandons a started response, so SCM's clients see a transport
error, as they would a lost response, never an HTTP error status. A scenario
installs its rules through the `lane_double_rules` fixture
(`e2e-tests/tests/e2e/roles/helpers/lane_doubles.py`), whose finaliser deletes
them and fails naming any rule a case still waited on. A control no scenario
exercises is proven by its double's own suite through the typed client.

The payments double also serves a reservation control,
`POST /test/transactions/{id}/reserve` with `{"through": <Unix seconds>}`. The
double runs no scheduler of its own, so the further reservation the payments
service's scheduler would make is one a scenario programs: the control reserves
each of the transaction's running rate parts — started and not stopped — through
that instant, as far as the part's end and the payer's balance allow, and
answers each part's `reserved_through`, the funded boundary its signed snapshot
then reports. A transaction with no started, unstopped rate part is refused
`409 no_running_rate_part` and nothing changes, so a reservation stage run too
early or against the wrong deal fails where it runs. The rate rows call it, and
the payments double's suite proves it through the typed client.

**The lanes' payments target.** Every end-to-end lane runs the payments double,
`tools/payments-lane-double`: an HTTPS service at `https://payments-double:8443`
over the payments kit's `PaymentsAuthority` engine, mirroring the payments
service's API, signing only `livemode: false` receipts, and holding only
labelled public development fixtures (its [README](../../tools/payments-lane-double/README.md)
says what it serves and claims). Its callers trust its committed lane CA through
their payments configuration's `ca_bundle_path`, never `SSL_CERT_FILE`. Each lane
target runs the runner under `ACTIVE_PROFILES=docker,payments-lane,<lane>-lane`
(`RUNNER_PROFILES` in `e2e-tests/Makefile`): `config-payments-lane.yml` holds the
double's target, receipt identity, fee policy, CA bundle path, accounts and the
buyer's credentials, and `config-<lane>-lane.yml` the payments settings that
differ by lane — the seller's marketplace credential, and in the bare-metal lane
its price and dispute window — Dynaconf merging the `payments` section key by
key, and the lane's `lane_time` section: the run's time mode and every party the
lane runs, with what the lane-time fixture reaches each by
(`e2e-tests/tests/e2e/roles/helpers/lane_time.py`). Unset, the runner runs under `docker` alone and
has no payments target. The runner's environment carries no payments value; the
lane CA reaches it as one mount. Tests hold every value a lane profile restates
to the fixture or identity file it comes from. Once the stack is up, each lane
runs its payment storefront's `check-payments` from the storefront's own
container, an authenticated read of the seller's balance at the double, and a
failed check fails lane setup by name before any scenario.

**The lanes' mediation target.** Every lane also runs the mediation double,
`tools/mediation-lane-double`, at `https://mediation-double:8443` under the same
lane CA: it reproduces the dispute authority's API mechanics and rules a case
only when a rule or operator decision says so, then executes the ruling's effects
at the payments double — a `reverse`; a `stop` through the part's `chosen` entry
as its own account, followed, when the stop's time has passed, by its reversal of
the earnings since; and a `penalty` as reversals of what the parts still hold —
and refuses an `award`
([test-compatibility, "The in-lane mediation double"](../../openspec/specs/test-compatibility/architecture.md#the-in-lane-mediation-double);
its [README](../../tools/mediation-lane-double/README.md) states its deviation
from its producer). The lanes' registries recommend its identity and one of the rule
systems its public description lists, `mechanical-and-contested`, which sellers and
buyers take from the registry rather than from a `[[Dispute]]` entry of their
own, so every hosted option and Agreement a lane makes names it. `config-payments-lane.yml`'s `mediation` section holds the target, its
identity, `lane_owned: true`, the CA bundle path, the buyer's token, the
variable the buyer's credential names it by, and the control token;
`e2e-tests/tests/e2e/roles/helpers/mediation.py` fails setup by name on an
unready lane-owned target and reports a blocked skip for an unready external
one, as the payments helper does. The harness writes the buyer's
`[[DisputeCredential]]`, with its `api_key_env` and `ca_bundle_path`, and hands
the buyer's token to each `market` process under that variable, never into the
runner's environment. Each compute lane's storefront, Bob's and bare metal's,
holds the seller's dispute credential, with the lane CA as its
`ca_bundle_path`, in its secret overlay. A claimed end the double's time has not
reached is refused as the authority refuses one, so a lane can meet the refusal
([deal lifecycle, "Buyer surrender and cases"](../../openspec/specs/deal-lifecycle/architecture.md#buyer-surrender-and-cases)). The lanes run no
`check-mediation`: the VM payment scenario's case stages and the VM dispute
scenarios prove the storefront's mediation access, and the local release's Helm
test runs the check ([`chart-render-tests.md`](../guidance/repository/chart-render-tests.md#where-they-live-and-how-they-run)).

**The VM lane's account service.** The VM lane runs the account double,
`tools/account-lane-double`, at `https://account-double:8443` under the same lane CA,
on lane time and with no host port. It mirrors the account service contract this
repository publishes — the identity specification's requirements, written as the
account service's obligations, and the vectors under
`kit/identity/src/market_identity/fixtures/` that the contract holds the hosted account
service to ([marketplace identity, "Account login and the account service"](../../openspec/specs/marketplace-identity/architecture.md#account-login-and-the-account-service))
— and, where the contract leaves the account service a choice the hosted account
service has made, that service's choice, as its
[README](../../tools/account-lane-double/README.md) states. It
serves RFC 8414 metadata naming `arkhai_key_writeback_endpoint`, the authorization
code grant with PKCE — its browser step answered at once for the programmed account,
with a redirect to the CLI's loopback listener — the device authorization grant, the
token endpoint with refresh and resource indicators, key writeback, revocation, and
30-minute certificates signed with a committed, labelled development key at its lane
time, deriving `cnf.jkt` with `joserfc` itself rather than through the identity kit,
so the vectors are met by two implementations. Its refresh grant rotates the refresh
token and refuses a superseded one `invalid_grant` at any time: within the reuse grace
its fixture states, `refresh_reuse_grace_seconds` of lane time from the refresh that
superseded it, the grace's last second included, the refusal changes nothing, as the
hosted service's does; past it, the refusal revokes the session's refresh token and
its writeback tokens. Its controls program the account that
signs in (a key programmed over an existing account replaces it), approve a pending
device code, and expire or revoke an account's refresh tokens, ending each session's
current token; the controls' rules
make it refuse a route, become unreachable, or drop a revocation's answer after it
takes effect. The lane's registries both load `dev-env/registry/config-account-lane.env`,
which pins the double's issuer key, and the VM lane's runner profile names the double
among its lane-time parties and, in its `account` section, the issuer, client, lane CA
and control token from which the harness writes the buyer's `[Account]`, beside the
reuse grace, the issuer entry and a clock bound of 0 that the shared stages read, each
restatement held to the fixture or the registry profile by a unit test
(`e2e-tests/tests/unit/test_account_lane_settings.py`).
Two scenarios sign in through the double, each described with the capability it
proves: `e2e_account_login`, in
[marketplace identity's "The lane"](../../openspec/specs/marketplace-identity/testing.md#the-lane),
and `e2e_buyer_rfq`, in
[buyer compute RFQs' "The lane"](../../openspec/specs/buyer-compute-rfqs/testing.md#the-lane).
The Helm release runs no account double, so both run in the pipeline's VM lane alone.

A payment scenario run against both lane-owned doubles logs the label *lane
doubles* with each double's installed contract hashes, read from its status
through the typed control client (the `lane_doubles_evidence` fixture); only a
hosted target yields live evidence.

**The payments helper.** Payment scenarios read their payments policy through
`e2e-tests/tests/e2e/roles/helpers/payments.py`. A blank PAYMENTS.SERVICE_URL
means no payments target is configured, and the scenario reports a blocked skip,
never an Alkahest fallback. With SERVICE_URL set, SERVICE_IDENTITY,
BUYER_ACCOUNT, BUYER_MARKETPLACE_CREDENTIAL and SELLER_MARKETPLACE_CREDENTIAL
are required, and a missing one fails the scenario by name before the target's
`/health` is checked (timeout 5 seconds, environment proxies disabled, trusting
CA_BUNDLE_PATH alone when it is set). An unready target is a blocked skip when
it is external and a failure naming its URL when the run marks it its own
(LANE_OWNED, as every lane profile does); LANE_OWNED with no SERVICE_URL fails
too. FEE_BPS defaults to 250; LIVEMODE, DEVELOPMENT_AUTH and LANE_OWNED default
to false and are read as strict booleans, and LIVEMODE is emitted explicitly in
buyer TOML. API_KEY_ENV is required without DEVELOPMENT_AUTH, and the two are
mutually exclusive. The buyer's token is the setting BUYER_API_KEY, never a
runner variable: the harness writes it into each `market` process's environment
under the variable API_KEY_ENV names, as the buyer's own provider reads it. The
helper serializes only the named payments table, its `ca_bundle_path` included,
not domain configuration or payer selection.
See [shared payment-scenario configuration](../../e2e-tests/README.md#shared-payment-scenario-configuration)
for an external run's setup.

**Current example:** complete deals settled through the Arkhai payments service are qualified by that service's own suite. Here, `kit/arkhai-payments` generates its models from the service's published schema and checks the published vectors, all vendored and identified by content hash in `kit/arkhai-payments/schema/SOURCE.md`: the current producer vectors through the strict models, signatures and transaction identities, and the historical vectors as raw transaction identities, receipt framing, signatures and attachment hashes only, which the current models refuse, as [`test-compatibility`'s "Payment Receipts in Tests"](../../openspec/specs/test-compatibility/testing.md#payment-receipts-in-tests) describes. Neither proves live service responses, provider funding or physical delivery.

## Offline Review Validation

Review validation packages a scoped wheelhouse rather than copying a
virtual environment or sharing a package cache, so an offline reviewer
can run each affected project's real `make test` target with network
and Python downloads disabled. The scope resolver accepts an explicit
project list or a review manifest, and otherwise maps a Git diff to
repository-owned project roots and applies impact-expansion rules from
there. Each project keeps its own locked third-party requirements rather
than being forced into one synthetic shared environment; the review environment
uses the wheelhouse's declared Python version
([`project-environments.md`](../guidance/repository/project-environments.md#the-interpreter-stays-configurable)).

**Current implementation:** `make review-wheelhouse` (scope preview via
`make review-wheelhouse-scope`, controlled by `REVIEW_PROJECTS`,
`REVIEW_SCOPE_FILE`, or `BASE_REF`), which rebuilds wheels, refreshes
scoped lockfiles (`scripts/uv_project.py lock`), and bundles the
result via `scripts/package-review-wheelhouse.sh`.
