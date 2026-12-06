## Why

The inference deal scenario proves a purchase buys a number of requests, but
it waits on wall-clock windows (a one-second poll outlasting the gate's verify
cache after a top-up), asserts only the status of a refusal, which the gateway
and the model stub share for an unknown model, and reads a balance only from
delivered credentials: a charge is inferred by counting requests until one is
refused.

## What Changes

- **No wall-clock waits.** The lane runs the gate with no verify cache; the
  model stub gains a request journal, a stepped release of stream chunks, and
  programmed faults, so a scenario synchronizes on what happened rather than
  on time.
- **Balances asserted directly**, through the buyer balance route, before and
  after the first purchase, after a request, and after a top-up. Expected
  charges are literal constants from the stub's token table, not read back
  from the response's usage.
- **Precise refusals.** An unlisted model, an exhausted balance and an
  out-of-scope key each have their own code and body, and the stub's journal
  shows no upstream call for any of them.
- **New scenarios:** a streamed charge, an upstream failure that costs
  nothing, settlement re-drive and idempotency, and metered charges against
  expected token counts.
- **Lane parity**: whatever `test-compatibility` requires of every lane that
  the inference lane still lacks; it already composes the payments and
  mediation doubles.

## Capabilities

### Modified Capabilities

- `inference`: the end-to-end scenarios that prove its charging.
- `test-compatibility`: the inference lane meets the lane requirements.

## Non-Goals

- Multi-seller discovery, concurrency, revocation mid-stream, key rotation,
  and a lane against a protected real model server: `qualify-inference-market`'s.

## Dependencies and Related Changes

- **Depends on** `report-api-family-balances-to-buyers` (the route every
  balance assertion reads) and `meter-inference-usage` (the charges asserted).

## Impact

- Touched: the inference scenarios, the model stub, the inference lane's
  Compose stack and configuration.
- Wire: none. Database: none.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `test-compatibility`.
- [x] `docs/development/TESTING.md` — the inference lane and its doubles.

## Status

Design phase. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
