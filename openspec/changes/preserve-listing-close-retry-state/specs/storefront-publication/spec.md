## ADDED Requirements

### Requirement: A repeated close changes nothing a completed close recorded

This requirement governs VM, API-credit, and bare-metal publication.

A close of a listing already closed for the reason the close would record, a seller's close keeping the seller as its reason, and supplying no other field change, is a repeat, whatever request it arrives under. A repeat MUST leave the listing as it is stored, the time of its last update included. A close that changes the recorded reason, or supplies another field change, is not a repeat.

A storefront's seller close route is `RECORDED` (`marketplace-identity`, "Each route declares how an exact retry is resolved"): an exact retry of the request is answered as that requirement resolves it and closes nothing again. This holds for a request admitted before the route was `RECORDED`, for as long as it is retained.

The API-credit seller close route MUST answer 503 `listing_close_incomplete`, directing the seller to send a new request under a new request identity, where an operational failure of its database is proven to precede the local close's commit. It MUST NOT give that answer for a failure at or after the commit, and the answer MUST NOT state that the listing is unchanged.

The rest of this requirement governs a close made through the publication lifecycle with publication enabled. With publication disabled, a repeat sends nothing and answers as a first close would.

A repeat MUST send the close to each configured registry whose recorded outcome says it did not take it, and MUST NOT send to, or change the record of, a configured registry whose recorded outcome says it did. A repeat MUST NOT change a record that says so when the repeat comes to write, one written after the repeat read the records included. It MUST NOT send to a configured registry with no recorded outcome for the listing while another configured registry's recorded outcome says it did not take the close. Where none says so and some configured registry has no recorded outcome while another has one, a seller's repeat MUST send the close to each registry with none, and a reconciliation repeat MUST NOT. Where no configured registry has a recorded outcome, or the outcomes cannot be read, a repeat MUST send the close to every configured registry. Except over such a record, a repeat MUST record the outcome of a close it sends to a registry whose recorded outcome it read as any close's is; for a registry with no recorded outcome, or one it could not read, it MUST record a success and MUST NOT record a failure. It MUST answer that the listing is closed where a configured registry's recorded outcome, as the repeat read it, says it took the close, whatever another registry answers it, and otherwise as a first close would.

#### Scenario: A close is retried after a later write

- **WHEN** a seller closes an API-credit listing, the close's response is recorded, an administrator then pauses or resumes the listing, and the close's exact retry arrives at a later second
- **THEN** the retry is answered with the first attempt's response, the listing and every publication record are as the later write left them, and no registry is sent anything

#### Scenario: A close admitted before the route was recorded is retried while its lease is held

- **WHEN** an exact retry arrives for a close the API-credit storefront admitted as `RERUN`, while that attempt's lease is held
- **THEN** it is answered `request_in_progress` and nothing is dispatched

#### Scenario: A close admitted before the route was recorded is retried after its lease

- **WHEN** an exact retry, then a second, arrives for a close the API-credit storefront admitted as `RERUN` and still retains, after its lease has ended
- **THEN** each is answered `exact_retry_outcome_unknown`, and neither writes the listing or its publication records or sends a registry anything

#### Scenario: A failed close is retried

- **WHEN** a close that no registry took, its response recorded, is retried exactly, and the seller then closes again under a new request identity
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

#### Scenario: A repeated close fails after another recorded success

- **WHEN** two repeated closes are sent to a registry whose record says it missed the close, one succeeds and is recorded, and the other's failure arrives afterwards
- **THEN** the record still says the registry took the close, and the registry is not resent it

#### Scenario: A registry has no record and none disagrees

- **WHEN** a seller's close is repeated, one configured registry records the close and another has no record for the listing
- **THEN** the close is sent to the registry with no record alone, its success is recorded, its failure creates no record, and the repeat answers that the listing is closed

#### Scenario: A registry has no record beside one that missed the close

- **WHEN** a close is repeated, one configured registry's record says it did not take the close and another has no record
- **THEN** the close is sent to the first alone

#### Scenario: Reconciliation repeats a close beside a missing record

- **WHEN** reconciliation repeats a close one configured registry records and another has no record for
- **THEN** neither registry is sent anything and no record is created

#### Scenario: A close fails before the listing is written

- **WHEN** an API-credit close's database fails operationally before the local close commits
- **THEN** no registry is told, the route answers 503 `listing_close_incomplete` directing a new request identity, and, where that response was recorded, the exact retry is answered with it

#### Scenario: A close's response cannot be recorded

- **WHEN** an API-credit close is answered but recording its response fails, and its exact retry arrives after the attempt's lease has ended
- **THEN** the retry is answered `exact_retry_outcome_unknown` and nothing is dispatched

#### Scenario: A seller closes a listing reconciliation closed

- **WHEN** a seller closes a listing that reconciliation closed
- **THEN** the close is not a repeat: the seller is recorded as its reason and the registries are told as for a first close

#### Scenario: Reconciliation repeats a seller's close

- **WHEN** reconciliation closes a listing its seller closed
- **THEN** the listing is unchanged, its reason and its update time included

## MODIFIED Requirements

### Requirement: Registries converge on each listing's local status

This requirement governs VM, API-credit, and bare-metal publication.

For those, a listing's local status is the publication decision and its registries follow it. A new listing MUST be recorded locally, with its durable binding, before any registry is told of it, so no registry can hold a listing the storefront has no record of. A close or reopen MUST change the local listing before any registry is told, except that a close the local listing already durably holds ("A repeated close changes nothing a completed close recorded") has no change to make. A local write, or the read it makes of the listing, that fails MUST be reported to its caller with no registry told — a seller's close that an operational database failure stopped before its local write could commit is reported as retryable. Each registry's outcome for every publish, close, and reopen MUST be recorded durably, except where "A repeated close changes nothing a completed close recorded" has a repeated close leave it unrecorded. Every publication pass — each VM publication cycle, each API-credit capacity reconciliation, and each run of the bare-metal publication command — MUST then resend, to each configured registry whose recorded outcome disagrees with its listing's local status, exactly what that status implies — a close for a closed listing, and for an open one the listing republished and reopened — and to no other registry. A registry still unreachable stays recorded as diverged for the next pass.

#### Scenario: A registry misses a close

- **WHEN** a listing closes locally and one of its registries fails the close
- **THEN** the next publication pass sends the close to that registry alone

#### Scenario: A registry misses a reopen

- **WHEN** a listing reopens locally and one registry fails to reopen it
- **THEN** the next publication pass republishes and reopens the listing at that registry alone

#### Scenario: A local close fails

- **WHEN** the local close of a listing fails before it commits
- **THEN** no registry is told
- **AND** where an operational database failure stopped it, a seller's close is reported as retryable, that attempt having left the listing unchanged

#### Scenario: A new listing's local record fails

- **WHEN** publication derives a new listing and recording it locally fails
- **THEN** no registry is told of the listing

#### Scenario: A bare-metal registry that missed a close is repaired by the next run

- **GIVEN** a bare-metal listing closed locally whose registry close failed
- **WHEN** the operator runs bare-metal publication again
- **THEN** the close is resent to that registry, and to no other
