## ADDED Requirements

### Requirement: A connected paid storefront holds Arkhai payments on payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` (`[StorefrontConnection.installed]`, `case = "paid"`) MUST treat Arkhai payments as
unready, with the blocker `payout_not_ready`, unless it holds a payout status the connection
service signed whose state is `ready` and whose `valid_until` has not passed. It MUST read
that status at preflight, signed by its principal, from the service whose origin and
principals it resolves from the seller-services document its `[StorefrontConnection]`
section pins, accepted as the seller CLI accepts it. The blocker MUST state its kind from
its cause: `configuration` for a signed `pending`, `incomplete` or `error` status, a missing
`[StorefrontConnection]` section, or a document that fails its signature or names another
environment; `reachability` for no answer, a `ready` status past its `valid_until` with no
fresh one, a document that cannot be fetched or is served past its validity, or no status
read since start. Every other mechanism's readiness, contact among them, MUST be unaffected.
A storefront configured with no connection, or with an `introductions` connection, MUST read
no payout status and MUST judge Arkhai payments readiness as before. An installed marker
without a connection id or with an unknown case MUST be refused at startup.

#### Scenario: Payouts are ready

- **WHEN** a connected paid storefront's preflight reads a signed `ready` status within its validity
- **THEN** Arkhai payments is ready and its options publish

#### Scenario: Payout status cannot be read

- **WHEN** the connection service does not answer a connected paid storefront's status request
- **THEN** Arkhai payments is unready with the reachability blocker `payout_not_ready`, and its contact options still publish

#### Scenario: Payouts are not ready

- **WHEN** a connected paid storefront's preflight reads a signed `pending` status
- **THEN** Arkhai payments is unready with the configuration blocker `payout_not_ready`

#### Scenario: A published paid-only listing's payouts become not ready

- **WHEN** an open listing whose only option is Arkhai payments loses its `ready` status to a signed `pending` one
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same listing identity on the first cycle after a `ready` status

#### Scenario: A published paid-only listing's payout status cannot be read

- **WHEN** an open listing whose only option is Arkhai payments loses its `ready` status because the connection service stops answering
- **THEN** the listing is held on its last-published terms, and no listing gains a paid option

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

### Requirement: A connected paid storefront accepts no Arkhai payments deal without current payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` MUST NOT accept a deal settling through Arkhai payments unless it holds a payout
status the connection service signed whose state is `ready` and whose `valid_until` has not
passed. Without one it MUST refuse the acceptance with `payout_not_ready`, which the buyer
may retry, whether or not the listing is open or held. Acceptance of every other mechanism,
and acceptance at a storefront with no connection or an `introductions` connection, MUST be
unaffected.

#### Scenario: A held listing during an outage

- **WHEN** a buyer accepts an Arkhai payments option of a held listing while the connection service does not answer the storefront's status request
- **THEN** the storefront refuses the acceptance with `payout_not_ready`, and accepts no deal through Arkhai payments

#### Scenario: Payout status returns

- **WHEN** the buyer accepts again after the storefront has read a fresh signed `ready` status
- **THEN** the deal is accepted

#### Scenario: A storefront without a paid connection

- **WHEN** a buyer accepts an Arkhai payments option at a storefront with no connection
- **THEN** no payout status is consulted and acceptance is judged as before
