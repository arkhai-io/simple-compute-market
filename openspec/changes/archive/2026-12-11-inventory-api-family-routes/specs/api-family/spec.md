## ADDED Requirements

### Requirement: The authority holds the provider's routes

The family's authority library MUST hold each route its provider serves as one
record its operator registers whole: the route's identity, its pool, its
capacity in units, whether it is enabled, the address buyers call, and its
domain's resource block naming what is served. Registering a route MUST write,
in one transaction, a capacity declaration in the site ledger — the route's
identity as the resource identity, the domain's offering mode as the resource
type, and the resource block as one declaration attribute that is the
declaration's domain view configuration — and an endpoint record holding the
address. A route's identity MUST be admitted wherever a release could have
declared a resource under it — one to 255 characters with no `/` and no
ASCII control character, and not `.` or `..` — and the family's client MUST refuse,
naming it, an identity a signed request cannot carry, which is registered by
document alone. The address MUST be an
absolute `http` or `https` URL with a host, MUST hold no whitespace or control
character, no credentials, no query, and no fragment, and any port it states
MUST be in range; it MUST be stored and delivered as given, MUST NOT be
probed, and MUST NOT appear in the declaration or in any projection. Each
domain MUST validate its own resource block at registration, by a kind that
names the block's own contract and not the listing's.

The authority MUST refuse a registration that would give a pool two enabled
routes with one service identity, judging a single request against the routes
as stored and a route-definitions document against the routes as the whole
document leaves them, whatever the order of its entries. A service identity
MUST be one to 255 characters, and one no grant already records MUST have no
surrounding whitespace and no control character. The authority MUST refuse a registration whose service
identity differs from the one its stored declaration states; where the stored
declaration states none, it MUST refuse a service identity that no issuance
grant recorded under that resource names, naming the services recorded, MUST
admit any one of the services those grants name, and MUST check nothing where
no grant is recorded. The authority MUST refuse, writing nothing, the site's
capacity resource declaration for a resource that has an endpoint record, so
that a route's declaration is written only by registering the route. A route
MUST NOT be deleted: it is withdrawn by registering it not enabled, and its
records stay.

Registration — one route, or a route-definitions document, with a mode that
validates a document without applying it — and the site's capacity resource
declaration MUST admit the operator alone. A read of the registered routes
with their addresses MUST admit the seller and service roles, and an export
of them as a route-definitions document that applies unchanged MUST admit the
operator alone. A
route-definitions document is authoritative when submitted: applying one MUST
replace each route it names whose stored form differs, MUST keep each route it
does not name, MUST apply nothing when any entry is refused, and MUST answer
with each route it created, updated, or left unchanged, as its validating mode
does without applying. At startup the authority MUST apply a
route-definitions document from a configured path once per document digest,
MUST stop when the document cannot be applied, and MUST NOT report healthy
before it has done so.

#### Scenario: A route is registered

- **WHEN** the operator registers a route naming a pool, a capacity, an
  address, and a resource block
- **THEN** the site ledger holds its declaration and the authority its
  endpoint record, both or neither

#### Scenario: A route states an address that is not a URL

- **WHEN** the operator registers a route whose address is not an absolute
  `http` or `https` URL
- **THEN** the registration is refused and nothing is written

#### Scenario: A route is named as an existing resource is

- **WHEN** the operator registers a route whose identity is one the site
  already holds a declaration under, with characters a narrower pattern would
  refuse
- **THEN** the route is registered under that identity

#### Scenario: A route states an address with a query or credentials

- **WHEN** the operator registers a route whose address carries a query,
  credentials, a fragment, whitespace, or a port out of range
- **THEN** the registration is refused and nothing is written

#### Scenario: A resource block is of another domain's kind

- **WHEN** the operator registers at one domain's authority a route whose
  resource block names another domain's kind
- **THEN** the registration is refused and nothing is written

#### Scenario: A second route serves the same identity

- **WHEN** the operator registers an enabled route whose service identity an
  enabled route in the same pool already has
- **THEN** the registration is refused naming the route that holds it

#### Scenario: A route's service identity is changed

- **WHEN** the operator registers an existing route identity with another
  service identity
- **THEN** the registration is refused and the stored route is unchanged

#### Scenario: A route names a service no grant on its resource records

- **WHEN** the operator registers, over a resource whose stored declaration
  states no service identity, a route naming a service that none of the
  resource's issuance grants names
- **THEN** the registration is refused naming the services recorded, and
  nothing is written

#### Scenario: A resource's grants name several services

- **WHEN** the operator registers, over a resource whose issuance grants name
  two services, a route naming one of them
- **THEN** the route is registered, and every key scoped to the other service
  keeps its balance

#### Scenario: A document moves an identity between routes

- **WHEN** a route-definitions document withdraws one route and enables
  another with the same service identity, in either order
- **THEN** the document is applied

#### Scenario: A document leaves two routes one identity

- **WHEN** a route-definitions document, as a whole, leaves two enabled routes
  of one pool with one service identity
- **THEN** it is refused naming both entries, and nothing is applied

#### Scenario: A route's resource is declared as capacity

- **WHEN** the operator declares, through the site's capacity resource
  declaration, a resource that has an endpoint record
- **THEN** the declaration is refused as a conflict and the route is unchanged

#### Scenario: A resource that is no route is declared as capacity

- **WHEN** a capacity resource with no endpoint record is declared
- **THEN** it is declared as the site declares any

#### Scenario: The routes are exported

- **WHEN** the operator exports the registered routes and applies the export
  as a route-definitions document
- **THEN** every route is left unchanged

#### Scenario: A storefront declares a capacity resource

- **WHEN** a caller holding the seller role declares a capacity resource at
  the authority
- **THEN** the request is refused as one only the operator may make

#### Scenario: A storefront registers a route

- **WHEN** a caller holding the seller role registers a route or submits a
  route-definitions document
- **THEN** the request is refused as one only the operator may make

#### Scenario: A service reads the routes

- **WHEN** a caller holding the seller or the service role reads the
  registered routes
- **THEN** it receives each route with its address

#### Scenario: A later document omits a route

- **WHEN** the authority starts with a route-definitions document that does
  not name a route an earlier document registered
- **THEN** the route is kept as it was

#### Scenario: A route changed by request survives a restart

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority restarts with the same document
- **THEN** the route is as the request left it

#### Scenario: A changed document replaces a route changed by request

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority starts with a changed document that still names the
  route
- **THEN** the route is as the document states it

#### Scenario: A document is validated without applying it

- **WHEN** the operator submits a route-definitions document in the
  validating mode
- **THEN** the answer names each route the document would create, update, or
  leave unchanged, and no route is changed

#### Scenario: A document holds a refused entry

- **WHEN** a route-definitions document holds one entry the authority refuses
- **THEN** no entry of the document is applied, and at startup the authority
  stops without reporting healthy

#### Scenario: A route is withdrawn

- **WHEN** the operator registers a route as not enabled
- **THEN** its declaration, its endpoint record, and every grant naming it
  remain

### Requirement: A route's served facts reach the storefront as a publication view

The authority MUST publish each route's resource block as the domain
publication view of its resource-pool projection entry, built from the route's
declaration, MUST withhold the attribute holding the block from the entry's
attributes, and MUST publish that view only for a declaration that has an
endpoint record. A declaration with no endpoint record MUST project as the
site projects any declaration, with its own enabled state and no view of the
domain.

#### Scenario: A storefront reads the projection

- **WHEN** a storefront reads the resource-pool projection of an authority
  holding one enabled route
- **THEN** the route's entry carries its served facts under its domain's view,
  no attribute repeating them, and no address

#### Scenario: A resource has no endpoint record

- **WHEN** the site ledger holds a declaration no route registered
- **THEN** its projected entry carries its own enabled state and no view of
  the domain, and a storefront derives no listing from it

### Requirement: Api-family listings are derived from registered routes

An api-family storefront MUST derive its listings from the site projections it
holds of its authority, joined with the offers its configuration states, and
MUST NOT create a listing from a request's arguments. For each enabled route —
a projected entry carrying its domain's publication view — whose service
identity an offer names it MUST derive one listing: what is served from the
route's publication view, and the display name, price, and settlement options
from the offer. An offer MUST NOT state a served fact. The storefront MUST
derive at most one open listing per route: it MUST refuse, naming the route, a
second offer naming a service identity an earlier offer names. It MUST publish
nothing for a route no offer names or an offer no route serves. An open
listing whose offer is removed MUST close through reconciliation and reopen
under the same identity when the offer is stated again, unless its seller
closed it. The storefront MUST hold, neither refreshing nor closing it, a
listing whose offer it cannot read, whose derived listing the domain refuses
to build, or whose route's pool declarations do not resolve, and MUST hold every listing while an offer entry cannot be
attributed to a service identity. It MUST NOT publish a listing its seller
closed, MUST NOT republish an open paused one, and MUST NOT publish by any
path a listing that records neither a settlement option nor an accepted
escrow. A site whose projection refresh fails MUST keep deriving from its
last complete generation, and a site never loaded MUST decide nothing.

Where a storefront derives its listings, the derivation cycle alone MUST
close and reopen them, one pass at a time: it MUST close an exhausted backed
listing whatever else holds it, but MUST hold one whose route's pool
declarations do not resolve while its route is enabled, against which an acceptance is refused as a
declared mismatch, and a failed delivery's release MUST reopen
only through an entry that closes and then reopens existing listings on the
availability it is given.

A route the projection carries with a problem building its view MUST hold its
listing unless the route is not enabled, and an acceptance against it MUST be
refused as a declared mismatch naming the site's problem. A route that is not
enabled, or that the projection carries with neither its view nor a problem
building it, MUST close its listing as a withdrawn source whether or not the
listing's backing bounds availability and whether or not its pool's
declarations resolve, and an acceptance against such a
listing MUST be refused as a declared mismatch; the storefront MUST read the
route's own enabled state from the projection. A listing so closed MUST reopen
under the same identity when its route is enabled again, unless its seller
closed it. A storefront that cannot reach its authority MUST close and reopen
nothing. A seller MUST be able to reopen, through the storefront's resume
route, a listing they closed whose source supports it. The resume MUST run
the source check an acceptance runs before it writes anything: where the
check supports the listing, it MUST clear the seller's close and the pause
and publish it; where the check cannot confirm the source, it MUST be
refused as unavailable for a new request, writing nothing; where the check
answers a declared mismatch or unavailable, or the route's view cannot be
built, it MUST be refused as a conflict naming the reason, writing nothing,
and the listing MUST NOT reopen by itself when its source returns. A resume
of a listing that records neither a settlement option nor an accepted escrow
MUST open it and clear its pause without the check and withhold it from
every registry. A resume of a listing reconciliation closed MUST be refused
as a conflict, leaving it as it was. A seller's close and pause bind the
listing: a route moved to another pool or registered under another identity
derives a listing they do not bind.

#### Scenario: Two routes serve two models

- **WHEN** an authority holds two enabled routes with different service
  identities and the storefront's configuration states an offer for each
- **THEN** the storefront publishes two listings, neither stating an address

#### Scenario: A route has no offer

- **WHEN** an authority holds an enabled route whose service identity no offer
  names
- **THEN** no listing is published for it

#### Scenario: An offer has no route

- **WHEN** the storefront's configuration states an offer for a service
  identity no enabled route has
- **THEN** no listing is published for it

#### Scenario: Two offers name one service identity

- **WHEN** the storefront's configuration states two offers for the service
  identity of one route
- **THEN** one listing is derived for the route, and the second offer is
  refused naming the route

#### Scenario: An offer states a served fact

- **WHEN** an offer states a field its route's publication view states
- **THEN** the offer is refused and no listing is derived from it

#### Scenario: An offer cannot be read

- **WHEN** a published listing's offer can no longer be read
- **THEN** the listing is held, neither refreshed nor closed

#### Scenario: A request asks for a listing

- **WHEN** a seller's request asks the storefront to create a listing from its
  arguments
- **THEN** the storefront serves no such route and no listing is created

#### Scenario: An offer is removed and stated again

- **WHEN** an open listing's offer is removed from the storefront's
  configuration, and later stated again
- **THEN** the listing closes through reconciliation, and the same listing
  reopens

#### Scenario: The site could not build a route's view

- **WHEN** the projection carries an enabled route with a problem building its
  view, and a buyer accepts against its listing
- **THEN** the listing is held, neither refreshed nor closed, and the
  acceptance is refused as a declared mismatch naming the site's problem

#### Scenario: A held listing's route is exhausted

- **WHEN** a backed listing is held because its offer cannot be read, and its
  route has no unit left
- **THEN** the listing closes as unavailable

#### Scenario: A site's refresh fails

- **WHEN** the storefront cannot refresh a site's projection it had loaded
- **THEN** that site's listings keep deriving from its last complete
  generation

#### Scenario: A seller resumes a listing whose route is withdrawn

- **WHEN** a seller resumes a listing they closed whose route is registered as
  not enabled
- **THEN** the resume is refused as a conflict naming the withdrawn route, the
  listing stays closed by its seller with its pause as it was, and it
  does not reopen when the route is enabled again until its seller resumes it

#### Scenario: A seller resumes a listing whose source cannot be confirmed

- **WHEN** a seller resumes a listing they closed while its site cannot be
  read
- **THEN** the resume is refused as unavailable, nothing is written, and a
  new resume once the site is read publishes it where its source supports it

#### Scenario: A seller resumes a listing with no terms yet

- **WHEN** a seller resumes a successor that records neither a settlement
  option nor an accepted escrow
- **THEN** the listing is open and withheld from every registry, and a later
  cycle that writes its terms publishes it

#### Scenario: A route is moved to another pool

- **WHEN** the operator registers a route, whose listing its seller closed, in
  another pool
- **THEN** a new listing is derived for it, open, and the earlier listing
  stays closed by its seller

#### Scenario: An unbacked route is withdrawn

- **WHEN** the operator registers as not enabled a route in a pool whose
  backing does not bound availability
- **THEN** the route's open listing closes, and an acceptance against it is
  refused as a declared mismatch

#### Scenario: A route leaves the projection

- **WHEN** the projection the storefront holds no longer carries an open
  listing's route with its view
- **THEN** the listing closes as a withdrawn source

#### Scenario: A withdrawn route is enabled again

- **WHEN** a route whose listing reconciliation closed is registered enabled
  again
- **THEN** the same listing reopens

#### Scenario: A seller-closed listing's route is enabled again

- **WHEN** a route is registered enabled again while its listing is closed by
  its seller
- **THEN** the listing stays closed

#### Scenario: The authority cannot be reached

- **WHEN** the storefront cannot read its authority's projections
- **THEN** it closes and reopens no listing

#### Scenario: A seller reopens their own close

- **WHEN** a seller resumes a listing they closed whose source supports it
- **THEN** the listing is open, published, and reconciled like any other

### Requirement: Issuance resolves and records the route's address

An issuance result that carries an address MUST be a version of the result of
its own, and the request MUST keep its version and its digest. A request MAY
name, outside its digest, the result versions its caller accepts, and a read
of an issuance MAY name them too; a request naming none is a caller of the
earlier release. The authority MUST answer the highest version it supports
among those named, choosing from the names alone, and MUST refuse, naming the
versions it supports and before writing anything, a request or read that
names none it supports. To a caller that names none the authority MUST issue
as it did before routes and answer the earlier version, with no address and
none of the refusals below. The family's client MUST read both versions and
MUST name the versions its composer gives it, and none where it gives none.
The authority's administrator system status MUST report, as
`last_unaddressed_issuance_at`, when the latest grant made by issuance that
records no address was granted, as an ISO 8601 UTC time, or null where no such
grant exists, grants made before routes included.

To a caller that accepts the version carrying an address, the authority MUST
answer a repeated issuance from its recorded fulfillment
before judging the route, and MUST judge the route before the key. For a
fulfillment it has not recorded it MUST refuse, naming the refusal:

- as a route not registered, with a status its callers retry, a resource that
  has a declaration and no endpoint record, keeping any quota hold placed for
  the purchase;
- as an unavailable route, finally, a resource with no declaration, and a
  route that is not enabled unless a live quota hold exists for the purchase;
- as a service mismatch, finally, a request whose service identity differs
  from the route's.

A hold placed while its route was enabled MUST commit after the route is
withdrawn. The selling library MUST retry an issuance refused as a route not
registered, running no failure action, for as long as the purchase is
re-driven.

Such a result MUST carry the route's address, outside the request digest.
The authority MUST record the address it returned with the grant and MUST
return that recorded address on every repeat, whatever the route's address or
enabled state has become. A repeat MUST NOT be judged as a route: on a repeat
of a grant with no recorded address the authority MUST record and return the
address of the resource's endpoint record, whatever the route's enabled state
or service, and where the resource has none MUST refuse the repeat as a route
not registered, writing nothing. A read MUST record nothing: it answers the
version carrying an address only where the grant records one. Comparing a
result with its request MUST NOT compare the address.

#### Scenario: A resource awaits its route

- **WHEN** a purchase accepted before routes existed is settled while its
  resource has a declaration and no endpoint record
- **THEN** issuance is refused as a route not registered, no failure action
  runs, the purchase's hold stands, and the re-driven issuance grants under
  the same fulfillment identity once the operator registers the route

#### Scenario: A resource has no declaration

- **WHEN** issuance is requested over a resource the site ledger does not hold
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A withdrawn route has no hold

- **WHEN** issuance is requested over a route that is not enabled, with no
  live quota hold for the purchase
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A route is withdrawn after acceptance

- **WHEN** a route is registered as not enabled after a purchase's quota hold
  was placed, and that purchase's issuance is requested
- **THEN** the hold commits and the key is issued with the route's address

#### Scenario: The storefront names another service

- **WHEN** an issuance request's service identity differs from the registered
  identity of the route it names
- **THEN** it is refused finally as a service mismatch, nothing is granted,
  and no key is changed

#### Scenario: A top-up names another service

- **WHEN** a top-up request onto an existing key names a service that differs
  both from its route's and from the key's scope
- **THEN** it is refused as a service mismatch, not as a key out of scope

#### Scenario: A caller of the earlier release requests an issuance

- **WHEN** a request naming no accepted result version asks for an issuance
  over a resource, whether or not it is a route
- **THEN** the authority issues as it did before routes and answers the
  earlier result version, with no address

#### Scenario: A grant made before routes is repeated

- **WHEN** an issuance granted before its resource was a route is requested
  again, by a caller accepting the version carrying an address, after the
  route is registered
- **THEN** the recorded grant is returned with the route's address, which is
  recorded with it

#### Scenario: A caller names a version the authority does not support

- **WHEN** a request or a read names only result versions the authority does
  not support
- **THEN** it is refused naming the versions supported, and nothing is granted
  or changed

#### Scenario: A caller names both versions

- **WHEN** a request names the earlier version and the version carrying an
  address
- **THEN** it is judged and answered as one naming the later alone

#### Scenario: A grant with no recorded address is repeated before its route is registered

- **WHEN** a caller accepting the version carrying an address repeats an
  issuance whose grant records no address, over a resource with no endpoint
  record
- **THEN** the repeat is refused as a route not registered, the grant and its
  key are unchanged, and a later repeat, once the route is registered, is
  answered with its address

#### Scenario: A grant with no recorded address is repeated after its route was withdrawn

- **WHEN** such a repeat is made over a route registered as not enabled
- **THEN** it is answered with the route's address, which is recorded

#### Scenario: An issuance is read by a caller accepting the address

- **WHEN** a grant with no recorded address is read by a caller naming the
  version carrying an address, after its route is registered
- **THEN** the earlier version is returned and no address is recorded

#### Scenario: A route identity cannot be carried by a request

- **WHEN** the family's client is asked to register a route whose identity is
  not ASCII
- **THEN** it refuses, naming the identity, and a route-definitions document
  naming that identity is applied

#### Scenario: An issuance is repeated after the address changed

- **WHEN** a route's address is changed and an issuance already granted over
  it is requested again
- **THEN** the result carries the address the first answer carried

#### Scenario: An issuance is repeated after the route was withdrawn

- **WHEN** a route is registered as not enabled and an issuance already
  granted over it is requested again
- **THEN** the recorded result is returned

#### Scenario: A grant made before routes is reported

- **WHEN** the administrator reads the status of an upgraded authority whose
  latest issuance grant was made before routes and records no address
- **THEN** `last_unaddressed_issuance_at` is that grant's time in ISO 8601 UTC

### Requirement: A delivery records the address its issuance returned

The selling library MUST deliver, as a credential's base URL, the address the
authority's issuance result carried, MUST record it in the delivery's public
result as the address issued, and MUST serve it from that record. It MUST
deliver and record only the address the issuance result carried, as the
client accepted it, and MUST NOT state the address in the issuance evidence it
signs. It keeps no copy of the authority's signed answer. An issuance subject
MUST NOT carry an address.

#### Scenario: A delivery is read after the route's address changed

- **WHEN** a buyer reads a delivery again after its route's address was
  changed
- **THEN** the delivery shows the address issued with the key

#### Scenario: A purchase accepted before routes existed is settled

- **WHEN** a purchase accepted against a listing that stated an address is
  settled after its resource's route is registered
- **THEN** the delivered base URL is the route's, resolved at issuance

#### Scenario: Issuance evidence is signed

- **WHEN** the selling library signs the issuance evidence of a delivery
- **THEN** the evidence states no address

#### Scenario: A domain's projection names an address

- **WHEN** a domain's issuance projection returns a subject carrying an
  address
- **THEN** the subject is refused before any issuance is requested

### Requirement: A listing bound before routes is closed and succeeded

A storefront MUST NOT reopen a listing bound under the listing source envelope
that preceded routes, MUST close such a listing by reconciliation while it is
open, in the derivation cycle and only after its seller's state is carried,
and MUST keep its row and binding. While its authority cannot be reached, or
its route's view or its offer cannot be read, or the domain refuses to build
its derived listing, it MUST hold such listings.

At the head of every derivation cycle the storefront MUST carry seller state to each
route's derived listing from its predecessors: the earlier listings whose
bound resource is the route's and whose recorded service name is the route's
service identity. It MUST bind the successor closed by its seller, and
unpublished, only when every predecessor was closed by its seller, and MUST
bind it paused when any open predecessor was paused or, where no predecessor
is open, when any predecessor its seller did not close was paused. It MUST
carry state only
as it first binds the successor and MUST NOT alter a successor that exists. An
earlier listing with no enabled route for its resource, another service name,
no offer, or a route whose pool is disabled or no longer advertises the mode MUST
carry nothing. At every derivation cycle that reads the authority, the
storefront MUST report each earlier listing, open or closed, whose successor
that cycle does not find, in its system status under `publication_derivation`,
among the `reports` of the listing's site: as `successor_unknown` while its
successor cannot yet be known, or `no_successor` once the cycle finds none,
each with its reason in `detail`, and its `closed_by` and `paused` as the
cycle found it, before any close that cycle makes. A cycle that cannot read
the authority MUST leave the last such reports standing. One whose route's
pool cannot be resolved MUST be held until the pool resolves, as a derived listing is, because an unknown
declaration is not a withdrawn one.

The storefront MUST refuse to start on a configuration that states a seed
listing, naming the offers and the route-definitions document that replace it.

#### Scenario: A deployed storefront is upgraded

- **WHEN** a storefront holding open listings bound before routes starts
  against an authority that registers a route for each one's resource
- **THEN** each earlier listing closes and stays closed, and a listing derived
  from its route is published

#### Scenario: Every earlier listing of a route was closed by its seller

- **WHEN** a storefront starts holding earlier listings of one resource and
  service, all closed by their seller
- **THEN** the listing derived for that route is bound closed by its seller
  and is not published

#### Scenario: One earlier listing of a route was left open

- **WHEN** a storefront starts holding two earlier listings of one resource
  and service, one closed by its seller and one open
- **THEN** the listing derived for that route is published

#### Scenario: An earlier listing was paused

- **WHEN** a storefront starts holding an open earlier listing that was paused
- **THEN** the listing derived for its route is bound paused

#### Scenario: An earlier listing without a successor is reported at every cycle

- **WHEN** successive derivation cycles read an authority that registers no
  route for an earlier listing's resource
- **THEN** each cycle's system status reports the listing under its site's
  `publication_derivation` `reports` as `no_successor`, with its reason in
  `detail`, and its `closed_by` and `paused` as that cycle found it, before
  any close it makes

#### Scenario: An earlier listing names another service

- **WHEN** a storefront starts holding an earlier listing whose service name
  differs from its resource's route's
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: A seller resumed a carried successor

- **GIVEN** a successor bound closed by its seller that its seller has resumed
- **WHEN** the storefront restarts
- **THEN** the successor stays open

#### Scenario: An open, unpaused predecessor outweighs a closed, paused one

- **WHEN** a route's predecessors are an open, unpaused earlier listing and a
  paused one reconciliation closed
- **THEN** the successor is bound open and unpaused

#### Scenario: Only reconciliation-closed predecessors

- **WHEN** a route's predecessors were all closed by reconciliation, one of
  them paused
- **THEN** the successor is bound paused

#### Scenario: A withdrawn route's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route is registered as
  not enabled and whose pool declarations do not resolve
- **THEN** the listing closes as a withdrawn source

#### Scenario: A derived listing's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route's pool
  declarations do not resolve, its route exhausted or not
- **THEN** the listing is held, neither closed nor refreshed, and an
  acceptance against it is refused as a declared mismatch

#### Scenario: An earlier listing's pool cannot be resolved

- **WHEN** a cycle reads an open, paused earlier listing whose route's pool
  declarations do not resolve
- **THEN** the listing is held, and once the pool resolves its successor is
  bound paused

#### Scenario: An earlier listing's pool is disabled

- **WHEN** a cycle reads an earlier listing whose route's pool is disabled
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: The authority cannot be reached at upgrade

- **WHEN** a storefront holding open listings bound before routes starts
  while its authority cannot be reached
- **THEN** it holds them, closing none

#### Scenario: A configuration still states a seed

- **WHEN** a storefront starts with a configuration stating a seed listing
- **THEN** it refuses to start, naming the offers and the route-definitions
  document

## MODIFIED Requirements

### Requirement: The issuance projection reads the accepted listing

The selling bundle's issuance projection MUST map the listing as accepted and
pinned to the negotiation thread to the authority's issuance command's named
service identity and quota resource, and the selling library MUST combine them
with the accepted terms' quantity and key target into that command; neither
MUST read a listing changed since acceptance. The selling library MUST record
the listing as accepted with the negotiation, immutably, before the
negotiation's success is recorded, and MUST settle and issue from that
record, refusing a negotiation that has none or is asked for
another listing; only a negotiation accepted before recording existed, whose
thread is unbound, MAY issue from the stored listing. For a quota-backed
domain the selling library MUST refuse, before publication and again before
acceptance, a listing that names no quota resource, and before acceptance a
listing whose quota resource differs from the one its durable binding records.
The selling library MUST read no domain field name of its own. The address a
delivery carries is not an accepted term: it is the address the authority
resolves at issuance.

#### Scenario: A listing is republished after acceptance

- **WHEN** a listing is republished with a new service identity after a
  buyer's acceptance against the old one
- **THEN** the issuance command for that acceptance carries the identity the
  buyer accepted

#### Scenario: A listing's service changes in place after acceptance

- **WHEN** a listing's service identity changes after a buyer's acceptance
  while its quota resource stays the same
- **THEN** the issuance command carries the service recorded at acceptance

#### Scenario: An Agreement names another listing than its negotiation

- **WHEN** the accepted Agreement's listing differs from the listing its
  negotiation thread names
- **THEN** settlement is refused under every mechanism before any evidence is
  recorded or any credit issued

#### Scenario: An issuance result answers another request

- **WHEN** the authority's signed issuance result differs from the submitted
  request in its fulfillment identity, request digest, negotiation, owner,
  service, quota resource, quantity, or key target
- **THEN** no credential is stored and no fulfilled progress is recorded

#### Scenario: A quota-backed listing names no resource

- **WHEN** a domain's publication mapping yields a listing with no quota
  resource under a quota-backed profile
- **THEN** publication is refused naming the listing, and an acceptance against
  such a listing is refused before any issuance

#### Scenario: A listing's quota resource no longer matches its binding

- **WHEN** a listing's stored resource names a quota resource other than the
  one its durable binding recorded at creation
- **THEN** the source check before every seller decision and acceptance
  refuses the listing as a declared mismatch

### Requirement: Each domain composes the authority kit in its own service root

The authority library MUST own the key service, the prepaid ledger, the
quota-as-capacity composition, the provider's routes and their endpoint
records, the models and migration chain, the
framework-free route services, and the route-declaration adapter, and MUST NOT
construct an application, install authentication, or mount routes. Each
API-selling domain MUST have a service composition root that creates the
application, reads configuration, constructs the authority library's
collaborators, installs the site kit's authentication over the adapted
declarations, mounts the authority's routers and any routes the domain
contributes, and passes the library its issuance label and one validated,
immutable capacity profile — offering mode, seeded pool provider, identity, and
label, deliverable and advertisable modes, and backing.
The authority library MUST read every such value from the profile and MUST name
no domain's value itself. Deployments of different domains MUST NOT share a
database or key namespace.

#### Scenario: The API-credits root composes the kit

- **WHEN** the API-credits service starts
- **THEN** its distribution name, image, entry point, and version response
  are unchanged, and every authority behaviour is served by
  the authority library under the `api-credits` label and the API-credits
  capacity profile

#### Scenario: A reservation under another offering mode

- **WHEN** a root passes a profile whose offering mode is `inference` and a
  reservation names `inference`
- **THEN** the authority admits it, and a reservation naming `api_credits` is
  refused under that profile

#### Scenario: A domain contributes a route

- **WHEN** a domain's service root mounts a router its own package supplies
  beside the authority's routers
- **THEN** the route is served behind the same authentication, resolves to
  exactly one declaration, and the authority library is unchanged
