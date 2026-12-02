## MODIFIED Requirements

### Requirement: Delivery fires once per reveal and re-delivery is explicit

Seller-side delivery MUST be dispatched at most once per introduction, by the
introduction start that completes its reveal, whether that is the first start, an exact
retry of a start whose completion failed, or a new start after it. Once completion
succeeds, the start MUST claim the introduction's seller-side delivery with a write that
succeeds for exactly one caller, and only the start that claims it MUST dispatch; an
exact retry of a start that completed, a subsequent read of the durable reveal, or any
other start, concurrent or later, MUST NOT dispatch again. The claim records that
dispatch was scheduled, not that a sink received it: a dispatch lost before it ran, or
failed at every sink, is recovered only by re-delivery. Each side MUST offer an explicit
operator action that re-delivers an already-revealed introduction, and no counterparty
request MUST cause a side's sinks to send again.

An introduction start MUST be declared `RERUN`, so its response body, which holds a
counterparty's contact, is never recorded for replay. Completing a reveal whose completion
failed MUST remain the buyer's, by a start of its own: an exact retry of the failed start
runs the start again under current authorization and completes the reveal, as a new start
with a fresh request identity does, dispatching the seller's side once through the same
claim. The failed start's answer MUST say that starting the introduction again completes
it. A start whose introduction already holds a record MUST take the seller's contact from
that record before any contact is resolved from configuration, so a later change to the
configured contact does not turn an applied start's replay into a refusal.

An introduction whose contact payloads have been deleted MUST NOT be delivered: an
introduction start that finds the payloads already deleted MUST NOT deliver, and an
operator's re-delivery request for such an introduction MUST be refused without
contacting any sink. Re-delivery reads the durable reveal rather than reconstructing
one, so once the payloads are gone there is nothing it may send. A start that completed
the reveal from payloads it read before the deletion committed preceded the deletion, and
the one dispatch it claims belongs to it even if the deletion commits before that dispatch
is scheduled.

#### Scenario: An applied start is replayed after the seller's contact changed

- **WHEN** an introduction start completes its reveal and loses its answer, the operator
  then changes the seller's configured contact, and the start's exact replay arrives
- **THEN** the replay is answered from the stored reveal, dispatches nothing, and is not
  refused for the changed contact

#### Scenario: The reveal request is retried

- **WHEN** a buyer repeats a completed introduction start as an exact retry
- **THEN** no additional delivery occurs on either side

#### Scenario: A reveal's first completion failed

- **WHEN** a buyer's first introduction start persisted the introduction and answered 503
  because completion failed, and the buyer's next start, a new request, completes it
- **THEN** the seller's side is dispatched once, by that next start
- **AND** no later start dispatches again

#### Scenario: A failed start is replayed exactly

- **WHEN** a start whose completion failed and answered 503 is resent as an exact retry
- **THEN** the retry runs the start again, completes the reveal and answers it
- **AND** the seller's side is dispatched once, by that retry, and no later start
  dispatches again
- **AND** no copy of the revealed contact is held for replay

#### Scenario: Two starts complete a reveal concurrently

- **WHEN** two starts with different request identities complete the same introduction
  at once
- **THEN** exactly one of them claims the seller-side delivery and dispatches it
- **AND** the other dispatches nothing

#### Scenario: A buyer repeats a completed start

- **WHEN** a buyer sends further starts for an introduction whose reveal already completed
- **THEN** each answers the durable reveal and no seller-side sink is contacted

#### Scenario: Operator re-delivers after a failed send

- **WHEN** an operator explicitly requests re-delivery of a revealed introduction
- **THEN** the same introduction is sent to the configured sinks again, and the action
  reports each sink's outcome

#### Scenario: Deletion commits while the first reveal is completing

- **WHEN** a start has read the introduction's payloads and completed its reveal, and a
  deletion of the payloads commits before that start dispatches the seller's delivery
- **THEN** that start claims and dispatches the one delivery from the payloads it holds,
  best-effort like every dispatch
- **AND** no later start or re-delivery delivers again

#### Scenario: Operator re-delivers a deleted introduction

- **WHEN** an operator requests re-delivery of an introduction whose contact payloads
  have been deleted
- **THEN** the request is refused and no configured sink is contacted
