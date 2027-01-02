---
tags: [engineering, implementation]
---

# Implementation

How production code is written: what it guards against, what it builds rather than
reuses, how shared behaviour is composed, how an external program or service is
reached, which reading of shared data is definitive, how classes are related, how a
service's layers and its functions divide the work, which operations are safe to
repeat, where a process reads the time, and how a long-running worker is driven by
hand. What an operational command does when run with no arguments is
[Operational commands](operational-commands.md).

## No speculative guard code

Production code adds no refusal, warning, probe, or hardening for a case nobody can
describe, or that no integration or end-to-end test could deliberately trigger: such
a guard is code no test defends.

## Prefer an existing library

Use an existing open-source library or tool wherever one meets the requirements, and
build your own only when none does. Before building something to get a property from
a tool the system already uses, such as reproducible output, check whether that
tool's current version provides it. Where a tool the system uses falls short, look
first for an established solution at that tool's own level, such as one of its
features, a plugin, or a companion tool of its ecosystem, before building a mechanism
beside it: a limit one project meets, others have usually met and solved.

## Generic infrastructure is a standalone component

Generic infrastructure that is not specific to the system's domain does not belong
in a domain package. Having to build it at all is a warning sign, accepted only when
no existing software fits ([Prefer an existing library](#prefer-an-existing-library));
when it is built, it is a standalone component. Such a component publishes its
interface — a specification, a test vector, a pins file — and domain code conforms
to it, and may check its own copies against it: the consumer reads the producer, and
the component never reads domain code or names a domain concept.

The test of such a component is whether another organization could adopt it as an
open-source library as it stands. What is particular to the system or the
organization that built it, such as a registry host, a naming scheme or a repository
layout, is supplied by its consumer as a parameter or configuration, never built in
as a constant or a default, and its documentation serves a reader who knows nothing
of that system. It may carry its publisher's name in identifiers of its own, such as
its package name or the namespace of a format it defines. The test is of the design:
it does not ask that the component be published, nor that it serve needs no consumer
has.

## Composition from one component

Where two parts of a system handle one concern differently and nothing their own
requirements state calls for the difference, one behaviour is chosen for both and
composed from a component both use, rather than patching the part that showed the
defect. Two importers that each give up on a failed upload in their own way, for
example, share one retry policy from the library both import; each keeps only what
its own source needs, such as its file format. Before adding behaviour to one of two
parts that handle one concern, check whether the other has it or needs it, so the
difference is not introduced in the first place.

## An external program or service is reached through one component

Within a component that is installed as a whole, such as a service or a library, each
external program or service it uses is reached through one wrapper, which the parts
that need it are given. The wrapper offers what its callers need by name, such as the
branch checked out, and keeps to itself how the program is started: its arguments,
environment and time limit, how its output is read, and the error raised when it
fails. Those are then settled once, a test has one place to put a stand-in, and a
question asked repeatedly shows where it can be answered once.

A media service that converts uploads with a command-line encoder, for example, has
one encoder class with a method for each conversion; no request handler builds the
encoder's command line itself.

Two components installed separately may each have their own wrapper, and share one
where [Composition from one component](#composition-from-one-component) calls for it.
A standalone script that asks a program a question or two needs none.

## One interpreter is definitive

Where several components interpret the same data, one of them is definitive, and the
definitive answer is never split between them: a single source of truth. Among a
cache and the databases behind it, one record is definitive; where several parties
process the same data, one party's definition of it is definitive. Anything else that
reads the data — a derived copy, an index, a narrowing that picks candidates — is
derived from the definitive interpreter and never decides an answer on its own, so it
is never a second definition. A derived reading may then be approximate, and owes only
the property that keeps the definitive answer whole: a narrowing never omits what the
definitive interpreter would pass, so it is tested where the full definition lives,
and can be derived again from it at any time.

A document search, for example, may let its database pick the documents whose indexed
words could match a query, and then decide each candidate with the one query
evaluator the service already runs; the index may be coarse, such as words lower-cased
and stripped of accents, so long as every document the evaluator would match is among
the candidates. Translating the query language into the database's own predicates
instead would give the query two meanings to keep in step.

## Contradictory classes do not subclass one another

A subclass keeps every promise its base makes; subclassing to refine or extend
behaviour is fine. Two classes whose behaviours contradict — one refuses what the other
does — do not subclass one another: they implement a shared interface, or derive from a
common base that holds only what both do. Where behaviour is shared between classes
that otherwise differ, prefer composing it in over inheriting it. A guard switched off
by a subclass is the sign the hierarchy is inverted. A read-only document store that
refuses writes, for example, is not the writable store's base with a subclass switching
the refusal off; both implement one store interface, and the writable store adds writes.

## Thin controllers

Within a service, controllers stay thin: routing, request and response schemas, and
translating errors into responses. Business rules, orchestration, and I/O
composition live in the service layer beneath them.

## Separate creation from use

A function generally does one of three things:

1. **Creates** a data structure: builds it, parses it, or fetches it from a database,
   a file or another service.
2. **Calculates** over data structures it is given, and returns the result.
3. **Coordinates**: calls functions of the first two kinds and passes the results
   between them.

A function that does more than one of these is split. A calculation that fetches its
own input can be tested only with the source of that input in place, and changes
whenever the source does; one that is given its input is tested by itself, on
structures the test writes out directly.

A shop deciding whether an order may be refunded, for example, has functions that
load the order, its delivery status and its payment; one that takes all three and
answers with the refund or the reason for refusing it; and one that calls the
loaders, passes what they return to the decision, and has the result stored. A test
of the refund rules needs no database, carrier or payment service.

What each level of test proves of each kind is
[Test levels, "What each level proves of each kind of function"](test-levels.md#what-each-level-proves-of-each-kind-of-function).

The separation is between functions, not between moments in time. A coordinating
function may fetch one structure, calculate on it, and only then decide whether to
fetch the next, and it keeps the fetch, the calculation and the write that follows in
one transaction where the result depends on the data not changing.

## A service's specification is its API contract

A service that serves HTTP has one specification of its API, such as an OpenAPI document,
and it is the only place the API is stated: each operation's method, path, inputs and
answers, how its request is authenticated, which callers it admits, and how an exact
retry of an authenticated request is resolved. Everything else about the API is generated
from the specification or tested against it ([Generated code](generated-code.md)), so a
service and its callers cannot disagree about an operation. The specification describes
every operation the service serves, the administrator's included.

Around the specification, a service's HTTP surface has four pieces:

1. **Wire classes**: the request and response classes, generated from the specification,
   with the validation that refuses a malformed request before dispatch. A class written
   by hand may stand in for one, where it has behaviour a schema cannot state or is shared
   with code that reads no HTTP. A test then holds it to its schema.
2. **Client**: one method for every operation, generated from the specification and
   packaged apart from the service, so a caller does not install the service's code to
   call it.
3. **Routes and handlers**: the service builds its routes, and what authenticates and
   admits each request, from the specification as it starts. The service supplies one
   handler for each operation, named for it. A handler is a thin controller
   ([Thin controllers](#thin-controllers)): it takes the wire classes, calls a route
   service, and turns the route service's error into a response.
4. **Route service**: a framework-free class over the service's collaborators that
   validates and performs each operation and shapes its response. It reports a refusal as
   an error carrying a status code and detail, and it imports no web framework.

A mismatch refuses startup: an operation with no handler, a handler with no operation, or
a declaration that is missing or unknown. A test that builds the service's application
meets each first.

The diagram below follows one request through the pieces. Solid arrows follow the request;
a dashed arrow points from a piece to what it is generated or built from. The
diagram's source is [`route-contract-pattern.drawio`](route-contract-pattern.drawio),
beside its export.

![A service's API specification, and the pieces of its HTTP surface made from it](route-contract-pattern.svg)

A request is checked in the order of what it takes to judge it. What the request
establishes by itself is validated by its wire classes, so the server refuses it before
dispatch or database work, as HTTP 422. Checks that need the
composed service — registered providers, provider-owned configuration — or stored
state — immutable fields — belong to the route service and refuse through its own
error. A comparison of stored and proposed state is one pure function shared by
every write path that needs it, individual and bulk alike, rather than repeated per
adapter. The order is a default, not a ranking of messages: a path is not
reordered, nor a lookup added, only to report a different error first.

An exact retry is an authenticated request sent again under the request identity of
one already received, as a caller does when it has lost the acknowledgement. Each
operation declares how an exact retry is resolved: the operation runs again, or the
retry is answered from the recorded outcome of its first attempt. The declaration is
required and has no default, so a specification that omits it is refused when the service
starts: a default of running again applies twice a mutation that is not safe to
repeat, and a default of recording keeps outcomes no retry needs. A mutation declared
to run again is one that is safe to repeat
([Idempotent operations](#idempotent-operations)), proven by a test that dispatches
the same request twice with a later write to the same resource between them and
asserts that the second dispatch leaves the later write intact and answers as the
route's recognition of the repeat prescribes
([Idempotent operations](#idempotent-operations)): from the record the first request
left, as applied, or, where only the state it produced recognises it, as a first
request would be answered now. A second dispatch straight after the first proves only that the operation is
idempotent against itself.

## Idempotent operations

An operation can be idempotent and safe to repeat when one of the following holds:
there is no side effect, the side effect itself is idempotent, or the service can
recognise a repeat and handle the repeat safely.

A repeat is recognised before it is judged again: before any check that governs only
whether a new request may apply, such as an expiry, the freshness of a timestamp the
request carries, the service's configuration, or another system's state. Any of
those can change after the first request applied, and a repeat refused by one tells
a caller whose request succeeded that it failed. How the repeat is answered follows
from what recognises it:

- **A record the first request left** — a stored key, an audit entry, a job it
  created — recognises it whatever has happened since, and the repeat is answered
  from that record, as applied.
- **Only the state the first request produced** recognises it where no record does,
  and a later write may since have replaced that state, so the repeat is answered as
  a first request would be answered now: the caller learns the current state, which
  is what it must act on.

An operation that neither a record nor its state recognises is not safe to repeat on
its own: what it applied is remembered outside it, or it is not repeated.

Idempotence against itself is not enough when a later write intervenes. An absolute
setter applied twice in a row leaves what one application leaves, but applied again
after a later write it re-asserts the older value over the newer one. A repeat is
safe only when it changes nothing, whatever was written after its first application.

An orders service, for example, cancels an order named by its identifier. The
cancelled order is the state the cancellation produced, so a repeated cancellation
changes nothing and answers the order as it stands, even after a refund has been
issued against it. A payment captured under the caller's idempotency key is
recognised by the stored key, so a repeat is answered from the stored capture before
the card's authorisation is checked again, although that authorisation may have
expired since. A request setting the order's delivery address is idempotent against
itself, but repeated after the customer has changed the address again it restores
the old one, so it is not safe to repeat on its own.

## One time source per process

A process reads the time of the world — any instant it stores, signs, sends to
another party, or compares with an instant another party knows — from one time
source, installed by its composition root, and from nothing else. A read straight
from the wall clock bypasses that source: where a test sets the time every party
reads, the one read of the wall clock disagrees with every other party. What an
instant means once it crosses to another party is
[Adversarial design, "Clocks"](adversarial-design.md#clocks).

A duration of the process's own activity — a timeout, a poll budget, a backoff, a
rate-limiter window, a loop interval — is not the time of the world. It is measured
on the monotonic clock, which neither stops when the source's time is held nor
jumps when it is set: a timeout measured on a held clock never expires, and one
measured on a clock that was just moved forward expires at once. A value only
subtracted from another reading in the same process is such a duration.

A billing service, for example, stamps each invoice with the time source's instant
and compares a payment's due date with it, while the retry loop that sends the
invoice bounds its wait on the monotonic clock. A function that takes a clock to
stay testable defaults it to the process's source when the clock reads the time of
the world, and to the monotonic clock when it measures a duration, never to the
wall clock.

## Operator lifecycle controls

A long-running lifecycle worker may expose authenticated one-cycle controls when
deterministic recovery, testability, or diagnosing a reported problem requires them.
A manual cycle invokes the same production handler as the timer-driven worker; it
never implements alternate lifecycle transitions. Diagnostic responses are bounded
and may expose aggregate state counts, claim ages, and failure counts, but not
credentials or unbounded provider payloads. A test drives such a worker through these
controls ([Test seams](test-seams.md#pause-the-loop-then-advance-it-explicitly)).

A subsystem an operator switches off winds down rather than stopping: it stops
serving and stops whatever needs what the operator may then withdraw, such as a
secret, and keeps running the cleanup that needs neither, with its controls, so state
it holds is still removed when its time comes. It never refuses to start over state
it left behind, which would leave the operator needing a procedure, and functions to
carry it out, only to wind it down. A service whose messaging feature is switched off,
for example, stops accepting messages and stops re-encrypting stored ones under a new
key, and keeps deleting stored messages as their retention ends; switched on again,
it first deletes whatever fell due while it was off.
