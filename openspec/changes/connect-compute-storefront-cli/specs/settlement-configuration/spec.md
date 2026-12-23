## ADDED Requirements

### Requirement: A connected paid storefront holds Arkhai payments on payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` (`[StorefrontConnection.installed]`, `case = "paid"`) MUST treat Arkhai payments as
unready, with the blocker `payout_not_ready`, unless its payout status probe's last result is
a status the connection service signed as ready and which is trusted at that moment, as "A
payout status is trusted only inside its window under proven clock bounds" requires.

The storefront MUST read that status apart from readiness evaluation, in its
`payout-status-probe` lifecycle loop, registered only for a `paid` connection, with the
pause and explicit step every storefront loop has. A step MUST resolve the service's origin
and principals from the seller-services document its `[StorefrontConnection]` section pins,
accepted as the seller CLI accepts it, request the payout status signed by the storefront's
principal, verify the answer, and keep it as the probe's last result. The loop's timer MUST
start a step once per configured probe interval, the first at startup. One configured budget
MUST bound the whole step, its document fetch, its status request and any retry included;
every request MUST be a fresh one under a new request id, and an answer to an earlier request
MUST NOT be used. Arkhai payments readiness MUST read the probe's last result and MUST NOT
call the connection service itself.

Only the last result counts, but for an authenticated negative it cannot be ordered after. A step that gets no answer, an answer that does not verify or is
outside the provider's published contract, or that fails a trust or clock check MUST end trust
in any earlier ready status at once. So MUST an authenticated negative, a signed state the
provider's published contract defines as payouts not being ready; a generic error, a refusal
of the request and a transport failure MUST NOT be read as one, and no answer that does not
verify may be read as readiness or as a signed negative. After an authenticated negative, a
ready status MUST NOT be trusted unless a step begun after it reads one later than the
negative by more than twice the provider's operating bound, ordered by instants the
producer's reviewed ordering contract signs and never by arrival or signing time; a failed
step in between MUST NOT clear the negative. No status and no remembered negative MUST be
carried over a restart. A newer ready status whose
window has not opened MUST grant nothing; the ready status before it MAY still count, within
its own window alone, only where the newer one verified, names the same connection, payee and
mode, and states a `read_at` no earlier than its own.

The blocker MUST state its kind from its cause: `authority` for an authenticated negative and
for a ready status that does not yet outrank it; `configuration` for a missing
`[StorefrontConnection]` section, a document that names another environment, a well-formed
signed document no configured directory principal signed, no configured source of the
host's clock proof, or one that does not apply to the process's time source or is not the
qualified source; `reachability` for every other cause, among them no answer, a generic
error, a status answer that does not verify, an unsigned gateway error and one signed by a
principal the document does not list included, a document that cannot be fetched, is served
past its validity or is no signed document, no published operating bound of the provider's
for the environment, no step since start, a ready status outside its window, a clock proof
that is stale, disrupted or contradicted, and an answer outside the contract. The mechanism's public readiness detail MUST carry the cause's
own reason, distinct for each, the action that clears it, and when the last step ran, and no
action MUST tell an operator to loosen a time check. Every other mechanism's readiness,
contact among them, MUST be unaffected, and so MUST the servicing of every deal already
accepted.

A storefront configured with no connection, or with an `introductions` connection, MUST read
no payout status and MUST judge Arkhai payments readiness as before, reading no clock proof
for it. An
installed marker without a connection id or with an unknown case MUST be refused at startup.

#### Scenario: Payouts are ready

- **WHEN** a connected paid storefront's payout status probe holds a signed ready status inside its window under current clock evidence
- **THEN** Arkhai payments is ready and its options publish

#### Scenario: Readiness calls nothing

- **WHEN** a connected paid storefront evaluates readiness for several publication candidates in one cycle
- **THEN** no request reaches the connection service but those its payout status probe sends

#### Scenario: Not yet probed

- **WHEN** a connected paid storefront has started and its payout status probe has not yet stepped
- **THEN** Arkhai payments is unready with the reachability blocker `payout_not_ready`

#### Scenario: Payout status cannot be read

- **WHEN** the connection service does not answer a step while the probe holds a ready status whose window has not ended
- **THEN** Arkhai payments is unready from that step on with the reachability blocker `payout_not_ready`, and its contact options still publish

#### Scenario: A generic error

- **WHEN** the connection service answers a step with a server error naming no payout state
- **THEN** the blocker is `reachability`, and an open paid-only listing is held rather than closed

#### Scenario: A replacement does not verify

- **WHEN** a step's answer is signed by a principal the document does not list while the probe holds a ready status
- **THEN** neither status is trusted, and the blocker is `reachability` with a reason naming the signature

#### Scenario: A gateway answers unsigned

- **WHEN** a proxy answers a step with an unsigned error page while an open paid-only listing is published
- **THEN** new paid work is held and the blocker is `reachability`, so the listing is held rather than closed

#### Scenario: A ready status too close to a negative

- **WHEN** a step reads a ready status whose instant is within twice the operating bound of an authenticated negative's
- **THEN** the negative stands with the `authority` blocker, until a step reads a ready status later than it by more than that

#### Scenario: The service answers again

- **WHEN** a step reads a fresh signed ready status, inside its window under current clock evidence, after the service stopped answering
- **THEN** Arkhai payments is ready again, without a restart

#### Scenario: Payouts are not ready

- **WHEN** a step reads an authenticated negative
- **THEN** Arkhai payments is unready at once with the authority blocker `payout_not_ready`

#### Scenario: Payouts become ready

- **WHEN** a step reads a signed ready status later than an authenticated negative by more than twice the operating bound, and the status is inside its window
- **THEN** Arkhai payments is ready from that step on

#### Scenario: A newer ready status is not yet in its window

- **WHEN** a step reads a coherent ready status whose window has not opened while the held one's has not ended
- **THEN** the held status counts until its own window ends and no longer, and the newer one counts once its window opens

#### Scenario: A step spends its budget on the document

- **WHEN** the seller-services document's fetch uses a step's whole budget
- **THEN** the step ends with no status read, and Arkhai payments is unready until a later step reads one

#### Scenario: A published paid-only listing's payouts become not ready

- **WHEN** an open listing whose only option is Arkhai payments loses its ready status to an authenticated negative
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same listing identity on the first cycle after a ready status is trusted, subject to every publication approval control that applies to it

#### Scenario: A published paid-only listing's payout status cannot be read

- **WHEN** an open listing whose only option is Arkhai payments loses its ready status because the connection service stops answering
- **THEN** the listing is held on its last-published terms, and no listing gains a paid option

#### Scenario: A manually configured storefront

- **WHEN** a storefront with Arkhai payments configured and no connection runs its preflight
- **THEN** no payout status or clock proof is read and its readiness is judged as before

#### Scenario: An introductions connection

- **WHEN** a storefront whose installed connection's case is `introductions` runs its preflight
- **THEN** no payout status or clock proof is read and Arkhai payments readiness is judged as before

#### Scenario: The service document cannot be resolved

- **WHEN** a connected paid storefront's pinned seller-services document does not verify, has expired, or is not configured
- **THEN** Arkhai payments is unready with `payout_not_ready`, no status request is sent, and its contact options still publish

#### Scenario: A malformed marker

- **WHEN** the installed marker names a case other than `paid` or `introductions`
- **THEN** the storefront refuses to start, naming the setting

### Requirement: A payout status is trusted only inside its window under proven clock bounds

A connected paid storefront MUST trust a signed ready payout status only while two bounds are
proven: its host's current clock proof, and the operating bound the payments service
publishes with its reviewed contract for the environment, within which each of a status's
`read_at` and `valid_until` stands of UTC as fixed at the issuer's observation, without
reliance on how the issuer's clock runs afterwards.

The clock proof MUST be evidence about the system clock the process's wall time source
reads, and MUST give no time: its bound on that clock's distance from UTC, drift included;
when it was observed and until when it holds; whether the clock was disrupted; its
generation; its source's identity; and the time source it applies to. Every instant of the
judgement MUST come from the process's one time source. Each judgement MUST read the proof,
read the source once, as `t`, and read the proof's source identity and generation again,
trusting nothing where either changed. The proof MUST have been observed before `t + 1`
and hold beyond `t + 1`, its instants being readings of the clock it is about. The earliest
instant MUST be `t` less the proof's bound and the latest `t + 1` plus it. The status MUST be trusted only while the earliest instant less the
operating bound is at or after its `read_at`, and the latest instant plus the operating bound
is before its `valid_until`; equality at `valid_until` MUST be expired.

A proof MUST NOT be applied to a time source it was not made about: under injected time no
proof a production setting can name MUST apply, and no setting MUST select test evidence. A
proof that does not apply, or is not from the qualified source, MUST grant no paid trust and
MUST NOT refuse startup or the time source.

The storefront MUST rely on the operating bound only under a reviewed publication that never
widens it within a compatible contract: a wider bound arrives only in an incompatible version
whose statuses the storefront's version refuses, shown by reviewed evidence that incompatible
versions fail closed, and without that evidence no widening is permitted.

The proof's generation MUST change across every lapse, disruption and restart of the proof's
source or of its qualified observer, never repeating one, and MUST NOT change on a routine
refresh of unbroken validity. A probe step MUST record it and the source's identity when it
begins and MUST NOT keep an answer as trusted when either has changed by the time the answer
is judged; every later judgement MUST compare them again. The storefront MUST NOT approximate it by polling the proof.

Readiness and acceptance MUST each make that judgement at the moment they read, from a clock
proof read then, with no call to any service. Where either bound is absent, where the proof
is past the instant it holds until or reports a disruption, or where its generation is not the
one the status was read under, the status MUST NOT be trusted, and MUST NOT be trusted again
until a probe step begun under current evidence has read a fresh one. A `read_at` later than
the latest instant plus the operating bound contradicts the evidence: neither that status nor
an earlier one MUST stay trusted, until such a step. A `read_at` later than the earliest
instant less the bound, but not later than the latest plus it, MUST grant nothing and end
nothing. An answer's signing time MUST NOT enter either judgement, and every answer's
signature, freshness and expiry checks apply unchanged. The storefront MUST NOT assume a
value for a missing bound, extend or clamp a window, apply a leeway, or derive a bound from
the rate or offset of earlier answers.

A status without `read_at`, or whose `valid_until` is more than 60 seconds after its
`read_at`, MUST be refused whole, and the answer's signing time MUST NOT stand in for
`read_at`. Missing or failed clock evidence MUST NOT stop the storefront or keep it from
starting.

A `paid` configuration whose probe interval plus step budget is 60 seconds or more MUST be
refused at startup, naming both settings. The interval and the budget MUST be settings of
`[StorefrontConnection]`, 30 and 10 seconds by default, and no setting MUST state a clock
margin.

#### Scenario: A status inside its window

- **WHEN** a status read at 12:00:00 and valid until 12:01:00 is judged at a reading of 12:00:58, the proof's bound being 0.2 seconds and the operating bound 0.5
- **THEN** it is trusted

#### Scenario: Equality at the end

- **WHEN** the same status is judged at a reading of 12:00:59
- **THEN** it is expired

#### Scenario: Before the window opens

- **WHEN** the same status is judged at a reading of 12:00:00
- **THEN** it is not yet trusted, and it is at a reading of 12:00:01

#### Scenario: A step during a judgement

- **WHEN** the proof's generation or source identity differs between the reads around the time reading
- **THEN** nothing is trusted

#### Scenario: A proof observed within the current second

- **WHEN** the source reads `t` and a current proof was observed after `t` and before `t + 1`
- **THEN** the proof applies to the judgement

#### Scenario: A proof observed at the next second

- **WHEN** the source reads `t` and the proof states it was observed at `t + 1`
- **THEN** no status is trusted

#### Scenario: A proof that ends within the reading

- **WHEN** the source reads `t` and the proof holds only to some instant no later than `t + 1`
- **THEN** no status is trusted

#### Scenario: A host proof under injected time

- **WHEN** a storefront on injected time is configured with the host's clock proof source
- **THEN** it starts, its introductions publish, and Arkhai payments is unready with a configuration blocker naming the time source

#### Scenario: A slow answer

- **WHEN** a signed ready status arrives after its window has ended under the bounds
- **THEN** it is not trusted, and the reason says the status had expired

#### Scenario: The clock steps between two probe steps

- **WHEN** the host's proof reports a disruption while the probe holds a trusted ready status
- **THEN** the next readiness evaluation and the next acceptance find it untrusted, before any probe step runs

#### Scenario: A stale proof

- **WHEN** the instant until which the host's proof holds has passed and no newer proof is given
- **THEN** no status is trusted, and the reason says the proof is stale, distinct from a missing and from a disrupted one

#### Scenario: The proof returns

- **WHEN** the host's proof becomes current again while the held status's window has not ended
- **THEN** that status is not trusted, and a fresh ready status a later step reads is

#### Scenario: A disruption no reader saw

- **WHEN** the host's clock is disrupted and resynchronized between two judgements, so that the next reads a current proof of another generation
- **THEN** the held status is not trusted, and a fresh ready status a later step reads is

#### Scenario: A routine refresh

- **WHEN** the proof is renewed with its validity unbroken
- **THEN** its generation is unchanged and the held status stays trusted within its window

#### Scenario: The provider publishes no operating bound

- **WHEN** a paid storefront runs against an environment with no published operating bound
- **THEN** it starts, its introductions publish, its accepted deals are serviced, and Arkhai payments is unready with a reachability blocker whose reason names the missing bound

#### Scenario: A status dated in the future

- **WHEN** a verified answer states a `read_at` of 12:00:00 and is judged at a reading of 11:59:57, the proof's bound being 0.2 seconds and the operating bound 0.5
- **THEN** it is refused as contradicting the clock evidence, and no earlier status stays trusted

#### Scenario: A window not yet open is no contradiction

- **WHEN** the same status is judged at a reading of 12:00:00
- **THEN** it grants nothing, and an earlier coherent ready status still counts within its own window

#### Scenario: A status with no read instant

- **WHEN** a verified ready status states `valid_until` and no `read_at`
- **THEN** it is refused as outside the contract, whatever its signing time

#### Scenario: A schedule that can renew nothing

- **WHEN** a storefront with a `paid` connection is configured with an interval of 50 seconds and a budget of 10
- **THEN** it refuses to start, naming both settings

### Requirement: A connected paid storefront accepts no Arkhai payments deal without current payout readiness

A storefront whose configuration names an installed storefront connection with the case
`paid` MUST NOT accept a deal settling through Arkhai payments unless its payout status
probe's last result, the one Arkhai payments readiness reads, is a ready status the
connection service signed and which is trusted at the moment of acceptance. Its acceptance
MUST read that result and MUST NOT call the connection service itself. Without one it MUST
refuse the acceptance, whether or not the listing is open or held, with a retryable refusal
the storefront answers 503 with `error` `payout_not_ready`, leaving the negotiation open and
unchanged so the buyer may accept again; every cause MUST be answered alike, telling the
buyer nothing of the seller's payout state or the storefront's clock, and the storefront
client MUST classify the refusal as retryable by a new acceptance request, with a new
request id. An exact retry of the refused request MUST be answered with its recorded 503,
as the accept route answers every exact retry. Acceptance of every other mechanism, deals
already accepted, and acceptance at a storefront with no connection or an `introductions`
connection, MUST be unaffected.

#### Scenario: A held listing during an outage

- **WHEN** a buyer accepts an Arkhai payments option of a held listing while the connection service does not answer the storefront's status request
- **THEN** the storefront answers 503 `payout_not_ready`, leaves the negotiation open, and accepts no deal through Arkhai payments

#### Scenario: Payouts not ready at acceptance

- **WHEN** a buyer accepts an Arkhai payments option while the probe's last result is an authenticated negative
- **THEN** the storefront answers 503 `payout_not_ready` exactly as for an unknown status, naming no payout state

#### Scenario: No clock proof at acceptance

- **WHEN** a buyer accepts an Arkhai payments option while the host gives no current clock proof
- **THEN** the storefront answers the same 503 `payout_not_ready`, naming nothing of its clock

#### Scenario: Payout status returns

- **WHEN** the buyer accepts again, by a new acceptance request, after a step of the payout status probe has read a fresh signed ready status that is trusted
- **THEN** the deal is accepted

#### Scenario: An exact retry of a refused acceptance

- **WHEN** the buyer resends the refused acceptance with the same request id and body after a step has read a fresh signed ready status
- **THEN** the storefront answers the recorded 503 `payout_not_ready` again, and accepts no deal on that request

#### Scenario: A ready status expires before acceptance

- **WHEN** a buyer accepts an Arkhai payments option after the probe's last ready status has stopped being trusted
- **THEN** the storefront refuses the acceptance with `payout_not_ready`

#### Scenario: A deal accepted before the status was lost

- **WHEN** a paid deal was accepted and the storefront then loses its payout status or its clock proof
- **THEN** the deal is settled, delivered and serviced as before

#### Scenario: A storefront without a paid connection

- **WHEN** a buyer accepts an Arkhai payments option at a storefront with no connection
- **THEN** no payout status is consulted and acceptance is judged as before

## MODIFIED Requirements

### Requirement: Readiness blockers state their kind

Every mechanism's readiness blocker MUST carry a kind: `configuration`, which the
storefront's own configuration causes and only an operator can clear; `reachability`,
raised because readiness could not be determined, a dependency the mechanism needs not
having been reached or probed yet, or no usable evidence being had from it; or `authority`,
which an authority the mechanism depends on states, under its signature, after it was
reached, and which the seller clears at that authority rather than in the storefront's
configuration. The kind MUST be set on every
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

- **WHEN** a connected paid storefront's payout status probe reads, signed by the connection
  service, a state its published contract defines as payouts not being ready
- **THEN** Arkhai payments' blocker is the authority blocker `payout_not_ready`, and status
  reports its kind as `authority`
