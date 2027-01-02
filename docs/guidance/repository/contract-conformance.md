---
tags: [repository, testing]
---

# Contract conformance

How this repository's independent implementations of one protocol are held to it.

## Cross-language contract conformance

This repository's independent implementations of one protocol are held to
[`conformance-tests.md`](../engineering/conformance-tests.md).

**Current example:** the API-credits gating middleware's Python
(reference implementation), TypeScript, and Rust ports all replay
`domains/apicredits/middleware/conformance/session.json` — one recorded
session of requests against the gate, with each step asserting the
allow/deny decision, the deny body's machine-readable error code,
whether a `purchase` pointer is present, and call counts against the
stateful collaborators the step is meant to exercise (cache-hit
skipping, zero-calls-on-known-exhaustion). See
`domains/apicredits/middleware/conformance/README.md` for what each step
field asserts, and the runners at
`domains/apicredits/middleware/python/tests/conformance_runner.py`,
`domains/apicredits/middleware/typescript/test/conformanceRunner.ts`,
and `domains/apicredits/middleware/rust/tests/conformance.rs`.
Beside it, `calls.json` records each call the ports' clients make of the API-credit
service, the answer, and what the client makes of it. Each port also holds the requests
it sends and the answers it reads to that service's `openapi.json`.

**The signed profile is held the same way.** `kit/identity` ships two files of examples
in `market_identity.fixtures`, which every signer and verifier replays, whatever its
language: `market_v3.json`, whole signed requests and answers, and
`signed_resources.json`, the resource a template gives for a request and the requests it
refuses, one for each boundary of the rules
([`service-api-contracts`, "The two extensions"](../../../openspec/specs/service-api-contracts/architecture.md#the-two-extensions)).
