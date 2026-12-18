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

### Requirement: Commercial mapping identity
A VM or bare-metal listing's commercial mapping between an authoritative capacity identity and the published listing MUST be its immutable common listing binding. VM and bare-metal publication, reconciliation, close, and reopen MUST NOT read or write a domain-owned mapping table (`derived_compute_listings`, `derived_bare_metal_listings`); a closed listing is found again by its candidate's derivation key in the common binding. A bare-metal listing's derivation key MUST include its pool, so a Physical Resource moved to another pool derives a new listing and its old listing closes as a withdrawn source. Pricing, settlement terms, and seller policy MUST continue to live on the generic `listings` table, addressed by `listing_id` — no mapping carries commercial fields of its own. Each derivation key MUST include the owning `site_id`, since a pool or resource identifier is only unique within one site, never globally, and MUST include the offering mode and the exact domain identity and contract version, since one pool may be published under more than one offering mode. A derivation key MUST be collision-resistant by construction against any values its constituent fields (`site_id`, `pool_id`, `resource_id`) may take — these are operator-chosen strings with no character restrictions, so a naive delimiter-joined encoding is not sufficient.

#### Scenario: Two sites name a pool identically
- **WHEN** two different sites each have a pool sharing the same operator-chosen `pool_id`
- **THEN** their listing bindings have distinct derivation keys and neither binding is silently overwritten by the other's

#### Scenario: An operator-chosen identifier contains a delimiter character
- **WHEN** a `site_id`, `pool_id`, or `resource_id` value contains a character that would otherwise separate fields in a naively joined key
- **THEN** the resulting derivation key remains distinct from any other combination of values that could produce the same joined string

#### Scenario: Two specific-resource candidates share a pool
- **WHEN** a multi-member pool publishes more than one `specific_resource` candidate, each naming a different physical resource
- **THEN** each candidate's derivation key is resource-keyed and distinct, and binding one candidate does not overwrite another's

#### Scenario: A closed listing's slice becomes publishable again
- **WHEN** a closed VM listing's candidate is derived again with the same derivation identity
- **THEN** the listing bound under that derivation key reopens, rather than a new listing being bound under a colliding key

#### Scenario: A Physical Resource moves to another pool
- **GIVEN** an open bare-metal listing bound under a Physical Resource's pool
- **WHEN** the site projects that Physical Resource under a different pool that admits bare metal, and the operator runs bare-metal publication
- **THEN** the listing closes as a withdrawn source and a new listing publishes under the new pool's binding, once a publication approval of its terms exists where the storefront's publication approval is `operator`

### Requirement: A listing's identity is the physical resource it offers

A listing's identity MUST be the physical resource it offers: the supply it draws
from (site, and pool or Physical Resource), what the resource is (offering mode,
resource type and subtype, and categorical attributes), where it is (region), and how
much of it one listing offers (the enumerated quantity and every other declared
dimension the listing publishes). Every other published field — price and pricing
hints, settlement options, maximum duration, and service level — is a term of sale.

A listing commits only to the fields it publishes. A field a listing does not publish
is no commitment. Reconciliation MUST NOT add an identity field to a listing that did
not publish one, because that would make a new commitment under an existing listing
identity.

A change to a term of sale MUST update the listing in place and retain its identity;
where the storefront's publication approval is `operator`, the update MUST wait for a
publication approval of the new terms, the listing keeping its approved terms meanwhile,
except that a settlement option the storefront now rules out MUST be withdrawn without
one. A change to an identity field MUST NOT be applied to an existing listing in place.
Where the listing's derivation identity captures the changed field, the existing listing
closes and a newly derived listing is published, in `operator` mode once a publication
approval of its terms exists. Where it does not, the existing
listing MUST close and MUST NOT reopen while its published value differs from its
source, and the refusal MUST be logged naming the source and the differing fields.

Capacity backing is not an identity field under this requirement: it is recorded on
the binding at creation and governed by the backing requirements.

#### Scenario: A term of sale changes

- **WHEN** the price or settlement options behind an open listing change, and the storefront's publication approval is `automatic`
- **THEN** the listing is updated in place at the storefront and every registry, and retains its listing identity and derivation key

#### Scenario: An identity field outside derivation identity changes

- **WHEN** a declaration behind an open listing changes a published categorical attribute that the listing's derivation identity does not capture
- **THEN** the listing closes and is not reopened while the published value differs from the declaration
- **AND** the refusal is logged naming the declaration and the differing attribute

#### Scenario: A newly published field is absent from an existing listing

- **WHEN** publication begins emitting an identity field that an existing listing did not publish
- **THEN** the existing listing is neither closed nor updated to carry the field, because it made no commitment about it
- **AND** listings published afterwards carry the field

#### Scenario: A pool returns with the opposite backing

- **WHEN** a site's pool is recreated under an existing pool ID with backing opposite to the discriminator on listings bound from it
- **THEN** those listings close and are not reopened, and the refusal is logged naming the pool
- **AND** no replacement listing binds under their derivation identity

#### Scenario: A term of sale changes in operator mode

- **WHEN** the price behind an open listing changes and the storefront's publication approval is `operator`
- **THEN** the listing keeps its approved price and is reported awaiting approval, and is updated in place, retaining its identity and derivation key, once an operator approves the new terms' digest

### Requirement: Source publication and capacity availability reconcile separately

Source-publication reconciliation MUST apply to every listing regardless of backing:
a removed or disabled source declaration MUST close the listings derived from it, and
a changed source declaration MUST be reflected in what is published according to the
listing identity requirement and, where the storefront's publication approval is
`operator`, once a publication approval of the changed terms exists. A projected pool that declares itself disabled is a
disabled source. Source-publication reconciliation MUST re-derive open listings and
compare them with what is published, so that a change to a term of sale reaches an open
listing.

Every path that reopens a listing MUST apply the same comparison first: a listing whose
published identity differs from its source, or whose binding's backing disagrees with
its source's, MUST NOT be reopened by any path, including one driven by a capacity
event.

Capacity-availability reconciliation and its close-before-reopen sequencing MUST
apply only to capacity-backed listings. An unbacked listing's quantity is bounded by
what its source declares, never by availability, which is what its inexhaustibility
means; it is not an exemption from having its published state follow its
declaration.

An unbacked listing, like every listing, MUST be derived only from the site
projection. No storefront-local table may source its shape or capacity; its
storefront-local records are its listing row and its immutable binding. That
prohibition does not exempt it from source-publication reconciliation.

#### Scenario: An unbacked listing's source declaration is removed

- **WHEN** a capacity resource or pool an unbacked listing derives from is removed or disabled
- **THEN** the published listing closes

#### Scenario: An unbacked source is re-enabled

- **WHEN** a disabled declaration behind closed unbacked listings is enabled again with the same declared shape
- **THEN** those listings reopen under their original listing identities

#### Scenario: A declared shape change alters derivation identity

- **WHEN** a source declaration changes a field the derivation source envelope carries
- **THEN** the existing listing closes and a newly derived listing is published with a different derivation key, in `operator` mode once a publication approval of its terms exists
- **AND** the original binding row is unmodified

#### Scenario: A pool is disabled at its site

- **WHEN** a projected pool that open listings derive from declares itself disabled
- **THEN** those listings close

#### Scenario: A capacity release would reopen a diverged listing

- **WHEN** a capacity event makes a closed listing's slice available again while a published identity field of that listing still differs from its source
- **THEN** the listing is not reopened and the refusal is logged

#### Scenario: Capacity deltas do not reach an unbacked listing

- **WHEN** capacity-availability reconciliation runs, including after a settlement against an unbacked listing
- **THEN** no unbacked listing is closed, reopened, or resized by it

### Requirement: A backing change closes and republishes

A listing's backing is fixed for the life of its durable binding. Where the supply
behind a listing moves between backed and unbacked, the existing listing MUST close
and a new listing MUST bind with its own durable identity and its own backing
discriminator. Where the storefront's publication approval is `operator`, the close
MUST proceed without approval and the new listing MUST NOT bind until a publication
approval of its terms exists.

An implementation MUST NOT attempt an in-place update of a listing's backing, in
either the durable binding or the published payload. Every domain MUST compare a
listing's bound backing with the backing its source now declares before any other
comparison, on every refresh, every reopen, and every source check, and a mismatch
MUST close an open listing and refuse any reopen or refresh. Backing MUST be neither
an identity field nor a term of sale, because a pool re-created under the same
identifier with the opposite backing yields a candidate under the same derivation
identity.

#### Scenario: Supply moves from unbacked to backed

- **WHEN** the supply behind an unbacked listing is moved to a pool declaring capacity backing, and the storefront's publication approval is `automatic`
- **THEN** the unbacked listing closes and a new listing binds with a distinct durable identity and a capacity-backed discriminator
- **AND** the original binding row is unmodified

#### Scenario: A pool is re-created with the opposite backing

- **WHEN** a pool is removed and re-created under the same identifier with the opposite backing, and publication derives a candidate under an open listing's derivation identity
- **THEN** that listing closes rather than refreshing in place, and it is reopened by no path

#### Scenario: A source check finds the backing changed

- **WHEN** a seller decision rechecks a listing whose source now declares the opposite backing
- **THEN** the check reports a declared mismatch

#### Scenario: Supply moves to backed in operator mode

- **WHEN** the supply behind an unbacked listing is moved to a pool declaring capacity backing and the storefront's publication approval is `operator`
- **THEN** the unbacked listing closes without any approval, and the capacity-backed candidate is reported awaiting approval and binds only once an operator approves its digest

### Requirement: A VM listing's derivation identity includes its shape

**Identity.**
- Every VM listing's derivation identity MUST include a canonical digest of its shape, taken
  over the family-grouped form rather than the flattened field names, whichever source
  produced the shape.
- Its durable binding MUST record the shape in the current source envelope version.
- A stored listing's derivation identity MUST be read from its binding rather than
  recomputed from its published fields.
- A change to a pool's shapes MUST therefore close listings under a withdrawn shape and
  publish listings under a new one, where the storefront's publication approval is
  `operator` once a publication approval of each new listing's terms exists.

**Listings bound before shapes.** A listing bound under the earlier envelope, which carries
no shape, MUST NOT be reopened, and while open MUST close through source reconciliation.

**Seller state carries across.** Before any lifecycle loop runs, the storefront MUST carry a
seller's close and a seller's pause from each such listing to the listing bound for its
equivalent default shape:
- a listing its seller closed MUST have its successor bound closed by its seller and
  unpublished;
- a paused listing MUST have its successor bound paused.

The carry-over MUST be idempotent. A successor it binds MUST hold its predecessor's
published terms exactly, and those are its approved terms: where the storefront's
publication approval is `operator`, it MUST be published at them only on its seller's
explicit resume or reopen, never by a publication cycle, and a term of its source that
differs from them MUST await a publication approval of its own. A carried paused
successor is refreshed by a cycle as the requirement that a cycle never publishes a
paused VM listing no registry holds governs. An open, unpaused
listing bound before shapes has no carried successor: its equivalent shape derives under
a key no listing holds and, in `operator` mode, awaits approval like any new candidate.

#### Scenario: A shape is edited

- **WHEN** a pool's only listed shape changes its memory from 64 to 96 GiB, and the
  storefront's publication approval is `automatic`
- **THEN** the listing for the 64 GiB shape closes and a listing with a distinct derivation
  key is published for the 96 GiB shape, leaving the original binding row unmodified

#### Scenario: A site declares the shape its pool published by default

- **WHEN** a pool publishing a default one-GPU shape gains a `listing_shapes` hint stating
  exactly that shape
- **THEN** the listing keeps its derivation key and is neither closed nor republished

#### Scenario: A storefront upgrades

- **WHEN** a storefront whose listings were bound before shapes starts for the first time
  with shapes
- **THEN** each open earlier listing closes once and a listing for its equivalent shape
  publishes under a shape-bearing derivation key, in `operator` mode once a publication
  approval of its terms exists

#### Scenario: A seller-closed listing crosses the upgrade

- **WHEN** a listing its seller closed was bound before shapes
- **THEN** after upgrade the listing for its equivalent default shape is closed by its
  seller, is not published, and no reconciliation reopens it until the seller does

#### Scenario: A paused listing crosses the upgrade

- **WHEN** an open, paused listing was bound before shapes
- **THEN** after upgrade the listing for its equivalent default shape is paused and withheld
  from registries until the seller resumes it

#### Scenario: A carried paused successor is resumed in operator mode

- **GIVEN** a storefront in `operator` mode whose paused pre-shape listing's successor was carried, and whose source's terms are unchanged
- **WHEN** publication cycles run, and then the seller resumes the successor
- **THEN** no cycle publishes it, and on the seller's resume it is published at its carried terms without any approval

#### Scenario: A carried seller-closed successor is reopened in operator mode

- **GIVEN** a storefront in `operator` mode whose seller-closed pre-shape listing's successor was carried, and whose source's terms are unchanged
- **WHEN** publication cycles run, and then the seller reopens the successor
- **THEN** no cycle publishes it, and on the seller's reopen it is published at its carried terms without any approval

#### Scenario: A carried successor's terms changed

- **WHEN** a carried successor's source now derives a different asking rate in `operator` mode and its seller resumes or reopens it
- **THEN** it is published at its carried terms, and the new rate is reported awaiting approval until an operator approves its digest

#### Scenario: A paused successor's terms are refreshed before its resume

- **GIVEN** a carried paused successor that no registry holds
- **WHEN** an operator approves its changed terms, or the storefront's configuration rules out one of its options, and publication cycles run before its seller resumes it, in either mode
- **THEN** each cycle refreshes the listing locally and publishes it to no registry, and on the seller's resume it is published at its refreshed terms

### Requirement: Storefront pool overrides are written against the site's live projection

A storefront MUST expose authenticated administrator operations to replace, read, list, and
delete a pool override. They MUST address the site, pool, and offering mode in the request
body or query rather than the path, and MUST bind them into the signed resource with an
unambiguous encoding. Replacement MUST replace the whole record. Deletion MUST be idempotent.

Before accepting a replacement, the storefront MUST refuse:

- a site it has not configured;
- a structurally invalid record, including a shape outside the domain's vocabulary;
- asking rates its domain cannot read, judged exactly as publication reads them, so an
  accepted write never later holds the pool.

It MUST then fetch that site's resource-pool projection live through the site's
authenticated client, not from its cache:

- a pool absent from the live projection MUST be refused;
- an unreachable site, or a response that does not verify, MUST be refused as retryable,
  with a reason distinct from an absent pool;
- a pool present in the live projection MUST be accepted even when its declarations are
  unresolvable.

A shape no member of the live projection is feasible for MUST NOT cause refusal. The
response MUST report feasibility per shape against that live projection and identify the projection generation it
used. After accepting a write, the storefront MUST cause its held projection of that site to
refresh, without writing the live result into the held state itself, and MUST cause its
publication loop to run. A failed refresh MUST NOT fail the accepted write.

#### Scenario: The pool is unknown to the site

- **WHEN** an administrator writes an override for a pool the site's live projection does
  not contain, while the storefront's cached projection still lists it
- **THEN** the write is refused and nothing is stored

#### Scenario: The site is unreachable

- **WHEN** an administrator writes an override while the named site cannot be reached
- **THEN** the write is refused as retryable, naming the site as unavailable rather than the
  pool as unknown

#### Scenario: An override's shape is feasible nowhere

- **WHEN** an administrator writes an override whose only shape no member of the live
  projection is feasible for
- **THEN** the override is stored, the response reports the shape as infeasible, and
  the next publication cycle publishes no listing for it

#### Scenario: A shape outside the vocabulary

- **WHEN** an administrator writes an override whose shape names a family or field the
  domain does not define
- **THEN** the write is refused without contacting the site

#### Scenario: An override states a rate its domain cannot read

- **WHEN** an administrator writes an override whose asking rate names a shape outside
  the domain's vocabulary, a period this version does not accept, or a shape another
  entry already prices
- **THEN** the write is refused without contacting the site

#### Scenario: A bare-metal override is accepted between runs

- **WHEN** an administrator writes an override for a bare-metal pool while the loops are
  not held, and the storefront's publication approval is `automatic`
- **THEN** the write is stored and reported, the site's held projection is refreshed,
  and the woken publication loop publishes under it

#### Scenario: An override is accepted in operator mode

- **WHEN** an administrator writes an override that changes a published listing's terms
  while the loops are not held, and the storefront's publication approval is `operator`
- **THEN** the write is stored and reported, the site's held projection is refreshed,
  and the woken publication loop reports the changed terms awaiting approval and
  applies them only once an operator approves their digest

### Requirement: A bare-metal listing's derivation identity includes its shape

A bare-metal listing's derivation identity MUST be its site, pool, Physical Resource, and a
canonical digest of its shape taken over the family-grouped form, and its durable binding
MUST record the shape digest. A Physical Resource anchors at most one open listing at a time.
A change to its declared shape MUST close its listing and publish a listing under a new
derivation key, leaving the original binding unmodified; where the storefront's
publication approval is `operator`, the close MUST proceed without approval and the new
listing MUST be published only once a publication approval of its terms exists.

A listing bound under a derivation identity that carries no shape digest matches no
candidate, and MUST close through source reconciliation. It MUST NOT be reopened.

#### Scenario: A declared dimension is corrected

- **WHEN** a Physical Resource behind an open listing changes its declared memory from
  1024 to 2048, and the storefront's publication approval is `automatic`
- **THEN** that listing closes and a listing with a distinct derivation key publishes for
  the new shape

#### Scenario: A storefront upgrades

- **WHEN** a bare-metal storefront whose listings were bound without a shape digest runs
  publication, and its publication approval is `automatic`
- **THEN** each such open listing closes as a withdrawn source and a listing for the same
  Physical Resource publishes under a shape-bearing derivation key in the same run

#### Scenario: A declared dimension is corrected in operator mode

- **WHEN** a Physical Resource behind an open listing changes its declared memory and the
  storefront's publication approval is `operator`
- **THEN** that listing closes without any approval, and the listing for the new shape is
  reported awaiting approval and publishes only once an operator approves its digest

### Requirement: An asking-rate change refreshes the listing in place

An asking rate is a term of sale under the requirement that a listing's identity is
the physical resource it offers. Changing the amount, asset, or period that applies
to a listing MUST refresh the listing in place at the storefront and every registry,
retaining its identity and derivation key; where the storefront's publication approval
is `operator`, the refresh MUST wait for a publication approval of the new terms, the
listing keeping its approved rate meanwhile. Removing the rate that applies to a
listing MUST refresh it without an asking rate; it remains discoverable and becomes
absent from rate-bounded queries. Where the storefront's publication approval is
`operator`, that refresh MUST likewise wait for a publication approval of the new
terms, the listing keeping its approved rate meanwhile.

A rate change MUST NOT close a listing and publish it under a new identity.

#### Scenario: A seller changes a declared rate

- **WHEN** the rate declared for a published shape changes, and the storefront's
  publication approval is `automatic`
- **THEN** the listing is refreshed carrying the new rate under its existing identity

#### Scenario: A seller removes a declared rate

- **WHEN** the entry pricing a published shape is removed, and the storefront's
  publication approval is `automatic`
- **THEN** the listing is refreshed without an asking rate
- **AND** it remains discoverable while absent from rate-bounded queries

#### Scenario: The storefront overrides a declared rate

- **WHEN** an override starts stating a different rate for a shape the pool already
  prices, and the storefront's publication approval is `automatic`
- **THEN** the listing is refreshed carrying the override's rate under its existing
  identity

#### Scenario: A seller changes a declared rate in operator mode

- **WHEN** the rate declared for a published shape changes and the storefront's
  publication approval is `operator`
- **THEN** the listing keeps its approved rate and is reported awaiting approval, and is
  refreshed carrying the new rate under its existing identity once an operator approves
  its digest

#### Scenario: A seller removes a declared rate in operator mode

- **WHEN** the entry pricing a published shape is removed and the storefront's
  publication approval is `operator`
- **THEN** the listing keeps its approved rate and is reported awaiting approval, and is
  refreshed without an asking rate once an operator approves its digest

## ADDED Requirements

### Requirement: A compute storefront's publication approval is configured

The VM and bare-metal storefronts MUST each read `[capacity].publication_approval`,
whose value is `automatic` or `operator`, and MUST treat an absent key as `automatic`.
A storefront whose value is neither MUST refuse to start, naming the key. In
`automatic`, publication MUST run as it runs without the key. In `operator`, no new
listing MUST be published, and no changed term of sale MUST be applied to a published
listing, until a publication approval of its exact terms exists, except the withdrawal
of a settlement option the storefront rules out, which the requirement that an approved
listing keeps its approved terms while a change awaits approval governs. System status MUST
report the mode in force. The API-credit storefront has no such setting.

The VM and bare-metal storefronts MUST each read
`[capacity].publication_approval_retention_seconds`, a positive whole number of seconds
bounding how long an approval no longer authorizing publication is kept, and MUST treat
an absent key as no limit. A storefront whose value is not a positive whole number MUST
refuse to start, naming the key.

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

A publication approval MUST name a candidate's derivation key and a terms digest. The
terms document MUST be a JSON object holding `"terms_document": 1` beside the identity
and term fields the domain's own listing comparison names, `rate_structure` among them;
its digest MUST be the SHA-256 digest of its RFC 8785 canonical JSON, written `sha256:`
followed by 64 lowercase hexadecimal digits. Each domain MUST supply that document and
its digest through the publication kit's hook, so that approval and refresh share one
definition of a term of sale. A change to the fields a domain's comparison names, or to
their encoding, MUST raise the document's version; an approval under an earlier version
then matches no candidate, which is reported awaiting approval at its new digest.

In `operator` mode a candidate under a derivation key no listing holds, the
shape-bearing successor of an open, unpaused listing bound before shapes included, MUST
await an approval of its current digest. A published listing whose comparison reports `terms_differ` MUST await
an approval of its new digest before the change is applied, except the withdrawal of a
settlement option the storefront rules out, which MUST need no approval. A reopen whose
terms are unchanged, a refresh that only discloses the binding's backing, and a change
no term field reports, such as a rotation of the publisher principal, MUST need no
approval; a listing closed for having no settlement option MUST NOT reopen without an
approval.

Each derivation key MUST have a withdrawal epoch, which each withdrawal of a ruled-out
settlement option in `operator` mode MUST raise before the listing write that withdraws
it commits, or in the same transaction, so that no listing is narrowed under an epoch
an earlier approval still names. An approval MUST record the epoch it was made in, and only an approval of the
key's current epoch MUST authorize publication.

An approval whose digest is not the candidate's current digest MUST be refused, naming
the current digest, and a cycle MUST publish or apply only terms whose digest an
approval of the key's current epoch names, or a listing's approved terms less the
settlement options the storefront rules out.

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
derivation key, terms digest and withdrawal epoch, with the administrator subject that
approved it and when, before the request is answered. Recording an approval MUST NOT
publish anything; the publication cycle publishes. Repeating an approval within an
epoch MUST change nothing; an approval of the same digest in a later epoch MUST be
recorded as a new approval, and an earlier epoch's approvals MUST be kept, within their
retention, as the record of who approved what. A publication that fails MUST leave its approval in place. A storefront MUST NOT store
pending candidates: each cycle derives them. A listing stored by the storefront MUST be
its own approved baseline: a listing is stored only by a publication its mode admitted,
a refresh to approved terms or a withdrawal of a ruled-out settlement option, a seller's
own create, or the carry-over of a published pre-shape listing's terms, and each
approves the terms it stores. A storefront switching to `operator` mode, or upgrading
with published listings, MUST therefore keep those listings published at their stored
terms with no approval recorded for them.

Approvals MUST be retained by time as `[capacity].publication_approval_retention_seconds`
configures: with a limit, the publication cycle MUST prune only approvals whose epoch
is earlier than their key's current one, and only once the key's latest withdrawal is
older than the limit, measuring an approval's age from that withdrawal and never from
when it was approved; it MUST NOT prune an approval of the key's current epoch; absent,
every approval MUST be kept. A key's withdrawal epoch and its no-option close mark MUST
NOT be pruned.

#### Scenario: Approvals past their retention

- **GIVEN** a storefront in `operator` mode with a retention limit, holding for one key an approval of an earlier epoch and an approval of its current epoch, both approved before the limit, and the key's latest withdrawal older than the limit
- **WHEN** a publication cycle runs
- **THEN** the earlier epoch's approval is pruned, the current epoch's approval is kept, and the key's withdrawal epoch is unchanged

#### Scenario: A recent withdrawal keeps an old approval

- **GIVEN** a storefront in `operator` mode with a retention limit, holding for one key an earlier epoch's approval given before the limit, and the key's latest withdrawal more recent than the limit
- **WHEN** a publication cycle runs
- **THEN** the earlier epoch's approval is kept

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
place.

A settlement option of a listing's approved terms that the storefront's configuration or
a mechanism's readiness now rules out MUST be withdrawn without approval: the listing
MUST be refreshed in place to its approved terms less those options, keeping every other
term and option, while any other pending change still awaits its own approval, and it
MUST close as having no settlement option when none remains. Each such withdrawal MUST
raise the key's withdrawal epoch. Adding an option, including one whose mechanism became
ready again, and reopening a listing closed for having no settlement option MUST await
an approval of the key's current epoch, even of a digest approved before the withdrawal.
A listing reconciliation closed for availability MUST reopen at unchanged terms without
approval.

Each domain's publication hook MUST classify every option of a listing's stored
approved terms on its own, its mechanism first: the mechanism is ruled out when the
storefront does not compose, configure or enable it, or when it is unready with any
blocker other than a reachability blocker; unknown when it is unready with reachability
blockers only; kept when it is ready. An option whose mechanism is ruled out is ruled
out. An option whose mechanism is kept or unknown is ruled out when a per-option check
the publication door applies from the storefront's configuration refuses it, such as
the rate servicing declaration no longer servicing a treatment it names; otherwise it
is kept. A ruled-out option MUST be withdrawn; an unknown mechanism rules nothing out
and its option MUST be kept, so a listing with no option ruled out MUST be held at its
last terms. Accepted deals MUST be serviced under the terms they were accepted on.

While any option of a published listing's approved terms has an unknown mechanism, the
listing MUST be held at its approved terms less any ruled-out options: no changed term
MUST be reported awaiting approval or applied, and its site's derivation MUST report
the hold as `settlement_mechanism_unknown`. A candidate under a key no listing holds
any of whose admissible mechanisms is unknown MUST be held and reported the same way,
and MUST NOT be reported awaiting approval.

Where `use_registry_dispute_authorities` is on and a registry the storefront publishes
through is unread, a published listing, or a candidate under a key no listing holds,
any of whose approved or admissible options carries dispute authorities MUST be held in
the same way, its ruled-out options still withdrawn, and its site's derivation MUST
report the hold as `dispute_authorities_unread`. So no terms digest offered for
approval depends on whether a dependency could be reached.

A close MUST NOT need approval: a withdrawn source, a candidate whose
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

#### Scenario: Configuration rules out an approved settlement option

- **GIVEN** an approved listing in `operator` mode offering an Alkahest escrow option and an Arkhai payment option, with an asking-rate change awaiting approval
- **WHEN** the storefront's configuration rules out the Arkhai payment mechanism
- **THEN** the next cycle refreshes the listing to its approved terms without the Arkhai payment option and without the new rate, and the rate change is still reported awaiting approval

#### Scenario: A seller removes an option the storefront still admits

- **GIVEN** an approved listing in `operator` mode offering an Alkahest escrow option and an Arkhai payment option
- **WHEN** its seller removes the Arkhai payment option from its declaration while the storefront's configuration and the mechanism's readiness still admit it
- **THEN** the listing keeps the Arkhai payment option and the change is reported awaiting approval, whereas the configuration ruling the same mechanism out would withdraw the option at once

#### Scenario: A ruled-out mechanism becomes ready again

- **GIVEN** a listing approved at digest D in `operator` mode, one of whose options was then withdrawn
- **WHEN** the option's mechanism becomes ready again, so that the candidate's digest is D once more
- **THEN** the option's return is reported awaiting approval, the approval recorded at D before the withdrawal authorizes nothing, and the listing is refreshed to carry it only once an operator approves D again

#### Scenario: A listing closed for having no option reopens

- **GIVEN** a listing in `operator` mode closed because every option it offered was ruled out
- **WHEN** a mechanism of its stored terms becomes ready again
- **THEN** the listing is reported awaiting approval and reopens only once an operator approves its digest, while a listing closed for availability reopens at unchanged terms without approval

#### Scenario: A mechanism is unknown

- **WHEN** a listing's settlement mechanism cannot be reached in `operator` mode
- **THEN** the listing is held at its last terms and no option is withdrawn

#### Scenario: A change waits out an unknown mechanism

- **GIVEN** an approved listing in `operator` mode with one ready and one unknown mechanism, whose asking rate has changed
- **WHEN** publication cycles run while the unknown mechanism stays unreachable, and then it answers
- **THEN** each cycle reports the listing held as `settlement_mechanism_unknown`, with no entry awaiting approval and both options kept, and once the mechanism answers the rate change is reported awaiting approval at a digest carrying both options

#### Scenario: A new candidate has an unknown mechanism

- **WHEN** a new candidate in `operator` mode has one ready and one unknown admissible mechanism
- **THEN** it is held and reported as `settlement_mechanism_unknown`, not as awaiting approval, until the unknown mechanism answers

#### Scenario: A change waits out an unread registry

- **GIVEN** an approved listing in `operator` mode with `use_registry_dispute_authorities` on, whose options carry a registry's recommended dispute authorities, and whose asking rate has changed
- **WHEN** the storefront restarts while that registry's descriptor cannot be read, publication cycles run, and then a re-read succeeds
- **THEN** each cycle before the re-read reports the listing held as `dispute_authorities_unread`, with no entry awaiting approval and its approved authorities kept, and after it the rate change is reported awaiting approval at a digest carrying the recommended authorities

#### Scenario: A rate treatment is withdrawn from the servicing declaration

- **GIVEN** an approved listing in `operator` mode offering a rate option whose treatment is `returned` and a once option, through a ready mechanism, with an asking-rate change awaiting approval
- **WHEN** the storefront's rate servicing declaration stops servicing `returned`
- **THEN** the next cycle refreshes the listing to its approved terms without the rate option, keeping the once option and its approved rate, and the rate change is still reported awaiting approval

#### Scenario: One mechanism is unknown and another is ruled out

- **WHEN** one of an approved listing's mechanisms in `operator` mode reports only reachability blockers and another is ruled out by a configuration blocker
- **THEN** the next cycle refreshes the listing to its approved terms without the ruled-out option, keeping the unknown mechanism's option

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
awaiting one. The approve route MUST derive the candidate's current terms before it
answers, and MUST:

- record the approval of the current digest in the key's current withdrawal epoch, and
  succeed without change when it is already recorded in that epoch;
- judge a key a listing holds against that listing's site alone;
- refuse a derivation key that no candidate derives and no listing holds as the
  retryable `candidate_unavailable`, naming every site whose derivation failed and its
  reason, when any configured site's derivation failed in that request, and otherwise
  as `candidate_unknown`;
- refuse a key whose candidate cannot be derived now — its site's projection not held,
  its declaration unreadable, or its payload unbuildable — as the retryable
  `candidate_unavailable`, naming the reason, and record nothing;
- refuse a key whose candidate or listing is held, as `settlement_mechanism_unknown` or
  `dispute_authorities_unread`, whatever digest the request gives, as the retryable
  `candidate_unavailable`, naming the hold's reason, and record nothing;
- refuse a digest not of the form `sha256:` and 64 lowercase hexadecimal digits as
  `terms_digest_malformed`;
- refuse a well-formed digest that is not the current one as `terms_digest_stale`,
  naming the current digest.

The list route MUST report approvals and candidates per site, MUST report each
candidate or listing that is held as held, with its hold's reason, and MUST report a
site whose derivation failed as failed, with its reason, never as having no candidates. `market-storefront publish approve` and `bare-metal-storefront publish
approve` MUST record an approval through those routes, signed with the operator's
administrator credential, and MUST open no database. A recorded approval MUST wake the
publication loop; while the lifecycle loops are held it MUST wait for a stepped cycle
or a resume.

#### Scenario: An operator previews a candidate awaiting approval

- **WHEN** an operator runs `publish --dry-run` against a storefront in `operator` mode with a new eligible candidate
- **THEN** the report names the candidate's derivation key, identity, terms of sale and terms digest, and status reports it as `awaiting_approval`

#### Scenario: An operator approves a candidate that cannot be derived

- **WHEN** an operator approves a candidate whose site's projection the storefront does not hold
- **THEN** the approval is refused as retryable `candidate_unavailable`, naming the site, and nothing is recorded

#### Scenario: An operator approves a held candidate

- **GIVEN** a new candidate in `operator` mode held as `settlement_mechanism_unknown`, one ready and one unknown admissible mechanism
- **WHEN** an operator approves its derivation key at any well-formed digest, and then lists approvals
- **THEN** the approval is refused as retryable `candidate_unavailable`, naming `settlement_mechanism_unknown`, no digest is named as current, nothing is recorded, and the list reports the candidate held with that reason

#### Scenario: An operator approves an unmatched key while a site fails

- **WHEN** an operator approves a derivation key that no derived candidate and no listing matches while one configured site's derivation fails
- **THEN** the approval is refused as retryable `candidate_unavailable`, naming the failed site and its reason, and nothing is recorded

#### Scenario: An operator approves an unknown key or a malformed digest

- **WHEN** every configured site derives and an operator approves a derivation key no candidate derives and no listing holds, or gives a digest that is not `sha256:` and 64 hexadecimal digits
- **THEN** the approval is refused as `candidate_unknown` or `terms_digest_malformed` respectively, and nothing is recorded

#### Scenario: An approval predates a terms-document version

- **GIVEN** an approval recorded under terms-document version 1 for a candidate not yet published
- **WHEN** the storefront upgrades to a release whose terms document is version 2
- **THEN** the candidate is reported awaiting approval at its version-2 digest, nothing is published until an operator approves it, and published listings are unaffected

#### Scenario: A site's derivation fails while listing

- **WHEN** an operator lists approvals while one site's derivation fails
- **THEN** that site is reported as failed with its reason, and the other sites' candidates are listed

#### Scenario: An operator approves while the loops run

- **WHEN** an operator runs `publish approve` with a candidate's current derivation key and digest and the loops are not held
- **THEN** the publication loop wakes and publishes the listing without waiting for its interval

#### Scenario: An operator approves while the loops are held

- **WHEN** an operator approves a candidate while the lifecycle loops are held
- **THEN** nothing is published until an operator steps a publication cycle or resumes the loops

### Requirement: A cycle never publishes a paused VM listing no registry holds

In either publication approval mode, a VM publication cycle that refreshes a paused
listing no registry holds — a listing its seller created paused, or a carried paused
successor — to approved terms, or by the withdrawal of a settlement option the
storefront rules out, MUST write the listing's refreshed terms locally and MUST NOT
publish it to any registry. Its seller's resume MUST publish its stored terms.

#### Scenario: A listing created paused is refreshed before its resume

- **GIVEN** a VM listing its seller created paused, which no registry holds
- **WHEN** its source's asking rate changes, in `automatic` mode or in `operator` mode once an operator approves the new digest, and publication cycles run before its seller resumes it
- **THEN** each cycle refreshes the listing locally and publishes it to no registry, and on the seller's resume it is published at its refreshed terms
