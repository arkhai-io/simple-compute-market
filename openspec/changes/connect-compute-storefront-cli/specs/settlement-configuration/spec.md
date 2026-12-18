## ADDED Requirements

### Requirement: A connected paid storefront holds Arkhai payments on payout readiness

A storefront whose configuration names an installed `paid` storefront connection MUST
treat Arkhai payments as unready, with the blocker `payout_not_ready`, unless it holds a
payout status the connection service signed whose state is `ready` and whose `valid_until`
has not passed. It MUST read that status at preflight, signed by its principal, and MUST
fail closed on `pending`, `incomplete`, `error`, an expired answer or no answer. Every other
mechanism's readiness, contact among them, MUST be unaffected, and a storefront configured
with no connection MUST judge Arkhai payments readiness as before.

#### Scenario: Payouts are ready

- **WHEN** a connected paid storefront's preflight reads a signed `ready` status within its validity
- **THEN** Arkhai payments is ready and its options publish

#### Scenario: Payout status cannot be read

- **WHEN** the connection service does not answer a connected paid storefront's status request
- **THEN** Arkhai payments is unready with `payout_not_ready`, and its contact options still publish

#### Scenario: A manually configured storefront

- **WHEN** a storefront with Arkhai payments configured and no connection runs its preflight
- **THEN** no payout status is read and its readiness is judged as before
