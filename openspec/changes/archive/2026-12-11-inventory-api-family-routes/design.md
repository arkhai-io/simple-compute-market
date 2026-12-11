# Design — the api family's authority holds the provider's routes

## Context

An api-family listing states where a buyer calls: the inference model card's
`endpoint.base_url`, and `base_url` on an API-credits listing resource. The
seller types it into the storefront's configuration, the storefront copies it
into the issuance subject as delivery metadata
(`domains/inference/storefront/src/inference_storefront/issuance.py`), and the
selling library delivers it as the credential's base URL
(`domains/api/selling/src/arkhai_api_selling/issuance.py`). No authority holds
it. The served model's other facts — its name, weights, context length,
quantization — are typed into the same configuration.

Each api-family domain already runs a site authority. Its service root mounts
`kit/site`'s capacity router over a capacity ledger, seeds one pool from its
profile, and holds keys, balances, grants, and quota as capacity
(`docs/development/ARCHITECTURE.md`, "Authority boundaries"). The storefront's
startup seed registers the quota resource there, signing as the seller, and
publishes a listing over it through `POST /api/v1/listings/publish-from-quota`,
whose arguments carry the whole card. A listing closes when its resource is
exhausted and reopens when units return.

Two written rules the api family does not meet today bear on the design.
`ARCHITECTURE.md`, "Storefront capacity boundary", derives a listing's shape,
backing and terms only from the site projections the storefront holds and from
durable storefront sources, "never from a command's arguments".
`storefront-publication`'s "Projection-backed listing candidate derivation"
makes projection-backed derivation a storefront's only candidate path. The
api family's quota-backed publication requirements say instead that an
operator creates a listing.

The release this change is measured against is `marketplace-v0.4.0`. Its bill
of materials names the five API-credits wheels, and its tree carries
`publish-from-quota`, the seller-registered quota resource, `base_url` on the
listing resource, and the storefront's `[seed]` table. No tag carries a
distribution under `domains/api` or `domains/inference`. Under
`docs/guidance/repository/package-versions.md` the interfaces owe nothing but
their version bumps, and what a deployed API-credits stack holds — listings,
quota resources, keys, grants — rolls forward.

## Decisions

### D1 — The domain's authority holds the routes

A route is registered at the api-family authority each domain's service root
already composes. No inventory service is added, and the compute provisioning
service holds none of it.

The authority is already the provider's site: it serializes admission for the
quota a route caps, and `ARCHITECTURE.md` gives sellable capacity — each
resource's declared shape, quantity, pool and match attributes — to the site
authority. A route is such a resource. Issuance runs at the same service, so
resolving a route at issuance is a local read, and the meter
`meter-inference-usage` adds reads routes from the service it checks grants
against.

Rejected: a separate inventory service, which would put a route and the quota
it caps in two sites or move the quota too, for a boundary the `api-family`
companion already declines ("a shared family service would buy nothing"); and
the compute provisioning service, since api-family domains acquire no
compute-provisioning dependency (`ARCHITECTURE.md`, "System overview").

The service keeps the name the repository gives it, the domain's authority or
service root. "Provisioning service" names the compute one.

### D2 — A route is one document: a capacity declaration and an endpoint record

The operator writes one document per route to a family route,
`PUT /api/v1/routes/{route_id}`:

```json
{
  "pool_id": "inference",
  "capacity": {"units": 1000000},
  "enabled": true,
  "endpoint": {"base_url": "https://models.provider.example/v1"},
  "resource": {
    "kind": "inference.route.v1",
    "model_id": "meta-llama/llama-3.1-8b-instruct",
    "served_model_name": "llama-3.1-8b",
    "artifact_ref": "hf://meta-llama/Llama-3.1-8B-Instruct",
    "api_style": "openai.v1",
    "context_length": 131072,
    "max_completion_tokens": 8192,
    "quantization": "fp8",
    "architecture": {"modality": "text->text", "instruct_type": "chat"},
    "supported_parameters": ["max_tokens", "temperature", "stream"],
    "provenance": "self-hosted"
  }
}
```

API credits registers the same document with its own resource:

```json
{
  "pool_id": "api-credits",
  "capacity": {"units": 50000},
  "enabled": true,
  "endpoint": {"base_url": "https://api.provider.example"},
  "resource": {"kind": "api_credits.route.v1", "service": "weather",
               "openapi_url": "https://api.provider.example/openapi.json"}
}
```

In one transaction the authority writes two records:

- **The capacity declaration** in the site ledger: the route id as the resource
  id, the domain's offering mode as the resource type, `capacity.units`, the
  pool, `enabled`, and the `resource` block as the single declaration
  attribute `api_resource`, the declaration's domain view configuration in
  `site-capacity`'s sense, as bare metal's `bare_metal_publication` is.
  `site-capacity` requires a projected resource's descriptive facts to derive
  from one authoritative record, its capacity declaration, and a domain's
  publication view to be built from the declaration; so the served facts live
  there and not in a second table. The authority supplies the site router's
  resource-inventory hook, which omits `api_resource` from the row's
  attributes and publishes it as the row's `publication_views` entry under the
  block's `kind`. A claim matches only the attributes it names, and none names
  `api_resource`, so it constrains no admission. `kit/site` does not change.
- **The endpoint record** in the authority's own table, keyed by the route id,
  holding `base_url`. `site-capacity` forbids a projected entry a "connection
  address, or tenant-facing address", so the address is in neither the
  declaration nor any projection. The authority checks that it is an
  absolute `http` or `https` URL with a host; that it holds no whitespace or
  control character, no credentials, no query and no fragment; and that a
  port it states is in range. It stores and delivers the address as given,
  its trailing slash or lack of one included, and does not probe it.

A route's identity is any identifier a release could have declared a
resource under: one to 255 characters with no `/` and no ASCII control
character, and not `.` or `..`, which no released client could send. The
control characters beyond ASCII are admitted as any non-ASCII character is,
since a released client would have sent them escaped. So every quota
resource a release declared can be named as a route; the client escapes the
identity in a request's path. A narrower rule would leave such a resource no
route, and a key is scoped to its resource, so a new identity could not take
its place. An identity a signed request cannot carry — non-ASCII, or with
surrounding whitespace — is registered and withdrawn by document alone, and
the client refuses it by name.

The hook publishes a domain view only for a declaration that has an endpoint
record. A declaration with none projects as the site projects any
declaration, with its own `enabled` state, and with no view of the domain; a
storefront derives a listing only from a row carrying its domain's view, so a
resource registered some other way yields no listing. The projected `enabled`
stays the declaration's own, which `site-capacity` requires and which the
site's other projections and its availability snapshot read from the same
ledger.

Each domain validates its own `resource` block by `kind`. A block's kind
names the block's own contract — `inference.route.v1`,
`api_credits.route.v1` — and is the key its publication view is published
under; it is not the listing's kind, which names another document with its
own version. The facts on the
route are every statement of what is served: for inference the model identity,
served name, weights, interface style, limits, quantization, architecture,
supported parameters, and provenance. `api_style` and `openapi_url` describe
the interface a buyer compares on before buying, so they are served facts,
published on the card; only `base_url` is the address. What the storefront
adds is commercial: a display name, the rate card, and settlement.

The capacity dimension stays `units`, the credits a route may sell, which is
what issuance reserves. A request-rate cap is `meter-inference-usage`'s, since
nothing here could enforce one.

`GET /api/v1/routes` returns the registered routes with their endpoints to the
`seller` and `service` roles.

Rejected: stating the address as an attribute, which the capacity-bucket
projection and a reservation's match payload carry even when a view consumes
it; stating the served facts as separate top-level attributes, which splits
them between attributes and a view and makes each a claim key nothing uses; a
view-configuration field of its own in the site kit's declaration, a change
to a kit compute shares for what an attribute already does; two calls, one
for the declaration and one for the route, which admit a half-registered
route; and the name `reach` for the address, which renames the `inference`
specification's existing `endpoint`.

### D3 — Listings are derived from routes

An api-family storefront holds its authority's site projections in the
publication kit's per-process projection state and reconciles on every
change, as the compute storefronts do. A site whose refresh fails keeps its
last complete generation, reported stale, and its listings keep deriving from
it, as `storefront-publication` requires of every storefront deriving from
projections; a site never loaded decides nothing. For each enabled route in the
resource-pool projection it builds one listing candidate from the route's
publication view joined with an offer in the storefront's configuration:

```toml
[[offers]]
served_model_name = "llama-3.1-8b"
display_name      = "Llama 3.1 8B Instruct"
rate_card         = { prompt_credits_per_million = 0, completion_credits_per_million = 0, request_credits = 1 }
token             = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"
chain             = "anvil"
```

A route with no offer publishes nothing, and an offer with no route publishes
nothing. An offer the storefront cannot read holds its listing. A storefront
derives at most one open listing per route: a second offer naming a service
identity an earlier offer names is refused, naming the route, and derives
nothing.

`POST /api/v1/listings/publish-from-quota`, the storefront CLI's publish
command, and the startup seed are removed for both domains. The publish route
and the seed are family code, so converting one domain would leave two
publication paths in one library.

The offer is the storefront's configured default. `storefront-publication`
admits one override store above the projected pool hint and the configured
default; adopting the pool-override kit for a price changed at runtime is not
this change's.

The kit's projection state, cycle driver, candidate, binding and reconcile
types are used as they are; the family's selling library gains its own
reconcile cycle, as each compute domain has one.

An offer that is removed closes its listing through reconciliation, and one
stated again reopens it under the same identity unless its seller closed it.
A listing is held, neither refreshed nor closed, while its offer cannot be
read or the domain refuses to build it; an offer entry that cannot be
attributed to a service identity holds every listing, since any could be its.
The cycle publishes no listing its seller closed and republishes no open
paused one. The library reads only an offer's service identity and settlement
terms; the rest is the domain's mapping, and a candidate's settlement terms
come from a builder the storefront injects from its settlement composition.

Where a storefront derives its listings, the derivation cycle alone closes
and reopens them. The reconciliation passes of quota publication decide
nothing there: their exhaustion close would close an earlier listing before
its seller's state is carried, and their reopen knows nothing of an offer, a
pause, or a listing never published. The cycle judges exhaustion before the
reasons it holds a listing for, so a held listing whose route has no unit
left still closes, except one whose route's pool declarations do not resolve:
its backing cannot be read, so the cycle holds it, unless its route is not
enabled, which closes it as a withdrawn source (D6); an acceptance against
it is refused as a declared mismatch until the pool resolves. Such a listing
is held whether derived or earlier (D10), neither closed nor refreshed,
because an unknown declaration is not a withdrawn one (`storefront-publication`,
"Backing is declared by the projected pool"); a pool that is disabled, no
longer advertises the mode, or no longer holds the resource closes it as a
withdrawn source (D6). Quota publication's passes, while a storefront runs
them, hold such a listing too. A failed delivery's release reopens through
an entry that only closes and then reopens existing listings on the
availability it is given, with no carry-over, no new listing and no convergence, as the VM
storefront's failed-deal path applies one predicate over held projections. A
storefront runs one derivation pass at a time, under a lock made for the
event loop it runs on, taken before the pass snapshots its projections and
not held across the poll of the authority; a seller's resume does not take
it, and a cycle's convergence repairs a resume that raced its close.

A seller's close stays the seller's: reconciliation never reopens it. A
resume publishes or writes nothing unless the listing's source supports it.
The storefront's `resume` route first runs the source check an acceptance
runs. Where it supports the listing, the seller's close and the pause are
cleared and the listing is published. Where it cannot confirm the source, the
resume is refused as unavailable (`listing_source_unavailable`, 503) and
nothing is written. Where it answers a declared mismatch or unavailable, or
the route's view could not be built, the resume is refused as a conflict
naming the reason (`listing_source_unsupported`, 409) and nothing is written:
a listing its seller closed stays theirs, and does not reopen by itself when
its source returns, so the seller resumes it again then. The route records
its outcome, so an exact retry is answered the recorded refusal; a new
request runs the check again. A listing recording neither a settlement option
nor an accepted escrow, as a successor bound by the carry-over does until a
cycle writes its terms, is opened unpaused without the check and withheld
from every registry. So no path reopens a listing its source does not support
(`storefront-publication`, "Source publication and capacity availability
reconcile separately"), and a seller reopens what they closed once its source
supports it (`storefront-publication`, "A seller's close is durable"). No
listing that records neither a settlement option nor an accepted escrow is
published by any path. A resume of a listing reconciliation closed, or bound
before routes, is refused as a conflict.

A seller's close and pause bind the listing, whose identity includes its
route and its pool. A route moved to another pool, or replaced under a new
identity, derives a new listing that is open and unpaused whatever its seller
did to the earlier one, as a moved Physical Resource does in bare metal;
moved back, the earlier listing is found as its seller left it. The
carry-over from listings bound before routes is another matter: it re-keys
the same supply under a change of the platform's, where a pool move is new
supply by the listing's identity. A seller takes a service off sale across
such changes by removing its offer, which is service-wide and a change of
configuration; a listing's close is not a lasting refusal to sell a service.

Rejected: keeping the publish command and reading only the served facts from
the route, which leaves the commercial terms as command arguments and a new
route unsold until a seller acts; and leaving publication as it is with
`endpoint` dropped, which keeps the seller typing facts the route now holds.

### D4 — One enabled route per service identity in a pool

Registration refuses a second enabled route in a pool whose service identity
matches an enabled one: `served_model_name` for inference, `service` for API
credits. The `inference` specification already makes `served_model_name` the
service identity a grant digests, and strips quantization from `model_id`, so
two builds of the same weights are two routes with one `model_id` and two
served names. Offers are keyed by the same identity. A service identity is
one to 255 characters, as an issuance's service is; where no grant already
records it, it also has no surrounding whitespace and no control character,
which a released service name, recorded as it was typed, is not held to.

A provider with several model servers for one served name puts them behind
one address with its own ingress and registers that address. Several routes
may share an address.

A route's service identity does not change under its route id. A registration
is refused when its service identity differs from the one the stored
declaration's `api_resource` states. Where the stored declaration states none
— a quota declaration a release without routes wrote — the identity must be
one an issuance grant recorded under that resource names: a service no such
grant names is refused, naming the services recorded; where the grants name
several, as that release allowed, the registration's choice among them is
admitted, and keys scoped to the others keep their balance and take no
top-up; with no grant recorded nothing is checked. The grants are the
authority's only record of what a resource was sold as, and it cannot change
them, so refusing a choice among several would leave the operator no way
forward.

A route's declaration is written only by registering the route. The site's
capacity resource declaration replaces a declaration whole, its
`api_resource`, `enabled` and pool with it, so the authority refuses it, as a
conflict, for a resource that has an endpoint record; a resource with none is
declared as the site declares any. The refusal is made in the ledger the
site's route writes through, under the lock a registration holds, so these
rules hold on every declaration write the service roots serve; the ledger's
in-session writers, which the registry alone calls there, are not guarded.

A
route replaced under a new id closes its listing and publishes another; an
address changed in place under the same id changes neither the listing nor a
key's scope.

One listing per route removes API credits' scenario of two listings over one
quota resource. A listing carries several settlement options, which is what
the second listing was for.

Rejected: several routes per service identity with the authority choosing one
at issuance. A prepaid key is bound to its route at purchase, not per request,
so placement at issuance balances nothing a provider's ingress does not; the
ledger can already place a claim that names no resource, so this is declined
on its merits and recorded as unowned work. And one listing per route for the
same served model, which shows a buyer duplicate listings differing in a
hidden address.

### D5 — The operator registers routes, by document and by route

Routes are the operator's to declare, as `ARCHITECTURE.md` gives sellable
capacity to "an operator", and as compute declares capacity:

- **At startup** the authority reconciles a route-definitions document from a
  configured path, once per document digest. Each entry replaces its route
  whole; a route the document does not name is kept; removal is an explicit
  `enabled: false`. A document that cannot be applied stops startup.
- **By route**, `PUT /api/v1/routes/{route_id}` and
  `POST /api/v1/routes/definitions/import`, the latter with a validate-only
  mode, admit the operator alone.

Route documents follow
`docs/guidance/engineering/definition-documents.md`: a document is
authoritative when it is submitted. A startup with a changed document, or an
import, replaces every route it names whose stored form differs, one changed
by request since included; a restart against an unchanged document leaves
such a route as it is. An import's answer, validate-only included, names each
route it creates, updates, or leaves unchanged, so a validate-only import
before a release shows which stored routes the document would replace. A
refused entry refuses the whole document. One enabled route per service
identity is judged of the routes as the whole document leaves them, so the
order of its entries does not matter and one document can move an identity
between routes or exchange two routes' pools; a single request is judged
against the routes as stored.

`GET /api/v1/routes/definitions/export` answers the operator with a document
that imports unchanged. It holds registered routes only, so it cannot write
the first document of a deployment whose quota resources are not yet routes.

The family authority's route table admits the operator alone on the site's
`PUT /api/v1/capacity/resources/{resource_id}`, and the authority refuses it
for a route (D4). A storefront holding the seller role could otherwise
declare capacity at its provider's site. The
override is in the authority's own table; `kit/site`'s contracts, which the
compute provisioning service shares, do not change. The storefront registers
nothing.

The authority reports healthy only once the startup import has run. Stacks,
lanes and charts register by mounted document.

Rejected: keeping the seller role on registration, which is the storefront
stating a physical fact; and registration by route alone, which needs a job
after the authority starts where a mounted file does not.

### D6 — A disabled route is a withdrawn source

A route is removed by registering it `enabled: false`. Its records stay, since
grants name its resource id, and no route is deleted.

A disabled route, or one the projection no longer carries, closes its listing
as a withdrawn source, backed or not, and whether or not its pool's
declarations resolve, since the route's own `enabled` is read apart from
them; it refuses an acceptance against it as a declared mismatch. The storefront reads the projected route's own `enabled`
on the declared side of the source check. Exhaustion remains the availability
close of a backed listing alone. Reusing the exhaustion rule would leave an
unbacked route's listing open, because the backing check asks availability
only of supply availability bounds.

The listing reopens under the same identity when the route is enabled again,
unless its seller closed it. An authority that cannot be reached closes and
reopens nothing.

A route the projection carries with a problem building its view holds its
listing, neither refreshed nor closed, unless the route is not enabled; an
acceptance against it is refused as a declared mismatch naming the site's
problem, since a retry cannot succeed until the operator registers the route
again, as bare metal refuses an opening whose view the site could not build.

Disabling a route stops new sales. Keys sold on it keep their balance; whether
they are admitted is the request path's, which `meter-inference-usage` owns.

Rejected: a delete, which needs a site operation and a rule for grants naming
a deleted route, for no caller; and a close that never reopens, which differs
from exhaustion for no gain.

### D7 — The delivery records the address issuance returned

The storefront stores the address in the delivery's public record, as the
address the authority resolved at issuance, and serves it from that record,
as a VM storefront records a delivery's SSH endpoint. The address is no
longer an accepted term: the service identity and resource are pinned at
acceptance, and the address is resolved at issuance.

The record is what was issued, not the route's current address. A buyer whose
key outlives an address change holds the old one, and the key still admits.
The current address of a buyer's key is read from the authority through the
buyer's key listing, which `report-api-family-balances-to-buyers` adds.

The key's bearer secret still travels through the storefront's private result.
Removing that store needs the authority to serve a secret again, or the
delivery to change, and is `deliver-api-family-keys-without-storing`'s.

Rejected: resolving the current address on every read, which makes reading a
delivery depend on the authority and departs from the compute precedent.

### D8 — A key is bound to its route through its first grant

A key is scoped by its first grant, which names a service and a resource, and
a top-up outside that scope is already refused. With the route id as the
resource and the route's service identity as the service, that grant binds
the key to the route. No field is added to a key.

Issuance judges the route after it has looked for a recorded fulfillment and
answered a repeat from it, and before it judges the key, so a storefront's
mistake is not named as a fault of the buyer's key:

| Refusal | Status | Class | When |
|---|---|---|---|
| `route_not_registered` | 503 | retried; the hold stands and no failure action runs | the resource has a declaration and no endpoint record |
| `route_unavailable` | 409 | final | the resource has no declaration, or its route is disabled and no live hold exists for the purchase |
| `route_service_mismatch` | 409 | final | the request's service differs from the route's registered service identity |

A hold placed while the route was enabled commits after the route is
withdrawn: the buyer has paid. The storefront's statement of the service is
advisory beside the authority's record, and a retry cannot change it.

A resource declared but not yet registered as a route is one a release
without routes left, awaiting the operator's document; the selling library
retries `route_not_registered` on both mechanisms whatever its status, its
hold kept. The retry lasts as long as the purchase's own re-drive: an escrow
purchase each time its buyer settles or polls, a payments purchase until the
route is registered or the operator refunds. An escrow whose route registers
after its funding expires has its grant committed late; the grant is rolled
back, no failure policy runs, and the escrow is not collected. On a final
refusal the failure policy
runs as it does for any refused issuance: an escrow is not collected, and a
payment stays held unless the policy or the operator refunds it.

A result that carries an address is a new version of the issuance result,
`issuance-result.v2`: the earlier version's readers refuse a field they do not
know, and a versioned contract is not changed in place
(`docs/guidance/engineering/versioning.md`). The request keeps its version,
since its schema is inside the request digest and a grant made before this
release must still answer its repeat. A request, and a read of an issuance,
may name the result versions its caller accepts, outside the digest. The
authority answers the highest version it supports among those named, chosen
from the names alone and never from the resource's state, and refuses as
`result_version_unsupported` (422, final, naming those it supports), before
it writes anything, a request or read naming none it supports; a version's
rules are its own, so a caller cannot escape the route's by naming the
earlier version too. To a caller that accepts `v2` the
authority judges the route as above and answers `v2` with the route's
`base_url`; to a caller that names none it issues as the release without
routes did and answers `v1`, with no address and none of the three refusals,
and that caller delivers the address its own listing states. That path is a
storefront of the earlier release meeting an upgraded authority, and is
retired with the release that follows.

The authority records the address it returned beside the grant, and a repeat
returns the recorded address whatever the route says now, since a retry
answers from the outcome recorded. A repeat is never judged as a route, since
its grant is committed and a final refusal would run the failure policy over
a credit that stands. A repeat of a grant with no recorded address — one made
before routes, or answered `v1` — from a caller that accepts `v2` records and
returns the address of the resource's endpoint record, whatever the route's
enabled state or service, so a purchase whose first answer was lost across an
upgrade is still delivered with an address; where the resource has no
endpoint record the repeat is refused `route_not_registered`, retried, with
nothing written and no secret rotated, until the operator registers the
route. A read records nothing. A result comparison does not include the
address.

This repeat is current behaviour, not a compatibility path: its retirement
cannot be stated. Once the earlier result version retires no grant is written
without an address, but grants are kept and each stays answerable; the
authority cannot tell which of them still has a purchase awaiting delivery;
and refusing the repeat would, if final, run the failure policy over a credit
that stands, and, if retried, leave an escrow purchase undelivered without end
and a payment to the operator's refund.

The storefront delivers and records the address the issuance result carried,
as its client accepted it; it keeps no copy of the authority's signed answer.
The storefront's own issuance evidence does not state the address, which is
the authority's fact. A buyer has no record by which to check that the address
is the authority's.

Checking a key against the route a request was sent to is the request path's.

Rejected: one `route_unavailable` for both the missing and the withdrawn
route, which either fails a purchase awaiting its route or retries a
withdrawn route without end; and reusing `key_out_of_scope` or
`fulfillment_conflict` for the new
refusals — the first refuses a key, and a new key's issuance has none; the
second means the fulfillment identity is bound to another request.

### D9 — The registered address is the one buyers call

A route's address is whatever answers buyers there. In the inference stack and
lane it is the gateway's, which admits only paid requests; registering the
model server's address would send a buyer's key past it.

The gateway changes only with the card it validates. It selects its one
listing from the storefront by resource and served name, as it does now, since
the price, listing identity and accepted terms it reads are the storefront's;
its upstream stays its own setting. Derived cards keep `resource_id` and
`served_model_name`. `meter-inference-usage` removes the gateway and reads
routes from the authority.

For API credits the registered address is the seller's gated application.

### D10 — Released state rolls forward; removed interfaces take their bump

Read against `marketplace-v0.4.0`.

**Interfaces.** `publish-from-quota`, the publish command, the seller-scoped
capacity write, `base_url` on a listing, and `endpoint` on the model card are
removed outright, and each affected package takes its incompatible bump. The
recorded baselines of the api contracts and the API-credits storefront and
service are re-recorded.

**Listing kinds.** The inference filter specification drops a required field,
so its specification version becomes `2`; the schema identity and its version
do not change (`registry-discovery`). API credits' `base_url` is optional, and
its writers stop stating it.

**A deployed API-credits stack.** No migration writes a route: the address is
in the storefront's database and configuration, the route is the authority's,
and a migration seeds only fixed rows. The operator:

1. replaces `[seed]` with `[[offers]]`. A storefront refuses to start on a
   configuration stating `[seed]`, naming its replacements;
2. writes a route document naming each existing quota resource id with its
   address and the service it was sold as. The import adopts the existing
   declaration and adds its endpoint record, holding the service to the
   grants recorded on the resource (D4); keys, grants and balances are
   untouched. A resource never sold has no grant to hold it to, and a
   misspelled service there refuses a purchase in flight; the operator
   handbook says where the service is read from;
3. upgrades the authority, then the storefront, in the order the pair already
   upgrades, and rolls both back together. A storefront of marketplace 0.5.0
   that meets the upgraded authority meanwhile is answered as it was before
   (D8). One of 0.4.0 signs under a request version the credits service has
   refused since 0.5.0, so it is refused `unsupported_protocol` by the
   upgraded authority as by 0.5.0's.

**Listings bound before routes.** A listing's binding is immutable and its
derivation identity was the listing itself, so no earlier listing is adopted.
The listing source envelope takes a new version. A listing bound under the
earlier one is never reopened, and while open closes through source
reconciliation, as VM listings bound before shapes do; its row and binding
are kept, and it is closed by the derivation cycle once its seller's state
is carried, never by source reconciliation before. At the head of every
derivation cycle, and not at startup, where no listing is derived, the
storefront carries seller state to each route's derived listing from its
predecessors: the earlier
listings whose bound resource is the route's and whose recorded service name
is the route's service identity. The successor is bound closed by its seller,
and unpublished, only when every predecessor was closed by its seller: an
open or reconciliation-closed predecessor shows the seller left that service
on sale, and nothing the seller closed reopens, since the earlier listings
stay closed. It is bound paused when any open predecessor was paused or,
where none is open, when any predecessor its seller did not close was paused:
a reconciliation close keeps the pause, and an open, unpaused predecessor
shows the seller is selling that service now. State
is carried only as the successor is first bound; a successor that exists is
never altered, so one its seller resumed stays open across restarts. An
earlier listing with no enabled route for its resource, another service name,
or no offer, or whose route's pool is disabled or no longer advertises the mode,
carries nothing and closes; each cycle that reads the authority reports every
earlier listing whose successor it does not find, as `successor_unknown` or
`no_successor`, with its reason, its seller's close and its pause, and a cycle
that cannot read the authority leaves those reports standing. One whose route's pool cannot be resolved is held
until it resolves, as a derived listing is (D3): an unknown declaration is
not a withdrawn one (`storefront-publication`, "Backing is declared by the
projected pool"). While the authority cannot be reached such listings are
held; when it answers and publishes no route for them they close. The
storefront does not refuse to start over them.

**Purchases in flight.** A purchase accepted before the upgrade settles on its
recorded acceptance; issuance resolves the address from the route by the
accepted resource id, and with no route registered yet it is refused
`route_not_registered` and retried (D8), never delivered without an address.
One the earlier authority had already granted, its answer lost, is repeated
by the upgraded storefront and answered with the route's address (D8).
That repeat has no retirement row: D8 settles it as current behaviour.

Rejected: adopting an earlier listing under its listing id, which rewrites an
immutable binding and invents a rule for several listings on one resource; and
refusing to start until routes exist, which stops the servicing of purchases
in flight.

## Implementation cadence

Four rounds, each implemented by one session and followed by its own
implementation review and validation. Each round steps the version of every
package it is the first to change.

1. **The authority, additively.** The endpoint record and its migration; the
   register, import and read routes, with a registration's own refusals; the
   startup document import; the publication view; the address returned, in a
   `v2` result to a caller that accepts one, and recorded, where a route has
   an endpoint record. Nothing a lane does today
   is refused: the capacity declaration stays the seller's and issuance
   refuses nothing new. Every lane passes as it is.
2. **Derivation, uncomposed.** The family's reconcile cycle, the offers join,
   source withdrawal from the route's `enabled`, the new source envelope
   version, the carry-over of seller state, and the seller's reopen, tested
   within the selling library. Storefronts still publish from quota.
3. **The cut-over.** Storefronts compose derivation; `publish-from-quota` and
   the seed are removed and `[seed]` is refused; the operator-only capacity
   declaration and the three issuance refusals take effect; the delivery
   records the address issuance returned; stacks and lanes mount route
   documents and offers; the model card and the API-credits listing lose their
   address, and the inference filter specification, which requires the card's
   `endpoint` today, drops it and takes specification version `2`; baselines
   are re-recorded.
4. **The remainder.** The buyer commands, the seller cookbook, and the
   operator's and release documents.

Until round 3 adds the refusals, a caller accepting `v2` over a resource with
no endpoint record is answered `v1`; no caller names a version before then.

The authority rules in round 3 cannot precede it: each breaks a lane that
still seeds its quota as the seller. The filter specification cannot follow
it: a registry serving the earlier specification refuses a card with no
`endpoint`.

## Notes for planning

- Not verified: that nothing compares a digest over a listing resource across
  the upgrade; that the authority's client exposes the signed response for
  the storefront to keep. The publication runner's database handling fits
  the selling library's client.
- A duplicate offer for an identity no route serves is reported only among
  the offers' problems; the storefront's status should carry it. The cycle
  has no preview. A resume racing a cycle's close of the same listing is
  repaired by the cycle's convergence and is not locked out.
- No test fixture holds a populated v0.3.0 or v0.4.0 API-credits database,
  only schema fixtures; the upgrade test builds earlier-envelope listings
  itself, as the VM carry-over test does.
- The inference lane's second listing is registered as the seller and
  published through the removed route today; it becomes a second route and a
  second offer in the lane's mounted documents, present at startup.
- The VM carry-over module is VM-specific: a pattern, not a dependency. It
  closes an existing successor at every start, which this design does not
  copy.
- Not verified: that the site ledger offers a public read of a stored
  declaration within a session, which D4's comparison needs; the lock order
  between the key service's lock and the ledger's serialization.
- D4's uniqueness is a scan under the key service's lock and the ledger's
  serialization, not a database constraint.
- A storefront seed re-declares its quota resource when no open listing
  derives from it. Refused for a route, it gives the cycle up once and
  publishes nothing, so no stack or lane mounts a route document over a
  seeded resource before the seed is removed.
- Not verified: how Compose recreates the pair during an upgrade; whether an
  escrow purchase interrupted at a stop is stored pending or failed by the
  earlier release.
- API credits is released: `marketplace-v0.4.0` carries its wheels, which
  is a release under `package-versions.md` though that release promoted no
  API-credits image or chart.

## Open Questions

None open here. The maintainers' question on D1, whether their chart list
means an inventory deployed apart from the authority, is recorded in
`chart-api-family-domains`' proposal.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — the domain's authority holds the routes | `openspec/specs/api-family/spec.md`, "The authority holds the provider's routes" (archive); `openspec/specs/api-family/architecture.md#conceptual-model` and `#service-roots-and-the-capacity-profile`; `docs/development/ARCHITECTURE.md#runtime-service-map`, `#authority-boundaries` (the routes in the api-family service root's row, and a row for a route and its address) and `#one-name-per-concept` (a route beside the quota resource as a publication source) |
| D2 — a route is a capacity declaration and an endpoint record | `openspec/specs/api-family/spec.md`, "The authority holds the provider's routes" and "A route's served facts reach the storefront as a publication view" (archive); `openspec/specs/api-family/architecture.md#conceptual-model` and `#contribution-bundles`; `openspec/specs/inference/spec.md`, "One listing is one served model" (archive), and `openspec/specs/inference/architecture.md#one-listing-one-served-model`; `openspec/specs/api-credits/architecture.md#authority-boundaries` (`api_credits.route.v1`) |
| D3 — listings are derived from routes and offers | `openspec/specs/api-family/spec.md`, "Api-family listings are derived from registered routes" (archive); `openspec/specs/api-family/architecture.md#contribution-bundles` (`route_publication`) and `#negotiation-publication-and-lifecycle`; `openspec/specs/storefront-publication/spec.md`, "Api-family listing derivation waits for an unreachable authority or mechanism" and "A seller's close is durable" (archive), and `openspec/specs/storefront-publication/configuration.md`; `openspec/specs/settlement-configuration/spec.md` (archive) and `openspec/specs/settlement-configuration/configuration.md`; `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit` and `#composition`; `openspec/specs/api-credits/spec.md`, "Quota-backed publication" (archive), and `openspec/specs/api-credits/architecture.md#implementation-composition` and `#listing-bindings-and-the-bound-pool`; `openspec/specs/test-compatibility/architecture.md#current-limits`; `docs/development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition` (offers); `docs/cookbooks/vllm-apicredits-seller.md`; `docs/guidance/repository/deterministic-tests.md` (the `listing-derivation` loop) |
| D3 — review rounds' outcomes | A resume runs the acceptance's source check and writes nothing unless it publishes, refused `listing_source_unavailable` or `listing_source_unsupported` (R3, R4); an unresolvable pool holds its listing, a withdrawn route closes whatever its pool (R3, R4); a stale projection keeps deriving from its last complete generation (R3); one derivation pass at a time, its lock not held across the authority's reads, and the failed-delivery reopen through the derivation (R5): `openspec/specs/api-family/spec.md` and `openspec/specs/storefront-publication/spec.md` (archive); `openspec/specs/api-family/architecture.md#negotiation-publication-and-lifecycle` |
| D4 — one enabled route per service identity in a pool | `openspec/specs/api-family/spec.md`, "The authority holds the provider's routes" (archive); `openspec/specs/api-family/architecture.md#service-roots-and-the-capacity-profile` and `#current-limits` (why several routes are declined); `openspec/specs/api-credits/architecture.md#listing-bindings-and-the-bound-pool` (one listing per route, several settlement options); the unowned row in `openspec/changes/README.md` |
| D5 — the operator registers routes by document and by route | `openspec/specs/api-family/spec.md` (archive); `openspec/specs/api-family/architecture.md#conceptual-model` and `#service-roots-and-the-capacity-profile`; `docs/operator-handbook.md#route-definitions`; `docs/development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition` (the document's path) |
| D6 — a disabled route is a withdrawn source | `openspec/specs/api-family/spec.md` and `openspec/specs/api-credits/spec.md`, "An API-credit listing is rechecked against its source" (archive); `openspec/specs/api-family/architecture.md#negotiation-publication-and-lifecycle`; `openspec/specs/api-credits/architecture.md#listing-bindings-and-the-bound-pool` |
| D7 — the delivery records the address issuance returned | `openspec/specs/api-family/spec.md`, "A delivery records the address its issuance returned" (archive); `openspec/specs/api-family/architecture.md#the-accepted-listing-and-the-issuance-projection`; `openspec/specs/inference/spec.md`, "The buyer plugin discovers by model card under the inference schema" (archive); `openspec/specs/inference/architecture.md#current-limits` |
| D8 — a key is bound to its route through its first grant | `openspec/specs/api-family/spec.md`, "Issuance resolves and records the route's address" (archive); `openspec/specs/api-family/architecture.md#the-accepted-listing-and-the-issuance-projection` and `#current-limits` (no record of the address's origin; a key of a withdrawn route); the unowned rows in `openspec/changes/README.md` |
| D9 — the registered address is the one buyers call | `openspec/specs/inference/architecture.md#one-listing-one-served-model` and `#role-composition-over-the-family-kit` |
| D10 — released state rolls forward; removed interfaces take their bump | `openspec/specs/deployment-state/spec.md`, "Api-family stacks register routes by document" and "A deployed API-credit pair is upgraded to routes" (archive); `openspec/specs/api-family/spec.md`, "A listing bound before routes is closed and succeeded" (archive); `openspec/specs/api-family/architecture.md#negotiation-publication-and-lifecycle`; `openspec/specs/inference/spec.md`, the filter specification's version `2` (archive); `docs/operator-handbook.md#upgrading-an-api-credit-pair-to-routes`; `docs/release-handbook.md#compatibility-to-retire` (`issuance-result.v1` and the carry-over); `docs/development/TESTING.md`; `docs/development/ROADMAP.md` |
| D10 — review rounds' outcomes | The carry-over runs at the head of each cycle, never at startup (R3); the open predecessor's pause decides (R4); an earlier listing whose pool does not resolve is held (R3, R4); the status reports every earlier listing still owed its carry-over, as found, and one at a site no longer configured (R6, R7, R9, R10); a held site's report stands once (R8); the authority reports the last issuance answered with no address (R6): `openspec/specs/api-family/spec.md` (archive); `openspec/specs/api-family/architecture.md#negotiation-publication-and-lifecycle`; `openspec/specs/storefront-publication/architecture.md#autonomous-publication` (the `publication_derivation` paragraph); `docs/release-handbook.md#compatibility-to-retire` |
| Implementation record | `last_unaddressed_issuance_at`, the authority's administrator status of the last grant issuance answered with no address: `openspec/specs/api-family/spec.md` (archive) and `docs/release-handbook.md#compatibility-to-retire` |
| Roadmap currency | `docs/development/ROADMAP.md`, Goal 10: this change's gap row removed; the current state says the operator registers each route at the domain's authority, a listing is derived from the route and the storefront's offer, a card's served facts are the provider's, and issuance delivers the route's address |
| Campaign index currency | `openspec/changes/README.md`: this change's row `in closeout`, then linked to its archive directory; the inference goal's graph lines unchanged, its dependents released at archive cleanup |

The archive writes the `spec.md` of `api-family`, `inference`, `api-credits`,
`storefront-publication`, `deployment-state` and `settlement-configuration`
from the six deltas.
