# Registry Discovery Architecture

The [normative contract](spec.md) defines publication and query behavior. This document explains why the registry is the schema-centralizing boundary for one market composition.

## Discovery-schema authority

A registry operator chooses one active listing/filter vocabulary. The registry validates publication and evaluates discovery filters against that vocabulary while remaining opaque to domain payload meaning beyond configured validation and indexing rules.

```text
storefront publication
        ↓ signed mutation
registry validation and storage
        ↓ schema-defined query
buyer discovery
```

Centralizing filter meaning prevents every buyer and storefront from independently inventing discovery semantics. Domain packages still own interpretation of listing fields; the registry owns whether a document conforms and how declared filter operations are evaluated.

Which registry a listing is published to is an operator curation decision, expressed by forking a filter specification, rather than a property of the listing. A registry deployment serves one filter specification and buyer commands match its declared schema identity, so listing shape is deployment-scoped. The compute family's form factors share one schema identity rather than needing a registry each; separate profiles exist for listings whose shape genuinely differs, such as the sparse option-only profile an introduction market ships (`core/registry/filter-spec.introductions.yaml`).

The same specification is the vocabulary of demand. A registry offering RFQs derives an RFQ declaration from it at startup (`core_registry.rfq_declaration`): its typed capacity fields become an RFQ's `requirements`, its asking-rate object an RFQ's `target_rate`, and its filters are projected into the seller's search direction, so supply and demand evolve together and an operator keeps no second schema in step ([buyer compute RFQs, "The declaration derived from the listing schema"](../buyer-compute-rfqs/architecture.md#the-declaration-derived-from-the-listing-schema)). The registry derives it only with RFQs on, so a listing schema the derivation cannot read never stops a registry that serves no RFQ.

From version 10 the compute specification bounds the one asset a buyer compares across listings, `pricing.asking_rate.asset`, to a code's form, `^[A-Za-z0-9:._-]{1,66}$`: a currency code, a ticker or a `0x` address, never free text, and the asset an RFQ's `target_rate` inherits. The pattern sits beside a `not: {pattern: "\n"}` clause, since the registry's JSON Schema validator applies `pattern` with Python's `re.search`, whose `$` matches before a final newline; the storefronts' copy of the pattern, which they match whole, refuses it too ([storefront publication, "Asking rates"](../storefront-publication/architecture.md#asking-rates)). The other assets a listing carries, each `pricing.rate_structure` entry's and each settlement option's price, are a settlement mechanism's and keep any non-empty string: the Arkhai payments mechanism prices in scaled codes such as `USD/6`, and a shape-priced clause's rate is composed from family rates in that clause's own asset, so what such an asset may be is its mechanism registration's to say, not the listing schema's. A listing retained under an earlier version is still served, and its next publication must fit. Version 10 also adds `sla_min`, a buyer's lower bound beside the exact `sla` filter.

## Stable publisher and listing subjects

Cryptographic principals are credentials; publishers and listings are durable registry subjects. A valid first publication can establish a publisher without a separate preregistration service or chain lookup, but later replacement and removal resolve the caller's complete canonical principal to that stable publisher. Possession of a listing identifier, an identifier text that matches under another scheme, or a body-level ownership claim is therefore insufficient.

The publisher chooses the listing identifier and signs it with the rest of the publication body. Reusing that identifier by the same publisher addresses the existing listing, while a different publisher cannot take it over. Keeping registry-assigned publisher identity and publisher-chosen listing identity independent of the current credential lets key rotation and schema migration preserve discovery URLs, replay outcomes, and storefront recovery state.

Storefront-local listing state is not global discovery truth. A storefront decides what it intends to advertise; the registry decides which authenticated publication is currently visible under its configured schema.

## Query-semantic concurrency

The filter specification has an entity tag because a query has meaning only under the vocabulary against which it was constructed. The ETag a query carries as the signed query parameter `filter_spec_etag` protects a client from silently submitting an old query after operator configuration changed; an `If-Match` header is refused, since the version 3 request profile does not sign it:

```text
read filter specification + ETag
        ↓ construct query under that meaning
query with filter_spec_etag
        ↓
execute, or reject if meaning changed
```

This is stronger than ordinary cache freshness. It is semantic concurrency control. Clients that omit the parameter do not receive that protection, and the ETag does not by itself provide rolling compatibility across non-additive schema changes. RFQ search follows the same rule under the RFQ declaration's own ETag, and the buyer CLI reads the declaration it compiles against and sends its ETag with every RFQ search.

Two value types carry meanings a string or a number cannot. A `utc_instant` compares parsed UTC instants (`market_core.utc_instants`, the one reading the grammar, the compiler and `Agreement` share): a query bound that does not parse is refused, and a stored value that does not parse is no value, so `on_missing` decides it, as for a malformed decimal. A `region` admits only `in` and matches by containment under the registry's packaged code tables (`core_registry.regions`, a snapshot of CLDR's territory list and containment with its release and licence beside it, so search never depends on an upstream service): two letters claim an ISO 3166-1 alpha-2 country and three digits a UN M49 area, either refused when the snapshot does not know it; a query value matches a document region it equals, contains or is contained by, so `region=DE` finds `DE`, `155`, `150` and `001`; and any other trimmed text of 1 to 64 characters is an opaque token, such as a provider's own region name, matching only itself. Most sellers are independent operators with no standard region codes, so the grammar does not tell a provider's code from a word; matching several known region formats at once is an unowned gap in the [change index](../../changes/README.md). The query compiler checks a region's form (`market_core.region_forms`) and passes the values on as `in` unchanged; it cannot know the table, so only the registry expands containment and refuses an unknown code.

The resource-query compiler therefore reads the active filter specification before parsing field semantics. Aliases, accepted operators, types, and missing-value rules come from that document rather than a VM-specific CLI table. The compiled canonical parameters retain the same ETag and behavior-affecting values enter the signed semantic request body.

This pushdown boundary is semantic, not a promise about physical execution. A declared predicate can be evaluated through the registry's current scan path whether or not metadata mentions indexing. Explanation reports that the registry owns the predicate; it does not claim an index or alternate route. The measured activation contract governs listing filters: a future indexed path for them must first prove semantic equivalence under it. RFQ search is not that path: its filters are narrowed in the database by search values derived from the filter evaluator and decided by the evaluator over each candidate, under buyer compute RFQs' rules ([buyer compute RFQs, "Search in the database"](../buyer-compute-rfqs/architecture.md#search-in-the-database)), so it needs no measured activation, since the volume an RFQ search pays for is set by whoever posts rather than by a workload to measure.

## Configuration boundary

A registry may load another vocabulary on restart, but safe live rotation and coexistence of incompatible client generations are separate rollout concerns. The baseline does not treat a configured registry as a universal domain interpreter.

## Self-description boundary

The well-known registry descriptor assembles facts without creating a second
authority for them. Its principal comes from the loaded response signer, its
schema identity comes from the active filter specification, its access
posture comes from the read gate, its `accountIssuers` from the issuers the
registry binds to its admission core, and its `writeAdmission` from the write gate.
Only the public base URL, display name,
operator identity, and—when reads are gated—the acquisition pointer are
operator-authored configuration. Contradictory or incomplete inputs stop
startup.

The descriptor read is the registry's one public operation: its request
carries only a request identity, the operation and a request ID, with no
signature, and needs no read key, and the registry answers it with the version
3 signed response bound over that identity. Nothing is reserved, since the read
changes nothing. A client adding a registry by its URL knows no registry
principal, so the bootstrap, the client package's `bootstrap_descriptor`,
verifies the signed answer against the principals the descriptor names, which
its caller then pins; that answer, bound to the client's fresh request ID,
proves that whoever answered holds the named key at the time of the read and
is no replay of an older descriptor. A client configured with the registry's principals verifies
the same answer against them.

That is proof of possession, not an endorsement of the claimed URL or
operator. The bootstrap therefore makes TLS its precondition: it refuses a URL
whose scheme is not `https`, before sending any request, unless its caller
passes `allow_insecure_http`, an opt-in for local stacks and tests, and the
client's certificate checking proves the host. It refuses a descriptor whose
base URL is not the URL it read, so a site holding a certificate for its own
name cannot pin its key under another registry's base URL. Trust on first use
is kept for adding a registry by URL; after it, every read is verified against
the learned principal. A directory may separately curate and sign the portable
descriptor body; that offline assertion is a different trust layer from the
registry's online response proof.

The descriptor always states both of its account statements, apart:

```json
"access": {"posture": "public"},
"accountIssuers": ["https://accounts.example.net"],
"writeAdmission": {"gated": true}
```

`accountIssuers` lists the URLs of the issuers whose certificates the registry
authenticates, an empty list when it trusts none, and `gated` states
`REGISTRY_REQUIRE_WRITE_API_KEY`. The registry is the authority on both, so each is
its own signed statement: a buyer's CLI reads `accountIssuers` to decide whether to
attach its certificate
([marketplace identity, "Account certificates"](../marketplace-identity/architecture.md#account-certificates)),
and `gated` tells a client whether a write needs a grant before a refusal does. A
field the kind of message fixes is always present
([`messaging.md`, "A message's kind fixes which fields it carries"](../../../docs/guidance/engineering/messaging.md#a-messages-kind-fixes-which-fields-it-carries)),
so the strict descriptor carrier (`market_core.RegistryDescriptor`, with
`RegistryWriteAdmission`) requires both and refuses a descriptor without them. The
issuers are not nested under `writeAdmission`, which would join whom the registry
authenticates to what it grants, and are bare URLs, since a client needs no more.

The descriptor always states whether the registry offers RFQs, its `offered` value
fixing which fields follow:

```json
"rfqs": {"offered": true,
         "retention": {"window_seconds": 2592000, "basis": "current_policy",
                       "scope": "introduction_record"}}
```

With RFQs off it is `{"offered": false}`. `retention` is introduction custody's
disclosure value, built from the registry's introduction retention, and every
introduction's reveal carries the same value, so a client learns before it signs a
write both whether RFQs are served and how long an introduction's contacts are kept;
the CLI's response and selection previews show it, and the consenting request echoes
it ([buyer compute RFQs, "Consent bound to what was shown"](../buyer-compute-rfqs/architecture.md#consent-bound-to-what-was-shown)).
One registry-wide statement serves every RFQ, so no RFQ detail repeats it. The strict
carrier (`RegistryRfqs`, `RegistryRfqRetention`) requires `rfqs`, so a client of an
earlier release refuses the descriptor, as `accountIssuers` already made it do; it
carries custody's `basis` and `scope` as tokens, restating none of custody's terms.

The optional `recommendedDisputeAuthorities` list is operator-authored and
signed with the rest of the descriptor. A role resolves its local preferences
before the recommendations of the registry it read them from, and a buyer opts
in to them explicitly. A recommendation is not an embedded authority or
credential.

## Injected signer boundary

The registry client depends on the scheme-neutral signer interface rather than a raw key or an address. The signer exposes only its canonical public principal and signing operation, so Ed25519 and EIP-191 follow the same client and server path and private material does not enter request models, listing payloads, logs, or registry persistence. The registry resolves the exact `{scheme, identifier}` to a stable publisher; it never infers ownership from identifier shape.

## Body-bound exchanges and durable replay

The registry admits every signed request through the market's admission core (`kit/authenticated-requests`), under the shared version 3 request profile, whose signature binds the body bytes' digest, caller role and principal, method, query, semantic operation, resource where the operation has one, audience, request ID, origin, and signing time. The route supplies the expected operation and resource independently of URL spelling, and query inputs that affect discovery, the filter-spec ETag among them, travel in the query the signature covers. Authentication precedes schema validation and dispatch, ensuring a valid proof cannot accompany altered listing fields.

Registry responses are authenticated in the opposite direction. The version 3 response profile binds the authority principal, status, originating request, signing time, and response body; the client checks it against an explicit registry trust set before treating a publication, read, update, close, or rotation result as authoritative.

Replay reservations are durable rows in the admission core's replay table on the registry's own database, keyed by principal and request ID. A reservation is acquired before dispatch and leased to one attempt. Changed reuse is rejected, and a concurrent attempt cannot run beside the lease owner. Each route declares how an exact retry is resolved: listing publication, update, and deletion are recorded, so an exact retry within the retention is answered the recorded status and body under a freshly signed response and never runs again; the reads and publisher rotation and retirement run an exact retry again, and an expired unfinished lease on such a route can be reclaimed. Every row expires and a periodic sweep deletes it. This makes retry after a lost acknowledgement safe without weakening request freshness or duplicating a mutation.

## Write admission

Who signed is authenticated before any route runs; what a signer may do is each
route's policy
([`messaging.md`, "Who signed is authenticated apart from what a signer may do"](../../../docs/guidance/engineering/messaging.md#who-signed-is-authenticated-apart-from-what-a-signer-may-do)).
The admission core authenticates an account a request's certificate carries against
the issuers the registry pins
([marketplace identity, "The admission core"](../marketplace-identity/architecture.md#the-admission-core);
[`configuration.md`, "Account issuers"](configuration.md#account-issuers)), and one
rule in code, `admit_write` (`core_registry.api.admission`), decides every signed
write over the write key and that account
([Registry writes are admitted by a fixed rule over write keys and authenticated accounts](spec.md#requirement-registry-writes-are-admitted-by-a-fixed-rule-over-write-keys-and-authenticated-accounts)).
The registry has no admission mode: `REGISTRY_REQUIRE_WRITE_API_KEY` keeps its
meaning, and each write route's handler states whether the write is granted to accounts, by
which of two dependencies stands before it, `require_write_access` or
`require_account_write_access`; the registry's specification says the same to a caller,
naming `account_certificate` among the security schemes of those that are. The five listing and publisher write routes — publication,
update and deletion, rotation and retirement — never do, so a registry that vets its
sellers can trust an issuer for its buyers without opening publication to everyone
who signs up. A key is `Authorization: Bearer`; a header of another scheme sends no
key, as the read gate reads it.

| Gate | Route grants to accounts | Key | Account | Outcome |
|---|---|---|---|---|
| off | either | any, ignored | any | admitted, `open` |
| on | either | write-scoped, valid | any | admitted, `write_key` |
| on | either | invalid or revoked | any | signed 401, `"Invalid or revoked API key"` |
| on | either | read-scoped | any | signed 403, `"Write access requires a write-scoped API key"` |
| on | no | none | any | signed 403 `admission_required`, `"accepts": ["write_key"]` |
| on | yes | none | authenticated | admitted, `account` |
| on | yes | none | none | signed 403 `admission_required`, `"accepts": ["write_key", "account"]` |

A key that is sent is judged alone: a failing key is refused even where an account
would have granted the write, so each request has one outcome and a revoked key
reaches its holder, and with a valid key and an account both, the key grants. The
refusal of a gated write presenting no grant, `{"code": "admission_required",
"accepts": [...], "detail": ...}`, names in `accepts` what the route grants on — which
the descriptor already discloses — so a client can name the remedy, an operator key or
`market login`. The rule returns `WriteAdmission(granted_by, account, key)`: what
granted the write, `open`, `write_key` or `account`; the authenticated account whatever
granted it, so a deny of an account can stand in front of it, a key-admitted write
carrying one included; and, on a `write_key` grant alone, the granting key as a
`WriteKey` of its id and name, never its row, secret or hash. The registry stores
nothing per account, and revoking an account at its account service takes effect when
its certificate expires. A
configured mode for every write, accepted admissions per writer role, a failing key
falling back to the account, a key and an account together refused, a list of
admitted principals the account service maintains on the registry, and asking the
account service on each write were each weighed against this rule and rejected: a
mode turns away sellers holding keys, roles are each caller's own claim, a fallback
hides an operator's revocation, refusing both refuses every write of an account-bound
buyer holding a key, a list copies the service's users into every registry, and a call
per write makes every write depend on that service.

The RFQ writes are the routes that grant to accounts, so a buyer or seller who signed
in through `market login` writes without an operator's key: create, the deadline
move, close, dismiss and select under the role `buyer`, respond and withdraw under
`seller`, and an introduction's end under either
([buyer compute RFQs, "Owners and grants"](../buyer-compute-rfqs/architecture.md#owners-and-grants)).
The rows for a route granting to accounts are proven through the registry's typed
client on those routes, with its certificate source attached
([buyer compute RFQs' testing](../buyer-compute-rfqs/testing.md)); the registry keeps
the request's certificate in an RFQ create's request record and records no grant, so
`granted_by` is not on the wire.

The write key travels in `Authorization`, which the request signature does not cover,
a stated limit. Covering it would put a bearer secret among the covered values the
registry keeps as evidence of a publication, and a record with the secret stripped
([`messaging.md`, "A secret is stripped before the message is kept"](../../../docs/guidance/engineering/messaging.md#a-secret-is-stripped-before-the-message-is-kept))
would not rebuild the signature base. Leaving it uncovered costs little:
stripping the key only brings a refusal or, where the request carries an account, a
grant to that account; replacing it needs another valid key; and adding an invalid one
brings the refusal the rule gives, no more than dropping the request, which anyone on
the path can do.

### Attribution in the logs

The rule records its judgement of every signed write on the request's state before it
returns or raises — admitted with its grant, key and account, or refused with its
reason — and `WriteAttribution` (`core_registry.api.write_attribution`), a middleware
the registry adds to its application inside the admission core's wrapper, writes one
line for it once the route has answered, carrying the status the route answered
([Registry writes are attributed to their grant in the registry's logs](spec.md#requirement-registry-writes-are-attributed-to-their-grant-in-the-registrys-logs)).
The line goes to a logger of its own, `core_registry.writes`, which no module's move
moves and an operator filters on: the tag `[WRITE]` and one JSON object, inside the
registry's one log format (`%(asctime)s - %(name)s - %(levelname)s - %(message)s`),
every field present on every line and `null` where it does not apply. JSON keeps each
value exact whatever an operator-chosen key name holds, as
[frp grant admission](../frp-grant-admission/spec.md)'s line does. What an operator
does with the lines is the operator handbook's
[Attributing a registry write to its key](../../../docs/operator-handbook.md#attributing-a-registry-write-to-its-key).

| Field | Value |
|---|---|
| `event` | `admitted` or `refused`: the rule's judgement, not a claim that anything was stored |
| `reason` | a refusal's reason; otherwise `null` |
| `operation` | the route's operation, such as `listing.update` |
| `resource` | the resource the request binds — the listing id, the publisher id, the RFQ id, `<rfq_id>:<reference>` for a response, the introduction id, `<publisher id>:<nonce>` for a rotation's retirement; the body's `listing_id` for `listing.publish`, admitted or refused; the RFQ id `rfq.create` created, whatever its status; `null` for a publication whose body has no non-empty string `listing_id` and an RFQ creation that created no RFQ |
| `status` | the status the route answered, 500 where it raised |
| `principal` | the complete signing principal, `<scheme>:<identifier>` |
| `request_id` | the request id, read with `principal` |
| `exact_retry` | whether a re-run route serves an exact retry |
| `granted_by` | `open`, `write_key` or `account` when admitted; `null` when refused |
| `key` | `{"id", "name"}` of the granting key, or of a revoked or read-scoped key refused; otherwise `null` |
| `account` | `{"issuer", "subject"}` of the authenticated account, whatever the judgement; otherwise `null` |

`status` says what became of the write. A 2xx took effect, now or before: four routes
answer a write already applied as applied, with a 2xx that writes nothing, whether or
not as an exact retry — publisher rotation repeated with its nonce, retirement of a
retired rotation, selection of a selected response, and the end of an ended
introduction. Since the signature does not cover the key, such a line names the key
presented with its request, not necessarily the one whose write applied, and the log
gives candidates for the applying write's line rather than an answer: a line is
written once its route has answered, not at its commit, so a request arriving between
the two can log first, and a process stopped between them, or a log rotated since,
leaves the applying write no line. A 4xx, or the 503 a rotation answers while the
registry's authority is unset, is a write refused before anything was written: every
write route raises its refusals before its commit. A 500 is a route that raised, whose
outcome is unknown, since a route can raise after its commit — RFQ creation commits
before it builds its answer — and the operator resolves it from the registry's state
for the line's request and target. The two routes whose target is not the request's
binding report it on the request's state (`report_target`) as soon as they have it, so
a refusal or a failure names it too: publication its body's `listing_id`, when it is a
non-empty string, before the rule judges it; RFQ creation its RFQ's id once generated,
before its commit.

Every grant logs, so an open registry's writes and account writes are attributed too,
to their principal and account. `key` names a granting key on a `write_key` grant
alone: an open registry ignores a presented key without verifying it. Every refusal
the rule makes logs with its reason:

| Reason | Status | Key named | Level |
|---|---|---|---|
| `unknown_key` | 401 | no | WARNING |
| `revoked_key` | 401 | by id and name | WARNING |
| `read_scoped_key` | 403 | by id and name | WARNING |
| `no_grant` | 403 `admission_required` | no key was sent | INFO |

The rule finds the presented key by its hash in one query that ignores revocation
(`find_api_key`, `core_registry.api.api_key_auth`), and judges revocation before
scope, so a revoked read-scoped key is refused as a revoked key. What the caller
receives is the table above's: the 401 says `"Invalid or revoked API key"` for an
unknown and a revoked key alike, after the same one query, and only the line names
the revoked key and whoever still signs with it. A `no_grant` refusal is INFO, as it is
usually a storefront without its key or a buyer not signed in. Admitted lines are INFO
too, so they are written only at `LOG_LEVEL` `info`, the default, or below.

A request the rule never judges writes no line: one the admission core refused before
any route ran, whose refusals judge no key, and an exact retry a recorded route
answers from its recorded outcome, whose first attempt's line attributes the write. A
retry so answered presenting a key revoked since its first attempt still receives that
outcome, its key never judged: a stated limit. An exact retry a re-run route serves is
judged again and logs its own line, `exact_retry` true. A line names a key by its id
and name alone, never its secret or hash. Minting and revoking a key, and seeding the
bootstrap key, log its id and name on `core_registry.api.api_key_auth`
(`[API_KEY] minted key id=… name=… scope=…`, `[API_KEY] revoked key id=… name=…`,
`[BOOTSTRAP] seeded api_keys with the env-provided write key id=… name=…`) and not on
`core_registry.writes`: the administrator routes are authenticated by the one shared
administrator key, so they have no caller to attribute. A mint under an
[issuance id](#recovering-a-key-issuance) adds `issuance=…` to its line, and the
issuance routes log there `[API_KEY] issuance repeated issuance=… key id=…`,
`[API_KEY] issuance withdrawn issuance=… key id=…` or `key none`, and
`[API_KEY] issuance refused issuance=… reason=conflict`, `withdrawn` or `busy`. Only
the revocation that set a key's revocation time logs its line.

The attribution is the operator's own record, kept as long as the deployment keeps the
registry's logs; the registry stores no record of the key that admitted a write. What
it stores names who signed: a listing's `publication.request` and each entry of its
`updates` keep the signed request's principal and request id, and an RFQ its consent
records, and a line is joined to them on that pair, which the replay store keeps unique
per principal. Since the key travels outside the signature, a line names the key
presented with a request the principal provably signed, not evidence a seller cannot
dispute
([`adversarial-design.md`, "A party's own log is believed as far as others hold commitments over it"](../../../docs/guidance/engineering/adversarial-design.md#a-partys-own-log-is-believed-as-far-as-others-hold-commitments-over-it)).
The line is not written at admission, as "admitted" is not "wrote": a key's refused
attempt on another publisher's listing would read as a write of it, and an RFQ
creation could not name its RFQ. Nor is it an admission line and an outcome line both,
two lines per write joined in every query; nor does it come from the admission core's
signed-outcome hook, which fires for reads too and whose records do not hold the key;
nor is it written as `key=value` pairs, whose quoting of free text is an encoding of
its own, or by a whole-line JSON handler, which would put two formats in one
process's output.

## Recovering a key issuance

The contract of the administrator key routes is the specification's: issuing, listing
and revoking keys
(["Administrator keys are issued, listed and revoked behind the administrator key"](spec.md#requirement-administrator-keys-are-issued-listed-and-revoked-behind-the-administrator-key)),
issuance under an id
(["A key issuance is recovered by its issuance id without a second key"](spec.md#requirement-a-key-issuance-is-recovered-by-its-issuance-id-without-a-second-key)),
withdrawal
(["An issuance id is withdrawn without minting"](spec.md#requirement-an-issuance-id-is-withdrawn-without-minting))
and the recorded artifacts
(["The key issuance contract is recorded in versioned artifacts"](spec.md#requirement-the-key-issuance-contract-is-recorded-in-versioned-artifacts)).
This section explains its shape.

A caller can name one issuance with an identifier of its choosing, its **issuance
id**, and mint under it with `PUT /admin/api-keys/issuances/{issuance_id}`, behind the
administrator key. A caller whose reply was lost repeats the request while it still
holds approval to create the key: the repeat is answered from the key the id minted,
or mints it if the first request never arrived, so the caller never needs a second key
to find out what happened to the first.
The manual `POST /admin/api-keys` mints without an id, and nothing it answers can be
recovered.

Issuance has a path of its own, rather than a field or a header on the manual route,
because a registry that serves no issuance refuses an unknown path before any handler
runs. A registry ignores a field or header it does not know, so a caller repeating
against one would mint a second key whose predecessor it could never name. For the same
reason the issuance and withdrawal routes never answer 404 themselves: to a
well-formed issuance id, a 404 means only that the registry serves no issuance.

### Meant for one registry

An issuance id and a key id mean something only inside the registry that recorded
them, and two registries can hold a key of the same id. A recovery request therefore
states the authority it is meant for in `Expected-Registry-Authority`, the principal
that registry's signed descriptor names. The issuance and the withdrawal require it;
the exact-key revoke accepts it, and without it checks no authority. The
registry compares it with its own principal, exactly, before any database work, and
refuses another's `412 authority_mismatch`. The check is at the point of effect
because a descriptor read and a later write are separate requests, which routing can
send to different registries.

Two limits follow. A registry that serves no issuance ignores the header, so an
exact-key revoke misrouted to one that accepts the same administrator key would revoke
there: no two registries share an administrator key, and that is the revoke's only
guard against it. And the authority principal comes from the registry's signing
credential, so replacing the credential changes it: every open issuance's repeat,
withdrawal and authority-stating revoke is then refused 412 naming the new principal,
and the registry honours no former one. A caller verifies the new descriptor before it
binds an issuance to the new principal. The records are unchanged, so where a `201` was
lost, an authorized withdrawal stating the new principal, sent once the registry is
confirmed to be the same one with only its credential replaced, names exactly the key the
issuance minted
([operator handbook, "Issuing a registry key by its issuance id"](../../../docs/operator-handbook.md#issuing-a-registry-key-by-its-issuance-id)).

### The request

An issuance takes `name` and `scope` alone. `scope` has no default, `name` is 1 to 128
characters once its surrounding whitespace is stripped, and an unknown field is refused
422, so a repeat's input hides no default and nothing the registry did not compare.

### The answers

The request that mints is answered `201` with the key's secret. A repeat of an id
that minted, with the same name and scope, is answered `200` with a receipt whose type
has no secret field: the key's exact id, its name and scope, its creation time and its
revocation time. A repeat with another name or scope is refused
`409 issuance_conflict`, and a `PUT` under an id withdrawn with no key
`409 issuance_withdrawn`; neither writes anything. A repeat also meets the refusals any
request does, the authority's `412` and the busy `503` among them. Of the two successful
statuses, `201` alone means the caller holds the only copy of the secret. A secret
whose reply was lost is gone, since the registry keeps only its hash; the caller retires
that key by its exact id and, while its approval holds, issues a replacement under a new
issuance id.

The `201`, the `200` answers and the `412` carry `registry_authority`, derived from the
signer the descriptor is built from, so a caller checks that an answer came from its
registry before it uses a key id in it. No other answer carries it: none returns a
key. The administrator routes answer unsigned: the signed descriptor is the proof
a caller binds to, and the field shows a request that reached the wrong registry. No
route reads an issuance back, since a read finding no key cannot rule out an issuance
still in flight; a repeat of the `PUT`, or a withdrawal, resolves it.

### The record

`api_key_issuances` holds the issuance id, the id of the key it minted if any, its
creation time and its withdrawal time: no secret, no hash and no copy of the request.
A repeat's input is compared with the key row's own name and scope, which no route
changes, so there is one source of truth for what the id minted. An id stays bound to
its key, revoked or not, or to its withdrawal, for the life of the registry's records;
an id that expired would let a late request mint again.

### Serialization

Requests under one issuance id, and revocations of one key, serialize through the
database's own lock, on an engine of their own over the registry's database. On SQLite
each transaction opens with `BEGIN IMMEDIATE` on a connection of its own, never the
application's shared connection, so a second writer waits and then reads the committed
record. On PostgreSQL a second writer waits on the first's uncommitted issuance row,
and on its unique violation rolls back only its own transaction and answers from the
committed record; a second revocation waits on the key row. The engine holds at most
five connections, with no overflow, so a replica's recovery requests hold no more than
five beside the application's own pool.

A wait beyond five seconds, for the lock or for a connection, rolls back only its own
transaction and is answered `503`, `issuance_busy` or `revocation_busy`, with
`Retry-After`. It is an uncertain outcome, as a lost reply is, resolved by repeating
the same request; an issuance `PUT` is repeated only while the caller still holds
approval to create the key, and once that lapses the caller withdraws the id instead.
A duplicate in flight is otherwise never refused for being in flight,
which would turn a concurrent lost reply back into an unknown outcome.

### Revocation and withdrawal

`DELETE /admin/api-keys/{key_id}` sets a key's revocation time only while it has none,
in one conditional write in a transaction of its own, so the time a caller reads back
is the first one and never changes, and only the revocation that set it logs a line.
A transaction on a connection another session shares could read that session's
uncommitted time, answer `204` having written nothing, and leave the key usable once
the other rolled back.

`DELETE /admin/api-keys/issuances/{issuance_id}` withdraws an id without minting or
revoking:
it reports the key the id minted, leaving it as it is, or records the id withdrawn so
that nothing mints under it. It gives a caller that may no longer create a key, whose
approval has lapsed, a certain answer without a `PUT`.

### Schema

The table arrives by one revision that needs no backfill: a key with no issuance
record is one minted manually or at bootstrap. Its downgrade refuses, naming the backup
to restore, since dropping the table would let a withdrawn id mint again.

### The recorded contract

A consumer that calls the three recovery operations over HTTP — the issuance, the
withdrawal and the exact-key revoke — builds against two things the registry package
carries:

- `core_registry/openapi.json`, the specification the registry serves from, which states
  the three with every answer and its schema, beside the registry's other operations;
- `core_registry/contract_data/api-key-issuance.v1.cases.json`, requests with their
  expected or lost answers, which a consumer replays against its double. Its `vocabulary`
  states what each step says, which values the replayer supplies and what state a case
  starts from.

Each version the registry serves has a cases file of its own, named by its version, and the
registry's tests replay every such file with each answer held to the specification, so a
version whose operation the specification lost fails. What a later
version must preserve is
[the specification's](spec.md#requirement-the-key-issuance-contract-is-recorded-in-versioned-artifacts):
a breaking change takes a path of its own, which a registry serving only v1 refuses
before any handler runs, and v1 stays served while it is supported, so that an issuance
made through it can still be repeated and withdrawn.

## Publisher principal rotation

Publisher identity history is separate from publisher and listing records. Rotation proves possession of both the active current principal and the replacement over one canonical intent scoped to the stable publisher and this registry authority. A nonce and intent hash make application idempotent; row locking, uniqueness constraints, and a single-active-overlap rule serialize competing ownership transitions.

The replacement becomes primary immediately. The old credential is either retired immediately or remains an active overlap credential until the bounded deadline, and only the replacement primary can retire it early. The registry exposes the recorded rotation state so a multi-authority coordinator can verify convergence before retiring an old credential elsewhere; no cross-service database transaction is assumed. Neither rotation nor retirement rewrites publisher IDs, listing IDs, or listing ownership.

## Retained publication documents

A registry stores the complete body a publication was admitted with, as one JSON document, and serves it with its own fields overlaid: publisher identity and principals, creation and update times, and the publication and update evidence below. Every term the configured schema admits survives, including properties the schema does not name and explicit nulls, so a domain adds a listing term by declaring it in its filter specification, with no registry code change. Keeping the body whole is less fragile than mirroring the listing schema in database columns, and it is what keeps the registry opaque to domain payloads: the alternative, keeping only a fixed set of carriers, would acknowledge a term and then discard it, and pushes every new commercial term into the capacity description, where it does not belong.

Publication authenticates first, then validates the complete body against the configured listing shape, as the dry run does, so the dry run and publication cannot disagree on whether a listing is valid; a publisher sends a complete schema-valid document, never a patch. A refused publication or republication changes nothing: the listing last stored stays in place and served. Names the registry owns in its responses are refused at publication by that exact list, so a published document cannot spoof registry metadata or seller evidence. A current limit: by default a registry admits publication from any self-generated key (`REGISTRY_REQUIRE_WRITE_API_KEY` defaults to false) and sets no request-body size limit, so nothing but the schema bounds what a retained document holds. Nothing bounds what the registry reads either: the admission core's wrapper buffers every request body whole, through `tools/request-replay`'s `read_body`, before routing, signature checks or schema validation, on every authority, so a stored RFQ is bounded by its schema while the read ahead of admission is not. Write hardening, which owns a request-body limit with more granularity than one limit for every route, is an unowned gap in the [change index](../../changes/README.md).

Republication replaces the document whole. A term the publisher omits disappears, and a null is kept as a null rather than read as a request to keep an old value: a per-field merge would leave a withdrawn term live. Listing and publisher identity and creation time stay stable; status survives a republication that states none, since close and reopen are explicit updates. The update route stays narrow, status and oracle address alone, and refuses any other key by name rather than discarding it.

A row stored without a document is served by rebuilding the old discovery shape from its carrier columns, with null publication evidence. Nothing backfills such rows: a backfill cannot recover a term the carriers discarded or a signature never kept, and nothing may attribute either to the seller. The seller's next valid republication stores the document and its proof together. On every other row the carriers other than `oracle_address`, which the update route still writes, are stale and are not read. Filters evaluate the served document, rebuilt rows included, so indexed execution, when activated, must project the document and match rebuilt rows rather than read the carriers. A rebuilt row carries no `pricing`, so it drops out of asking-rate filters until republished.

A listing's signed `storefront_url` is its own, so a storefront that moves reaches each listing at its next republication; the publisher record's URL serves rebuilt rows and the publisher detail. The database revision that adds the document and evidence columns refuses to downgrade, because dropping them would discard every retained document and seller proof, which the carriers cannot rebuild; rollback is restoring the pre-upgrade backup.

## Seller publication evidence

The registry's response signature proves what the registry served, not what the seller published ([`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else)). A listing therefore also carries the seller's own evidence, the seller's request record beside the body bytes: `publication` holds `body_base64`, the exact HTTP body bytes received, and `request`, the record of the seller's signed request as the admission core admitted it — every value its signature covers, as data: protocol, principal, role, method, query, operation, resource where the request named one, request ID, signing time, origin, audience, and proof. No digest is kept, since the verifier computes it from the body, and no header is kept, since the record holds every signed value and the profile's one accepted spelling rebuilds the signature base from it. The signature binds the body bytes' digest, so keeping the transport bytes keeps exactly what the seller signed. No secret is retained, and the per-row size is acceptable at this scale. Evidence the registry retained under version 2 is returned as stored, its `request` the version 2 envelope, whose own `protocol` tells a reader which verifier applies.

A consumer verifies a listing's terms offline through `kit/identity`'s request evidence verifier, giving it the record, the decoded body, the listing's `publisher_principals` as the trusted principals, the `seller` role, and the `listing.publish` operation; the verifier reads either version by its `protocol`, rebuilds the signature base, computes the digest from the body, checks the proof under the principal's scheme and the principal against the trusted set, and the consumer then reads the terms from that verified body. Historical verification applies no request freshness and checks no audience membership, which concerned only the registry that admitted the request ([`adversarial-design.md`, "A record is verified as of the time it claims"](../../../docs/guidance/engineering/adversarial-design.md#a-record-is-verified-as-of-the-time-it-claims)). The registry attests which keys belong to the publisher, in `publisher_principals` at read time; the seller's proof attests the terms. One consequence of rotation follows: a listing signed by a key since retired does not verify until its seller republishes. An independent seller identity beside the registry-attested keys is a candidate for that write hardening. A rebuilt row has no seller evidence, and says so with nulls.

Status and oracle updates do not rewrite the publication evidence. `updates` maps each field a signed update changed, `status` or `oracle_address`, to that update's publication in the same `{body_base64, request}` shape, so an oracle change is never presented as part of the original signed publication. A republication overwrites the publication evidence and clears the oracle update's, since it supersedes the commercial content; it keeps the status update's when it states no status. Full mutation history is not kept; a consumer that needs it is the trigger to revisit the shape.

The read lays this evidence over the seller's published document, whose shape admits any extra field, so a seller's published document may not carry `publication`, `updates`, `publisher_publication`, or `publisher_updates`: publication refuses each by name as reserved registry metadata. The last two are the names a consumer's previously retained record may hold the evidence under, so no seller term is silently overwritten by evidence or read as evidence.

## Listing pricing and the resize carrier

A compute listing's listing-level prices travel together in one top-level `pricing` object: the `asking_rate` that rate filters read, and, for a shape-priced listing, the `rate_structure` of resolved family rates its prices derive from, keyed directly by family. A settlement option's price stays with its option, and the capacity description carries no price. The compute specification declares the object and names no family; the registry stores and serves it like any admitted term and never names or calculates a rate, so a domain's rate vocabulary belongs to its publication codec and schema, never to registry storage.

The specification refuses a price at its earlier locations, `listing_resource.asking_rate` and a top-level `rate_structure`, naming the replacement in the refusal, as it refuses its other retired names: admitted, a rate there would publish, store, and match no rate bound, and its seller would get no signal. No reader reads both locations, since that would need a precedence rule and temporary logic in every reader. Registries and storefronts therefore upgrade together: a storefront writing the earlier location is refused by a registry that requires `pricing`, visibly, and a registry that keeps only named carriers drops `pricing` with every other unnamed term. No publisher reads its registry's specification to adapt, which would be a new interface across every domain.

A buyer pricing a shape the listing does not offer reads `pricing.rate_structure` from the registry listing and can check it against the seller's publication evidence, so the registry is the carrier of the seller's own rates rather than an authority on them. Whether and how a buyer verifies before pricing is decided where the buyer's resize negotiation is built; no buyer reads the evidence today. A rebuilt row has no seller evidence to verify, and a buyer sees a local rate change only once its seller republishes.

## Related contracts

- [Marketplace identity](../marketplace-identity/spec.md)
- [Market composition](../market-composition/spec.md)
- [Storefront publication](../storefront-publication/spec.md)
- [Buyer orchestration](../buyer-orchestration/spec.md)
- [Buyer compute RFQs](../buyer-compute-rfqs/spec.md)

## Buyer fan-in identity

Buyer discovery retains registry provenance because subsequent publisher-trust
refreshes resolve through the selected authority. Its merge key is the stable
registry authority plus publisher-chosen listing ID, not the URL or listing ID
alone. Multiple endpoints for one authority can represent the same record;
independent registries do not establish shared ownership merely by returning
equal IDs. Cross-authority advertisement equivalence requires a separate trust
contract and is not inferred by discovery.

Ordinary discovery can report an unavailable registry and retain other results.
Resource-query and explain paths require all authenticated query preparations
to succeed, preventing an unavailable or incompatible registry from silently
changing the requested search scope.
