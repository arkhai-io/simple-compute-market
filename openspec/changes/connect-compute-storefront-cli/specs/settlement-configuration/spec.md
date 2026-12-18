## ADDED Requirements

### Requirement: A connected paid storefront holds Arkhai payments on payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` (`[StorefrontConnection.installed]`, `case = "paid"`) MUST treat Arkhai payments as
unready, with the blocker `payout_not_ready`, unless it holds a payout status the connection
service signed whose state is `ready` and whose `valid_until` has not passed. It MUST read
that status at preflight, signed by its principal, from the service whose origin and
principals it resolves from the seller-services document its `[StorefrontConnection]`
section pins, accepted as the seller CLI accepts it, and MUST fail closed on `pending`,
`incomplete`, `error`, an expired answer, no answer, or a service it cannot resolve. Every
other mechanism's readiness, contact among them, MUST be unaffected. A storefront configured
with no connection, or with an `introductions` connection, MUST read no payout status and
MUST judge Arkhai payments readiness as before. An installed marker without a connection id
or with an unknown case MUST be refused at startup.

#### Scenario: Payouts are ready

- **WHEN** a connected paid storefront's preflight reads a signed `ready` status within its validity
- **THEN** Arkhai payments is ready and its options publish

#### Scenario: Payout status cannot be read

- **WHEN** the connection service does not answer a connected paid storefront's status request
- **THEN** Arkhai payments is unready with `payout_not_ready`, and its contact options still publish

#### Scenario: A manually configured storefront

- **WHEN** a storefront with Arkhai payments configured and no connection runs its preflight
- **THEN** no payout status is read and its readiness is judged as before

#### Scenario: An introductions connection

- **WHEN** a storefront whose installed connection's case is `introductions` runs its preflight
- **THEN** no payout status is read and Arkhai payments readiness is judged as before

#### Scenario: The service document cannot be resolved

- **WHEN** a connected paid storefront's pinned seller-services document does not verify, has expired, or is not configured
- **THEN** Arkhai payments is unready with `payout_not_ready`, no status request is sent, and its contact options still publish

#### Scenario: A malformed marker

- **WHEN** the installed marker names a case other than `paid` or `introductions`
- **THEN** the storefront refuses to start, naming the setting
