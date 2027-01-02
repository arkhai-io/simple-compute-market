---
tags: [engineering, testing]
---

# Testing

How a test is placed and what it must show. The levels themselves, and what each
may prove, are [Test levels](test-levels.md).

## Where a test goes

- Put a test at the lowest level that can meaningfully prove the behaviour
  ([Test levels](test-levels.md)).
- Prefer observable seams, injected dependencies, and deterministic test controls
  over sleeps or brute-force patching ([Test seams](test-seams.md),
  [Deterministic tests](test-determinism.md)).
- A difficult-to-test failure is evidence to consider a testability refactor, not
  permission to bypass the boundary.

## Diagnosing a failure

When a failure cannot be reproduced locally, report useful diagnostic steps, and
identify any design decision needed before changing behaviour.

## Registration and traffic are different proofs

A test that a connection, proxy, or route was admitted also carries traffic through
it. A peer can report a registration it cannot serve — a tunnel listed as running
whose remote port reaches nothing, an address delivered that routes elsewhere — and
only bytes sent end to end show the admission did what it claims. A reverse proxy's
admission test, for example, sends bytes from the proxy's public port to a listener
behind its client, and a proxy that outlives a reload carries traffic on a held
connection and on a new one.

## A dependency's documented guarantee is cited; a double of it is verified live

A test proves the repository's own claims about a dependency, never the dependency's
promises. Where the repository runs a pinned build of a dependency directly and
relies on a property its documentation states, such as a tool's reproducible output
or a library's ordering, the design cites that documentation. The tests then prove
only the repository's side: that it uses the dependency as the documentation
requires, and that it refuses what it must refuse. No test re-proves the documented
property.

Where the repository's tests put a double in place of a dependency, the double is the
repository's own claim about how the dependency behaves, and it is verified against
the live dependency
([System tests](system-tests.md#locally-verifiable-and-external-topology-scenarios)),
whatever the dependency's documentation says. A hosted service runs code the
repository does not pin, and is verified live for that reason too.

A dependency used directly whose property is undocumented, or whose documentation
the design does not rely on, is tested, and the design says why.

## A program written to try the work out is promoted or removed

A program written to exercise new work for the first time, against a local stack or a
provider's sandbox, is evidence of that work and is kept with its record. Where what
it proves must stay true, its assertions become tests at their levels before the work
closes. The program is then removed, or kept only as a demonstration a guide cites,
asserting nothing a test does not hold. A program that asserts and that no gate runs
goes stale without failing.

## Work is not complete because its own tests pass

A unit of work is not complete because the tests written with it pass. The tier that
runs the whole system end to end catches what no in-process test reports: a wire
contract whose two sides disagree, a service that starts cleanly and cannot do its
work, a configuration gap no unit test can see ([Test levels](test-levels.md),
"System tests").
