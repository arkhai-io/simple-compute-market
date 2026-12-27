## ADDED Requirements

### Requirement: A repeated close changes nothing a completed close recorded

This requirement governs VM, API-credit, and bare-metal publication.

A close of a listing already closed for the reason the close would record, a seller's close keeping the seller as its reason, is a repeat, whatever request it arrives under. A repeat MUST leave the listing as it is stored, the time of its last update included. A close that changes the recorded reason is not a repeat.

A storefront's seller close route is `RECORDED` (`marketplace-identity`, "Each route declares how an exact retry is resolved"): an exact retry of the request is answered with its recorded outcome and closes nothing again.

The rest of this requirement governs a close made through the publication lifecycle with publication enabled. With publication disabled, a repeat sends nothing and answers as a first close would.

A repeat MUST send the close to each configured registry whose recorded outcome says it did not take it, and MUST NOT send to, or change the record of, a configured registry whose recorded outcome says it did. It MUST NOT send to a configured registry with no recorded outcome for the listing while another configured registry has one. Where no configured registry has a recorded outcome, or the outcomes cannot be read, it MUST send the close to every configured registry. Each outcome of a close it sends MUST be recorded as any close's is. It MUST answer that the listing is closed where a configured registry's recorded outcome says it took the close, whatever another registry answers it, and otherwise as a first close would.

#### Scenario: A close is retried after a later write

- **WHEN** a seller closes an API-credit listing, an administrator then pauses or resumes it, and the close's exact retry arrives at a later second
- **THEN** the retry is answered with the first attempt's response, the listing and every publication record are as the later write left them, and no registry is sent anything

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
