# Add buyer compute RFQs

## Why

A buyer who needs a block of compute for a term can search advertised supply, but cannot
publish the requirement so that sellers can respond. For example, a buyer may need 100
eight-GPU nodes for six months and welcome introductions to more than one provider.

An implementation of an earlier design of this change exists on an abandoned branch,
`feat/buyer-compute-rfqs` (pull request #401). Its review on 2026-11-27 replaced that
design: buyers sign RFQ operations with their own marketplace principal rather than
through a delegated account authority, contact custody is shared with the
contact-exchange mechanism rather than duplicated, and the request is structured. This
change is implemented from `dev` and reads that branch only for reference (design D23).

## What Changes

- **A buyer publishes structured compute demand in the registry.** An RFQ states its need
  in the listing's own vocabulary, through a declaration the registry derives at startup
  from the listing schema it loads, plus the demand's own fields: node count, regions,
  start window, term, a target rate and a response deadline. Every field is optional
  (design D4, D6).
- **An RFQ may carry a short note**, shown in its detail and never in a list or a filter
  (D5).
- **Callers sign RFQ operations with their own marketplace principal**, which owns its
  RFQs and responses (D1).
- **RFQ writes are the registry's first writes granted to an authenticated account**, as
  well as to a write key, so a buyer or seller who logged in writes without an operator's
  key (D2).
- **RFQs are read as listings are**: signed reads from any self-generated key. Search
  results omit the note and every party reference (D3).
- **Region has one name.** A region is a country, a UN M49 area or an opaque region token,
  such as a provider's own region name; RFQs carry a list of them, countries and areas
  matching by containment and a token only itself (D7).
- **Sellers search RFQs in their own direction**, with range filters for every numeric
  requirement, a target-rate floor, a start-date filter and two new filter value types,
  `utc_instant` and `region` (D8).
- **The listing schema moves to version 10**: every asset is bounded to a code's form,
  storefronts check that before publishing, and listings gain an `sla_min` filter (D9).
- **Any principal other than the buyer may respond**, with a partial or no node count.
  Each party consents to share a chosen contact, bound to the counterparty and the
  retention disclosure it was shown; the buyer may select several respondents, and only a
  selected pair reads each other's contact (D10).
- **Contacts are held by introduction custody**, which the registry now composes: its
  PostgreSQL dialect, the keyset, the retention, re-encryption and deadline workers with
  their controls, restore redaction and the disclosure in the descriptor (D11, D12, D14).
- **RFQs are switched on explicitly**: off by default in the service, on by default in the
  chart. A registry switched off winds down and never refuses to start (D13).
- **Only the deadline is editable**; any other change is close and repost (D15).
- **The registry keeps proof of authorship, and its own record of consent,** for its
  administrator (D16), and
  **an operator can take an RFQ down** (D17).
- **Each route declares its exact retry** (D18); **records are bounded and capped, and
  ended RFQs are purged** after a retention (D19). This change adds no request-body limit
  (D20).
- **The marketplace flow ends at the introduction.** The parties arrange any contract
  themselves (D21).
- **The account-granted write is proven through the typed client**, closing
  `add-buyer-account-login`'s raw-call debt (D22).

## Capabilities

### New Capabilities

- `buyer-compute-rfqs`: compute requests, their declaration and search, responses,
  consent, introductions, takedown, and the registry's composition of introduction
  custody.

### Modified Capabilities

- `registry-discovery`: listing schema version 10 (bounded assets, `sla_min`), the filter
  grammar's `utc_instant` and `region` value types and their compilation, and the
  descriptor's statement of RFQ support.
- `introduction-custody`: its PostgreSQL dialect.
- `storefront-publication`: storefronts refuse to publish an asset the registry would
  refuse.

`contact-exchange-settlement` and `marketplace-identity` are unchanged.

## Dependencies and Related Changes

- Builds on `add-buyer-account-login`, `unify-introduction-custody`,
  `redesign-authenticated-requests` and `qualify-account-login-against-the-hosted-service`,
  all landed on `dev`.
- `search-rfqs-in-the-database` follows it: it moves RFQ search into the database and
  gives a listing's `region` a region code's value.
- `rotate-registry-account-principals` follows it: until then a principal owns its RFQs,
  and a changed key cannot carry them.
- Registry write hardening, an unowned gap, owns a request-body limit (D20) and revisits
  the note's bound.
- Unsigned public reads of listings and RFQs, and city and cloud-region geography with
  matching across several known region formats, are recorded as unowned gaps.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [x] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: principal ownership to the new `buyer-compute-rfqs` specification and
  `docs/development/ARCHITECTURE.md`.
- D2: account-granted RFQ writes and their roles to `buyer-compute-rfqs`.
- D3: signed reads and what each reader sees to `buyer-compute-rfqs` and
  `docs/buyer-quickstart.md`.
- D4: the derived declaration to `buyer-compute-rfqs` and the `registry-discovery`
  companion, and the term RFQ to `docs/development/ARCHITECTURE.md`.
- D5: the note to `buyer-compute-rfqs`.
- D6: the RFQ's terms to `buyer-compute-rfqs`; canonical units on the wire, display units
  in clients, to `docs/guidance/engineering/messaging.md`.
- D7: the region concept and its code forms to `buyer-compute-rfqs`, `registry-discovery`
  and `docs/development/ARCHITECTURE.md`.
- D8: RFQ filters to `buyer-compute-rfqs`; the `utc_instant` and `region` value types to
  `registry-discovery`.
- D9: listing schema v10 to `registry-discovery` and the storefronts' check to
  `storefront-publication`.
- D10: consent binding and introductions to `buyer-compute-rfqs` and
  `docs/buyer-quickstart.md`.
- D11: contacts held in custody and the deadline worker to `buyer-compute-rfqs`.
- D12: the registry's custody composition to `buyer-compute-rfqs`, the PostgreSQL dialect
  to `introduction-custody`, the settings to `registry-discovery`'s configuration and
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, and its procedures to
  `docs/operator-handbook.md`.
- D13: the switch to `buyer-compute-rfqs`, `registry-discovery`'s configuration and
  `docs/development/DEPLOYMENT_AND_CONFIG.md`; a subsystem switched off winds down rather
  than refusing to start, to `docs/guidance/engineering/implementation.md`, "Operator
  lifecycle controls".
- D14: the descriptor's `rfqs` to `registry-discovery` and `buyer-compute-rfqs`.
- D15: deadline-only edits to `buyer-compute-rfqs`.
- D16: request records for the administrator to `buyer-compute-rfqs`.
- D17: takedown to `buyer-compute-rfqs` and `docs/operator-handbook.md`.
- D18: each route's exact retry to `buyer-compute-rfqs`.
- D19: bounds, caps and retention to `buyer-compute-rfqs` and `registry-discovery`'s
  configuration.
- D20: the unbounded body read ahead of admission to the `registry-discovery` companion's
  current limits.
- D21: the flow ending at the introduction to `buyer-compute-rfqs` and
  `docs/development/ROADMAP.md`, Goal 9.
- D22: the RFQ lane to `docs/development/TESTING.md`, and the typed-client proof of
  account-granted writes to `buyer-compute-rfqs`'s testing guidance.
- D23: no permanent destination — it records where implementation starts.
- The capability is indexed in `openspec/specs/README.md`, and its terms (RFQ, respondent,
  buyer reference, region) go to `docs/development/ARCHITECTURE.md`, "Shared vocabulary
  and identities".
