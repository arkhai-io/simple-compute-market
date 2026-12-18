## MODIFIED Requirements

### Requirement: Publication runs as a controllable storefront lifecycle loop

The VM storefront, alone or within the combined compute-family storefront, and the
bare-metal storefront MUST each run their domain's publication in their own process as a
timer-driven lifecycle loop on the storefront's lifecycle controller. Each cycle derives
candidates from its configured sources, publishes new listings, refreshes open listings,
closes listings whose source no longer supports them, holds listings whose source is
unresolvable, and reopens listings reconciliation closed, subject to the listing identity
comparison and, where the storefront's publication approval is `operator`, to publication
approval. A change in a site's resource-pool projection generation, observed by the
storefront's per-site projection state, MUST wake the loop, and so MUST a recorded
publication approval.

The loop MUST be held by the storefront's lifecycle pause like every other storefront
loop, without affecting trading. While held, an operator MUST be able to run exactly one
cycle — the cycle the timer runs, not an alternate transition — and to preview one: a
preview MUST report every publish, refresh, close, reopen, and hold the cycle would
perform with its reason, and every candidate awaiting publication approval, MUST apply
none of them, and MUST report the same result when repeated.

The loop MUST publish through the storefront's own services. A publication command
MUST reach the loop only through the storefront's API and MUST NOT read or write the
storefront's database directly.

The loop MUST build only the publication sources of the domains it publishes. A
storefront may register several domains whose publication runs in different places;
each publisher names the domains it builds, and naming one no registration carries
MUST fail before any source is built.

#### Scenario: A site declares new supply

- **WHEN** a site's projection gains an advertisable pool with enabled declarations, the loop is not held, and the storefront's publication approval is `automatic`
- **THEN** the storefront publishes the derived listings without any operator command

#### Scenario: A site declares new supply to a storefront that requires approval

- **WHEN** a site's projection gains an advertisable pool with enabled declarations, the loop is not held, and the storefront's publication approval is `operator`
- **THEN** no listing is published, and each derived candidate is reported as awaiting publication approval

#### Scenario: The loop is held

- **WHEN** the lifecycle loops are held and a site's projection changes
- **THEN** no listing is published, refreshed, closed, or reopened until an operator runs a cycle or resumes the loops

#### Scenario: An operator previews a cycle

- **WHEN** an operator previews a publication cycle twice without an intervening change
- **THEN** both previews report the same planned actions and reasons, and no listing, binding, approval, or registry publication changed

#### Scenario: A storefront registers another domain beside the one its loop publishes

- **WHEN** a storefront registers both the domain its loop publishes and another whose publication runs elsewhere
- **THEN** each cycle builds only the loop's own domain's sources and completes

#### Scenario: An operator runs one cycle while held

- **WHEN** an operator runs one publication cycle while the loops are held
- **THEN** exactly the actions a preview reported are applied and the loops remain held

#### Scenario: A bare-metal site declares new supply

- **WHEN** a site's projection gains a pool advertising `bare_metal` with an enabled declaration, the bare-metal storefront's loop is not held, and its publication approval is `automatic`
- **THEN** the storefront publishes the derived listing without any operator command

#### Scenario: An operator runs the bare-metal publication command

- **WHEN** an operator runs `bare-metal-storefront publish` against a running storefront
- **THEN** the command runs one cycle through the storefront's administrator API and reports it, and opens no database itself

## ADDED Requirements

### Requirement: A compute storefront's publication approval is configured

The VM and bare-metal storefronts MUST each read `[capacity].publication_approval`,
whose value is `automatic` or `operator`, and MUST treat an absent key as `automatic`.
A storefront whose value is neither MUST refuse to start, naming the key. In
`automatic`, publication MUST run as it runs without the key. In `operator`, no new
listing MUST be published, and no changed term of sale MUST be applied to a published
listing, until a publication approval of its exact terms exists. System status MUST
report the mode in force. The API-credit storefront has no such setting.

A seller's own listing create MUST be published as it is today in either mode, its
request approving the terms it states.

#### Scenario: A storefront states no mode

- **WHEN** a VM or bare-metal storefront starts with no `[capacity].publication_approval`
- **THEN** it reports the mode `automatic` and publishes derived listings without any operator command

#### Scenario: A storefront states an unknown mode

- **WHEN** a storefront starts with `[capacity].publication_approval = "manual"`
- **THEN** it refuses to start, naming the key and its accepted values

#### Scenario: A storefront requiring approval restarts before approval

- **GIVEN** a storefront in `operator` mode whose cycle reports a new candidate awaiting publication approval
- **WHEN** the storefront restarts and its loops run
- **THEN** no registry receives the candidate, and it is still reported as awaiting publication approval

### Requirement: A publication approval binds a candidate's identity and terms of sale

A publication approval MUST name a candidate's derivation key and a terms digest: a
SHA-256 digest over the canonical JSON of the identity and term fields the domain's own
listing comparison names, `rate_structure` among them. Each domain MUST supply that
document and its digest through the publication kit's hook, so that approval and
refresh share one definition of a term of sale.

In `operator` mode a candidate under a derivation key no listing holds, a shape-bearing
successor of a listing bound before shapes included, MUST await an approval of its
current digest. A published listing whose comparison reports `terms_differ` MUST await
an approval of its new digest before the change is applied. A reopen whose terms are
unchanged, a refresh that only discloses the binding's backing, and a change no term
field reports, such as a rotation of the publisher principal, MUST need no approval.

An approval whose digest is not the candidate's current digest MUST be refused, naming
the current digest, and a cycle MUST publish or apply only terms whose digest an
approval names.

#### Scenario: An operator approves the previewed terms

- **GIVEN** a storefront in `operator` mode whose preview reports a candidate with digest D
- **WHEN** an operator approves the candidate's derivation key at D and a cycle runs
- **THEN** exactly one listing is published with the previewed terms, and after a restart the registry reads back that listing

#### Scenario: Terms change after the preview

- **GIVEN** a preview reported a candidate with digest D, and its pool's asking rate then changed so that its digest is D′
- **WHEN** an operator approves the derivation key at D
- **THEN** the approval is refused, naming D′, and nothing is published

#### Scenario: An approval races a terms change

- **WHEN** an approval at D is recorded and the candidate's digest becomes D′ before the next cycle
- **THEN** the cycle publishes nothing and reports the candidate awaiting approval at D′

#### Scenario: A backed listing reopens with unchanged terms

- **WHEN** a published listing closed for availability becomes available and its terms are unchanged
- **THEN** it reopens without any approval

#### Scenario: The publisher principal rotates

- **WHEN** a storefront's publisher principal rotates and no term field changes
- **THEN** no listing awaits approval

### Requirement: Publication approvals are durable and idempotent

A publication approval MUST be recorded in the storefront's database, keyed by
derivation key and terms digest, with the administrator subject that approved it and
when, before the request is answered. Recording an approval MUST NOT publish anything;
the publication cycle publishes. Repeating an approval MUST change nothing, and a
publication that fails MUST leave its approval in place. A storefront MUST NOT store
pending candidates: each cycle derives them. A listing stored by the storefront MUST be
its own approved baseline, so a storefront switching to `operator` mode, or upgrading
with published listings, MUST keep those listings published at their stored terms with
no approval recorded for them.

#### Scenario: An approval is repeated

- **WHEN** an operator approves the same derivation key at the same digest twice, before and after the cycle that publishes it
- **THEN** one listing is published and both requests succeed

#### Scenario: A publication response is lost

- **WHEN** an approved candidate's listing is recorded locally and a registry's response to its publication is lost
- **THEN** the next publication pass republishes it to that registry alone, and no second listing is bound under its derivation key

#### Scenario: A storefront upgrades with published listings

- **WHEN** a storefront holding published listings starts in `operator` mode for the first time
- **THEN** each listing stays published with its captured listing ID and signed terms, and none awaits approval while its terms are unchanged

### Requirement: An approved listing keeps its approved terms while a change awaits approval

In `operator` mode, while a published listing's changed terms await approval, the
listing MUST keep its stored, approved terms: it MUST stay open and negotiate on them,
and a listing reconciliation closed MUST reopen at them when its source supports it.
Once an approval of the new digest exists, the next cycle MUST refresh the listing in
place. A close MUST NOT need approval: a withdrawn source, a candidate whose
configuration admits no settlement option, an identity or backing change,
reconciliation's availability close, the retirement of a listing the storefront does
not hold open, and a seller's close MUST each proceed as without approval. A seller's
reopen of a listing they closed MUST reopen it at its stored, approved terms, and a
pending change of its terms MUST still await its own approval. Settlement MUST keep
rechecking the storefront's configuration whatever terms a listing advertises.

#### Scenario: A price changes on an approved listing

- **WHEN** an approved, published listing's asking rate changes from 2.10 to 2.40 in `operator` mode
- **THEN** the listing stays open at 2.10, negotiations price at 2.10, and the change is reported awaiting approval until an operator approves its digest, after which the next cycle refreshes it to 2.40

#### Scenario: A source is withdrawn while a change awaits approval

- **WHEN** a listing whose changed terms await approval has its declaration disabled at its site
- **THEN** the next cycle closes it without any approval

#### Scenario: Another pool's approved listing is unaffected

- **WHEN** one pool's new candidate awaits approval in `operator` mode
- **THEN** a second pool's approved listing is refreshed, closed, and reopened as its source and availability require, and existing deals on either are serviced

#### Scenario: A seller reopens a listing whose terms changed

- **WHEN** a seller reopens a listing they closed whose source's terms have since changed
- **THEN** the listing reopens at its stored, approved terms and the change is reported awaiting approval

#### Scenario: A candidate cannot be built

- **WHEN** a published listing's site projection is not held, or its declaration cannot be read, in `operator` mode
- **THEN** the listing is held as it is without approval, and no approval is required or consumed

### Requirement: An operator previews and approves publication

A publication preview MUST report, for each candidate awaiting publication approval,
its site, its pool or Physical Resource, its derivation key, its identity, its terms
and its terms digest, and, for a published listing with a pending change, its listing
ID, its approved and pending digests, and the fields that differ. System status MUST
report each such entry as `awaiting_approval` in its site's `publication_derivation`.

The storefront MUST expose authenticated administrator routes that record an approval
of one derivation key at one digest and that list approvals and the candidates
awaiting one. `market-storefront publish approve` and `bare-metal-storefront publish
approve` MUST record an approval through those routes, signed with the operator's
administrator credential, and MUST open no database. A recorded approval MUST wake the
publication loop; while the lifecycle loops are held it MUST wait for a stepped cycle
or a resume.

#### Scenario: An operator previews a candidate awaiting approval

- **WHEN** an operator runs `publish --dry-run` against a storefront in `operator` mode with a new eligible candidate
- **THEN** the report names the candidate's derivation key, identity, terms of sale and terms digest, and status reports it as `awaiting_approval`

#### Scenario: An operator approves while the loops run

- **WHEN** an operator runs `publish approve` with a candidate's current derivation key and digest and the loops are not held
- **THEN** the publication loop wakes and publishes the listing without waiting for its interval

#### Scenario: An operator approves while the loops are held

- **WHEN** an operator approves a candidate while the lifecycle loops are held
- **THEN** nothing is published until an operator steps a publication cycle or resumes the loops
