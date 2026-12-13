## MODIFIED Requirements

### Requirement: Rate deals and dispute filings are verified live against a prepared topology

The live verification scenarios MUST each extend their lane twin in the live
verification form, on a deal of their own, with mock provisioning, against Arkhai
payments in test mode and, where they file, a hosted mediation authority. They MUST
share their stages across the compute domains, each domain's module declaring the shared
live stages beside its own listing and purchase stages, and their topology requirements
MUST be stated per compute domain, never per storefront program. The VM scenarios:

- the buyer's stop: a payer stop is recorded with cause `payer` and `charged`, and the
  started period is charged;
- funds running out: with the balance the topology funds for N periods, a `terms` stop
  falls at the funded boundary with N periods settled;
- a spot preemption: a payee stop with notice is pending, then final at the authority's
  receipt plus the notice, with `returned` and the unstarted remainder refunded;
- the term end: the part ends at the Agreement's end with `returned`;
- the buyer's stop during a spot notice: the seller's notice is held pending, the
  buyer's own stop before it is due is recorded with cause `payer` and `charged`, and
  once the notice's instant passes the payer's stop stands with no payee stop;
- the term end after a late start: the site activates past the Agreement's start, and
  the part ends at the Agreement's end, inside a period, with `returned`;
- a seller's filing: the storefront's own `delivery_end` filing as the payee is accepted
  with each part protected, and the authority's ruling is read — an authority stop with
  `returned` and its reversal of any earnings since the end, the capped penalty, each
  reversal attributed to its effect by the id its payload names, its extensions lifted
  and the case closed;
- a deal never delivered: on an option pricing a setup charge, the delivery deadline
  passes with the deal undelivered, the storefront files `delivery_end` as the payee with
  `delivered: false` for the Agreement's start, and the authority's ruling is read — the
  setup charge returned whole, and the payer returned everything it paid;
- the setup charge alone held: on an option pricing a setup charge, the storefront's
  filing as the payee before the rate part has earned a period is ruled, and the
  Agreement's premature-stop penalty, capped at what the parts hold, is read as the
  authority takes it from the setup charge;
- the site's end before the buyer's case: with the site's end unheard, the buyer's own
  end stops the part and surrenders with the storefront's concurrence, the buyer's
  `delivery_end` is ruled as a payee-signed claim, and the payee's revision for the
  site's earlier end is then ruled — its stop answered with the payer's, the period the
  payer's stop charged beyond the site's end reversed, and the Agreement's first penalty
  taking what the part still holds;
- a buyer's contested case: the buyer's filing is contested by the storefront, and the
  ruling the topology's declared policy makes — an authority stop with `returned`, with
  its reversal of any earnings since the ruled end, and a reversal — is read;
- a contested case carrying both parties' evidence: after the buyer's watchdog stops the
  part, the buyer's filing carries the watchdog's observation, the storefront contests
  with its availability record, the case's record is read holding both evidence classes
  as filed and appended, and the ruling the topology's declared policy makes — a delivery
  end and a reversal, with no stop of the part its payer stopped — is read;
- a case over a paid-out part: after the buyer's stop the part pays out at its release
  instant, the buyer's filing is accepted with the part not held for `paid_out`, and the
  case is dismissed with nothing held and no money moved;
- a revision: after the seller's filing is ruled and closed, the storefront records an
  earlier seller failure and files the payee's revision, and the authority's ruling is
  read — basis `payee_filed`, a delivery end at the earlier instant, a stop whose
  reversal covers only the earnings between the two ends, no penalty under an option
  stating none, its extensions lifted and the case closed — compared with row 3's lane
  twin through one shared assertion. That a premature-stop penalty is taken at most
  once across two payee rulings is not observed live: it rests on the dispute
  authority's `payee-revision-after-payee-ruling` trace and on the shared assertion's
  unit cases with a penalty. Its topology MUST provide a dispute authority whose
  advertisement, read through the mediation client, rules a payee's revision
  mechanically; without it the observation is unproven, naming that requirement.

The bare-metal scenarios, each bought by a default buyer under the shipped presets
through the bare-metal buyer's own purchase command:

- the buyer's stop: on an option pricing a setup charge, the buyer's own bare-metal end
  records a payer stop with cause `payer` and `charged` on the rate part, the started
  period is charged, and the setup charge is kept by the seller;
- a spot preemption: the bare-metal storefront's notice is pending, then final at the
  authority's receipt plus the notice, with `returned` and the unstarted remainder
  refunded.

The topology's ruling policy MUST, once the payee has answered, once, rule the case as
an operator, basis `operator`: on a part still running, a delivery end, a `stop`
returning its period and a `reverse`, in that order; on a part its payer has already
stopped, a delivery end and a `reverse`, in that order, with no `stop`. The case over a
paid-out part MUST require a dispute authority advertising a minimum filing window short
enough for the part to pay out within the run; without it that observation is unproven,
naming the requirement.

Each MUST be labelled live evidence with public-safe provenance. Evidence a scenario
needs a live deployment for MUST be supplied by a coordinator that deploys the topology
and runs the scenario, as a sanitized summary naming no host, project or path, each
observation made, failed or unproven; a change MUST declare the scenarios whose evidence
it gates on and, for each, the minimum commit holding the scenario in the form it needs.

#### Scenario: Funds run out on a live target

- **WHEN** the funds-exhausted scenario runs against a topology that funded its payer for
  N periods
- **THEN** it reads the funded boundary from the signed snapshot, polls until the part's
  stop, and compares the stop's cause, instant and settled amount with its lane twin's
  assertion

#### Scenario: The seller's filing is ruled live

- **WHEN** the seller-filing scenario's storefront files as the payee on a running rate deal
- **THEN** it reads the authority's ruled entry and the payment snapshot through the public
  clients and compares the stop and its reversal, the penalty and the closed case with
  its lane twin's assertion

#### Scenario: A revision is ruled live

- **WHEN** the revision scenario's storefront files the payee's revision against an
  authority advertising mechanical revisions
- **THEN** it reads the authority's ruled entry and the payment snapshot through the
  public clients and compares the basis, the delivery end, the stop's reversal, the
  absence of a penalty under an option stating none and the closed case with row 3's
  lane twin's assertion

#### Scenario: The authority does not rule revisions

- **WHEN** the revision scenario runs against a dispute authority whose advertisement does
  not name mechanical revisions
- **THEN** the revision observation is unproven, naming the requirement, and is never
  reported made

#### Scenario: A never-delivered deal's setup charge is returned live

- **WHEN** the never-delivered scenario's deal on a setup-priced option passes its
  delivery deadline undelivered and the storefront files `delivery_end` with
  `delivered: false`
- **THEN** it reads the authority's ruling and the payment snapshot and compares the
  setup charge's return and the payer's refund with its lane twin's assertion

#### Scenario: A contested case carries both parties' evidence live

- **WHEN** the buyer files carrying its watchdog's observation on a part its payer
  stopped and the storefront contests
- **THEN** the scenario reads the case's record holding the buyer's observation and the
  storefront's contest as their evidence classes, and the policy's ruling of a delivery
  end and a reversal with no stop, compared with its lane twin's assertions

#### Scenario: A paid-out case is unproven on a production-shaped window

- **WHEN** the paid-out scenario runs against an authority whose advertised minimum
  filing window does not let the part pay out within the run
- **THEN** it is a blocked skip naming the short-filing-window requirement, and the
  observation is unproven, not failed

#### Scenario: A bare-metal deal is bought and stopped live

- **WHEN** a default buyer buys the bare-metal storefront's setup-priced on-demand option
  through the bare-metal purchase command and ends it by its own stop
- **THEN** the scenario reads the payment snapshot, compares the rate part's payer stop
  with the same shared assertion the VM buyer's stop uses, and holds the setup part kept
  by the seller as its lane twin does

#### Scenario: The live stages serve both domains

- **WHEN** a VM and a bare-metal live module are collected
- **THEN** both declare shared live stages from the harness's helpers — the same stages
  where their options agree, a module whose option prices a setup charge the seller
  keeps adding the shared stage holding it kept — each adding only its domain's listing
  and purchase
  stages, and those stages identify the rate part by the deal's terms, after a setup part
  where the option prices one, failing a snapshot with a missing, extra or wrong-kind part
