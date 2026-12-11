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
- **The listing schema moves to version 10**: the asking-rate asset is bounded to a code's
  form, storefronts check that before publishing, and listings gain an `sla_min` filter
  (D9). Settlement mechanisms' assets, in option prices and rate structures, keep their own
  form, such as `USD/6`.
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

- `registry-discovery`: listing schema version 10 (a bounded asking-rate asset, `sla_min`), the filter
  grammar's `utc_instant` and `region` value types and their compilation, and the
  descriptor's statement of RFQ support.
- `introduction-custody`: its PostgreSQL dialect.
- `storefront-publication`: storefronts refuse to publish an asking-rate asset the
  registry would refuse.
- `test-compatibility`: every module of a compute pipeline lane holds the lifecycle loops
  of the lane's registries, as it holds the storefronts' and provisioning's timers.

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

## New paths

The paths this change creates, beside the new capability's `architecture.md`, `configuration.md`
and `testing.md` in its specification directory and the lane scenario `test_buyer_rfq.py` in the
VM lane's scenarios:

- `core/registry/src/core_registry/rfq_declaration.py`
- `core/registry/src/core_registry/rfqs.py`
- `core/registry/src/core_registry/rfq_records.py`
- `core/registry/src/core_registry/rfq_responses.py`
- `core/registry/src/core_registry/rfq_deadline.py`
- `core/registry/src/core_registry/custody.py`
- `core/registry/src/core_registry/api/rfq_routes.py`
- `core/registry/tests/unit/test_rfq_declaration.py`
- `core/registry/tests/integration/test_rfq_declaration.py`
- `core/registry/tests/integration/test_rfqs.py`
- `core/registry/tests/integration/test_rfq_custody.py`
- `core/registry/tests/integration/test_rfq_responses.py`
- `core/registry/tests/integration/test_rfq_takedown.py`
- `core/buyer/src/core_buyer/rfq_cli.py`
- `core/buyer/tests/unit/test_rfq_cli.py`
- `core/registry/tests/unit/test_rfq_lock_stripes.py`
- `dev-env/registry/config-introduction-custody.env`

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [x] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

The new capability's documents are `openspec/specs/buyer-compute-rfqs/spec.md` (by the
archive), `architecture.md`, `configuration.md` and `testing.md`; "the companion" below is
its `architecture.md`.

- D1: principal ownership to `buyer-compute-rfqs`' spec and companion, and to
  `docs/development/ARCHITECTURE.md`, "Terms".
- D2: account-granted RFQ writes and their roles to `buyer-compute-rfqs`' spec and
  companion, and `openspec/specs/registry-discovery/architecture.md`, "Write admission".
- D3: signed reads and what each reader sees to `buyer-compute-rfqs`' spec and companion,
  and `docs/buyer-quickstart.md`, a new "8. Request compute".
- D4: the derived declaration to `buyer-compute-rfqs`' spec and companion and
  `openspec/specs/registry-discovery/architecture.md`, "Discovery-schema authority"; the
  term RFQ to `docs/development/ARCHITECTURE.md`, "Terms".
- D5: the note to `buyer-compute-rfqs`' spec and companion.
- D6: the RFQ's terms to `buyer-compute-rfqs`' spec and companion; canonical units on the
  wire, display units in clients, to `docs/guidance/engineering/messaging.md`, a new
  "Values travel in canonical units".
- D7: the region concept and its forms to `buyer-compute-rfqs`' spec and companion,
  `openspec/specs/registry-discovery/architecture.md`, "Query-semantic concurrency", and
  `docs/development/ARCHITECTURE.md`, "Terms" and "One name per concept".
- D8: RFQ filters to `buyer-compute-rfqs`' spec and companion; the `utc_instant` and
  `region` value types to `registry-discovery`'s spec and
  `openspec/specs/registry-discovery/architecture.md`, "Query-semantic concurrency".
- D9: listing schema v10 to `registry-discovery`'s spec and
  `openspec/specs/registry-discovery/architecture.md`, "Discovery-schema authority"; the
  storefronts' asking-rate check to `storefront-publication`'s spec and
  `openspec/specs/storefront-publication/architecture.md`, "Asking rates".
- D10: consent binding and introductions to `buyer-compute-rfqs`' spec and companion, and
  `docs/buyer-quickstart.md`, "8. Request compute".
- D11: contacts held in custody and the deadline worker to `buyer-compute-rfqs`' spec and
  companion.
- D12: the registry's custody composition to `buyer-compute-rfqs`' spec, companion and
  `configuration.md`; the PostgreSQL dialect to `introduction-custody`'s spec and
  `openspec/specs/introduction-custody/architecture.md`, "The schema and the store"; the
  registry's settings and its keyset in the secret profile to `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Kubernetes: ConfigMap and Secret mounting"; the PostgreSQL gate to
  `docs/development/TESTING.md`, "2. Integration Tests"; its procedures to
  `docs/operator-handbook.md`, a new "RFQs on a registry".
- D13: the switch and wind-down to `buyer-compute-rfqs`' spec, companion and
  `configuration.md`, `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap
  and Secret mounting", and `docs/operator-handbook.md`, "RFQs on a registry"; the
  development keyset to `openspec/specs/introduction-custody/configuration.md`, "The
  development keysets"; a subsystem switched off winds down rather than refusing to start,
  to `docs/guidance/engineering/implementation.md`, "Operator lifecycle controls".
- D14: the descriptor's `rfqs` to `registry-discovery`'s spec,
  `openspec/specs/registry-discovery/architecture.md`, "Self-description boundary", and
  `openspec/specs/registry-discovery/configuration.md`, "Registry descriptor
  configuration".
- D15: deadline-only edits to `buyer-compute-rfqs`' spec and companion.
- D16: request and consent records for the administrator to `buyer-compute-rfqs`' spec and
  companion.
- D17: takedown to `buyer-compute-rfqs`' spec and companion and `docs/operator-handbook.md`,
  "RFQs on a registry".
- D18: each route's exact retry to `buyer-compute-rfqs`' spec and companion.
- D19: bounds, caps, retention and the purge to `buyer-compute-rfqs`' spec, companion and
  `configuration.md`.
- D20: the unbounded body read ahead of admission to
  `openspec/specs/registry-discovery/architecture.md`, "Retained publication documents", its
  current limit.
- D21: the flow ending at the introduction to `buyer-compute-rfqs`' spec and companion and
  `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to
  sellers who can supply it".
- D22: the RFQ lane to `docs/development/TESTING.md`, "Private Service Dependencies", and
  the typed-client proof of account-granted writes to `buyer-compute-rfqs`' `testing.md`;
  the lanes holding their registries' loops (40 F3) to `test-compatibility`'s spec, "Scenarios
  hold shared services for the whole module", by the archive, its companion's "Lane time
  and the doubles' controls", and `docs/guidance/repository/deterministic-tests.md`, written with the fix.
- D23: no permanent destination — it records where implementation starts.
- The capability is indexed in `openspec/specs/README.md`, "Capabilities", and the RFQ flow
  is a new "Requests for compute" under `docs/development/ARCHITECTURE.md`, "Major lifecycle
  flows".
