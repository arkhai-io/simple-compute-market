---
tags: [engineering, testing]
---

# Test levels

Tests belong at the lowest level that can prove the behaviour: unit, integration,
smoke, and system. Each level defends the narrowest observable contract appropriate
to it, and no level relies on system tests alone for behaviour it could prove itself.
Each has a defined jurisdiction, stated below with what it covers and what it does
not, and the table at the end divides the concerns between them.

## The levels are for product tests

The levels below divide tests of the product: the services, libraries, clients and
charts a repository ships. Two other kinds of check run in a repository's gates and
are not product tests.

A **compliance check** enforces a rule of the guidance on the repository's own tree:
an architecture check, a citation check, a scan of committed configuration, a drift
check holding a committed generated artifact to its source. It tests no behaviour of
the product, so it has no level and no column in the table. It fails naming the file
and the rule it breaks.

A **tooling test** tests the repository's own tooling, such as its release scripts,
generators and compliance checks, not the product. It follows the unit and
integration rules as a product test does: a unit test calls the tool's entry function
with arguments and injected collaborators, and one that runs real external programs
is external-process integration. Tooling tests are organized by those levels and kept
apart from the product's, so each can be run alone.

## Unit tests

**What they cover:** a class or function in isolation. A unit test instantiates one
class, passes test doubles for its injected dependencies, and asserts on the return
value or side effects of a specific method ([Test seams](test-seams.md)).

**What they do not cover:** orchestration. If a function's sole purpose is to call
other functions in sequence, that function has no meaningful unit tests — the
correctness of the sequence is an integration-test concern. Where a coordinating
function also branches on what those functions return, its branches are unit tested,
with mocks of the functions it calls. A final abstraction before an external boundary
(a database write, a subprocess invocation, an HTTP call) that only passes the call
through is similarly not meaningful to unit test in isolation; its behaviour is
proven by integration tests against the real boundary or a well-defined double of
it.

**An adapter over a client library.** An adapter wraps a client library for a service
the codebase does not own. Its own logic is the request it builds from its arguments
and the error of its own that it raises for each error the library raises. A unit test
proves that logic over a mock of the library's client class. The mock is built from
that class, so a call to a method the class does not have fails the test, and the
answers it gives are built from the library's own response and error types.

Such a test proves the adapter's side only. That the service gives the answer, or the
library raises the error, that the mock was programmed with is the test's premise. Each
premise is cited from the service's documentation or verified against the live
service, as [Testing](testing.md), "A dependency's documented guarantee is cited; a
double of it is verified live", says of any claim about a dependency. The design names
each premise that is neither.

A failure the live service cannot be asked to produce, such as an outage or a denied
permission, is proven by this test alone, and the design says so.

## Integration tests

**What they cover:** request-to-response paths with the full application stack
running — the real application, a real database, its dependency container wired —
and a controlled double only at the external boundary. Orchestration, background job
processing, retry behaviour, and error propagation are proven here, not in unit
tests.

**What they do not cover:** every edge case of data transformation, which belongs in
unit tests. An integration test needs one representative case per behaviour of the
external double, not exhaustive parametrization.

**The external boundary:** any I/O that crosses a process boundary — a subprocess
invocation, a call to a service the codebase does not own, a blockchain RPC call. A
test doubles it at the point the codebase's own code wraps that boundary
([Implementation](implementation.md#an-external-program-or-service-is-reached-through-one-component)),
not deeper.

Integration takes three forms, each named by what it runs:

- **Application integration** drives the running application in process, through
  its typed client ([Application integration tests](integration-tests.md)).
- **Library integration** drives a library's public API against the real storage it
  owns — a real embedded database, say — with collaborators it does not own
  injected, and no application. A library has no application, so this is what
  integration means for it. Such tests prove durable behaviour a unit test with
  doubled collaborators cannot: transaction boundaries, locking, and
  independent-session concurrency. They do not replace the application integration
  tests of a service composing the library, which remain the tests of that
  service's wire contract. A service's migration test with no application — its
  migration chain against real storage — is library integration too. A
  library test that exercises a real database but sits among the unit tests moves to
  the integration tests when it is next touched.
- **External-process integration** runs real external processes the test starts,
  such as a proxy and its client. It is skipped in the default suite where their
  binaries are absent, and run in a gate that fails on a skip.

## Smoke tests

**What they cover:** stateless, idempotent verification that a deployed stack is
wired correctly — services can reach each other, authentication is enforced, health
endpoints respond, expected routes exist.

**What they do not cover:** service semantics. By the time a smoke test runs,
semantics have already been proven by integration tests. A smoke test verifies that
a health endpoint answers 200 and that a protected endpoint answers 401 without
valid credentials; it does not submit a real job and poll for completion. A smoke
check that writes state belongs in an integration test instead.

## System tests

**What they cover:** cross-service contracts — scenarios that need two or more
services to interact over the network to produce a meaningful result
([System test scenarios](system-tests.md)).

**What they do not cover:** anything already covered by the three levels above.
These tests are expensive to run and brittle to maintain; they are minimal in count
and cover only the cross-service contract, not any one service's internal logic.

## What each level proves of each kind of function

The kinds are those of
[Implementation, "Separate creation from use"](implementation.md#separate-creation-from-use).

| Kind | Unit tests | Integration tests |
|---|---|---|
| Creates, by building or parsing what it is given | exhaustive | none of its own |
| Creates, by fetching | the structure built from each kind of answer, and the error raised for each failure, with the client it fetches through mocked | that a real call returns the answer the unit tests gave the mock |
| Calculates | exhaustive | none of its own |
| Coordinates | each branch, with mocks of the functions it calls passed in | that the real functions work together in sequence |

A repository class, for example, builds an order from the rows its database client
returns. Its unit tests mock the client with expected rows and cover every form an
order takes. Its integration test runs the real query against a real database and
shows that the rows match the ones the unit tests used. Both take the rows from one
[contract fixture](contract-fixtures.md), so the mock and the database cannot drift
apart unnoticed.

What only the real dependency can show, such as a query selecting the right rows, a
constraint, a lock or a transaction, is an integration test's to prove.

## Coverage between the levels

Duplicating coverage across levels creates maintenance burden without a
corresponding safety benefit: a change should need its assertions updated in one
place.

| Concern | Unit | Integration | Smoke | System |
|---|---|---|---|---|
| Calculation, decision, transformation, and parsing logic | ✅ exhaustive | one happy path | ❌ | ❌ |
| Request/response model validation rules | ✅ exhaustive | ❌ | ❌ | ❌ |
| Orchestration / job lifecycle | branching logic only | ✅ exhaustive | ❌ | ❌ |
| Retry / backoff arithmetic | ✅ | one case | ❌ | ❌ |
| Auth middleware enforcement | ❌ | ✅ | one case | ❌ |
| Client ↔ API contract | ❌ | ✅ | ❌ | ❌ |
| Service-to-service wiring | ❌ | ❌ | ✅ | ❌ |
| Cross-service business flow | ❌ | ❌ | ❌ | ✅ |

## Aggregate test targets

A build target that aggregates several projects' tests runs every included project's
default tests. A project's own target stays useful for focused work, but the
aggregate's contract is complete coverage, not a curated subset.
