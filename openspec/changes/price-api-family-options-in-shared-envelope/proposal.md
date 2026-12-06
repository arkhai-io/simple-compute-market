## Why

Inference states its price twice: the option must price one credit at one
base unit, and the model card's `rate_card` states whole base-unit rates with
an `asset` of its own. Two statements of one price can disagree, and whole
base units cannot name a fraction of one, so a per-token price on a fiat asset
is either unrepresentable or rounded. The numbers around the price are capped
unevenly: a purchase's credits stop at 2^53-1, a key's balance is a 64-bit
integer column with no guard on its running sum, and the TypeScript gate port
parses a balance as a JSON number.

## What Changes

- **Token rates in the shared envelope.** Prompt, completion and cached-token
  rates per million tokens, and any per-request charge, go in the option's
  `price.rates` as decimal text, in the `{asset, rate, per}` entries the VM
  domain's listings already state. That envelope is parsed today in the VM
  domain's own listings code; whether its parser moves into a kit is settled
  in design.
- **One asset.** `rate_card.asset` is removed; the option's asset is the only
  statement of what the listing is priced in.
- **Exact quantities.** Quantities and balances travel as decimal text on the
  wire and are stored in a column that cannot overflow.
- **Filtering.** The inference registry filter specification bounds prices
  through the shared envelope.

## Capabilities

### Modified Capabilities

- `inference`: the rate card's rates live in the shared envelope; the card
  carries no asset.
- `api-family`: quantities and balances are exact beyond 2^53.
- `api-credits`: its option price uses the same envelope.

## Non-Goals

- No change to how a charge is derived from a usage record beyond the
  representation of its rates.
- No settlement mechanism change; that is
  `settle-inference-through-arkhai-payments`'.

## Dependencies and Related Changes

- **Depends on** nothing open.
- Owns the change index's unowned row for `rate_card.asset`.
- Required by `settle-inference-through-arkhai-payments`, which prices in a
  fiat asset.

## Impact

- Touched: the inference domain's listing models, materialization and filter
  specification; the api family's contracts, authority and selling library;
  the VM domain's envelope parser.
- Wire: the inference listing's price moves into the envelope; quantities and
  balances become decimal text. Database: the authority's balance and quantity
  columns. Compatibility: owed to whatever the release record says was
  deployed; settled in design.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `api-credits`.
- [x] `docs/development/ARCHITECTURE.md` — the rate card term.

## Status

Design phase. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
