## ADDED Requirements

### Requirement: A repeated close changes nothing a completed close recorded

This requirement governs VM, API-credit, and bare-metal publication.

A close of a listing already closed for the reason the close would record, a seller's close keeping the seller as its reason, and supplying no other field change, is a repeat, whatever request it arrives under. A repeat MUST leave the listing as it is stored, the time of its last update included. A close that changes the recorded reason, or supplies another field change, is not a repeat.

A storefront's seller close route is `RECORDED` (`marketplace-identity`, "Each route declares how an exact retry is resolved"): an exact retry of the request is answered with its recorded outcome and closes nothing again. An exact retry of a request with no recorded outcome, one admitted before the route was `RECORDED` among them, closes nothing and is answered as that requirement answers an unknown outcome, while the request is retained.

The rest of this requirement governs a close made through the publication lifecycle with publication enabled. With publication disabled, a repeat sends nothing and answers as a first close would.

A repeat MUST send the close to each configured registry whose recorded outcome says it did not take it, and MUST NOT send to, or change the record of, a configured registry whose recorded outcome says it did. It MUST NOT send to a configured registry with no recorded outcome for the listing while another configured registry has one. Where no configured registry has a recorded outcome, or the outcomes cannot be read, it MUST send the close to every configured registry. Each outcome of a close it sends MUST be recorded as any close's is. It MUST answer that the listing is closed where a configured registry's recorded outcome says it took the close, whatever another registry answers it, and otherwise as a first close would.

#### Scenario: A close is retried after a later write

- **WHEN** a seller closes an API-credit listing, an administrator then pauses or resumes it, and the close's exact retry arrives at a later second
- **THEN** the retry is answered with the first attempt's response, the listing and every publication record are as the later write left them, and no registry is sent anything

#### Scenario: A close admitted before the route was recorded is retried

- **WHEN** an exact retry, then a second, arrives for a close the API-credit storefront admitted as `RERUN` and still retains
- **THEN** each is answered `exact_retry_outcome_unknown`, and neither writes the listing or its publication records or sends a registry anything

#### Scenario: A failed close is retried

- **WHEN** a close that no registry took is retried exactly, and the seller then closes again under a new request identity
- **THEN** the exact retry is answered with the recorded `error` and sends nothing, and the new close is sent to the registries that missed it

#### Scenario: Every registry already took the close

- **WHEN** a close is repeated after every configured registry took it
- **THEN** no registry is sent anything, every publication record is unchanged, and the repeat answers that the listing is closed

#### Scenario: A registry is unreachable when a completed close is repeated

- **WHEN** a close every configured registry took is repeated while one of them is unreachable
- **THEN** that registry's record still says it took the close, and the repeat answers that the listing is closed

#### Scenario: A new close repairs a registry that missed the close

- **WHEN** one of two configured registries missed a close and the seller closes again under a new request identity
- **THEN** the close is sent to that registry alone and its outcome recorded, the other's record is unchanged, and the close answers that the listing is closed whether or not that registry took it

#### Scenario: A registry has no record

- **WHEN** a close is repeated and one configured registry records the close while another has no record for the listing
- **THEN** neither registry is sent anything and no record is created

#### Scenario: A seller closes a listing reconciliation closed

- **WHEN** a seller closes a listing that reconciliation closed
- **THEN** the close is not a repeat: the seller is recorded as its reason and the registries are told as for a first close

#### Scenario: Reconciliation repeats a seller's close

- **WHEN** reconciliation closes a listing its seller closed
- **THEN** the listing is unchanged, its reason and its update time included

## MODIFIED Requirements

### Requirement: Registries converge on each listing's local status

This requirement governs VM, API-credit, and bare-metal publication.

For those, a listing's local status is the publication decision and its registries follow it. A new listing MUST be recorded locally, with its durable binding, before any registry is told of it, so no registry can hold a listing the storefront has no record of. A close or reopen MUST change the local listing before any registry is told, except that a close the local listing already durably holds ("A repeated close changes nothing a completed close recorded") has no change to make. A local write, or the read it makes of the listing, that fails MUST be reported to its caller with no registry told — a seller's close is reported as retryable. Each registry's outcome for every publish, close, and reopen MUST be recorded durably. Every publication pass — each VM publication cycle, each API-credit capacity reconciliation, and each run of the bare-metal publication command — MUST then resend, to each configured registry whose recorded outcome disagrees with its listing's local status, exactly what that status implies — a close for a closed listing, and for an open one the listing republished and reopened — and to no other registry. A registry still unreachable stays recorded as diverged for the next pass.

#### Scenario: A registry misses a close

- **WHEN** a listing closes locally and one of its registries fails the close
- **THEN** the next publication pass sends the close to that registry alone

#### Scenario: A registry misses a reopen

- **WHEN** a listing reopens locally and one registry fails to reopen it
- **THEN** the next publication pass republishes and reopens the listing at that registry alone

#### Scenario: A local close fails

- **WHEN** the local close of a listing fails
- **THEN** no registry is told, and a seller's close is reported as retryable with the listing unchanged

#### Scenario: A new listing's local record fails

- **WHEN** publication derives a new listing and recording it locally fails
- **THEN** no registry is told of the listing

#### Scenario: A bare-metal registry that missed a close is repaired by the next run

- **GIVEN** a bare-metal listing closed locally whose registry close failed
- **WHEN** the operator runs bare-metal publication again
- **THEN** the close is resent to that registry, and to no other
