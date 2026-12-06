## ADDED Requirements

### Requirement: The authority holds the provider's routes

The family's authority library MUST hold each route its provider serves as one
record its operator registers whole: the route's identity, its pool, its
capacity in units, whether it is enabled, the address buyers call, and its
domain's resource block naming what is served. Registering a route MUST write,
in one transaction, a capacity declaration in the site ledger — the route's
identity as the resource identity, the domain's offering mode as the resource
type, and the resource block as the declaration's domain view configuration —
and an endpoint record holding the address. The address MUST be an absolute
`http` or `https` URL, MUST NOT be probed, and MUST NOT appear in the
declaration or in any projection.

The authority MUST refuse a registration that would give a pool two enabled
routes with one service identity, and a re-registration that changes a route's
service identity. A route MUST NOT be deleted: it is withdrawn by registering
it not enabled, and its records stay.

Registration — one route, or a route-definitions document, with a mode that
validates a document without applying it — and the site's capacity resource
declaration MUST admit the operator alone. A read of the registered routes
with their addresses MUST admit the seller and service roles. At startup the
authority MUST reconcile a route-definitions document from a configured path
once per document digest, replacing each route the document names whole and
keeping each it does not name, MUST stop when the document cannot be applied,
and MUST NOT report healthy before the reconciliation has run.

#### Scenario: A route is registered

- **WHEN** the operator registers a route naming a pool, a capacity, an
  address, and a resource block
- **THEN** the site ledger holds its declaration and the authority its
  endpoint record, both or neither

#### Scenario: A second route serves the same identity

- **WHEN** the operator registers an enabled route whose service identity an
  enabled route in the same pool already has
- **THEN** the registration is refused naming the route that holds it

#### Scenario: A route's service identity is changed

- **WHEN** the operator registers an existing route identity with another
  service identity
- **THEN** the registration is refused and the stored route is unchanged

#### Scenario: A storefront declares a capacity resource

- **WHEN** a caller holding the seller role declares a capacity resource at
  the authority
- **THEN** the request is refused as one only the operator may make

#### Scenario: A later document omits a route

- **WHEN** the authority starts with a route-definitions document that does
  not name a route an earlier document registered
- **THEN** the route is kept as it was

#### Scenario: A route is withdrawn

- **WHEN** the operator registers a route as not enabled
- **THEN** its declaration, its endpoint record, and every grant naming it
  remain

### Requirement: A route's served facts reach the storefront as a publication view

The authority MUST publish each route's resource block as the domain
publication view of its resource-pool projection entry, built from the route's
declaration, and MUST project a declaration that has no endpoint record as not
enabled. Each domain MUST validate its own resource block at registration.

#### Scenario: A storefront reads the projection

- **WHEN** a storefront reads the resource-pool projection of an authority
  holding one enabled route
- **THEN** the route's entry carries its served facts under its domain's view
  and no address

#### Scenario: A resource has no endpoint record

- **WHEN** the site ledger holds a declaration no route registered
- **THEN** its projected entry is not enabled

### Requirement: Api-family listings are derived from registered routes

An api-family storefront MUST derive its listings from the site projections it
holds of its authority, joined with the offers its configuration states, and
MUST NOT create a listing from a request's arguments. For each enabled route
whose service identity an offer names it MUST derive one listing: what is
served from the route's publication view, and the display name, price, and
settlement options from the offer. It MUST derive at most one open listing per
route, MUST publish nothing for a route no offer names or an offer no route
serves, and MUST hold a listing whose offer it cannot read.

A route that is not enabled, or that the projection no longer carries, MUST
close its listing as a withdrawn source whether or not the listing's backing
bounds availability, and an acceptance against such a listing MUST be refused
as a declared mismatch; the storefront MUST read the route's own enabled state
from the projection. A listing so closed MUST reopen under the same identity
when its route is enabled again, unless its seller closed it. A storefront
that cannot reach its authority MUST close and reopen nothing. A seller MUST
be able to reopen, through the storefront's resume route, a listing they
closed.

#### Scenario: Two routes serve two models

- **WHEN** an authority holds two enabled routes with different service
  identities and the storefront's configuration states an offer for each
- **THEN** the storefront publishes two listings, neither stating an address

#### Scenario: A route has no offer

- **WHEN** an authority holds an enabled route whose service identity no offer
  names
- **THEN** no listing is published for it

#### Scenario: An unbacked route is withdrawn

- **WHEN** the operator registers as not enabled a route in a pool whose
  backing does not bound availability
- **THEN** the route's open listing closes, and an acceptance against it is
  refused as a declared mismatch

#### Scenario: A withdrawn route is enabled again

- **WHEN** a route whose listing reconciliation closed is registered enabled
  again
- **THEN** the same listing reopens

#### Scenario: A seller reopens their own close

- **WHEN** a seller resumes a listing they closed
- **THEN** the listing is open and reconciled like any other

### Requirement: Issuance resolves and records the route's address

The authority MUST answer a repeated issuance from its recorded fulfillment
before judging the route. For a fulfillment it has not recorded it MUST
refuse, naming the refusal, a resource with no endpoint record, a route that
is not enabled unless a live quota hold exists for the purchase, and a request
whose service identity differs from the route's. A hold placed while its route
was enabled MUST commit after the route is withdrawn.

An issuance result MUST carry the route's address, outside the request digest.
The authority MUST record the address it returned with the grant and MUST
return that recorded address on every repeat, whatever the route's address has
become; comparing a result with its request MUST NOT compare the address.

#### Scenario: A resource has no route

- **WHEN** issuance is requested over a resource with no endpoint record
- **THEN** it is refused as an unavailable route and nothing is granted

#### Scenario: A route is withdrawn after acceptance

- **WHEN** a route is registered as not enabled after a purchase's quota hold
  was placed, and that purchase's issuance is requested
- **THEN** the hold commits and the key is issued with the route's address

#### Scenario: The storefront names another service

- **WHEN** an issuance request's service identity differs from the registered
  identity of the route it names
- **THEN** it is refused as a service mismatch

#### Scenario: An issuance is repeated after the address changed

- **WHEN** a route's address is changed and an issuance already granted over
  it is requested again
- **THEN** the result carries the address the first answer carried

### Requirement: A delivery records the address its issuance returned

The selling library MUST deliver, as a credential's base URL, the address the
authority's issuance result carried, MUST record it in the delivery's public
result as the address issued, and MUST serve it from that record. It MUST
retain the authority's signed issuance answer as received, and MUST NOT state
the address in the issuance evidence it signs. An issuance subject MUST NOT
carry an address.

#### Scenario: A delivery is read after the route's address changed

- **WHEN** a buyer reads a delivery again after its route's address was
  changed
- **THEN** the delivery shows the address issued with the key

#### Scenario: A purchase accepted before routes existed is settled

- **WHEN** a purchase accepted against a listing that stated an address is
  settled after its resource's route is registered
- **THEN** the delivered base URL is the route's, resolved at issuance

### Requirement: A listing bound before routes is closed and succeeded

A storefront MUST NOT reopen a listing bound under the listing source envelope
that preceded routes, MUST close such a listing through source reconciliation
while it is open, and MUST keep its row and binding. Before any lifecycle loop
runs it MUST carry a seller's close and a seller's pause from each such
listing to the listing derived for the same resource and offer, so that
carrying them twice changes nothing. While its authority cannot be reached it
MUST hold such listings. It MUST refuse to start on a configuration that
states a seed listing, naming the offers and the route-definitions document
that replace it.

#### Scenario: A deployed storefront is upgraded

- **WHEN** a storefront holding open listings bound before routes starts
  against an authority that registers a route for each one's resource
- **THEN** each earlier listing closes and stays closed, and a listing derived
  from its route is published

#### Scenario: A seller had closed an earlier listing

- **WHEN** a storefront starts holding an earlier listing its seller closed
- **THEN** the listing derived for the same resource and offer is bound closed
  by its seller and is not published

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
