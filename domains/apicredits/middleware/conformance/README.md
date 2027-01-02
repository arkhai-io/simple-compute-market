# Middleware conformance fixtures

`session.json` is the shared behavioral contract for the API-credits
gating middleware. All three implementations reproduce this recorded
session exactly: Python (`../python`, the reference, which also gates
the e2e sample service), TypeScript (`../typescript`), and Rust
(`../rust`). Keeping the trace in data (not in each language's test
code) is what makes "identical behavior across three languages" a
checkable claim rather than a hope.

`calls.json` is the shared contract for the clients beneath the gates: each
call a client makes of the credits service, the answer the service gives it, and
what the client makes of that answer.

## What a call asserts

Each implementation makes every call and compares its client's result with
`result`. It also holds the request it sent (its path, method and body) and the
answer it read to the credits service's specification,
`domains/apicredits/service/src/apicredits_service/openapi.json`, as it holds the
answers `session.json` scripts. `operation` is the specification's
`operationId`. Each suite also changes a path, a body and an answer in a copy of
the specification, and fails unless the calls are told apart from it.

- Python — `python/tests/test_specification.py`
- TypeScript — `typescript/test/specification.test.ts`
- Rust — `rust/tests/specification.rs`

## What a step asserts

Each step feeds one request's `Authorization` header to the gate and
checks:

- `expect.allowed` / `expect.status` — the gate's decision (allow → the
  request reaches the app; otherwise the deny status).
- `expect.error` — the machine-readable code in the deny body
  (`missing_api_key`, `invalid_api_key`, `key_revoked`,
  `insufficient_credits`). Clients dispatch on this, not the status.
- `expect.purchase` — whether the deny body carries the `purchase`
  pointer (present on exhaustion/revocation so a client can re-enter the
  buy loop; absent on missing/invalid-key denials, which are not a
  credit problem).
- `verify_calls` / `consume_calls` — how many calls to the tokens
  service this single step triggered. These pin the two stateful
  behaviors: a repeated key skips `verify` (the short-TTL cache), and a
  key already known-exhausted denies with **zero** consume calls.

## The scripted service

`service.verify[key_id]` and `service.consume[key_id]` are ordered
response lists; a harness replays them in order and repeats the last
entry once exhausted. `verify` responses are always HTTP 200 (the real
service returns validity in the body); `consume` responses carry their
own `status` (200 on success, 402 on `insufficient_credits`). The gate
runs with `flush_interval_seconds = 0`, so every charge is a
synchronous consume and the call trace is deterministic.

## Implementing a harness

1. Stand up a mock credits service that records `verify`/`consume` calls
   per key and replays the scripted responses, and drive the **real**
   HTTP client against it (not a stub) so request shape and response
   parsing are validated too. The three reference harnesses do this with
   `httpx.MockTransport` (Python) and a real in-process HTTP server
   (`node:http` in TypeScript, `axum` in Rust).
2. Build the gate from `config`.
3. For each step: snapshot the call counters, call the gate with the
   step's `Authorization`, then assert the decision and the per-step
   call deltas.

The reference harnesses (identical structure in each language):

- Python — `python/tests/conformance_runner.py`
- TypeScript — `typescript/test/conformanceRunner.ts`
- Rust — `rust/tests/conformance.rs` (+ `rust/tests/common/mod.rs`)

## Scope: these fixtures do not cover service authentication

`session.json` pins the gate's *inbound* contract — the end user's
`Authorization` header, the allow/deny decision, the deny body, and the
verify/consume call counts — and `calls.json` the client's paths, bodies and
answers. Neither says how a middleware authenticates itself to the credits
service on the way out.

That matters, because it differs between the implementations. A credits
service with an identity authenticates every operation but its probes against
the marketplace's version 3 request profile and signs every
response to them, including refusals. The service accepts signed requests **or** the legacy
`X-Admin-Key` shared secret, never both, chosen by its own configuration.

- **Python** signs (`apicredits_middleware.signing`), gated behind the
  `signed` extra. It works against either service configuration.
- **TypeScript** and **Rust** send the shared secret only. They work
  against a service that has not enabled signed authentication, and are
  refused by one that has — including the compose topology in this
  repository, where it is enabled.

So all three reproduce both fixtures exactly, and are
behaviourally identical in everything they assert. They are not
interchangeable deployments.

Closing that gap needs a validation path for the TypeScript and Rust
clients before signing support, because neither has an end-to-end scenario:
signing code for them could pass its own language's unit tests, satisfy
these fixtures, and still be refused by a real service — which is precisely
the failure they cannot see.
