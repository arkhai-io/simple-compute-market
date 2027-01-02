# Design: add-buyer-compute-rfqs

## Context

The registry serves supply: sellers publish listings under their marketplace principal,
and buyers discover them with the filters of the filter specification the registry loads.
Nothing lets a buyer publish demand, and no seller can find it, respond, or be introduced
to the buyer.

The pieces this design composes have landed on `dev`:

- **Signed requests.** Every authority admits through one admission core
  (`kit/authenticated-requests`) under the version 3 request profile, and every route
  declares an exact retry `RERUN` or `RECORDED` (`redesign-authenticated-requests`).
  Listing discovery is a signed read from any self-generated key; the registry's
  descriptor read is its only public operation.
- **Account login.** `market login` writes an account-bound profile, the CLI attaches its
  account certificate wherever a registry's descriptor lists its issuer, and the registry
  decides every write by one rule, `admit_write(admitted, request, db, accounts=…)`, which
  grants a gated write to an authenticated account only where the route says so. No route
  grants to an account yet (`add-buyer-account-login`, D4 and D14). The login is
  qualified against the hosted account service
  (`qualify-account-login-against-the-hosted-service`).
- **Introduction custody.** `kit/introduction-custody` holds introductions' contacts
  encrypted under a Tink keyset, redacts them one-way after a disclosed window, and holds a
  single contact before an introduction exists (`hold`, `discard`, `promote`). The
  storefronts compose it; the registry's composition — the PostgreSQL dialect and its gate,
  the keyset, the workers and admin routes, restore redaction and the disclosure — was
  moved to this change by `unify-introduction-custody`'s D26.

Three facts of the registry shape the design. The registry is typed per deployment by
configuration, not by code: its filter specification states a schema identity and version,
validates every publication against its `listing_shape` JSON Schema, and is versioned by an
ETag clients send as the signed query parameter `filter_spec_etag`; buyer domain commands query only registries whose schema
identity they understand. The listing schema is open — `additionalProperties: true` and
open strings such as `cpu_type` — and its filters are written in a buyer's search
direction. And the registry has no Python model of a listing: each domain models the
payload its storefront publishes (`VmListing`, `BareMetalListing`).

The release read for compatibility is `marketplace-v0.4.0`. No RFQ form was ever in a
tagged release, so nothing is owed to an earlier RFQ form.

### Where this design came from

An earlier design was implemented on `feat/buyer-compute-rfqs` (pull request #401). Its
review on 2026-11-27 replaced that design, and a revision on that branch on 2026-11-29 was
never merged. That branch is abandoned: this change is implemented on its own branch from
`dev`, and the abandoned branch is read only for the sections D23 names. This design was
settled with the owner from 2026-12-06 to 2026-12-09. The discussion numbered its
decisions in the order it took them, so the labels in `interventions.jsonl` (`D0`, `D2`,
`D3`, `D4`, `D8`, `D9`, `cadence`) are the discussion's, not the headings below. The triage of
design review 20 amended D3, D4, D7, D8, D15, D16, D18 and D19; each amendment names its
finding (`20 F1` to `20 F8`). Implementation returned the change to design on 2026-12-09,
when D9's pattern refused the Arkhai payments assets the lanes publish; D9 now bounds only
the asking-rate asset. The triage of implementation review 40 and the owner's notes 42, on
2026-12-10, amended D4, D12, D13, D18 and D19 and the lane holds; each amendment names its
finding (`40 F1` to `40 F3`, `40 takedown-retry`, `42 O1`, `42 O3`).

## Decisions

### D1 — Callers sign with their own marketplace principal

Every RFQ operation is a version 3 request signed by the caller's own principal and
admitted by the registry's admission core, as its other signed routes are. The principal
owns the RFQs and responses it creates. There is no delegated signer, account namespace or
permission flag. A person who knows only an email login signs with the key the account
service writes back at `market login`.

A changed key cannot carry its RFQs until `rotate-registry-account-principals` lands; until
then a buyer whose key is compromised closes and reposts.

Rejected: a delegated account authority signing for users, which the 2026-11-27 review
removed — a buyer's key pair already identifies the buyer.

### D2 — RFQ writes go through the registry's write rule, granting to accounts

Every RFQ write calls `admit_write(…, accounts=True)`, so on a registry whose write gate is
on, an authenticated account grants it as a write key does, and on an open registry every
signed write is admitted. A respondent is admitted as its account like a buyer. The roles
are fixed by the operation: create, the deadline move, close, dismiss and select are signed
as `buyer`; respond and withdraw as `seller`; introduction read and end admit either; reads
admit the read roles. Any principal other than the RFQ's owner may respond, with no
publisher record or listing.

Rejected: an RFQ-only admission mode or a certificate scoped to RFQ operations, which
account login's fixed rule replaced.

### D3 — RFQs are read as listings are: signed, from any key

RFQ search, the RFQ read and the RFQ declaration (D4) are signed reads from any
self-generated key under the read roles, exactly as listing discovery is; with
`REGISTRY_REQUIRE_READ_API_KEY` on, a read key is also required. A web visitor who is not
signed in browses through an ephemeral key, or through the web application's server
signing for it.

What a reader sees follows its part in the RFQ, never whether it signed:

- **Search results** carry the published request without the note (D5) and without any
  party reference.
- **The detail** carries the published request, the note, the registry's identity, the RFQ
  id, the state, `version` (D15), `respond_by`, `latest_respond_by` (D15) and `buyer_reference`, the
  buyer's opaque reference scoped to that RFQ, which a respondent binds its consent to
  (D10). It links nothing across RFQs.
- **The owner** also sees every response with its respondent's reference, and its
  introductions; **a respondent** sees its own response and introduction. Each party's own
  list reads carry the request ID of the write that created each entry (D18).
- A closed, expired or taken-down RFQ reads as unknown to a non-party; parties keep their
  terminal history until the RFQ is purged (D19).

Rejected:

- Unsigned public operations for RFQs alone. RFQs would be more open than listings, the
  identity specification and the admission core would gain public operations with a target,
  and unsigned reads are unattributable.
- Unsigned public reads for listings and RFQs alike. Consistent, but it changes listing
  discovery and the identity specification, and the MVP needs only that a visitor can
  browse. It is recorded as an unowned gap in the change index.

### D4 — An RFQ reuses the listing vocabulary through a derived declaration

An RFQ states its need with the listing's own vocabulary, so supply and demand evolve
together; no key in its body names it a listing. At startup the registry derives an RFQ
declaration from the active filter specification:

- **`requirements`** is built from `listing_shape.properties.listing_resource`: a property
  is eligible when its schema is `integer`, `number`, `boolean`, or a `string` with an
  `enum`. `region` is replaced by `regions` (D7); open strings and unnamed properties are
  not requirements, and their substance goes in the note. The shape is closed. A listing
  schema construct the derivation cannot read, such as `$ref` or `anyOf` in an eligible
  property, refuses startup naming it.
- **`target_rate`** is the listing's `pricing.asking_rate` object unchanged (D6).
- **Every field is optional**, and `{}` is a valid RFQ. An object reused from the listing
  is whole when present: a `target_rate` without `period` is refused, as on a listing.
  Unknown fields and explicit nulls are refused.
- **Meaning.** A quantity is a per-node minimum, a categorical value one exact value, and an
  omitted field states no requirement.

The registry serves the declaration at `GET /rfqs/filter-spec` with its own `version` and
ETag. A search carries that ETag as the query parameter `filter_spec_etag`, which the request's
signature covers, as listing search does; a stale one is answered 412, and an `If-Match` header
is refused as listing search refuses it, since the version 3 profile does not sign it
(20 F1). The obligations split as listing search's do (40 F1): the registry refuses a stale
ETag and evaluates a search carrying none under the current declaration, and a client compiling
filters sends it — the typed client's `search_rfqs` takes it as a required argument, so every
caller of the typed client has read the declaration. Requiring it at the registry would make
RFQ search stricter than listing search; a change to that rule is both searches' together. It names the listing schema it came
from as `derived_from: {id, version, etag}`, carries `rfq_shape`, the JSON Schema of an RFQ
body, so a typed client validates before sending, and carries the filters of D8. The CLI's
RFQ commands check `derived_from.id` against the schema identities the buyer's domain
understands, as listing search does.

```json
{
  "requirements": {"gpu_model": "B300", "gpu_count": 8, "sla": 99.9},
  "node_count": 100,
  "regions": ["DE", "150"],
  "start_window": {"earliest": "2027-01-15T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
  "term_seconds": 15552000,
  "target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"},
  "respond_by": "2026-12-20T00:00:00Z",
  "note": "30% deposit, balance monthly. Prefer settlement in USDC."
}
```

Rejected:

- A separate RFQ schema, which drifted from the listing vocabulary at once in the earlier
  implementation.
- The listing's own paths and filters (`listing_resource` in an RFQ): the filters read
  backwards for a seller and the name says the RFQ is a listing.
- An operator-declared `rfq_shape` section beside `listing_shape`: a second schema to keep
  in step.
- A family-grouped capability shape: the registry would have to load a domain's code.
- A shape that, when present, requires fields the listing schema does not (a GPU model with
  its count): a second rule set, compute-only, that does not evolve with the listing
  schema. The listing schema requires nothing of a shape but the `region` D7 replaces.

### D5 — An optional note, shown only in the detail

An RFQ may carry `note`, plain text of at most 1,000 characters with no control characters
but newlines, beside its structured fields, so a request is not limited to what listings
can state. The note is in the RFQ detail and in no search result, and no filter reads it;
the web application and the CLI render it only in an RFQ's detail, never in a list. A
search result's kind carries no note, and the detail's kind always does, `null` when there
is none, so the wire matches the clients and reaching the text takes a read per RFQ.

Rejected: no free text at all, which limits a request to the listing vocabulary; a note in
search results, which puts whatever anyone writes into every list.

### D6 — The terms an RFQ states

The demand's fields are `node_count`, `regions` (D7), `start_window`, `term_seconds`,
`target_rate` and `respond_by`.

- **`target_rate`** is the buyer's ceiling for one node's whole shape per hour, the listing
  `asking_rate` object `{amount, asset, period}` on the same basis a listing's rate has for
  its one shape.
- **`term_seconds`** is in the listing's unit, so a seller compares it with its own
  `max_duration_seconds`. Presenting months or weeks is the clients' concern.
- **`start_window`** `{earliest, latest}` and **`respond_by`** are UTC instants as strings,
  the form the listing's `available_until_utc` and the registry's `created_at` take; either
  window bound may be omitted, and `earliest` is never after `latest`. An omitted
  `respond_by` is set by the registry (D19), which always reports it.
- **`sla`** is a typed listing field, so D4 makes it a requirement, read as a minimum.
- Settlement mechanism, dispute authority, early-termination rights, deposits and payment
  schedules are not structured: no marketplace deal follows (D21), and a buyer states a
  preference in the note.

Rejected: a term as `{count, unit}`, which nothing on the listing side compares with; epoch
seconds on the wire, which the registry uses only on its administrator's time route.

### D7 — One name for where compute is: region

The concept has one name. A region is an ISO 3166-1 alpha-2 country, a UN M49 area, or an
opaque region token, written as a bare string whose form gives its kind: two letters a
country, three digits an M49 area, and any other trimmed text of 1 to 64 characters with no
control character an opaque token — a cloud or neocloud region's own name, such as
`eu-central-1` or `Northern Virginia`. A two-letter or three-digit value the packaged
snapshot does not know is refused, since its form claims a country or an area. An RFQ carries
`regions`, 1 to 32 alternatives it would accept; an empty list is refused, as an omitted one
already states no requirement. A listing keeps its single `region`, free text until
`search-rfqs-in-the-database` gives it a code's value. Bare strings keep the listing field's
type, so that change alters values, not shape.

Countries and M49 areas match by containment (D8); an opaque token matches only itself,
exactly, with no geographic mapping and no validation of its form beyond the bound
(20 F2). Most sellers are independent neoclouds with no standard region codes, so the MVP
does not tell a provider's code from a word; matching several known region formats at once
is recorded in the change index's geography row, after the Goal 9 MVP. The code tables are a packaged snapshot with its source
and version, so search never depends on an upstream service. Planning chose CLDR's territory
containment and territory list, from a pinned CLDR release under the Unicode License v3, which
admits redistribution with its notice: it states both the ISO 3166-1 alpha-2 countries and the
M49 areas with their members in one maintained, versioned dataset. CLDR's two-letter groupings that are
not countries (`EU`, `EZ`, `UN`, `QO`) are not regions.

Rejected:

- `locations` beside `region`: two names for one concept.
- Typed `{kind, code}` objects: they change the listing field's type when listings align.
- Provider-qualified cloud codes (`aws:eu-central-1`), a separator-or-digit rule, or a
  packaged list of cloud codes, so that a word such as `Germany` is refused (20 F2): each
  is engineering for the major clouds, whose codes few sellers here use.
- Aligning listings in this change: it takes `search-rfqs-in-the-database`'s work and adds
  storefront publication's boundary.
- GeoNames cities and cloud-region geography from provider catalogues: several data sources
  to keep. They are recorded as an unowned gap in the change index.

### D8 — Sellers search in their own direction

The declaration's filters are projected from the listing filter specification and joined by
filters the registry owns for the demand fields.

| Listing filter | RFQ filter |
|---|---|
| `in` over an eligible `listing_resource` field (categorical or boolean) | The same name and op over `requirements` |
| Any filter over an eligible numeric field, whatever its op | A range over `requirements`, its bare name the upper bound — requests a seller's capacity covers — with `_min` and `_max` aliases, so `sla_min=90.0` finds RFQs requiring at least 90.0 |
| The asking-rate range | `target_rate` over `$.target_rate.amount`, its bare name the lower bound — buyers paying at least a seller's floor — with `target_rate_max`; both co-require `target_rate_asset` and `target_rate_period` |
| Settlement, escrow and oracle filters | Not projected |

The registry's own filters: `node_count` and `term_seconds` as ranges with bare upper
bounds; `region` over `$.regions[*]`; and `start_from` over `$.start_window.latest`, a lower
bound — "I can start on X" finds RFQs whose latest start is at or after X.

Two value types join the filter grammar. **`utc_instant`** compares parsed UTC instants; a
query bound that does not parse is refused, and a stored value that does not parse is no value,
so `on_missing` decides it, as a malformed decimal in a listing is today (20 F8). **`region`**
checks that each value has a region's form (D7) and matches by containment: a query value matches an RFQ region it equals,
contains, or is contained by, so `region=DE` finds RFQs stating `DE`, `155`, `150` or `001`,
and `region=150` finds `150`, its members and `001`; an opaque token matches only itself.
The query compiler passes a `region` filter's values as `in`; only the registry expands them.

An omitted requirement fails a specific filter (`on_missing: fail`), so a specific search
returns RFQs that state what it asks for, and a seller finds open-ended RFQs by browsing
without that filter. `start_from` passes an RFQ with no `latest`, which states no limit. The
note is in no filter.

Paging follows listing search: `limit` (default 50, at most 200) and `offset`, newest first
with the RFQ id breaking ties, answered `{items, count}`.

Rejected: keeping each listing filter's op, which leaves numeric fields such as `sla` exact;
omitted requirements passing specific filters, which floods every specific search with
blank RFQs; no date filter.

### D9 — The listing schema v10 bounds the asking-rate asset and adds `sla_min`

The compute filter specification moves to version 10. `pricing.asking_rate.asset` must match
`^[A-Za-z0-9:._-]{1,66}$`, which admits a currency code, a ticker or a `0x` address, so the
one asset a buyer compares across listings, and the one an RFQ's `target_rate` inherits (D4),
carries no free text. A retained listing is still served; its next republication must fit.
Listings gain an additive `sla_min` range filter, a buyer's lower bound beside the exact
`sla`.

The mechanism-defined assets keep version 9's `minLength: 1`: each settlement option's
price asset, and each `pricing.rate_structure` entry's asset, which is a mechanism asset
too, since a shape-priced listing's clause rate is composed from the family rates in that
clause's own asset (`compose_clause_rates`). The Arkhai payments mechanism's assets are
scaled codes, `<code>/<scale>` (`USD/6`), so a shape-priced listing settled through it
publishes `rate_structure` entries in `USD/6`. What such an asset may be is its mechanism
registration's to say, not the listing schema's.

Each storefront checks its declared asking rates and overrides against the same pattern
before publishing, holding a pool whose declaration fails as a malformed asking-rate
declaration holds it today, so a seller learns at configuration rather than at publication.
The pattern is one constant in the asking-rate contract the storefronts read
(`kit/resource-pools-contracts`) beside the filter specification's copy.

Rejected:

- Bounding the asset only in the RFQ declaration, which lets listings and RFQs diverge.
- The same pattern on every listing asset, as this decision first stood: it refuses the
  Arkhai payments `USD/6` option prices every lane publishes (found in implementation).
- Bounding the asking-rate and rate-structure assets but not option prices: it refuses every
  shape-priced listing settled through Arkhai payments, whose family rates are in `USD/6`,
  and the storefront's check would hold its pool.
- One optional scale suffix on every asset, `^[A-Za-z0-9:._-]{1,63}(/[0-9]{1,2})?$`, or `/`
  in the character class: it would bind each mechanism's asset form into the listing schema,
  and the Goal 9 MVP needs only the asset a buyer compares and an RFQ reuses bounded.

### D10 — Two consents bound to what each party was shown

A respondent submits a chosen contact and consents to share it with the buyer if selected;
the buyer submits its contact and consents when it selects that response, which completes
the introduction with no further step. Each consenting write names what its sender was
shown, and the registry refuses it when that is no longer current:

```json
{"counterparty": "rp_9c41e0a7",
 "consent": true,
 "disclosed": {"retention": {"window_seconds": 2592000, "basis": "current_policy",
                             "scope": "introduction_record"},
               "latest_respond_by": "2027-02-25T00:00:00Z"},
 "contact": {"email": "capacity@provider.example"},
 "node_count": 40}
```

A changed counterparty is refused `rfq_counterparty_changed`; a changed retention
disclosure, or for a response a changed `latest_respond_by`, `stale_disclosure`. `consent`
is the literal `true`. A selection names the respondent's reference and the retention
disclosure.

The buyer may select several respondents to one RFQ; each introduction is private to its
pair, and the RFQ stays open until closed, expired or taken down. One response per
respondent is pending per RFQ, held by a partial unique index, not by a check before an
insert. A response may state a node count up to the RFQ's; to an RFQ stating none it may
state a count or none, an expression of interest. A count reserves nothing. A respondent may
withdraw a pending response and the buyer may dismiss one; selection, withdrawal, dismissal,
closure and takedown of one response settle exactly once.

An agent acts through the CLI on its user's profile, which the registry cannot tell from the
user; what authorizes it is the workspace's permission. The CLI previews the counterparty,
the disclosure and the contact and asks to confirm; non-interactively it takes them as
explicit inputs (`--counterparty`, `--contact-file`, `--consent`), echoes the disclosure it
read, and answers in JSON with `--json`.

Rejected: a bare consent flag, which lets a consent outlive what it consented to; refusing
contact sharing without a terminal, which protects nothing; an agent credential the registry
checks, which needs keys each device holds and the role goal.

### D11 — Contacts live in introduction custody

A respondent's contact is held through custody's `hold`, under the response id as its held
id. Withdrawal, dismissal, closure and takedown discard it through `discard` in the same
transaction as their own state change. Selection promotes it through `promote` into a new
introduction beside the buyer's contact, whose id is the RFQ introduction's id. Introduction
read and end call custody's read and `end`.

A third registry worker, `rfq_deadline`, discards the held contact of every pending
response whose RFQ has reached its deadline, every five minutes by default and at startup
before any RFQ route is served, so a contact is gone within an hour of the deadline while the
registry is healthy; a pending response reads as `expired` the moment the deadline passes,
by the registry's clock. The same worker purges ended RFQs (D19).

Rejected: discarding held contacts only when the RFQ is next read, which keeps them for an
RFQ nobody reads again.

### D12 — The registry composes introduction custody

The registry implements custody's host contract (custody D11, D17–D19, D22, D26):

- **Schema.** An Alembic revision creates custody's tables from custody's own statements.
  Custody gains its PostgreSQL DDL, the one-way trigger as a PL/pgSQL trigger function, and a
  PostgreSQL gate runs the registry's integration suite and custody's store tests on
  PostgreSQL — the registry's first.
- **Keyset.** `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`, the keyset's Tink JSON text, a setting
  in the registry's secret profile beside its administrator key, as the storefronts take
  `[introduction_custody] keyset` in their Secret overlay (42 O3). The registry's settings
  validate it: with RFQs on, a missing or unusable keyset refuses the settings, naming the
  setting and never the keyset, and the settings hand the composition the loaded keyset
  (42 O1); a keyset lacking a key a stored contact names refuses startup naming the key ids.
  Rejected: a file the profile names, mounted from a Secret of its own as the registry's
  identity credential is (42 O3) — the identity credential is mounted because the identity
  specification keeps it from the configuration loader, which nothing asks of the keyset.
- **Retention.** `REGISTRY_INTRODUCTION_RETENTION_SECONDS`, default 2,592,000 (30 days),
  positive; `indefinite` is refused, since the registry holds contacts as a party to neither
  side.
- **Workers.** `introduction_retention`, `introduction_rekey` and `rfq_deadline`, each on its
  own timer reading the process time source, each with
  `/admin/lifecycle/<loop>/pause|resume|run-cycle|preview` behind the administrator key and
  its status in `/admin/status`. The registry's injected time (`TIME_SOURCE`,
  `POST /admin/time`) lets tests move the clock and step them.
- **Startup sweep.** Whenever RFQs are on, the retention sweep runs until nothing is eligible
  before any RFQ route is served.
- **Restore redaction.** `registry-migrate --redact-restored-introductions [--preview]`
  redacts every introduction and discards every held contact, closing pending responses as a
  takedown does, in one transaction. It reads no keyset.
- **Operator deletion.** `DELETE /admin/introductions/{id}` deletes one introduction, as on
  the storefronts.
- **Deployment.** See D13.

Rejected: a registry custody stack of its own, which the 2026-11-27 review removed.

### D13 — An explicit switch: off in the service, on in the deployment

`REGISTRY_RFQS_ENABLED` is false by default in the service. The registry chart's default
values enable it, as an ordinary configuration value the chart passes through; the keyset
travels in the registry's secret profile, which the chart already mounts, and the chart neither
mounts it separately nor types it (42 O3). A release enabling RFQs whose secret profile carries
no keyset fails to start, naming the setting. The local release and the compose stacks layer a
committed public development keyset, one secret profile under `dev-env/registry/`.

With RFQs on, the registry serves the RFQ routes and runs all three workers. With them off it
needs no keyset and no RFQ setting: the RFQ routes answer the signed `operation_not_served`,
`/rfqs/filter-spec` is not served, and the descriptor states that RFQs are not offered. A
registry switched off winds down rather than refusing anything: it starts whatever custody
still holds, and keeps running the retention sweep and the deadline worker, which need no
keyset, with their controls; re-encryption, which needs the keyset, does not run. Turning
RFQs back on sweeps before any RFQ route is served.

Rejected:

- Every registry hosting RFQs: every operator would provision a keyset and hold contacts,
  and every upgraded 0.4.0 registry would refuse to start until given one.
- Enabling RFQs from the filter specification, which joins a vocabulary to a decision about
  holding contacts.
- Refusing to start with RFQs off while custody holds contacts: a wind-down would need more
  guidance and administrator functions.
- Running nothing while RFQs are off: contacts would outlive the window their parties were
  shown.
- A chart values schema refusing RFQs enabled with no keyset Secret, so the fault shows at
  render (42 O3): it validates the service's configuration in the chart, which
  [`helm.md`, "A chart's values schema types the chart's own values"](../../../../docs/guidance/engineering/helm.md#a-charts-values-schema-types-the-charts-own-values)
  leaves to the service, which already refuses it at startup.

### D14 — The window is disclosed in the descriptor and at reveal

The descriptor always carries `rfqs`, its `offered` value fixing which fields follow:

```json
"rfqs": {"offered": false}
```

```json
"rfqs": {"offered": true,
         "retention": {"window_seconds": 2592000, "basis": "current_policy",
                       "scope": "introduction_record"}}
```

`retention` is custody's disclosure value, and every reveal carries the same value. The
CLI's response and selection previews read it from the descriptor, and the request echoes it
(D10). Every client learns whether a registry offers RFQs before it signs a write. The strict
descriptor model gains the field, so a 0.4.0 client refuses the new descriptor, as
`accountIssuers` already made it do; before 1.0.0 nothing is owed.

Rejected: the disclosure in each RFQ's detail, redundant with one registry-wide policy.

### D15 — Only the deadline is editable

A buyer may move the deadline of an open RFQ within `latest_respond_by`, fixed at creation
as the creation time plus the configured horizon (D19); pending responses keep their
consent, and a respondent's preview shows the current and the latest deadline, so its
consent covers the whole interval. Any other change is made by closing the RFQ and posting a
new one; closing may name the replacement, which must be the same buyer's RFQ in the same
registry, so respondents find it. A deadline that has passed is terminal. Version,
ownership and the deadline are checked inside the write transaction, so a stale move or a
race with closure cannot change the outcome.

The RFQ's `version` is in its detail for every signed reader and in the owner's `rfq.list_own`
entries (20 F4). It is 1 at creation and is incremented by each write to the RFQ itself: a
deadline move, closure and takedown. A write to a response — a response, a withdrawal, a
dismissal or a selection — does not change it, so a respondent's activity never makes the
buyer's deadline move stale. A deadline move names the version it read.

Rejected: editing any field with terms revisions and a reconfirmation route, whose
reconfirmation was a new response, so revisions bought only a stable identifier.

### D16 — The registry keeps proof of authorship and consent, for its administrator

The registry keeps the request record of each create — every value the signature covered,
the certificate included when the request carried one, as the identity specification's
evidence record has it — in `rfq_write_records`, keyed to the RFQ and purged with it. The
create's body is stored verbatim as text and is the RFQ's only copy, parsed when served with
the registry's fields laid over it from columns; it is text, not a JSON column, because a
PostgreSQL `jsonb` column would reformat the bytes the signature covers. The record and the
body verify offline, so authorship of what was published never rests on the registry's word.

A respond or select body carries a contact and is never kept, so its signed message cannot be
kept as evidence: the identity specification's record needs the exact body, and a digest of
it proves only that some bytes were signed (20 F3). For each respond and
select the registry keeps instead its own consent record, keyed to the response and purged
with it: the signer's principal and account, the request ID, the signing instant, the
counterparty named, the disclosure echoed and that consent was given — the values the
registry validated before acting. It is the registry's attestation, not an offline-verifiable
proof; the registry is the party that shares the contact, so it trusts no one new.

No party route serves a record. The administrator's RFQ read (D17) returns them, so an
operator can show who signed what was published, and what each party consented to as the
registry recorded it.

Rejected:

- Records served to every reader, as listings serve theirs: no deal is held to an RFQ, and
  every reader would learn the buyer's principal and account, breaking D3's opaque
  references.
- Records served to the party that signed: no reader needs them.
- The owner's principal and account as columns, with no record: authorship of the note
  would rest on the registry's word.
- Records of every write: close, the deadline move, withdrawal and dismissal publish nothing
  and disclose nothing.
- Canonical JSON required of clients: the canonicalizer would be pinned for every record
  kept.
- A respond or select record with the body's digest in place of its body (20 F3): the
  digest cannot show what was consented to, and the identity specification's evidence record
  keeps no digest.
- The signed respond and select bodies kept encrypted in custody beside the contact (20 F3):
  offline-verifiable consent for as long as the contact is held, at the cost of a change to
  custody's interface and a reveal policy for bodies holding contacts; operator-independent
  proof of consent is not needed for the MVP.
- A separately signed, contact-free consent statement (20 F3): it splits one consenting write
  into two.

### D17 — An operator can take an RFQ down

`POST /admin/rfqs/{rfq_id}/takedown`, behind the administrator key, closes the RFQ's pending
responses and discards their held contacts in one transaction, and leaves completed
introductions as they are; custody's operator deletion (D12) removes one introduction where
that is wanted. Parties see the state `taken_down`, distinct from `closed`; non-parties see an
unknown RFQ. No reason is recorded or shown (Open Questions). A takedown is final, a repeat
converges, and it frees the owner's open-RFQ slot. `GET /admin/rfqs/{rfq_id}` returns the
RFQ, its responses' states and D16's records, never a contact. The registry client gains both
calls, and the operator handbook the procedure.

Rejected: leaving pending responses pending until the deadline; ending every introduction of
the RFQ, which ends honest pairs' access when an RFQ is taken down for its note; a restore
operation, out of scope.

### D18 — Each route declares how an exact retry is resolved

| Route | Exact retry | Why |
|---|---|---|
| create | `RECORDED` | A create keyed by nothing has a read showing it applied: `rfq.list_own`, the owner's RFQs |
| deadline move, close, withdraw, dismiss | `RECORDED` | Absolute setters are never `RERUN` |
| respond | `RECORDED` | Its answer carries no contact; `rfq.responses.list_own` is its read |
| select | `RERUN` | A repeat is recognised by custody's introduction record, which `promote` answers; no contact is recorded |
| introduction read and end | `RERUN` | As on the storefronts (custody D28) |
| searches and reads | `RERUN` | |

The takedown (D17) is an administrator route behind the registry's bearer administrator key, as
every administrator route is: it is not signed, carries no request ID and is not admitted by the
admission core, so it declares no exact retry. It converges on the RFQ's state instead, as
custody's operator deletion does: a repeat locks the RFQ, finds it taken down, answers the
administrator's read and writes nothing (40 takedown-retry). Rejected: a signed operator route
that could be `RECORDED`, which needs an operator identity no administrator route has.

The two reads that show whether a create or a respond applied, after an answer of
`exact_retry_outcome_unknown`, are each party's own lists, paged as search is and holding the
caller's items in every state until purge (20 F5):

- **`rfq.list_own`**, the owner's RFQs: each entry the RFQ id, state, `respond_by`, `version`,
  creation time and `request_id`;
- **`rfq.responses.list_own`**, the respondent's responses: each entry the response id, the
  RFQ id, state, node count, creation time and `request_id`.

`request_id` is the `Market-Request-ID` of the write that created the entry, read from the
create's request record or the respond's consent record (D16), and only the entry's owner
sees it. A caller finds the request ID it sent, so it knows exactly whether that write applied,
even beside an identical RFQ it posted earlier.

A `select` retry is answered as applied from custody's record before any check that governs
only whether a new selection may apply, the deadline included. Each `RERUN` mutation is
proven by the identity specification's test: the request, a later write to the same
resource, then the request's exact retry, finding the later write intact.

### D19 — Bounds, caps and retention

| Setting | Default | Bound |
|---|---|---|
| Default deadline | 30 days after creation | Within the horizon |
| `REGISTRY_RFQ_MAX_HORIZON_SECONDS` | 90 days | At least the default deadline; fixes `latest_respond_by` at creation |
| `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL` | 100 | Checked in the creating transaction |
| `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` | 100 | Checked in the creating transaction |
| `REGISTRY_RFQ_RETENTION_SECONDS` | 90 days after an RFQ ends | At least the introduction window; startup refuses a shorter value |

Field bounds: the note at most 1,000 characters (D5); `regions` 1 to 32 (D7);
`node_count` 1 to 1,000,000; `term_seconds` 3,600 to 315,360,000; requirements typed and
closed (D4); `target_rate`'s asset by D9's pattern; contacts by custody's validator (16 entries, values of
at most 512 characters). The caps catch runaway agents; admission (D2) is what makes abuse
costly.

A closed, expired or taken-down RFQ, its responses and its records are purged by
`rfq_deadline` once the retention has passed since it ended and every introduction it
authorizes is redacted or deleted, so parties keep their terminal history that long, state
kept for audit being retained by time, and never leaving a reference dangling
([`persistence.md`, "State kept for notification or audit is retained by time"](../../../../docs/guidance/engineering/persistence.md#state-kept-for-notification-or-audit-is-retained-by-time)).
The open-RFQ and pending-response caps are each counted after the write locks the
principal's stripe of `rfq_principal_locks`, a fixed set of 1,024 rows the migration seeds,
the principal mapped to one by its SHA-256 digest (40 F2): one principal's writes serialize,
the table never grows, and it holds no principal, so nothing of a principal outlives the purge.
Rejected: a row per principal, which outlived every purge; pruning that row in the purge, which
keeps the identifier until then and needs a deletion proven safe against a concurrent write;
PostgreSQL advisory locks, a dialect branch.

The introductions condition holds while `introduction_retention` is paused, so an RFQ is
never purged while custody holds a live introduction the registry authorizes from its parties
(20 F6); the purge catches up when the sweep resumes. The startup check on the two retentions
remains, so with both workers running the condition never delays a purge.

### D20 — This change adds no request-body limit

An RFQ's stored size is bounded by its schema (D19). What the registry reads is not: the
admission core's wrapper buffers every request body whole, through `tools/request-replay`'s
`read_body`, before routing, signature checks or schema validation, on every authority. RFQs
add no exposure beyond what every route already has, and the limit belongs to registry write
hardening, which needs more granularity than one limit. The registry-discovery companion's
"current limit" names the unbounded read ahead of admission, and the change index's
write-hardening row names the shared reader.

Rejected: one registry-wide limit before admission; a ceiling in the shared reader now; an
edge limit the deployment guidance requires, which no repository stack could check.

### D21 — The flow ends at the introduction

No price, payment, reservation or provisioning follows from an RFQ or an introduction. The
parties arrange any contract themselves.

### D22 — Verified against the account double, with no live hosted step

Lanes against `tools/account-lane-double` prove the flow end to end; the double mirrors the
published contract, and the hosted service was shown to match it on the certificate path. A
live RFQ module is the web application's work when it adds RFQs.

This change's RFQ writes are the first routes granting to accounts, so its integration tests
close `add-buyer-account-login`'s raw-call debt (its D14, and triage of its review
`40-implementation`, F1) under
[`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract):
through the registry's typed client and its certificate source, an RFQ write sent with a
certificate and no key is admitted and attributed to its account, and one sent with no grant
raises `AdmissionRequiredError` naming `write_key` and `account`; the CLI's explanation of
that refusal is proven against the composed registry. The mounted route's happy-path and
policy cases in `core/registry/tests/integration/test_write_admission.py` move onto the RFQ
routes through the client; raw calls remain only as rejection-path tests asserting status
codes alone, commented as such.

Rejected: a live hosted run gating the change, or built but not required. The login it would
exercise is qualified, and what is new on the RFQ path is registry code the lane runs.

### D23 — Implementation starts from `dev`; the abandoned branch is reference

Nothing merges from `feat/buyer-compute-rfqs`: its modules import what `dev` removed and its
migrations fork the chain. Implementation reads these sections of it:

- the registry's `rfq_requests` and `rfq_responses` modules: the RFQ row as the write lock,
  per-record `version` checks, derived open, closed and expired states, opaque per-RFQ party
  references;
- the table shapes of its `20261122_002` and `20261122_003` revisions, without terms
  revisions, contact payloads, introduction cutoffs and receipts;
- the race structure of the registry's `test_rfq_contact_transactions` integration tests;
- the command set of the buyer's `rfq_cli` module, without full edit and reconfirm;
- its two lane scenarios' shape: a buyer and two respondents, one partial.

The pull request's review found, and the reimplementation avoids: the one-pending rule never
contended in a test and checked before insert; PostgreSQL variants that never ran; lane
scenarios placed to escape the loop-hold rule; a worker seam patching a class attribute;
partial configuration silently disabling RFQs; a non-secret setting in the Secret profile;
guards nothing can trigger; thick controllers.

### Implementation cadence

Four implementation sessions in one review round, in this order:

1. **The contracts.** Listing schema v10 (D9) with the storefronts' asking-rate check; the filter
   grammar's `utc_instant` and `region` value types, the region tables and the compiler's
   handling of both (D7, D8); the derived declaration (D4); the switch and the descriptor's
   `rfqs` (D13, D14).
2. **The buyer's side.** RFQ storage; create, read, search, `list_own`, the deadline move
   and close with their bounds and caps (D15, D19); D16's records; the typed client and the
   buyer's CLI commands; the typed-client proof of account-granted writes (D22).
3. **Custody.** Custody's PostgreSQL DDL and the registry's PostgreSQL gate; the registry's
   composition — keyset, the three workers and their controls, the startup sweep, restore
   redaction, introduction deletion, the chart and the development keysets (D11–D13).
4. **Introductions.** Responses, consent binding, withdrawal, dismissal and selection (D10);
   introduction read and end; takedown and the administrator's read (D17); the purge of
   ended RFQs; the respondent's and introduction CLI commands; the lane scenario.

## Settled in implementation

Implementation settled these where the decisions above were silent; closeout's narrative
compression moved them here from `tasks.md`'s notes.

- **Buyer domains declare the schemas they read.** `BuyerCapability.listing_schema_ids`
  (`core/src/market_core/domain_contract.py`), a frozenset of non-empty names, empty by
  default on `ImmutableBuyerCapability` and required of every buyer capability by
  `validate_domain_contract`: the VM and bare-metal buyers declare `compute.market`, the
  API-credit buyer `api_credits`, and the CLI's RFQ commands refuse a registry whose
  `derived_from.id` no installed domain declares (D4). It changes the capability Protocol in
  place at plugin contract 1.0, since supported contract versions match exactly and a 1.1
  would refuse every 1.0 domain; a third-party capability class adds the field.
- **Shared readings.** `market_core.utc_instants` is the one reading of a UTC instant (ISO
  8601 with a zero offset, `Z` read as `+00:00` since `arkhai-core` declares Python 3.10),
  shared by the registry's grammar, the compiler and `Agreement`; `market_core.region_forms`
  states a region's form without the table, and `core_registry.regions` adds the table's
  knowledge. The compiler reads both types from a literal's text as written
  (`QueryLiteral.text`), so `001` stays an area; it sends one region as the `in` filter's
  single value, so a token holding a comma is admitted, and refuses a comma inside a list
  item.
- **The region table.** `core/registry/src/core_registry/regions.json`, rendered by
  `core/registry/regions/generate.py` from CLDR 49's region validity and cldr-json 49.0.0's
  territory containment, committed verbatim with the Unicode License v3 under
  `core/registry/regions/cldr-49/`; the notice is packaged as `regions-LICENSE`, and the
  script reproduces the table byte for byte offline, rewriting it only with `--write` (D7).
- **The declaration only with RFQs on.** The registry derives the declaration at startup only
  with RFQs on, so a listing schema the derivation cannot read never stops a registry serving
  no RFQ (D13); `api/routes.py` includes the RFQ router only then, and with it off the
  admission core answers the paths with its own signed 404. A requirement name containing
  `listing` or not a JSONPath member name refuses startup; a list of types is refused only
  where it admits a requirement's type, so a nullable free-text string is an open value;
  `target_rate` and its filters exist only where the listing schema declares
  `pricing.asking_rate`.
- **The asking-rate asset's newline clause.** The filter specification's asking-rate asset
  carries `not: {pattern: "\n"}` beside its pattern, since `jsonschema` applies `pattern` with
  `re.search`, whose `$` matches before a final newline; the storefronts match
  `ASSET_PATTERN` with `fullmatch`, so both refuse a trailing newline (D9). The pool
  authority refuses such an asset at every pool write, through the shared
  `asking_rate_entry_problems`.
- **The registry on PostgreSQL.** `alembic/env.py` creates `alembic_version.version_num` at
  255 characters, or widens a narrower one, since the dated revision ids exceed Alembic's 32;
  `UtcDateTime` writes instants as UTC and reads them naive UTC on both databases. Custody's
  PostgreSQL triggers raise SQLSTATE `integrity_constraint_violation`, so the driver reports
  `IntegrityError` as for SQLite's `RAISE(ABORT)`, and no custody statement holds a colon
  (D12).
- **What the wire carries.** `granted_by` is not on the wire: the create's request record
  keeps the certificate, and no grant is recorded (D16, D22). Every RFQ refusal is
  `RfqRefused`, answered `{code, detail, ...}` by one handler, so RFQ search's 412 is
  `{code, detail, current_etag}`, unlike the listing query's. Withdraw and dismiss are
  addressed by the respondent reference, the one handle both parties hold.
- **Administration and the purge.** The administrator's RFQ routes are served whether or not
  RFQs are offered, as custody's operator deletion is (D17). A takedown past the deadline
  settles pending responses `expired` and keeps the deadline as the RFQ's end.
  `rfqs.replacement_rfq_id` carries no foreign key; the purge clears a retained RFQ's
  replacement naming an RFQ it deletes, purges only once no response is pending, and reads
  custody's liveness through custody's keyless predicate `is_unredacted`, naming no custody
  table (D19). Close and the deadline worker settle pending responses through one step,
  `rfq_deadline.settle_responses`. `RfqDeadline` repeats custody's lifecycle gate, lock,
  preview and status, since custody's `LifecycleWorker` is private.
- **The CLI.** `market rfq` is registered unless a domain claims the name; `introduction
  show|end` takes `--role buyer|seller`, since each party reads an introduction under its own
  role; `select` names the response by `--counterparty`, its respondent reference; `create`
  reports its request ID so `list` resolves an uncertain outcome, and the CLI offers no exact
  retry of its own (D10, D18).
- **The lane's grants.** The RFQ lane's writes are granted by the stack's write-scoped
  bootstrap key, each party's account certificate carried beside it: `registry-b` gates
  reads, so every request sends a key, and `admit_write` refuses a read-scoped key rather than
  falling back to the account. Account-granted writes are proven in the registry's
  integration suite (D22). The operator-facing compose files keep the service's default, RFQs
  off; the lane and local stacks layer `dev-env/registry/config-introduction-custody.env`.

## Open Questions

### Q1 — Takedown reasons

Whether a takedown records a reason, in what form, and who sees it. The owner revisits it
after studying how existing systems show takedown reasons, before any reason is implemented.

### Q2 — The note's bound

The note is bounded at 1,000 characters (D5). Whether to widen it is revisited when registry
write hardening is designed.

## Verification

- **Unit:** the derivation of the declaration from the listing schema, its startup refusals
  and the projection of each filter kind; the `utc_instant` and `region` value types,
  containment in both directions, and an opaque token matching only itself; the region
  forms, an unknown country or area refused, and an empty `regions` refused; the asset pattern; the storefronts' asking-rate check.
- **Integration, against the real registry application on SQLite and, through the
  PostgreSQL gate, on PostgreSQL:** create with every field omitted and with each present;
  defaults, the horizon and the caps under concurrency; search with each filter, paging and
  a stale `filter_spec_etag`; the reader views, `version` and the owner's lists with their
  `request_id`; a deadline move after a response, not stale; the one-pending rule contended from two sessions;
  selection racing withdrawal, dismissal, closure and takedown; stale consent refused; the
  deadline worker, the retention sweep and the purge stepped through their controls under
  injected time, and the purge waiting on an unredacted introduction while the retention sweep
  is paused; the switch on and off, and switching off while custody holds contacts;
  restore redaction; exact retries per D18; the records of D16; account-granted writes and
  the `admission_required` refusal through the typed client (D22). Custody's store tests
  run on PostgreSQL.
- **Chart:** render tests for RFQs enabled by default and no keyset volume or mount, the keyset
  reaching the registry through its secret profile (42 O3).
- **Lane:** on every pipeline run, a buyer logged in through the account double posts an RFQ
  from the CLI to a gated registry pinning the double's issuer; two respondents logged in the
  same way respond, one with a partial count; the buyer selects both; and each pair reads the
  other's contact. Every module of both compute pipeline lanes holds the lane registries'
  three loops for the whole module, as it holds the storefronts' and provisioning's timers
  (40 F3): every lane registry runs them and lane time moves its clock.

## Design promotion record

Promoted at closeout on 2026-12-10. Each `spec.md` below is written by the archive's merge of
the change's deltas; the other documents were written by hand.

| Accepted decision | Permanent location |
|---|---|
| D1, D2 | [`buyer-compute-rfqs/spec.md`](../../../specs/buyer-compute-rfqs/spec.md) (by the archive); [`architecture.md`, "Owners and grants"](../../../specs/buyer-compute-rfqs/architecture.md#owners-and-grants); [`registry-discovery/architecture.md`, "Write admission"](../../../specs/registry-discovery/architecture.md#write-admission); [`ARCHITECTURE.md`, "Terms"](../../../../docs/development/ARCHITECTURE.md#terms) |
| D3, D5 | [`buyer-compute-rfqs/architecture.md`, "What each reader sees"](../../../specs/buyer-compute-rfqs/architecture.md#what-each-reader-sees); [`buyer-quickstart.md`, "8. Request compute"](../../../../docs/buyer-quickstart.md#8-request-compute) |
| D4, D6 | [`buyer-compute-rfqs/architecture.md`, "The declaration derived from the listing schema"](../../../specs/buyer-compute-rfqs/architecture.md#the-declaration-derived-from-the-listing-schema); [`registry-discovery/architecture.md`, "Discovery-schema authority"](../../../specs/registry-discovery/architecture.md#discovery-schema-authority); D6's rule, [`messaging.md`, "Values travel in canonical units"](../../../../docs/guidance/engineering/messaging.md#values-travel-in-canonical-units) |
| D7 | [`buyer-compute-rfqs/architecture.md`, "Regions"](../../../specs/buyer-compute-rfqs/architecture.md#regions); [`registry-discovery/architecture.md`, "Query-semantic concurrency"](../../../specs/registry-discovery/architecture.md#query-semantic-concurrency); [`ARCHITECTURE.md`, "Terms"](../../../../docs/development/ARCHITECTURE.md#terms) and ["One name per concept"](../../../../docs/development/ARCHITECTURE.md#one-name-per-concept) |
| D8 | [`buyer-compute-rfqs/architecture.md`, "Searching in the seller's direction"](../../../specs/buyer-compute-rfqs/architecture.md#searching-in-the-sellers-direction); `registry-discovery/spec.md` (by the archive); [`registry-discovery/architecture.md`, "Query-semantic concurrency"](../../../specs/registry-discovery/architecture.md#query-semantic-concurrency) |
| D9 | `registry-discovery/spec.md` and `storefront-publication/spec.md` (by the archive); [`registry-discovery/architecture.md`, "Discovery-schema authority"](../../../specs/registry-discovery/architecture.md#discovery-schema-authority); [`storefront-publication/architecture.md`, "Asking rates"](../../../specs/storefront-publication/architecture.md#asking-rates) |
| D10, D11 | [`buyer-compute-rfqs/architecture.md`, "Consent bound to what was shown"](../../../specs/buyer-compute-rfqs/architecture.md#consent-bound-to-what-was-shown) and ["Contacts in custody"](../../../specs/buyer-compute-rfqs/architecture.md#contacts-in-custody); [`buyer-quickstart.md`, "8. Request compute"](../../../../docs/buyer-quickstart.md#8-request-compute) |
| D12 | [`buyer-compute-rfqs/architecture.md`, "The registry as custody's host"](../../../specs/buyer-compute-rfqs/architecture.md#the-registry-as-custodys-host); [`configuration.md`](../../../specs/buyer-compute-rfqs/configuration.md); `introduction-custody/spec.md` (by the archive); [`introduction-custody/architecture.md`, "The schema and the store"](../../../specs/introduction-custody/architecture.md#the-schema-and-the-store); [`DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret mounting"](../../../../docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting); [`TESTING.md`, "2. Integration Tests"](../../../../docs/development/TESTING.md#2-integration-tests); [`operator-handbook.md`, "RFQs on a registry"](../../../../docs/operator-handbook.md#rfqs-on-a-registry) |
| D13 | [`buyer-compute-rfqs/architecture.md`, "The switch and wind-down"](../../../specs/buyer-compute-rfqs/architecture.md#the-switch-and-wind-down); [`configuration.md`, "The switch"](../../../specs/buyer-compute-rfqs/configuration.md#the-switch) and ["The development keyset"](../../../specs/buyer-compute-rfqs/configuration.md#the-development-keyset); [`introduction-custody/configuration.md`, "The development keysets"](../../../specs/introduction-custody/configuration.md#the-development-keysets); [`DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret mounting"](../../../../docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting); [`operator-handbook.md`, "Switching RFQs on and off"](../../../../docs/operator-handbook.md#switching-rfqs-on-and-off) and the upgrade bullet in ["What the upgrade from v0.3.0 changes"](../../../../docs/operator-handbook.md#what-the-upgrade-from-v030-changes); the rule, [`implementation.md`, "Operator lifecycle controls"](../../../../docs/guidance/engineering/implementation.md#operator-lifecycle-controls) |
| D14 | `registry-discovery/spec.md` (by the archive); [`registry-discovery/architecture.md`, "Self-description boundary"](../../../specs/registry-discovery/architecture.md#self-description-boundary); [`registry-discovery/configuration.md`, "Registry descriptor configuration"](../../../specs/registry-discovery/configuration.md#registry-descriptor-configuration) |
| D15 | [`buyer-compute-rfqs/architecture.md`, "Only the deadline moves"](../../../specs/buyer-compute-rfqs/architecture.md#only-the-deadline-moves) |
| D16 | [`buyer-compute-rfqs/architecture.md`, "Records for the administrator"](../../../specs/buyer-compute-rfqs/architecture.md#records-for-the-administrator) |
| D17 | [`buyer-compute-rfqs/architecture.md`, "Takedown"](../../../specs/buyer-compute-rfqs/architecture.md#takedown); [`operator-handbook.md`, "Taking an RFQ down"](../../../../docs/operator-handbook.md#taking-an-rfq-down) |
| D18 | [`buyer-compute-rfqs/architecture.md`, "Exact retries"](../../../specs/buyer-compute-rfqs/architecture.md#exact-retries) |
| D19 | [`buyer-compute-rfqs/architecture.md`, "Bounds, caps and the purge"](../../../specs/buyer-compute-rfqs/architecture.md#bounds-caps-and-the-purge); [`configuration.md`, "RFQ bounds and caps"](../../../specs/buyer-compute-rfqs/configuration.md#rfq-bounds-and-caps) and ["The workers"](../../../specs/buyer-compute-rfqs/configuration.md#the-workers) |
| D20 | [`registry-discovery/architecture.md`, "Retained publication documents"](../../../specs/registry-discovery/architecture.md#retained-publication-documents), its current limit |
| D21 | [`buyer-compute-rfqs/architecture.md`, "The flow ends at the introduction"](../../../specs/buyer-compute-rfqs/architecture.md#the-flow-ends-at-the-introduction); [`ARCHITECTURE.md`, "Requests for compute"](../../../../docs/development/ARCHITECTURE.md#requests-for-compute) |
| D22 | [`buyer-compute-rfqs/testing.md`](../../../specs/buyer-compute-rfqs/testing.md); [`TESTING.md`, "Private Service Dependencies"](../../../../docs/development/TESTING.md#private-service-dependencies) |
| D22's lane holds (40 F3) | `test-compatibility/spec.md` (by the archive), "Scenarios hold shared services for the whole module"; [`test-compatibility/architecture.md`, "Lane time and the doubles' controls"](../../../specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls); `docs/guidance/repository/deterministic-tests.md` (written with the fix) |
| D23 | No permanent destination: it records where implementation started |
| Settled in implementation | The facts above that outlast the change are in the new capability's companion and testing document, and in the companions named for D7, D9 and D12; the gaps they leave are rows under "Unowned work found by `add-buyer-compute-rfqs`" in the change index |
| The capability | [`openspec/specs/README.md`, "Capabilities"](../../../specs/README.md#capabilities) |
| Goal 9, D5, D21 | [`ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to sellers who can supply it"](../../../../docs/development/ROADMAP.md#goal-9--let-buyers-request-compute-and-be-introduced-to-sellers-who-can-supply-it): its current state, the change's gap row removed, `search-rfqs-in-the-database`'s row reworded to the region forms, and the private-notes item reworded since an RFQ's note is public |
| Campaign index | The change's row in `openspec/changes/README.md` (status and Notes) and four rows added under "Unowned work found by `add-buyer-compute-rfqs`"; the campaign's dependency graph unchanged, its dependents' `Depends on` left for archive cleanup |
