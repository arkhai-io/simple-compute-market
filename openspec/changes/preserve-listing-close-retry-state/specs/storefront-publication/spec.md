## ADDED Requirements

### Requirement: A repeated close changes nothing a completed close recorded

This requirement governs VM, API-credit, and bare-metal publication.

A close of a listing already closed for the reason the close would record, a seller's close keeping the seller as its reason, is a repeat, whatever request it arrives under. A repeat MUST leave the listing as it is stored, the time of its last update included. A close that changes the recorded reason is not a repeat.

The rest of this requirement governs a close made through the publication lifecycle with publication enabled. With publication disabled, a repeat sends nothing and answers as a first close would.

An exact retry of a seller's close that finds its listing already closed by its seller MUST send nothing to any registry and MUST change no publication record. It MUST answer that the listing is closed where a configured registry's recorded outcome says it took the close, and otherwise, the outcomes unreadable included, that the close is not confirmed (`error`). An exact retry that finds the listing not closed by its seller is not a repeat.

Any other repeat MUST send the close to each configured registry whose recorded outcome says it did not take it, and MUST NOT send to, or change the record of, a configured registry whose recorded outcome says it did. It MUST NOT send to a configured registry with no recorded outcome for the listing while another configured registry has one. Where no configured registry has a recorded outcome, or the outcomes cannot be read, it MUST send the close to every configured registry. Each outcome of a close it sends MUST be recorded as any close's is. It MUST answer that the listing is closed where a configured registry's recorded outcome says it took the close, whatever another registry answers it, and otherwise as a first close would.

#### Scenario: A close is retried after a later write

- **WHEN** a seller closes an API-credit listing, an administrator then pauses it, and the close's exact retry arrives at a later second
- **THEN** the listing stays closed by its seller and paused, with the update time the pause gave it, and the retry answers as a new close would

#### Scenario: A close is retried after the listing is republished

- **WHEN** an administrator resumes a seller-closed API-credit listing, which republishes it without reopening it, and the close's exact retry then arrives
- **THEN** no registry is sent anything, the listing and every publication record are unchanged, and the retry answers `error`, no record confirming the close

#### Scenario: A retried close that a registry missed

- **WHEN** one of two configured registries missed a close and the close's exact retry arrives
- **THEN** neither registry is sent anything, both records are unchanged, and the retry answers that the listing is closed

#### Scenario: A retried close whose first attempt closed nothing

- **WHEN** a close's exact retry arrives and the listing is still open
- **THEN** the listing is closed and the registries are told as for a first close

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
