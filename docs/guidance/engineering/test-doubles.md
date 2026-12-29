---
tags: [engineering, testing]
---

# Test doubles

A test double stands in for a service, a provider, or a driver the code under test
calls. What it may answer, and what a test against it proves, follow from what it
stands in for. A provider's sandbox and a mock inside the calling service stand in
for a dependency too, and this file says when each serves.

## Standing in for an external dependency

A dependency that can be started where the test runs, such as a database, another
service of the repository or a provider's own emulator, is usually run for real; where
it is, it is none of the forms below. For one that is not, three forms are permitted,
and which to use is the team's choice:

- a **sandbox**: the provider's own test environment;
- a **double**: a stand-in service the repository builds, usually run on its own, and
  reached as the provider is;
- an **internal mock**: a stand-in inside the calling service, in place of its driver
  for the dependency.

What stands in for a program is [Standing in for a program](#standing-in-for-a-program).

A double can always be built; a sandbox that qualifies saves building one. They do not
prove the same thing, and what a form leaves unproven is named:

| Form | Proves | Leaves unproven |
|---|---|---|
| Sandbox | the provider's real behaviour, through the service's real driver | what the provider cannot be asked to do, such as an outage; and nothing on a run without its credentials |
| Double | the service's real driver against the repository's claim about the provider, on every run, failures included | that the claim is true, until the double is verified live |
| Internal mock | everything in the service behind its driver, on every run | the driver itself, which a sandbox or live run proves |

## A sandbox qualifies on these criteria

A sandbox qualifies where all of these hold:

- it mirrors the live service: the provider runs the same API and behaviour there;
- its effects are not real: no money moves and no message reaches a real person;
- it is usable concurrently: any number of developers and topologies run the same test
  at once, each run creating and addressing its own records;
- it is reached as the live service is: publicly, through the same authorization
  system;
- any developer and any topology can obtain a credential for it, without sharing one
  person's secret;
- it runs the API version the product uses in live, or can be pinned to it;
- a run can clean up what it creates, or what accumulates is harmless;
- the provider permits automated use at the rate the tests need.

A test against a sandbox is an external-topology scenario
([System tests](system-tests.md#locally-verifiable-and-external-topology-scenarios)).

## What every double does

A double, beside what the sections below ask of it:

- states what it covers, and fails a call outside that, never answering a default
  success;
- checks credentials as its producer does, so the caller's authorization is exercised;
- keeps its state per instance, so runs are concurrent;
- never ships in the product.

## An internal mock sits at the driver's seam

An internal mock sits at the seam the real driver implements, so the service composes
one or the other and nothing behind the seam knows which. It ships in the product only
as a test control the configuration rules admit
([Configuration](configuration.md#a-test-control-the-production-image-carries-is-off-by-default)).
Its answers are programmed through the service's test controls and default to what the
producer emits. A stage shared with a run on the real driver touches no control only
the mock has.

## Standing in for a program

An external program the code starts, such as a command-line tool, is not a service,
and a double does not stand in for it. Where it is not run for real, two forms are
permitted: an internal mock in place of the wrapper that starts it
([Implementation](implementation.md#an-external-program-or-service-is-reached-through-one-component)),
or a **stub program**, an executable the tests supply that is started in the
program's place and gives fixed answers.

Where the code under test runs in the test's own process, prefer the internal mock. A
stub program starts again for every call, and a suite pays that cost each time.

The wrapper is then proven by tests of its own that do start a process, one for each
way it starts the program: the arguments it passes, the streams it reads, and what it
does with a failing exit status and at its time limit. They run the real program
where it can do its work in the test's environment, and otherwise a stub program,
which proves the launch and not the program's behaviour.

A test whose subject is processes themselves, such as a signal's delivery or two
processes contending for a lock, starts real ones. So may a test whose question is
how the program itself behaves with the code.

## A double mirrors its producer

A double of a service mirrors its producer's API — routes, authentication,
admission, read authorization, idempotency, and error codes — unless there is a
compelling reason to deviate, and states any deviation. A double that answers
differently from its producer proves only that a client agrees with the double.
Where a double wraps the producer's own engine, it serves what that engine serves,
and narrows its claims rather than its behaviour.

A double takes its producer's decisions — a dispute authority's rulings, a provider
job's outcome — as answers a scenario programs, and never re-implements the
producer's decision logic: a rules engine held to the producer's traces drifts
whenever the producer revises its rules, and a test against a double proves the
client's handling of a decision, not the decision's arithmetic, which stays the
producer's to qualify.

A producer's scheduled actions — a billing service charging a renewal on its own
schedule, say — are decisions of the same kind: a scenario programs each through a
control when it needs it to happen. The double stays externally programmable and
gains no internal behaviour, such as a scheduler of its own, that a scenario could
program instead.

A producer's later decision reaches a consumer in one of two ways, and a scenario
reproduces each as the consumer receives it. A decision the consumer observes by
polling is programmed at the double, and the scenario steps the consumer's poller to
read it. A decision the producer delivers by an inbound call — a webhook, a
callback — is spoofed through the consumer's real inbound interface, signed as the
producer signs it, or made by a double control calling that interface as the
producer would.

A double's surface ends where the producer's public client ends. A consumer depends
on no endpoint that client lacks — a producer's private operator interface, say — so
neither its code nor its tests drive one. What lies past the public client, such as
how an operator's decision reaches a payment provider, is qualified by the
producer's own live tests.

## A double answers as its producer would

A double's default output is what the real producer emits for the request: a
provisioning double returns the output the shipped job would print for that job's
own parameters, in the same format, so the real reader runs on it and the linkage
between an output and its request is exercised as in a real run. A test that needs
an output the producer would not emit for its request states it explicitly, and
keeps to the level of the code that reads it.

## A capture programs a double

A capture of a producer's real answers, such as recorded responses or delivered
events, is gathered by a target a person runs against the producer, not by a test,
though the target may run a program. A committed capture is an input a double is
programmed with. It states when it was gathered and from which mode of the producer,
holds no secret, and is regenerated by the same target. Replaying it proves the
consumer's handling of those answers, never that the producer still gives them, which
stays live verification's to show.

## Controls are deterministic steps

A double's test controls — rules a scenario installs, faults it injects, a clock it
moves — are each a deterministic step: nothing delays, races, or runs in the
background. A fault never applies to a control route or to the double's health
check, so a test's cleanup can always remove the rule that caused it.

## Shared stages never depend on a double

Where one scenario runs against a double in one environment and against the real
driver in another, a stage shared by both never touches a control only the double
has. Holding a job at a double's gate, releasing it, or confirming the double is in
use is a stage of its own, declared only where the double runs; a stage that would
both advance the scenario and touch such a control is split at the control, so its
other part stays shared. A control answered by a real driver with a no-op would
report a hold that never happened, and a shared assertion would hold under one driver
and be vacuous under the other.
