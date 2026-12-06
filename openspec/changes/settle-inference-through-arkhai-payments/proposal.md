## Why

Inference cannot go to market without card payments through Stripe. The
inference storefront refuses at startup any settlement mechanism but Alkahest,
though the api family's selling library for `arkhai.payments.v1` exists and
API credits composes it.

## What Changes

- **Arkhai payments beside Alkahest.** The inference storefront and buyer
  compose `arkhai.payments.v1` beside Alkahest; the startup refusal is removed.
- **A purchase is a once-only payment part** funding a block of credit, as API
  credits sells today.
- **Earnings held through the dispute window** the option states.
- **Manual disputes** follow the period-billing goal's minimum: a case filed
  over held earnings, with the seller's signed usage receipts as evidence.
- **A reversed payment.** The ruling sets the money; the storefront cancels
  the unused allowance of the purchase the ruling reverses. That needs each
  credit spent attributed first-in-first-out across a key's top-ups, and a
  cancellation that is idempotent. The same applies to API credits.

## Capabilities

### Modified Capabilities

- `inference`: listings may settle through `arkhai.payments.v1`.
- `api-family`: a reversed payment cancels the purchase's unused allowance;
  spending is attributed to purchases first-in-first-out.
- `api-credits`: the reversal rule applies to its keys.

## Non-Goals

- No periodic reserve-then-settle billing: it needs a payments-service
  contract that does not exist yet.
- No change to the payments service.

## Dependencies and Related Changes

- **Depends on** `price-api-family-options-in-shared-envelope`: a fiat price
  needs the shared envelope's decimal rates.
- Replaces the inference goal's scope exclusion of a fiat option.

## Impact

- Touched: the inference storefront's composition and configuration, its
  buyer plugin, the api family's selling and authority code for reversal and
  attribution; the inference lane gains the payments and mediation doubles.
- Wire: none new beyond the payments mechanism's existing parts. Database:
  attribution of spending to purchases.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `api-credits`.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the inference stack's
      payments configuration.

## Status

Design phase. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11); the reversal rule is the owner's decision
on that review.
