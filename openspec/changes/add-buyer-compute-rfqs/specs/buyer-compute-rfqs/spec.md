## ADDED Requirements

### Requirement: Compute demand is independent of supply

The registry SHALL accept a buyer's compute RFQ in a separate demand collection.
Each buyer-entered field is optional. The registry SHALL assign the ID, owning
marketplace principal, creation time and response deadline. The deadline defaults
to 30 days after creation when the buyer omits it. An empty requirements object,
an empty location list and a blank note SHALL be omitted from the stored terms.
The registry MUST authenticate and bind submitted inputs before that normalization.
It MUST refuse nulls, unknown fields and type errors.

#### Scenario: A buyer posts an empty request

- **WHEN** an admitted buyer submits an empty RFQ object
- **THEN** the registry creates an open request with an assigned ID and a 30-day response deadline
- **AND** its structured fields and note remain absent
- **AND** it appears in ordinary open-RFQ browsing through the applicable read gate

#### Scenario: An input client sends empty optional values

- **WHEN** a buyer sends empty requirements and locations and a blank note in an otherwise valid create
- **THEN** those terms are absent in the stored and published RFQ

#### Scenario: The create request has an invalid explicit value

- **WHEN** an optional field is explicitly null, has the wrong type or name, or omits required parts of a supplied price
- **THEN** the registry refuses the request and creates no RFQ

### Requirement: A buyer can publish precise or descriptive terms

An RFQ SHALL accept optional listing-compatible compute requirements, node count,
locations, start window, rental tenor, target price and a bounded public note. The
registry SHALL enforce the configured listing vocabulary for shared fields the
buyer supplies. The target price MUST include amount, asset, period and capacity
basis. The start window, rental tenor and response deadline remain independent.

#### Scenario: A buyer states proposed commercial terms

- **WHEN** a buyer posts a six-month request with a USD target price per node-hour and a note describing an upfront deposit and monthly installments
- **THEN** the published RFQ preserves the structured price, tenor and note
- **AND** the registry creates a request independently of any billing or capacity allocation

#### Scenario: A buyer describes a request in the note alone

- **WHEN** a buyer submits an RFQ with a note as its only field
- **THEN** the note appears on the open request through its applicable read gate

#### Scenario: A stated price is incomplete

- **WHEN** a target price supplies an amount without its asset or quote unit
- **THEN** the registry refuses the field and writes no RFQ

### Requirement: Specific filters require positive matches

The registry SHALL reuse the configured declarative filter semantics for shared
structured RFQ fields. An RFQ with an absent field SHALL be excluded by a specific
criterion on that field. Price comparisons SHALL require a matching asset and
quote unit and compare exact decimal amounts. General browsing SHALL include open requests regardless of optional fields. An
unknown field or operator and a malformed or empty filter operand MUST be refused.

#### Scenario: A seller specifies a GPU

- **WHEN** a seller filters open RFQs for a GPU model
- **THEN** an open request that names that model can match
- **AND** an open request with no GPU model is excluded from that filter and remains browsable

#### Scenario: A seller filters by target price

- **WHEN** a seller supplies a price bound with an asset and quote unit
- **THEN** the registry compares requests with that asset and quote unit
- **AND** it excludes requests with missing or differently denominated prices

### Requirement: Location preferences use geographic identifiers or a bare cloud code

An RFQ MAY name alternative countries by ISO 3166-1 alpha-2, geographic regions
by UN M49, cities by GeoNames ID and cloud regions by bare code. An explicit
cloud-code search MUST match on the identical declared code. Geographic search
MUST support containment between declared geographic alternatives and match
unambiguous geographic data derived from a declared cloud code.

#### Scenario: A buyer uses a bare cloud code

- **WHEN** a buyer names `eu-central-1` as a cloud-region alternative
- **THEN** the stored RFQ accepts the bare code and matches an exact cloud-region search for it
- **AND** a Germany or containing geographic-region search can match when the reference data verifies that geography

#### Scenario: Catalogs disagree on a cloud code

- **WHEN** a declared cloud code is unmapped or catalogs disagree on its geography
- **THEN** exact-code search still finds it
- **AND** its code supplies no inferred geographic match

#### Scenario: A seller searches for a more specific geography

- **WHEN** a seller filters by a city within a buyer's explicitly requested country
- **THEN** the broad country preference can match
- **AND** a different named city, or a cloud code known only to be in that country, does not satisfy the city criterion

### Requirement: Public discovery follows supply reads

Open RFQ search and exact lookup by ID SHALL use the registry's supply read gate.
The registry SHALL preserve its identity in the result and keep private records in
authorized projections. An invalid supplied proof MUST be refused. Anonymous
lookup of a closed, expired or taken-down RFQ SHALL return the ordinary unknown
result. Public RFQ clients MUST provide a usable request ID and verify the
response context against the pinned registry authority before using the result.
The registry MUST sign every bindable public result or refusal. A request
without a usable ID receives an unsigned refusal.

#### Scenario: Public supply admits an unsigned lookup

- **WHEN** the registry allows anonymous supply reads and an unsigned visitor looks up an open RFQ
- **THEN** the visitor receives the public request including its published note when present
- **AND** the response contains the issuing registry identity and excludes party references, responses, introductions and contacts

#### Scenario: A public result comes from the wrong authority

- **WHEN** the client reads a public RFQ response supplied under an unexpected registry principal or a different request ID
- **THEN** it rejects the response before using the result

#### Scenario: The operator requires a read key

- **WHEN** the registry requires a read key and the caller lacks it
- **THEN** RFQ browsing and exact lookup are refused under the supply read policy

### Requirement: Principals use the registry write gate

A marketplace principal MUST sign every party mutation. The registry SHALL
enforce its configured open, operator-key or buyer-account admission mode. Buyer account admission MUST bind
the RFQ write scope and signing principal. An admitted principal distinct from the buyer MAY respond regardless of seller role
or listing. The registry SHALL authorize private RFQ history by ownership and
participant role.

#### Scenario: A signed-in buyer account responds

- **WHEN** a principal with current account admission responds to an open RFQ owned by another principal
- **THEN** the registry admits the response even when the respondent has no published seller listing

#### Scenario: An open registry receives a valid signed write

- **WHEN** a valid principal submits a signed RFQ write on an open-write registry
- **THEN** it may proceed through the standard operation checks

#### Scenario: An account-gated registry receives a mismatched certificate

- **WHEN** the caller supplies a certificate bound to a different marketplace principal
- **THEN** the registry refuses the mutation

### Requirement: Responses may offer partial capacity

A respondent MAY offer a positive node count or leave quantity unspecified. If the
RFQ states a node count, an offer MUST fit within it. A principal SHALL have at most
one pending response per RFQ. Responses reserve no capacity, and selection leaves
the published demand quantity intact.

#### Scenario: Two submissions contend for the same pending response

- **WHEN** one respondent submits two concurrent valid responses to one open RFQ with different request IDs
- **THEN** at most one pending response and one held contact are stored for that respondent

#### Scenario: The buyer receives a partial offer

- **WHEN** a respondent offers 40 nodes for a 100-node RFQ and is selected
- **THEN** the RFQ retains the advertised 100-node quantity and remains open for further responses and selections

### Requirement: An introduction requires separate consent from both parties

Responding SHALL bind the respondent's affirmative conditional consent and chosen
contact to the addressed buyer. Selecting SHALL bind the buyer's affirmative
consent and chosen contact to the addressed respondent. Before responding, a
caller SHALL be shown the RFQ's current deadline and the latest deadline to which
it can be moved. The registry MUST verify
the exact eligible RFQ-scoped party reference before either action commits. Each
selection SHALL create one pairwise introduction.

#### Scenario: The buyer selects two respondents separately

- **WHEN** a buyer selects two eligible responses with explicit consent for each referenced party
- **THEN** each pair can read only the contacts shared in its own introduction

#### Scenario: The checked recipient is stale or from another registry

- **WHEN** a contact-sharing request describes a party other than the addressed eligible party
- **THEN** the registry refuses the request and shares no contact

### Requirement: Ending a pending response discards its contact

The registry MUST use shared custody to hold the respondent's contact when the
response is pending. Selection promotes it on the same transaction as the response
transition. Withdrawal, dismissal, closure and takedown MUST discard affected
pending contacts in the transition. Expiry ends selection eligibility immediately.
The running registry SHALL sweep expired held contacts within one hour during
healthy operation and discard overdue held contacts during startup recovery.

#### Scenario: Withdrawal races a selection

- **WHEN** a withdrawal and selection contend for the same pending response
- **THEN** exactly one eligible transition commits
- **AND** the resulting state contains either one introduction or a discarded held contact

#### Scenario: The worker reaches an expired request

- **WHEN** the response deadline passes with an unselected response and the scheduled worker sweeps it
- **THEN** the response is ineligible from its deadline and its held contact is deleted by the worker

### Requirement: Introduction access follows current custody policy

The registry SHALL disclose its finite configurable contact-access window before a
party commits a contact and again at reveal. It defaults to 30 days for an
introduction. Shared custody SHALL enforce the current window on introductions it
still holds. Either participant MAY end access early for the pair. The registry
SHALL apply the shared host key, worker, rotation and restore requirements.

#### Scenario: The operator shortens the window

- **WHEN** an operator sets a seven-day window while custody still holds a ten-day-old introduction
- **THEN** contact reads are refused under the current policy and the contacts become eligible for deletion

#### Scenario: A participant ends contact access

- **WHEN** one eligible participant ends access early
- **THEN** custody removes contact access for both parties

### Requirement: Buyers may change only the deadline in place

An owning buyer MAY move the response deadline of an open RFQ within its fixed
lifetime cap measured from creation. Existing pending responses retain their consent. Changed terms use a new
RFQ and the old RFQ MAY name that replacement at closure. The replacement MUST
belong to the same principal and registry.

#### Scenario: The buyer extends the response deadline

- **WHEN** the buyer moves an open RFQ's deadline through a valid current write
- **THEN** the existing pending responses remain eligible until the new deadline or a terminal transition

#### Scenario: The buyer reposts a changed request

- **WHEN** the buyer closes an RFQ and links a new RFQ that they own in the same registry
- **THEN** their terminal history can point respondents to the replacement
- **AND** any response to the replacement requires its own consent

#### Scenario: Repeated deadline moves reach the lifetime cap

- **WHEN** a buyer attempts to extend an RFQ beyond its lifetime cap
- **THEN** the registry refuses the edit and retains the prior deadline
- **AND** the pending contacts and consents remain bounded by the original cap

### Requirement: Open RFQ activity is bounded

The registry MUST limit request size, field and collection sizes, the future
deadline horizon, and open requests and pending responses per principal.
Operators SHALL be able to configure the horizon and per-principal caps. The
registry MUST enforce caps when concurrent writes would otherwise exceed them.

#### Scenario: Concurrent requests reach a principal limit

- **WHEN** two requests compete for one remaining slot under the configured cap
- **THEN** at most one succeeds and committed state stays within that cap

### Requirement: Takedown ends pending responses while preserving completed introductions

An authenticated registry operator MAY take down an RFQ. The registry SHALL
remove the request from public discovery, close pending responses and discard their
held contacts in that transition. Completed introductions SHALL retain their shared
custody policy.

#### Scenario: An operator removes a request after one selection

- **WHEN** an operator takes down an RFQ with a completed introduction and a pending response
- **THEN** the RFQ disappears from public browsing and lookup and the pending contact is discarded
- **AND** the already introduced pair keeps its normal access window

### Requirement: Contact access is freshly authorized on retry

RFQ operations SHALL use shared signed request and response proofs and
principal-scoped replay. An exact mutation retry MUST resolve the same logical
outcome, and changed input under the same request ID MUST be refused. A repeated
contact read MUST reauthorize access under the current policy. Stored receipts
and ordinary logs MUST contain no contact material.

#### Scenario: A contact read is repeated after access ends

- **WHEN** a participant retries exactly a previously successful contact read after access ends
- **THEN** the registry refuses the read without returning the earlier contact data

#### Scenario: A selection acknowledgement is lost

- **WHEN** a buyer retries a committed selection with its original request ID and inputs
- **THEN** the operation resolves to the original introduction identity

### Requirement: People and authorized agents share the RFQ client contract

The buyer CLI SHALL cover the complete RFQ journey using the selected buyer
profile. It SHALL call the same signed operations used by browser integrations.
An authorized workspace agent SHALL be able to use those same commands with
explicit noninteractive consent and recipient inputs and machine-readable
outcomes. The workspace or signing environment holds the user's agent permission.
A browser integration SHALL obtain the same buyer-principal proof from a current
user-authorized account session and sign the exact approved RFQ operation.

#### Scenario: An authorized workspace agent selects a response

- **WHEN** a workspace agent with permission supplies the same verified context, chosen contact and explicit consent as the interactive CLI
- **THEN** the CLI submits the same selection operation under the buyer's profile
- **AND** the registry enforces the same principal, admission and recipient checks

#### Scenario: A browser signing session expires

- **WHEN** a browser attempts a contact-sharing operation after its signing session expires
- **THEN** fresh account authorization is required before the buyer's principal can sign the operation

### Requirement: Introduction completes the RFQ journey

RFQ posting, responding and contact exchange SHALL represent demand and
introduction only. A recorded RFQ price is a negotiating target and selection
SHALL create an introduction without allocating capacity or collecting funds.

#### Scenario: The introduced parties discuss a deal

- **WHEN** two parties exchange contact details through an RFQ introduction
- **THEN** they can arrange any resulting contract on their own
