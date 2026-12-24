## ADDED Requirements

### Requirement: A repeated close changes nothing a completed close recorded

This requirement governs VM, API-credit, and bare-metal publication.

A close of a listing already closed for the reason the close would record, a seller's close keeping the seller as its reason, is a repeat, whatever request it arrives under. A repeat MUST leave the listing as it is stored, the time of its last update included. A close that changes the recorded reason is not a repeat.

A repeat MUST send the close to each configured registry whose recorded outcome does not say it took the close, and MUST NOT send to, or change the record of, a configured registry whose recorded outcome says it did. Where no configured registry has a recorded outcome for the listing, or the outcomes cannot be read, a repeat MUST send the close to every configured registry. Each outcome of a close it sends MUST be recorded as any close's is.

A repeat MUST answer that the listing is closed where a configured registry's recorded outcome says it took the close, whatever another registry answers the repeat. Otherwise it MUST answer as a first close would.

#### Scenario: A close is retried after a later write

- **WHEN** a seller closes an API-credit listing, an administrator then pauses it, and the close's exact retry arrives at a later second
- **THEN** the listing stays closed by its seller and paused, with the update time the pause gave it, and the retry answers as the close answers now

#### Scenario: Every registry already took the close

- **WHEN** a close is repeated after every configured registry took it
- **THEN** no registry is sent anything, every publication record is unchanged, and the repeat answers that the listing is closed

#### Scenario: A registry is unreachable when a completed close is repeated

- **WHEN** a close every configured registry took is repeated while one of them is unreachable
- **THEN** that registry's record still says it took the close, and the repeat answers that the listing is closed

#### Scenario: A repeat repairs a registry that missed the close

- **WHEN** one of two configured registries missed a close and the close is repeated
- **THEN** the close is sent to that registry alone and its outcome recorded, the other's record is unchanged, and the repeat answers that the listing is closed whether or not that registry took it

#### Scenario: A seller closes a listing reconciliation closed

- **WHEN** a seller closes a listing that reconciliation closed
- **THEN** the close is not a repeat: the seller is recorded as its reason and the registries are told as for a first close

#### Scenario: Reconciliation repeats a seller's close

- **WHEN** reconciliation closes a listing its seller closed
- **THEN** the listing is unchanged, its reason and its update time included
