## ADDED Requirements

### Requirement: A connected paid storefront holds Arkhai payments on payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` (`[StorefrontConnection.installed]`, `case = "paid"`) MUST treat Arkhai payments as
unready, with the blocker `payout_not_ready`, unless it holds a payout status the connection
service signed whose state is `ready` and which is still trusted: its `valid_until`, less the
configured clock margin, has not passed on the storefront's clock.

The storefront MUST read that status apart from readiness evaluation, in its
`payout-status-probe` lifecycle loop, registered only for a `paid` connection, with the
pause and explicit step every storefront loop has. A step MUST resolve the service's origin
and principals from the seller-services document its `[StorefrontConnection]` section pins,
accepted as the seller CLI accepts it, request the payout status signed by the storefront's
principal with every call bounded by a timeout, verify the answer, and keep it as the
probe's last result. The loop's timer MUST step once per configured probe interval, and
the probe's timeout plus the clock margin before a held `ready` status stops being trusted,
and MUST NOT step sooner than one interval after its last step, whatever that instant
computes. The interval, the timeout and the clock margin MUST be settings of `[StorefrontConnection]`,
the interval 30 seconds and the margin 60 seconds by default. Arkhai payments readiness MUST
read the probe's last result and MUST NOT call the connection service itself. A `ready`
status MUST NOT be trusted once its `valid_until` less the clock margin has passed, whether
or not the loops are held.

The blocker MUST state its kind from its cause: `authority` for a signed `pending`,
`incomplete` or `error` status; `configuration` for a missing `[StorefrontConnection]`
section, or a document that fails its signature or names another environment;
`reachability` for no answer, a `ready` status no longer trusted with no fresh one, a
`ready` status already untrusted when it arrives, under a code of its own saying the
service's validity is shorter than the clock margin, a document that cannot be fetched or
is served past its validity, or no probe since start.
Every other mechanism's readiness, contact among them, MUST be unaffected.
A storefront configured with no connection, or with an `introductions` connection, MUST read
no payout status and MUST judge Arkhai payments readiness as before. An installed marker
without a connection id or with an unknown case MUST be refused at startup.

#### Scenario: Payouts are ready

- **WHEN** a connected paid storefront's payout status probe holds a signed `ready` status within its validity
- **THEN** Arkhai payments is ready and its options publish

#### Scenario: Readiness calls nothing

- **WHEN** a connected paid storefront evaluates readiness for several publication candidates in one cycle
- **THEN** no request reaches the connection service but those its payout status probe sends

#### Scenario: Not yet probed

- **WHEN** a connected paid storefront has started and its payout status probe has not yet stepped
- **THEN** Arkhai payments is unready with the reachability blocker `payout_not_ready`

#### Scenario: Payout status cannot be read

- **WHEN** the connection service does not answer a connected paid storefront's payout status probe
- **THEN** Arkhai payments is unready with the reachability blocker `payout_not_ready`, and its contact options still publish

#### Scenario: The service answers again

- **WHEN** a step of the payout status probe reads a signed `ready` status after the service stopped answering
- **THEN** Arkhai payments is ready again, without a restart

#### Scenario: Payouts are not ready

- **WHEN** a connected paid storefront's payout status probe reads a signed `pending` status
- **THEN** Arkhai payments is unready with the authority blocker `payout_not_ready`

#### Scenario: Payouts become ready

- **WHEN** a step of the payout status probe reads a signed `ready` status after a `pending` one
- **THEN** Arkhai payments is ready from that step on

#### Scenario: A ready status expires

- **WHEN** the probe's last result is a `ready` status whose `valid_until` less the clock margin has passed and no fresh one was read, the loops held or not
- **THEN** Arkhai payments is unready with the reachability blocker `payout_not_ready`

#### Scenario: A ready status is renewed before it lapses

- **WHEN** a connected paid storefront holds a `ready` status and the connection service answers the probe within its timeout
- **THEN** the probe reads a fresh `ready` status before the held one stops being trusted, and Arkhai payments stays ready throughout

#### Scenario: A ready status shorter than the margin

- **WHEN** the connection service answers every probe with a `ready` status whose `valid_until` less the clock margin has already passed when it arrives
- **THEN** Arkhai payments is unready with a reachability blocker whose code says the service's validity is shorter than the margin, and the probe steps no sooner than one interval after its last step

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
`paid` MUST NOT accept a deal settling through Arkhai payments unless its payout status
probe's last result, the one Arkhai payments readiness reads, is a payout status the
connection service signed whose state is `ready` and which is still trusted. Its acceptance
MUST read that result and MUST NOT call the connection service itself. Without one it MUST
refuse the acceptance, whether or not the listing is open or held, with a retryable refusal
the storefront answers 503 with `error` `payout_not_ready`, leaving the negotiation open and
unchanged so the buyer may accept again; a signed not-ready status and an unknown one MUST be
answered alike, telling the buyer nothing of the seller's payout state, and the storefront
client MUST classify the refusal as retryable by a new acceptance request, with a new
request id. An exact retry of the refused request MUST be answered with its recorded 503,
as the accept route answers every exact retry. Acceptance of every other mechanism,
and acceptance at a storefront with no connection or an `introductions` connection, MUST be
unaffected.

#### Scenario: A held listing during an outage

- **WHEN** a buyer accepts an Arkhai payments option of a held listing while the connection service does not answer the storefront's status request
- **THEN** the storefront answers 503 `payout_not_ready`, leaves the negotiation open, and accepts no deal through Arkhai payments

#### Scenario: Payouts pending at acceptance

- **WHEN** a buyer accepts an Arkhai payments option while the probe's last result is a signed `pending` status
- **THEN** the storefront answers 503 `payout_not_ready` exactly as for an unknown status, naming no payout state

#### Scenario: Payout status returns

- **WHEN** the buyer accepts again, by a new acceptance request, after a step of the payout status probe has read a fresh signed `ready` status
- **THEN** the deal is accepted

#### Scenario: An exact retry of a refused acceptance

- **WHEN** the buyer resends the refused acceptance with the same request id and body after a step has read a fresh signed `ready` status
- **THEN** the storefront answers the recorded 503 `payout_not_ready` again, and accepts no deal on that request

#### Scenario: A ready status expires before acceptance

- **WHEN** a buyer accepts an Arkhai payments option after the probe's last `ready` status has stopped being trusted
- **THEN** the storefront refuses the acceptance with `payout_not_ready`

#### Scenario: A storefront without a paid connection

- **WHEN** a buyer accepts an Arkhai payments option at a storefront with no connection
- **THEN** no payout status is consulted and acceptance is judged as before

## MODIFIED Requirements

### Requirement: Readiness blockers state their kind

Every mechanism's readiness blocker MUST carry a kind: `configuration`, which the
storefront's own configuration causes and only an operator can clear; `reachability`,
raised because a dependency the mechanism needs could not be reached, or has not yet been
probed, to determine readiness; or `authority`, which an authority the mechanism depends on
states, under its signature, after it was reached, and which the seller clears at that
authority rather than in the storefront's configuration. The kind MUST be set on every
blocker: by each mechanism's preflight on the blockers it reports, and by the settlement
runtime on the `not_configured` and `disabled` blockers it builds itself, which are
configuration blockers. Status MUST report it. A mechanism whose readiness contacts nothing
and reads no probe's result reports only configuration blockers. A disabled section's
readiness MUST list, after `disabled`, the configuration blockers its mechanism's preflight
reports for it.

#### Scenario: A chain cannot be reached

- **WHEN** Alkahest's chain probe cannot reach a configured chain
- **THEN** its blocker is the reachability blocker `alkahest.chain_unreachable`

#### Scenario: A required contract is not deployed

- **WHEN** Alkahest's chain probe reaches a chain that has no code at an address its
  address configuration requires
- **THEN** its blocker is the configuration blocker `alkahest.contract_missing`

#### Scenario: A wallet is missing

- **WHEN** Alkahest's seller wallet states no address and has no key to derive one from
- **THEN** its blocker is a configuration blocker

#### Scenario: A mechanism is disabled

- **WHEN** a mechanism's section is absent or disabled
- **THEN** the settlement runtime's `not_configured` or `disabled` blocker is a
  configuration blocker

#### Scenario: A disabled section could not settle

- **WHEN** a seller's Alkahest section is disabled and lacks its wallet key
- **THEN** its readiness reports `disabled` followed by the configuration blocker naming
  the problem, and no reachability blocker

#### Scenario: An authority states the seller cannot settle yet

- **WHEN** a connected paid storefront's payout status probe reads a signed `pending`
  status from the connection service
- **THEN** Arkhai payments' blocker is the authority blocker `payout_not_ready`, and status
  reports its kind as `authority`
