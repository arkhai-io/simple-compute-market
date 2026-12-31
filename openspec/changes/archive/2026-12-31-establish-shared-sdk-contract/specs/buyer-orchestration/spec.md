## ADDED Requirements

### Requirement: A production buyer reaches a storefront only through its client

A production buyer MUST send every storefront request through that market's generated storefront client, and MUST NOT build a storefront route, sign a storefront request or verify its answer itself. The shared buyer loop MUST state the storefront calls it makes and receive them from the market's buyer. An opening MUST carry its settlement selection as the request's own member, beside the proposal, and a buyer whose policy rejects a counter MUST end the negotiation with the action `exit`.

#### Scenario: A buyer opens with a selection and no amount

- **WHEN** a buyer opens a negotiation selecting an option that bargains no amount
- **THEN** the request carries `settlement_selection` beside the proposal, and the proposal holds none

#### Scenario: A buyer's policy rejects a counter

- **WHEN** a buyer's policy chain rejects the seller's counter
- **THEN** the storefront receives a continuation whose action is `exit` with the policy's reason, and the buyer reports the rejection

#### Scenario: A settle's answer is lost

- **WHEN** a buyer sends a settle again because its answer did not arrive
- **THEN** the client sends the first request's ID and origin, and the storefront resolves it as an exact retry

## MODIFIED Requirements

### Requirement: The typed client settles Agreement deals apart from EVM deals

The typed storefront client MUST settle an Agreement-settled deal with `settle_agreement(negotiation_id)` only where the domain has no buyer lifecycle route, which sends only the negotiation ID and the signer's principal; where the route exists the storefront client's lifecycle commit replaces it.

#### Scenario: A buyer settles a payments deal through the typed client

- **WHEN** a buyer settles an accepted Arkhai payments API-credit deal with `settle_agreement`
- **THEN** the request carries the negotiation ID and the buyer's principal and no EVM fields

#### Scenario: A buyer commits a VM payments deal

- **WHEN** a buyer has approved the mandate of a VM deal
- **THEN** it sends `commit` through the storefront client's lifecycle operation, not `settle_agreement`

### Requirement: Compute buyers end delivery through the canonical lifecycle client

The VM and bare-metal buyer end commands MUST end a deal through the buyer half's `end`, with the accepted buyer's profile signer and storefront trust, and its once-only end MUST use the storefront client's lifecycle end of delivery, `end_delivery(negotiation_id)`. The canonical verb is `end` in both domains — `market end` and `market bare-metal end` — registered from the buyer half's shared command, not a domain-only transport, so both take the same options and print the same result: the end's progress, the storefront's delivery read and whether capacity is released. `market bare-metal teardown` MUST remain a deprecated alias of `market bare-metal end` for one release: it prints a notice naming `end`, ends the deal as `end` does, and keeps the output its callers parse — the end's progress alone, exiting 0.

#### Scenario: A bare-metal buyer tears down

- **WHEN** the buyer runs `market bare-metal end` for its committed deal
- **THEN** it uses the same lifecycle operation of its storefront's client as the VM end verb and keeps the signed response

#### Scenario: A buyer runs the deprecated teardown

- **WHEN** the buyer runs `market bare-metal teardown` for its committed deal
- **THEN** a notice names `market bare-metal end`, the deal ends exactly as `end` ends it, and the command prints the end's progress alone

#### Scenario: A buyer leaves a reserved deal

- **WHEN** a buyer ends delivery on a `once`-only hosted deal or a current Alkahest deal without a lifecycle payment adapter
- **THEN** it sends `end_delivery` without trying an unsupported payment stop or claiming a refund

#### Scenario: The storefront is down

- **WHEN** a buyer's rate-part stop is accepted but the storefront cannot receive the hint
- **THEN** the command reports the accepted stop and unacknowledged hint separately and does not claim the resource was torn down

#### Scenario: The buyer obtains a site report

- **WHEN** the buyer's lifecycle read returns a site-signed `lease_ended` report
- **THEN** the buyer stores its exact bytes and proof even if it has no independently trusted site identity to verify it, without treating it as a payment authority record
