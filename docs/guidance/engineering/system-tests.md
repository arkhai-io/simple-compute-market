---
tags: [engineering, testing]
---

# System test scenarios

How a system test — an end-to-end scenario across deployed services
([Test levels](test-levels.md), "System tests") — is written, and what its evidence
can claim.

## A scenario is a sequence of state changes

A system test proves a deterministic sequence of state changes — a sequence diagram
run repeatably — never wall-clock time. A timer left running is an unscripted
participant in that diagram, and a scenario whose duration a timer sets measures the
timer rather than the work.

A scenario asserts only on side effects it asked for. While a service's timer loops
run, an observation races them: a record reconciled a second later reads differently
from one reconciled a second earlier, and waiting for the system to settle cannot
establish ordering even when it passes. So a scenario:

- holds every loop it depends on once, at the start, through the pause and step
  controls ([Test seams](test-seams.md), "Pause the loop, then advance it
  explicitly");
- for each transition, previews the move where the service offers a preview,
  advances exactly one side effect, and measures that effect through the services'
  typed clients;
- waits only on a request it made, or on an effect its own request caused, bounded —
  an event its request emits, or a message it sends off the request path — or, in
  a run on the wall clock (see "Time a test does not control"), for an instant the
  scenario's own data fixes or a producer recorded as the effect of the scenario's
  own request, then advances what acts on that instant explicitly; where one
  service reads another's state live, it reads the effect once after its step
  rather than polling for it;
- where a live producer acts on the scenario's request on a schedule of its own,
  which no control steps, polls the producer's public read for that effect,
  bounded, and fails at the bound: the bound is the producer's own schedule — the
  end of the period it settles, say — plus the poll's allowance, never an open wait
  for the system to settle;
- reaches an instant by setting the time every participant perceives, together,
  never by waiting and never by moving one participant alone: once the clocks of
  two participants that exchange signed or timestamped messages disagree by more
  than the exchange's tolerance, every exchange between them fails, and a decision
  one participant dates in another's future is never acted on. Moving a record's
  time into the past and stepping the loop that acts on it, which runs exactly the
  code an expiry runs, is admitted below setting time: weaker, since only that
  record moves, and discouraged once the participants' time can be set;
- leaves a behaviour defined by a window or interval elapsing to a level that can
  drive the clock, rather than waiting for it.

A request a scenario makes may carry its own effect into the service it addresses;
any further delivery from that service to another is a step of its own, which the
scenario holds and takes. An order service that records an order and notifies a
warehouse while answering is two state changes: the scenario holds the
notifications, places the order, asserts the order recorded and the warehouse not
yet told, then steps one notification and asserts its arrival. Left inline, the
second change happens inside the first request, or after it, or not at all if the
warehouse was down, and the scenario observes whichever happened. The service
half — a pause that holds such sends, and a step that sends what is due — is
[Test seams](test-seams.md), "Pause the loop, then advance it explicitly".

## Time a test does not control

A scenario run against a component whose time it cannot set — a hosted provider, a
security component with a clock of its own — handles that component's time by the
first of these that applies:

- if the scenario does not exercise the component's time-dependent behaviour, keep
  its times out of the way: expiries and windows set far enough ahead that no run
  reaches them;
- if it does, control the component's time through a control of its own, such as a
  provider's test clock, or else through a double standing in for the component
  whose time is set with every other participant's;
- below those, move the record's time into the past and step the loop that acts on
  it;
- otherwise the run uses the wall clock throughout: it waits only for an instant
  the scenario's own data fixes, such as a record's start plus an offset the
  scenario chose, or one the component recorded, in a record it signs, as the
  effect of the scenario's own request, and a stage needing any other instant
  skips, naming the instant it needed and the component whose time it could not
  set.

A proxy rewriting the times in a component's responses is none of these: it
changes only what the component reports, never when it acts, and cannot rewrite a
signed value, so it serves only times the scenario does not exercise.

A run either sets every participant's time or leaves every participant on the
wall clock, never a mix: once time is set, a participant whose time was set and one
on the wall clock disagree, and the exchanges between them fail. A shared stage
reaches an instant through one helper in either kind of run, so the stages stay
shared between them.

For example, a billing scenario run against the team's own services and a fake card
processor sets every service's time and the fake's to the end of a trial and steps
the renewal; run against the processor's hosted sandbox, it sets the sandbox's test
clock with the rest; run against a production-like sandbox with no test clock, its
renewal stage skips, naming the trial's end and the sandbox, while its sign-up
stages, which wait for nothing, run.

## A system test reaches services only through their interfaces

The process running a system test cannot import a service's internals. It uses typed
clients, explicit test controls, and the services' stage and event interfaces, the
same no-raw-calls discipline integration tests follow
([Application integration tests](integration-tests.md)); an observability seam a system test
needs is designed as such an interface.

A command-line client a system test runs is controlled on the same principles as a
service: a mock layer the test programs overrides its outbound IO and its time.
Unlike a service's, that layer can be applied in the test's own process — the test
runs the shipped command through its entry point there and replaces the command's
own composition factories — so no test functionality ships with the client. The
test still reaches every service only through its interfaces, and reaches into the
client only through those factories, its existing composition seam.

## Locally verifiable and external-topology scenarios

System tests come in two kinds, each with its own coverage. A *locally verifiable*
scenario runs against the repository's own stack, with every external service
replaced by a double; it runs on every pipeline run and proves that the services
compose into working behaviour. An *external-topology* scenario needs services or
hosts the repository does not deploy, such as a hosted provider or a real machine; it
runs only where a deployment supplies them, and it is the only evidence for what they
bring.

An external-topology scenario that performs the work a locally verifiable scenario
performs — a purchase, say — minimally extends that scenario. It shares that
scenario's stages wherever their bodies agree and adds only the stages its external
parts require, so the path both kinds run is proven on every pipeline run and the
external run adds only what no local run can observe. One that performs no such
work extends nothing: it follows, by name, the scenarios whose state it reads on the
same stack. Setup or teardown that needs knowledge the repository lacks — funding an
account at a provider's sandbox, providing the hosts — is the deployment's, and no
scenario performs it. An absent target is a skip naming what is missing, and a stage
whose input the target does not name skips naming that field.

An extending scenario takes one of two forms. The *complete* form runs the shared
stages to the scenario's end. The *live verification* form verifies the interactions
between the repository's services and the external systems that the locally
verifiable scenarios could not exercise, and need test nothing else: it gives the
live producer the inputs its locally verifiable twin gave the producer's double,
produced by the repository's own client code, checks that the producer emits the
outputs the twin expected, and runs none of the twin's stages after that output. The
comparison is one assertion the two scenarios share, stating which output fields it
compares exactly, which by relation, and which it ignores, so the double and the
live producer are held to one expectation. An output that differs fails the
observation, never skips it. The live verification form complements the complete
form; it does not replace it.

An extending scenario takes the live verification form unless the complete form is
cheaper. The locally verifiable twin already proves, on every pipeline run, the glue
between the repository's own services, so a live run needs to prove only that the
external parties behave as their doubles did, and re-proves none of that glue. The
complete form is chosen where one run of it costs less than the several live runs that
would cover the same external interactions. A scenario signing in through a hosted
identity provider, for example, gives the provider the twin's sign-in request and
compares the token it issues, while the twin's later stages, where the repository's
own services accept that token, stay the twin's alone.

A live scenario's modes follow what it proves. One proving a payment provider runs
with its hosts mocked, since a real host adds cost and failure modes to a claim that
does not rest on it, and states that mode among its requirements. A mode earns a
scenario of its own only where it makes the external party run different code: a
provider whose payout delay differs between its live and test modes applies one code
path to two values, so one scenario serves both.

A person's decision — an operator's ruling, a manual approval — reaches a live
scenario only through a policy the topology applies, or through the scenario itself
where the producer's public client offers that action. A policy watcher deciding as
the person would is a double for that person.

Each external-topology scenario states what a topology must provide for it, naming
no infrastructure: what it proves, its modes, the external services it needs and in
which mode, its accounts and their starting balances, any policy a person's decision
needs, the settings it reads, and the cleanup and balance reset its caller owes
between runs. The deployment prepares a topology meeting those requirements and runs
the scenarios against it. A requirement the topology does not meet leaves the
observations needing it unproven, naming the requirement, never passed.

Evidence from an external-topology run is supplied by whoever deploys the topology.
The scenarios assert, and log the identifiers each stage reads; the deployment's
operator presents the outcome as a free-form summary it has sanitized. Raw logs and
records stay in the operator's own storage and never enter the repository.

## An observation is made, failed, or unproven

Where a scenario exists to make named observations, its outcome is per observation,
not per run, because a run that passes with a skipped stage has not run every check
an observation requires. An observation is *made* when every stage requiring it
passed, *failed* when one failed, and *unproven* when none failed and one skipped
naming a prerequisite, which the outcome names. A stage the run did not collect
counts as not run, so deselecting a stage cannot make an observation. An observation
is made only by the stages requiring it, never inferred from another observation.
