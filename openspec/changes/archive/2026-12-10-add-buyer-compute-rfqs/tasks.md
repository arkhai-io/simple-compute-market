# Tasks

Each section bumps the version of every package whose contents it changes, as
[`package-versions.md`, "A version changes when its contents change"](../../../../docs/guidance/repository/package-versions.md#a-version-changes-when-its-contents-change)
requires, refreshes the locks its dependency changes need (`make lock`, the
after-functional-change hook), and places the imports it adds at module level
([`dependencies-python.md`, "Imports go at module level"](../../../../docs/guidance/engineering/dependencies-python.md#imports-go-at-module-level)).
Route handlers stay thin, each delegating to a registry service module that holds the
rule ([`implementation.md`, "Thin controllers"](../../../../docs/guidance/engineering/implementation.md#thin-controllers)),
and every application-level case drives the composed registry through its typed client
([`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract)).
The abandoned branch `feat/buyer-compute-rfqs` is read only for the sections D23 names
(`git show origin/feat/buyer-compute-rfqs:<path>`); nothing is merged from it, and none of
the defects D23 lists may reappear.

## 1. Listing schema version 10: a bounded asking-rate asset, `sla_min`, and the storefronts' check

Replanned against the design settled after implementation's return (D9 bounds only the
asking-rate asset); tasks 1.1 and 1.3 were replaced, and the notes below record the return.

Delivers D9: a compute listing's asking-rate asset is bounded to a code's form at the
registry and before a storefront publishes, mechanism assets in rate structures and option
prices keep their form, and listings gain `sla_min` ("Listings can be searched by a minimum
SLA", the MODIFIED "The compute schema carries a listing's asking rate"; storefront
publication's "A storefront publishes only asking-rate assets the registry admits" and the
MODIFIED "A listing's asking rate is declared per shape"). Touches
`core/registry/src/core_registry/filter-spec.yaml`, the repository's one copy of the compute
filter specification (the registry image copies it, `core/registry/Dockerfile`),
`core/registry/tests/`, `kit/resource-pools-contracts`
(`market_resource_pools_contracts/asking_rates.py`, `__init__.py`), the storefronts'
asking-rate reading (`domains/vms/listings/src/arkhai_vms_listings/asking_rates.py`;
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/site_reading.py`), and their
tests.

- [x] 1.1 Move the compute filter specification to version 10: give `pricing.asking_rate.asset` the pattern `^[A-Za-z0-9:._-]{1,66}$` in `listing_shape`, leave each `pricing.rate_structure` entry's `asset` and `settlement_options[].price.asset` at version 9's `minLength: 1` (undoing the pattern section 1's work in progress put on them, and narrowing the version 10 comment it added to the asking-rate asset), add the additive `sla_min` range filter over `sla` (a lower bound, `alias_kind` per the grammar), bump `version` to 10, and update the test asserting version 9 (`core/registry/tests/unit/test_filter_spec.py`, `test_the_compute_listing_resource_requires_only_its_region`) (D9; the MODIFIED "The compute schema carries a listing's asking rate"). A retained listing stored under version 9 is still served unchanged. Verify with application-integration cases in `core/registry/tests/integration/test_listing_assets.py` through the typed client: an asking-rate asset `US dollars, negotiable` refused naming the field; a `0x`-address and a `USD` asking-rate asset accepted; a listing whose rate-structure entries and settlement option price are in `USD/6` accepted and served unchanged (replacing the work in progress's two cases refusing free text in those assets); `sla_min=99.5` returning listings whose `sla` is at least 99.5; a listing retained before the bump still served by search and read; and `tests/integration/test_listings.py::TestPublishOrder::test_rate_option_naming_approval_window_round_trips` passing again.
  Done: `core/registry/src/core_registry/filter-spec.yaml` is at version 10: the asking-rate asset
  carries the pattern, the mechanism assets keep `minLength: 1`, and `sla_min` is a lower-bound
  range filter over `$.listing_resource.sla`. Differs from the plan: the asking-rate asset also
  carries `not: {pattern: "\n"}` (section 1 notes), so the registry and the storefronts'
  `fullmatch` agree on a trailing newline. `core/registry/tests/integration/test_listing_assets.py`
  (application integration, through `RegistryClient`) holds one case per behaviour the task names;
  `tests/unit/test_listing_validation.py` (unit, over the deployed specification) holds the
  pattern's edges: 66 characters admitted; 67, `USD/6`, empty and a trailing newline refused;
  mechanism assets in `USD/6` admitted. `arkhai-core-registry` 0.9.0.
- [x] 1.2 Add `ASSET_PATTERN`, the one copy of the pattern storefronts read, to `market_resource_pools_contracts.asking_rates`, exported from the package, and make `_token_problem` for `asset` refuse a value outside it, so an asking-rate declaration or override naming such an asset is unreadable and holds its pool as a malformed declaration does today (D9; "A malformed asking-rate declaration holds its pool"). Verify in `kit/resource-pools-contracts/tests/unit/test_asking_rates.py`: `US dollar` is a problem naming `asset`, `USD`, `usd` and a `0x` address are not; and a unit case asserting `ASSET_PATTERN` equals the pattern the packaged compute filter specification declares for `pricing.asking_rate.asset`, read from the registry's packaged file, so the two copies cannot drift.
  Done: `_asset_problem`, the only asset check, matches `ASSET_PATTERN` with `fullmatch`. Beyond
  the plan: `asking_rate_entry_problems` is shared by `validate_asking_rates`, so the pool
  authority's writes (`PoolCreate` and the document import in `kit/resource-pools`' `service.py`)
  refuse such an asset too, and a seller learns at configuration. The drift test reads
  `core/registry/src/core_registry/filter-spec.yaml` by path, since the contracts package may not
  import the registry. `kit/resource-pools-contracts/tests/unit/test_asking_rates.py` (unit);
  `kit/resource-pools`' `test_resource_pool_service.py::TestAskingRatesPersistenceAndDocuments::test_create_refuses_an_asset_that_is_not_a_code`
  (library integration, the pool service over its real database).
  `arkhai-kit-resource-pools-contracts` 0.7.0 and `arkhai-kit-resource-pools` 0.13.0; the
  storefronts and `arkhai-vms-listings` raise their floors to it.
- [x] 1.3 Prove the storefronts apply the pattern to asking rates alone (D9; "A storefront publishes only asking-rate assets the registry admits"). In each storefront, a pool whose asking-rate declaration names the asset `US dollar` is held and reported unreadable in system status, and one naming `USD` publishes with that rate (`domains/vms/storefront/tests/unit/test_listing_shape_resolution.py`; `domains/bare_metal/storefront/tests/test_http_publication_rates.py`). In the VM storefront, a shape-priced pool settled through the Arkhai payments mechanism, its family rates in `USD/6`, publishes its rate structure and option price in `USD/6` and is not held (beside `test_a_buyer_that_named_no_duration_verifies_the_accepted_pricing` in `domains/vms/storefront/tests/integration/test_buyer_selection_negotiation.py`, over `recurring_world`'s `SHAPE_PRICING`). No storefront checks a family rate's or an option price's asset against `ASSET_PATTERN`.
  Done: the check is the shared resolver's, so neither storefront's code changed. Differs from the
  plan: the VM storefront's held and publishing cases are in `test_reconciler_projection.py`
  (production derivation over a real SQLite database: a `US dollar` pool named under
  `unreadable_asking_rates` in the site report system status reads, a `USD` pool publishing), not
  `test_listing_shape_resolution.py`, where a resolver case would repeat the contract's unit cases.
  `test_buyer_selection_negotiation.py::test_a_shape_priced_pool_publishes_its_mechanism_assets_unheld`
  (application integration, the served storefront over `recurring_world`'s `SHAPE_PRICING`); the
  bare-metal storefront's `test_http_publication_rates.py` (application integration, the
  publication step route: `US dollar` held `asking_rates_unreadable` with nothing sent, `USD`
  published). Neither test reads the system-status route itself.
- [x] 1.4 Verification point: `make test-registry` (unit and application integration), `make -C kit/resource-pools-contracts test` (unit), the VM storefront's and the bare-metal suites (`make domains-test-storefront`, `make domains-test-bare-metal`) pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: every lane's publication scenarios publish under version 10 — `e2e_listing_shapes` and `e2e_vm_introduction` in the VM lane, `e2e_bare_metal_publication` in the bare-metal lane — their asking rates in `usd` and their Arkhai payments option prices in `USD/6`; none exercises a refused asset, and none is owed.
  Done: `make test-registry` (unit 209, application integration 233),
  `make -C kit/resource-pools-contracts test` (656), `make -C kit/resource-pools test` (153),
  `make domains-test-storefront` (unit 1170 and 1 skipped, integration 747),
  `make domains-test-bare-metal` (the bare-metal storefront's 788) and
  `change-workflow run pre-commit add-buyer-compute-rfqs` pass. The three scenarios publish asking
  rates in `usd` and option prices in `USD/6`; no lane declares another asking-rate asset.

### Section 1 notes

- **The return to design.** At 1.1, D9's pattern on every listing asset refused the Arkhai
  payments mechanism's scaled assets, `<code>/<scale>` (`USD/6`), which every lane publishes as
  option prices. The design was settled on 2026-12-09 to bound only the asking-rate asset (D9,
  "Where this design came from"), and 1.1 and 1.3 were replanned.
- **Trailing newlines.** The registry validates with `jsonschema`, which applies `pattern` with
  Python's `re.search`, whose `$` also matches before a final newline; any anchored pattern in a
  registry schema admits a trailing newline unless a clause refuses it.

## 2. The filter grammar's `utc_instant` and `region` value types

Delivers the grammar D7 and D8 need, for listings and RFQs alike ("The filter grammar
compares UTC instants", "The filter grammar matches regions by containment", "The query
compiler carries the new value types"). Touches the registry's filter grammar
(`core/registry/src/core_registry/api/filter_spec.py`, `filter_eval.py`), a new packaged
region table module in `core/registry` with its data and provenance, the buyer's query
compiler (`core/registry-client/src/registry_client/query.py`, whose `_value_type` maps the
registry's value types onto `core/src/market_core/query_dsl.py`'s `QueryValueType`), and their
unit tests.

- [x] 2.1 Package the region snapshot D7 names — CLDR's territory containment and territory list from a pinned CLDR release, under the Unicode License v3, its notice packaged beside the data — as data in `core/registry` with a header naming the CLDR release: the ISO 3166-1 alpha-2 countries and the three-digit M49 areas, each area with its members, CLDR's two-letter groupings that are not countries (`EU`, `EZ`, `UN`, `QO`) excluded, and a script under `core/registry` that regenerates it from that release byte-identically (D7). Verify with a unit case that loads the snapshot, finds `DE` in `155`, `150` and `001`, finds no `999`, `XX` or `EU`, and that the regenerating script reproduces the packaged file.
  Done: the inputs, CLDR 49's region validity (`common/validity/region.xml`) and cldr-json
  49.0.0's `territoryContainment.json`, are committed verbatim with the Unicode License v3 under
  `core/registry/regions/cldr-49/`. `core/registry/regions/generate.py` renders
  `core/registry/src/core_registry/regions.json` (257 countries, CLDR's `regular` regions, `XK`,
  `AC` and `DG` among them; 31 three-digit areas with their direct members; `source` naming the
  release), reporting whether it is current when run bare and rewriting it with `--write`; the
  notice is packaged beside it as `regions-LICENSE`. A grouping inside an area's group is replaced
  by its members (`009` keeps `AQ`), and a grouping's non-region members (`EU`, `EZ`, `UN`) are
  dropped. `core_registry.regions` closes members transitively and matches regions.
  `core/registry/tests/unit/test_regions.py` (unit): the task's cases, `AQ` in `009`, nested
  containment, and the script reproducing the file from the committed inputs, offline.
- [x] 2.2 Add the value type `utc_instant` to the grammar: a query bound is a UTC instant string compared as a parsed instant, refused as an invalid parameter when it does not parse; a stored value that does not parse is no value, so `on_missing` decides it (D8, 20 F8). Verify in `core/registry/tests/unit/test_filter_spec.py` and `test_filter_eval.py`: `next tuesday` refused; a lower bound `2027-01-15T00:00:00Z` passing `2027-01-15T01:00:00+00:00`; a malformed stored value decided by `on_missing` both ways.
  Done: `market_core.utc_instants` (`parse_utc_instant`, `format_utc_instant`) is the one reading
  of a UTC instant, ISO 8601 with a zero offset, shared by the grammar, the compiler and
  `Agreement`'s timestamp validator; it spells `Z` out as `+00:00`, since `arkhai-core` declares
  Python 3.10. `core/tests/unit/test_utc_instants.py` (unit); `test_filter_eval.py::TestUtcInstant`
  (unit): the task's cases, a set-form interval, and offset-free, `+02:00` and numeric stored values
  each decided by `on_missing`.
- [x] 2.3 Add the value type `region`, admitting only `in`: each query value is a known country (two letters), a known M49 area (three digits), or an opaque region token (trimmed text of 1 to 64 characters with no control character); a two-letter or three-digit value the snapshot does not know is refused; a query value matches a document region it equals, contains, or is contained by, and an opaque token matches only an exactly equal region (D7, D8). A specification declaring `region` with another op is refused at load. Verify in the same unit suites: `region=DE` matching `DE`, `150`, `001` and not `FR`; `region=150` matching `150`, `DE` and `001`; `region=eu-central-1` matching only `eu-central-1`; `999` refused; a tab refused; `range` over `region` refused at load.
  Done: `market_core.region_forms` states a region's form without the table, shared by the
  compiler and the registry; `core_registry.regions` adds the table. Two lower-case letters claim a
  country too, so `de` is refused as unknown rather than read as a token.
  `test_filter_eval.py::TestRegion` (unit); `test_filter_spec.py` (unit): `range`, `not_in` and
  `exists` over `region` refused at load.
- [x] 2.4 Teach the buyer's query compiler both types: a `utc_instant` bound compiled as a UTC instant string, refused when it does not parse; a `region` value compiled as an `in` value unchanged, refused when it has a control character or exceeds the bound, never expanding containment (D8). Verify in `core/tests/unit/test_query_dsl.py` and `core/registry-client/tests/test_query.py`: `region=Northern Virginia` sent unchanged; a tab refused before sending; `start_from=next tuesday` refused before sending.
  Done: `QueryValueType` gains `UTC_INSTANT` and `REGION`, both read from a scalar's text as
  written (`QueryLiteral.text`), since the lexer reads `001` as the integer 1. A `utc_instant` bound
  is sent in canonical form (`…Z`). One region is sent as the `in` filter's single value, so a token
  holding a comma (`Frankfurt, DE`) is sent; a list is sent in the set form, which refuses an item
  holding a comma. The compiler cannot know the table, so `999` is refused at the registry.
  `core/tests/unit/test_query_dsl.py` (unit); `core/registry-client/tests/test_query.py` (unit, over
  a constructed specification).
- [x] 2.5 Verification point: `make test-registry`, `make test-core` and `make test-registry-client` (unit) pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: no listing filter declares either type yet, so no scenario exercises this section alone; `e2e_buyer_rfq` (section 11) searches RFQs by region and start date. None is owed.
  Done: `make test-registry` (unit 260, application integration 233), `make test-core` (166, 295,
  257 and 120 across its projects) and `make test-registry-client` (68) pass, and
  `change-workflow run pre-commit add-buyer-compute-rfqs` passed. `arkhai-core` 0.8.0 and
  `arkhai-core-registry-client` 0.16.0; every package pinning `arkhai-core` exactly moved its pin.

### Section 2 notes

- **Not recorded elsewhere.** `openspec/specs/cli-query-language/spec.md` says the shared DSL
  parses "declared boolean, integer, decimal, string, and list values"; `market_core.query_dsl`
  also parses UTC instants and regions, and neither the change's deltas nor closeout's promotion
  names that capability. The region table and its generator, generic geography, sit in
  `core/registry`, as 2.1 places them, rather than in a standalone `tools/` component.

## 3. The RFQ declaration, the switch, and the descriptor's `rfqs`

Delivers the contracts every RFQ route stands on: the declaration derived from the
listing schema and its filters (D4, D8's projection), `REGISTRY_RFQS_ENABLED` with RFQ
routes refused while it is off (D13's switch), and the descriptor's `rfqs` (D14) ("The RFQ
declaration is derived from the listing schema", "The registry serves the RFQ
declaration", "An RFQ document is closed and every field is optional", "Sellers search
RFQs in their own direction", "RFQs are served only when switched on" as far as it reads
no keyset, "The descriptor states whether the registry offers RFQs"). The keyset
requirement with RFQs on is section 7's, so sections 4 and 5 run with RFQs on and no
keyset. Touches `core/registry/src/core_registry/` (`config.py`, a new
`rfq_declaration.py`, a new `api/rfq_routes.py` registered through `api/routes.py`, `main.py`'s
lifespan, `registry_descriptor.py`), `core/src/market_core/registry_descriptor.py` (the strict
`RegistryDescriptor`), and their tests.

- [x] 3.1 Derive the declaration at startup in `rfq_declaration.py` from the active filter specification: `requirements` from `listing_shape.properties.listing_resource`'s `integer`, `number`, `boolean` and enumerated `string` properties but `region`, closed; `regions` (1 to 32, D7's forms), `node_count` (1 to 1,000,000), `term_seconds` (3,600 to 315,360,000), `start_window` (`earliest`, `latest` as UTC instants), `target_rate` (the listing's `pricing.asking_rate` schema unchanged), `respond_by` and `note` (at most 1,000 characters, no control character but newline) — every field optional, unknown fields and explicit nulls refused, no key containing `listing` — as `rfq_shape`; a construct the derivation cannot read in an eligible property (`$ref`, `anyOf`, `oneOf`, `allOf`) refuses startup naming the property (D4, D5, D6, D7). The checks that JSON Schema cannot state — `earliest` not after `latest`, region codes known to the snapshot — are the declaration's own validator beside the schema. Verify in a new `core/registry/tests/unit/test_rfq_declaration.py`: the compute specification's derivation (`gpu_count` admitted, `cpu_type` refused, `region` absent); the introductions profile (`core/registry/filter-spec.introductions.yaml`) deriving an empty `requirements`; `{}` valid; a `target_rate` without `period` refused naming it; an inverted window, `term_seconds` 1800, `regions` `[]`, `999` and a note with a tab each refused naming the field; a `$ref` property refusing startup.
  Done: `core_registry.rfq_declaration.derive_rfq_declaration` derives the declaration from the
  served `FilterSpec`, and `current_rfq_declaration()` caches it per specification ETag.
  `RfqDeclaration.problems` is the schema's errors and the declaration's own checks, each
  `<field>: <problem>`, a value the schema refused not reported twice. Differs from the plan:
  startup derives it only with RFQs on, so a listing schema the derivation cannot read never stops
  a registry serving no RFQ. Where the plan was silent: a list of types is refused only where it
  admits a requirement's type (the API-credits specification's nullable free-text strings are open
  values); a requirement name containing `listing` or not a JSONPath member name, and an asking-rate
  property name containing `listing`, refuse startup; `target_rate` and its filters exist only where
  the listing schema declares `pricing.asking_rate`. `core/registry/tests/unit/test_rfq_declaration.py`
  (unit): the compute, introductions and API-credits derivations; `$ref`, `anyOf`, `allOf` and a
  nullable integer refused naming the property; `{}` and the design's example valid; fifteen
  refusals each naming its field.
- [x] 3.2 Project the filters (D8): `in` over each categorical or boolean requirement; a range over each numeric requirement whatever the listing filter's op, the bare name the upper bound with `_min` and `_max` aliases; `target_rate` over `$.target_rate.amount` as a lower bound with `target_rate_max`, both co-requiring `target_rate_asset` and `target_rate_period`; settlement, escrow and oracle filters not projected; and the registry's own `node_count` and `term_seconds` (ranges, bare upper bound), `region` over `$.regions[*]` (`value_type: region`, `on_missing: fail`) and `start_from` over `$.start_window.latest` (`utc_instant`, lower bound, `on_missing: pass`); every other filter `on_missing: fail`; the note in none. The declaration carries its own `version` and an ETag over its content, `derived_from: {id, version, etag}`, `rfq_shape` and the filters. Verify in `test_rfq_declaration.py`: each projection kind from the compute specification, `sla_min` declared over `requirements.sla`, the declaration's ETag changing when the listing specification's does.
  Done: every requirement is projected; in the compute specification every eligible field has a
  listing filter, so projecting from either agrees. A numeric requirement's range takes its own name
  for the upper bound, with the query alias `<name>_max`, beside `<name>_min`, the lower bound, since
  a filter declaration states one bound; `node_count` and `term_seconds` take the same form.
  `DECLARATION_VERSION` is 1, and the `etag` a SHA-256 over the version, `derived_from`, `rfq_shape`
  and the filters, which pass `filter_spec.check_filter_spec`, the loader's checks extracted.
  `test_rfq_declaration.py` (unit): each projection kind read by the registry's evaluator over RFQ
  documents, and the ETag following the listing specification's.
- [x] 3.3 Add `REGISTRY_RFQS_ENABLED` (default false) to the registry's settings, and serve `GET /rfqs/filter-spec` as a signed read under the read roles only with it on; with it off every RFQ route answers the signed 404 `operation_not_served` and `/rfqs/filter-spec` is not served (D13). Give the strict `RegistryDescriptor` the always-present `rfqs` — `{"offered": false}`, or `offered` true with `retention`, custody's disclosure value built from `REGISTRY_INTRODUCTION_RETENTION_SECONDS` (default 2,592,000, positive, `indefinite` refused, read in this section so the descriptor states it; its use by custody is section 7's) — and build it in `registry_descriptor.py` (D14). Add the declaration read to the registry's typed client (`core/registry-client/src/registry_client/client.py`, `models.py`). Verify with application-integration cases in a new `core/registry/tests/integration/test_rfq_declaration.py` through the typed client: the declaration read naming `derived_from` and `rfq_shape`; RFQs off answering `operation_not_served`; and in `test_registry_descriptor.py` both descriptor forms, `window_seconds` 2592000 by default; and unit cases in `core/registry/tests/unit/test_registry_descriptor.py` and `core/tests/unit/test_registry_descriptor.py` refusing a descriptor without `rfqs` or with `retention` while not offered.
  Done: the settings `rfqs_enabled` and `introduction_retention_seconds` (`indefinite`, `0`, a
  negative and a unit-suffixed value refused naming the setting). `api/rfq_routes.py` serves
  `GET /rfqs/filter-spec` as `rfq.filter.get`; `api/routes.py` includes the RFQ router only with
  RFQs on, so with them off the admission core answers the unrouted path with its signed 404
  `operation_not_served`. `RegistryDescriptor.rfqs` (`RegistryRfqs`, `RegistryRfqRetention`)
  carries `basis` and `scope` as tokens, and `build_registry_descriptor` fills it from custody's
  `retention_disclosure`, so the registry depends on `arkhai-kit-introduction-custody` from this
  section. The typed clients gain `get_rfq_filter_spec()`, answering `RfqDeclarationResponse`.
  `tests/unit/test_config_profiles.py` (unit); `tests/integration/test_rfq_declaration.py`
  (application integration through `RegistryClient`, the routes mounted by the `rfqs_offered`
  fixture, and the composition root imported in a process of its own mounting the route only when
  on); `test_registry_descriptor.py` (application integration, the registry's own startup);
  `test_client_parity.py`, `core/tests/unit/test_registry_descriptor.py` and
  `core/registry/tests/unit/test_registry_descriptor.py` (unit).
- [x] 3.4 Verification point: `make test-registry`, `make test-core` and `make test-registry-client` (unit and application integration) pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: every lane reads the descriptor, so every scenario bootstrapping a registry reads `rfqs` (`e2e_account_login` in the VM lane among them); `e2e_buyer_rfq` (section 11) reads the declaration. None is owed.
  Done: `make test-registry` (unit 305, application integration 239), `make test-core` (177, 295,
  257, 120), `make test-registry-client` (69), and the suites whose test descriptors gained
  `"rfqs": {"offered": false}` (bare-metal storefront 788, VM storefront integration 747,
  API-credits storefront 317, core buyer 295) pass, and `change-workflow run pre-commit
  add-buyer-compute-rfqs` passed. A release uploads in declaration order, so
  `manifests/release-components.json` lists the registry after `arkhai-kit-introduction-custody`
  (`scripts/tests/test_publish_matrix.py`, release tooling, holds the order).

### Section 3 notes

- **For the delta.** "The RFQ declaration is derived from the listing schema" says the registry
  derives the declaration at startup; it derives it at startup only with RFQs on (3.1), which the
  delta does not say.

## 4. RFQ storage and the buyer's routes

Delivers the RFQ as a buyer posts, reads, searches, lists, extends and closes it (D3, D5,
D6, D15, D16's create record, D18 for these routes, D19's bounds and caps; "RFQ operations
are signed by the caller's own principal", "RFQ writes grant to accounts under fixed
roles" for the buyer's writes, "An RFQ states its terms in canonical units", "An RFQ names
regions by code", "An RFQ's note appears only in its detail", "An omitted RFQ field fails a
specific filter", "RFQ search pages as listing search does", "What a reader sees follows
its part in the RFQ", "An ended RFQ is unknown to non-parties", "Only an RFQ's deadline is
editable", "Closing an RFQ may name its replacement", "Each party lists its own RFQs and
responses" for `rfq.list_own`, "An RFQ write's request is kept for the administrator" for
the create record, "Each RFQ route declares its exact retry" for these routes, "RFQs are
bounded and capped per principal"). Touches `core/registry/src/core_registry/`
(`db/models.py`, a new Alembic revision under `alembic/versions/`, new service modules
`rfqs.py` and `rfq_records.py`, `api/rfq_routes.py`, `config.py`), and
`core/registry/tests/`.

- [x] 4.1 Add one Alembic revision creating the RFQ schema, taking the shapes of the abandoned branch's `20261122_002` and `20261122_003` revisions without terms revisions, contact payloads, introduction cutoffs and receipts (D23): `rfqs` (id, owner principal, the create body verbatim as text, `respond_by`, `latest_respond_by`, `version`, state columns for closure and takedown, the replacement's id, `ended_at`, `created_at`); `rfq_responses` (id, RFQ id, respondent principal, node count, state, `created_at`, and the partial unique index over pending responses per respondent and RFQ, D10); `rfq_write_records` (RFQ id, the create's request record, D16); and `rfq_consent_records` (response id, D16's consent fields). Every column the schema needs is created here so later sections add none; the response routes are section 9's. Verify with `core/registry/tests/integration/test_migrations.py`: the chain upgrades from the packaged baseline to the new head and the partial unique index refuses a second pending response for one respondent and RFQ.
  Done: `20261209_001_registry_rfqs` creates `rfqs`, `rfq_responses` (its partial unique index
  `ux_rfq_responses_one_pending` over `(rfq_id, respondent_principal)` where `state = 'pending'`),
  `rfq_write_records`, `rfq_consent_records` keyed `(response_id, kind)`, and
  `rfq_principal_locks`, a fifth table the plan did not name, which a write locks before counting a
  cap (fixed stripes since "Triage of implementation review 40"); their models are in
  `db/models.py`. Beyond the plan's columns: `rfqs.buyer_reference` and
  `rfq_responses.respondent_reference` (unique, opaque), `introduction_id` and `settled_at`.
  `replacement_rfq_id` carries no foreign key, since a replacement may be purged first.
  `core/registry/tests/integration/test_migrations.py` (library integration):
  `test_the_rfq_revision_keeps_one_pending_response_per_respondent_and_rfq`;
  `tests/unit/test_migration_states.py` lists the revision.
- [x] 4.2 Implement create in `rfqs.py`, `RECORDED`: validate against the declaration (section 3), default `respond_by` to 30 days after creation, fix `latest_respond_by` at creation plus `REGISTRY_RFQ_MAX_HORIZON_SECONDS` (default 90 days, at least 30 days, refused at startup otherwise), refuse a `respond_by` past it, check `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL` (default 100) in the creating transaction, store the body verbatim as text and the create's request record — the identity specification's evidence record — in `rfq_write_records` (D6, D15, D16, D19). The route calls `admit_write(…, accounts=True)` under the role `buyer` (D2). Verify with application-integration cases in a new `core/registry/tests/integration/test_rfqs.py` through the typed client (section 5's client methods land with this task, their CLI in section 5): `{}` created with a default deadline; every field present round-tripping; each field bound refused naming it; the stored body and its record verifying offline through the identity kit's evidence operation; two concurrent creates at a cap of 100 from 99 open creating exactly one.
  Done: `core_registry.rfqs.Rfqs.create` behind `POST /rfqs` (`rfq.create`): the signed bytes are
  checked by the declaration and stored verbatim, and `rfq_records.keep_create_record` keeps the
  request record; `REGISTRY_RFQ_MAX_HORIZON_SECONDS` below 30 days is refused at load; the cap is
  counted after the owner's lock (its stripe, as corrected by "Triage of implementation review 40")
  is taken in the creating transaction. Refusals are `RfqRefused`, answered `{code, detail, ...}`
  by a handler `main.py` registers. `core/registry/tests/integration/test_rfqs.py` (application
  integration through `RegistryClient`): the task's cases, the stored body and record verified
  offline by `verify_request_evidence`. Library integration, the service module over two sessions,
  since the served application runs its handlers on one event loop:
  `test_two_creates_racing_at_the_cap_create_exactly_one`, and
  `test_a_body_no_json_answer_can_carry_is_refused` (`NaN`, `Infinity` and UTF-16 refused 422
  `rfq_invalid`). `tests/unit/test_config_profiles.py` (unit): both settings.
- [x] 4.3 Implement the RFQ read and search, `RERUN`, under the read roles (D3, D5, D8): the detail carries the published request, `note` (`null` when absent), the registry's identity, the RFQ id, state (`open`, `closed`, `expired`, `taken_down`, derived from columns and the registry's clock), `version`, `respond_by`, `latest_respond_by`, `buyer_reference` (opaque, scoped to the RFQ, linking nothing across RFQs) and, for a closed RFQ, the replacement's id; search evaluates the declaration's filters over open RFQs, carrying `filter_spec_etag` as a signed query parameter (412 when stale, an `If-Match` header refused naming `filter_spec_etag`), pages by `limit` (default 50, at most 200) and `offset`, newest first with the RFQ id breaking ties, answers `{items, count}`, and carries no note and no party reference; a closed, expired or taken-down RFQ reads as unknown to a non-party and is absent from search, while its owner keeps reading it. Verify in `test_rfqs.py`: each filter of section 3.2 (`sla_min=90.0`, a target-rate floor with asset and period, `region=DE` finding an RFQ stating `150`, `start_from` passing an RFQ with no `latest`, an omitted `gpu_model` failing `gpu_model=B300` and passing a search with no filters); paging; a stale `filter_spec_etag` answered 412 and an `If-Match` refused; two RFQs by one owner with different `buyer_reference`; a non-party reading a closed RFQ as unknown and the owner reading `closed`; with `REGISTRY_REQUIRE_READ_API_KEY` on, a read without a read key refused.
  Done: `Rfqs.read` behind `GET /rfqs/{rfq_id}` (`rfq.get`) and `Rfqs.search` behind `GET /rfqs`
  (`rfq.search`). The detail is flat: the published request (without its note, `respond_by` from
  its column) with `rfq_id`, `registry`, `state`, `version`, `created_at`, `latest_respond_by`,
  `buyer_reference`, `replacement` (closed only) and `note`; a search item is `rfq_id`, `state`,
  `created_at` and the published request, and `count` is every match. Search evaluates
  `current_rfq_declaration().search_spec` with `build_criteria` and `evaluate_all`; its 412 body is
  the RFQ refusal shape (`{code, detail, current_etag}`), not the listing query's. The typed client
  answers `RfqSummary` (no `note`) and `RfqDetail`. `test_rfqs.py` (application integration): the
  task's cases; the `If-Match` refusal is a rejection-path raw call asserting 400 alone.
- [x] 4.4 Implement `rfq.list_own`, `RERUN`: the caller's RFQs in every state until purge, paged as search is, each entry the RFQ id, state, `respond_by`, `version`, creation time and `request_id` read from the create's request record, served only to the owner (D18, 20 F5). Verify in `test_rfqs.py`: a create answered `exact_retry_outcome_unknown` after it applied, beside an identical earlier RFQ, resolved by finding its request ID in exactly one entry; no search or read by another principal carrying `request_id`.
  Done: `Rfqs.list_own` behind `GET /rfqs/own`, `request_id` read by
  `rfq_records.create_request_ids`. `test_rfqs.py` (application integration): with the replay
  store's record lost (`_LosesItsRecord`), a create's retry answered 409
  `exact_retry_outcome_unknown` and resolved by its request ID; no other reader carrying
  `request_id`; every state over two pages.
- [x] 4.5 Implement the deadline move and close, each `RECORDED` under the role `buyer` and checked inside the write transaction (D15): the move names the `version` it read, sets a deadline after now and no later than `latest_respond_by`, and increments `version`; close optionally names a replacement owned by the same principal in the same registry, increments `version`, sets `ended_at`, and frees the owner's open slot; a passed deadline is terminal; only the owner may act. Closing is where section 9 adds the discard of held contacts. Verify in `test_rfqs.py`: a move past `latest_respond_by` refused unchanged; a stale version refused; a move after a later read applied; a close naming another principal's RFQ refused; a non-owner's close refused; a move racing a close from two sessions settling one outcome; each route's exact retry answered from its recorded outcome.
  Done: `Rfqs.move_deadline` behind `POST /rfqs/{rfq_id}/deadline` (`rfq.deadline.move`, body
  `{version, respond_by}`) and `Rfqs.close` behind `POST /rfqs/{rfq_id}/close` (`rfq.close`, body
  `{}` or `{replacement}`), each locking the RFQ's row by an update before reading it. A non-owner is
  refused 403 `rfq_not_owner` (404 once the RFQ is not open), a write to an RFQ not open 409
  `rfq_not_open`, a stale version 409 `rfq_version_stale` naming the current. Close sets
  `closed_at`, `ended_at` and the replacement. `test_rfqs.py` (application integration): the task's
  cases and each write's exact retry;
  `test_a_deadline_move_racing_a_close_cannot_change_the_closed_rfq` (library integration).
- [x] 4.6 Verification point: `make test-registry` (unit and application integration) passes, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: `e2e_buyer_rfq` (section 11) posts and searches an RFQ. None is owed.
  Done: `make test-registry` (unit 315, integration 282), `core/registry-client`'s `make test` (75)
  and `change-workflow run pre-commit add-buyer-compute-rfqs` pass.

### Section 4 notes

- **Deferred.** The registry's routes have no route contract both sides read: `RouteAdmission` and
  the client's `request_route` each declare a route's operation, roles, resource and exact retry,
  held together by `core/registry-client/tests/test_auth.py`'s binding table. It is a row under this
  change's unowned work in `openspec/changes/README.md`.
- **The filter grammar sits in `api/`.** `rfqs.py`, a service module, imports the evaluator from
  `core_registry.api.filter_eval`, so `core_registry.api` re-exports nothing (its docstring says
  why: the re-export made an import cycle). Moving the grammar out of `api/` is owned by no change.

## 5. The typed client, the buyer's CLI, and account-granted writes through the client

Delivers the buyer's commands and closes `add-buyer-account-login`'s raw-call debt (D22;
D4's schema-identity check, D13's descriptor check; "RFQ writes grant to accounts under
fixed roles", the buyer's half of "The CLI confirms what a party consents to"). Touches
`core/registry-client/src/registry_client/` (`client.py`, `models.py`), `core/buyer/src/core_buyer/`
(a new `rfq_cli.py` registered in `cli.py`, `account_certificates.py`'s `RegistryAttachment.explain`,
which no command calls yet), their tests, and
`core/registry/tests/integration/test_write_admission.py`.

- [x] 5.1 Complete the RFQ methods of `SyncRegistryClient` and its async twin for section 4's routes — the declaration, create, read, search with `filter_spec_etag`, `list_own`, the deadline move and close — each with its typed answer, the certificate source attached as on every signed request. Verify with `core/registry-client/tests/` (unit) covering each method's request and answer model.
  Done: the methods landed with section 4: `create_rfq`, `get_rfq`, `search_rfqs`,
  `list_own_rfqs`, `move_rfq_deadline` and `close_rfq`, sync and async.
  `core/registry-client/tests/test_rfqs.py` (unit, each client over an in-process transport
  answering signed): each method's signed request and answer model, the certificate attached, an
  `admission_required` create raising `AdmissionRequiredError`, a refusal keeping its body.
- [x] 5.2 Prove account-granted RFQ writes through the typed client against the composed registry with the write gate on and an issuer pinned (D22): a create sent with a certificate and no key admitted and attributed to its account (`granted_by` `account`); one sent with no grant raising `AdmissionRequiredError` with `accepts` `["write_key", "account"]`; a listing publication with a certificate and no key still refused with `accepts` `["write_key"]`. Move the happy-path and policy cases of `core/registry/tests/integration/test_write_admission.py` from the mounted test route onto the RFQ routes through the client, keeping raw calls only for rejection-path tests that assert status codes alone, each commented as such, and remove the mounted route if nothing else uses it. Verify with `make test-registry`.
  Done: `core/registry/tests/integration/test_write_admission.py` (application integration,
  through `RegistryClient` with a certificate source double) drives the write rule and the
  issuer-pinning cases through `create_rfq`; the mounted `POST /test/account-writes` route is gone.
  With the gate on, a keyless create carrying a certificate is stored with that certificate in its
  request record; with no grant, `AdmissionRequiredError` with `accepts` `("write_key", "account")`;
  a listing publication with a certificate still `("write_key",)`; a revoked or read-scoped key
  beside a certificate refused without falling back. The administrator's key mint and revoke remain
  raw calls, deferred as a row under this change's unowned work in `openspec/changes/README.md`.
  Differs from the plan: `granted_by` is not on the wire, since the RFQ routes keep the certificate
  with the create but not the grant, so the attribution shown is the certificate kept, and
  `account` is shown as the one grant that admits a keyless gated write.
- [x] 5.3 Add `market rfq` commands in `core_buyer/rfq_cli.py`, following the abandoned branch's command set without full edit and reconfirm (D23): `create` (fields as options or a JSON file), `show`, `search` (the declaration's filters, compiled by the query compiler, each result without a note), `list` (`rfq.list_own`), `extend` (the deadline move with the version read) and `close [--replacement]`; each reads the descriptor first and refuses, signing nothing, when `rfqs.offered` is false, and refuses a registry whose `derived_from.id` is not a schema identity the buyer's domain understands; `show` renders the note, and no list renders it (D4, D5, D13). An `admission_required` refusal of an RFQ write is explained through `RegistryAttachment.explain`, naming the issuer and the remedy. The command module's factories are its seam ([`testing-python.md`, "A command module's factories are its seam"](../../../../docs/guidance/engineering/testing-python.md#a-command-modules-factories-are-its-seam)). Verify with unit tests in `core/buyer/tests/unit/test_rfq_cli.py` (a registry not offering RFQs, an unknown schema identity, the note shown only by `show`) and an application-integration case in `core/buyer/tests/integration/` driving the CLI against the composed gated registry: a create refused `admission_required` explained with the issuer and `market login`.
  Done: `core_buyer/rfq_cli.py`'s `build_rfq_app(domains)`, registered by `cli.build_app` as
  `market rfq` unless a domain claims the name: `create` (`--file` and options, each
  `--requirement name=value` typed by `rfq_shape`; it reports the create's request ID, so `list`
  finds a create whose outcome is unknown), `show`, `search` (`--query` compiled by
  `compile_resource_query` against the declaration, sent with its ETag), `list`, `extend` and
  `close [--replacement]`, each under `--registry` when several are configured. The factories
  `registry_urls`, `registry_client` and `registry_attachment` are the seam. Differs from the plan:
  `market_core`'s `BuyerCapability` gains `listing_schema_ids`, since no contract carried the
  schema identities a buyer domain reads (section 5 notes). `core/buyer/tests/unit/test_rfq_cli.py`
  (unit, over a stand-in registry signing its answers);
  `core/buyer/tests/integration/test_rfq_commands.py` (application integration: the served
  registry, write gate on, the account double's issuer pinned, the buyer's certificate expired and
  the issuer unreachable; `market rfq create` exits 1 naming `write_key or account`, the issuer and
  `market login`).
- [x] 5.4 Verification point: `make test-registry`, `make test-registry-client` and `make test-core` (whose target runs `core/buyer`'s suites) pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: `e2e_buyer_rfq` (section 11) drives these commands. None is owed.
  Done: `make test-registry` (unit 315, integration 282), `make test-registry-client` (114) and
  `make test-core` (`market_core` 181, `core/buyer` 313, storefront 257, storefront client 120)
  pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` passed. `arkhai-core-buyer`
  0.11.0; `arkhai-vms-buyer` 0.15.0, `arkhai-bare-metal-buyer` 0.11.0 and
  `arkhai-apicredits-buyer` 0.10.0.

### Section 5 notes

- **The buyer capability's `listing_schema_ids`.** In `core/src/market_core/domain_contract.py`,
  a frozenset of non-empty names, empty by default on `ImmutableBuyerCapability`;
  `validate_domain_contract` requires it of every buyer capability. The VM and bare-metal buyers
  declare `compute.market` (the compute registry serves bare-metal listings under it), the
  API-credit buyer `api_credits`. The plugin contract stays 1.0, since its supported versions are
  exact and a 1.1 would refuse every 1.0 domain: an incompatible change to the capability Protocol
  made in place, which a third-party capability class meets by adding the field.
- **For closeout.** `openspec/specs/registry-discovery/architecture.md` still describes the
  write-admission suite's mounted route; the "Write admission (D2)" promotion replaces it.

## 6. Introduction custody on PostgreSQL, and the registry's PostgreSQL gate

Delivers custody's PostgreSQL dialect and the gate proving it and the registry's suite on
PostgreSQL (D12's schema; introduction custody's "Custody runs on PostgreSQL"). Touches
`kit/introduction-custody` (`market_introduction_custody/schema.py`, its tests'
`conftest.py`, `pyproject.toml`), `core/registry/tests/integration/conftest.py`,
`core/registry/src/core_registry/db/migrations.py` where its compatibility check reads SQLite
alone, the root and `kit` `Makefile`s, and `.github/workflows/tests.yml`.

- [x] 6.1 Add custody's PostgreSQL statements to `SCHEMA_STATEMENTS`: both tables, their checks and partial index, and the three triggers as PL/pgSQL trigger functions with the SQLite triggers' rules (`custody_introductions_one_way`, `custody_introductions_keep_unredacted`, `custody_held_contacts_reencryption_only`), so `schema_statements("postgresql")` returns them and any other dialect is still refused naming the supported ones (D12). Verify with `kit/introduction-custody/tests/integration/test_schema.py`, parametrized over SQLite and PostgreSQL: a redacted contact set back to a ciphertext refused by the trigger, an unredacted row's deletion refused, a held contact updated other than by re-encryption refused, and a held contact promoted leaving nothing held.
  Done: `schema.py`'s `_POSTGRESQL`: both tables (`BYTEA` contacts), their checks, the partial
  index, and each trigger as a PL/pgSQL function of the same name run `BEFORE ... FOR EACH ROW`,
  raising SQLSTATE `integrity_constraint_violation`, so the driver reports `IntegrityError` as it
  reports SQLite's `RAISE(ABORT)`. No statement holds a colon, so a host may pass each through
  SQLAlchemy's `text`. Custody's whole conformance suite runs on each dialect through
  `conftest.py`'s `engine` fixture (library integration), dialect-specific reaches in
  `tests/integration/database.py`. The plan's four scenarios: `test_schema.py`'s
  `TestARedactedIntroduction::test_a_code_path_cannot_restore_a_redacted_contact`,
  `TestAnUnredactedIntroduction::test_a_code_path_cannot_remove_it` and
  `TestAHeldContact::test_anything_but_re_encryption_is_refused`, and `test_held_contacts.py`'s
  `test_a_promotion_reveals_both_contacts_and_removes_the_held_contact`;
  `tests/unit/test_layout.py` (unit) holds the dialect refusal and
  `test_no_statement_holds_a_bind_parameter`. `arkhai-kit-introduction-custody` 0.2.0.
- [x] 6.2 Build the gate: a database fixture in custody's and the registry's integration `conftest.py` parametrizing each store test and the registry's integration suite over SQLite and a PostgreSQL URL from `ARKHAI_TEST_POSTGRES_URL`, skipping the PostgreSQL variant only when the URL is unset and failing instead under `POSTGRES_REQUIRED=1`; a `make test-registry-postgres` target that starts a disposable PostgreSQL container, runs custody's store tests and the registry's integration suite against it with `POSTGRES_REQUIRED=1`, and removes it; and a `test-registry-postgres` matrix target in `.github/workflows/tests.yml` with a PostgreSQL service container, the URL and `POSTGRES_REQUIRED=1` (D12, D23's "PostgreSQL variants that never ran"). Fix what the registry's suite finds on PostgreSQL — sections 4 and 5's tests included, and `db/migrations.py`'s compatibility check, whose file reading and compaction are SQLite's — in the code, not the tests; a SQLite-only case (compaction) is marked as such, naming why. Verify by running `make test-registry-postgres` locally and recording the passed counts of both suites.
  Owed by validation (ci tests.yml): job `test · test-registry-postgres` — custody's store tests and the registry's integration suite run on PostgreSQL with no PostgreSQL variant skipped, and pass.
  Done: the PostgreSQL variant carries the `postgresql` mark in both projects, and a test marked
  `sqlite_only(reason=...)` has none. Custody's `engine` fixture and the registry's `dialect`
  fixture (`pytest_generate_tests`; `registry_database`, copied from a template migrated once per
  session, and `empty_database`) skip the variant with the URL unset and fail it under
  `POSTGRES_REQUIRED=1`; both name the driver `postgresql+psycopg2`, since SQLAlchemy 2.1's bare
  `postgresql` means psycopg 3. `make test-registry-postgres` runs custody's `test-postgres` and the
  registry's `test-integration-postgres` against `ARKHAI_TEST_POSTGRES_URL`, or through
  `scripts/with-disposable-postgres.sh` (`postgres:16-alpine` on a free loopback port, removed
  after); with neither a URL nor Docker it reports a skip, and fails under `POSTGRES_REQUIRED=1`.
  `tests.yml`'s matrix and `make test` gain the target (`scripts/tests/test_tests_workflow.py`
  holds them equal). Found on PostgreSQL and fixed in the code:
  `core/registry/src/core_registry/alembic/env.py` creates `alembic_version` on PostgreSQL with a
  255-character `version_num`, or widens a narrower one, since the dated revision ids exceed 32
  characters; and
  `db/models.py`'s `UtcDateTime` reads zoned columns as naive UTC on both databases
  (`tests/unit/test_utc_datetime.py`, unit). `db/migrations.py` needed no change.
  `test_migrations.py` marks its SQLite-file cases `sqlite_only`, each naming why, and runs the
  chain, both indexes, the startup check, the widening, the lifespan's refusal and
  `registry-migrate` on both databases; `test_publisher_rotation.py`'s snapshot reads through
  SQLAlchemy, its `sqlite3` reader having passed vacuously on PostgreSQL.
- [x] 6.3 Verification point: `make -C kit/introduction-custody test`, `make test-registry` and `make test-registry-postgres` pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: no lane runs PostgreSQL; none exercises this section, and none is owed — the CI job above is its evidence beyond the local run.
  Done: `make -C kit/introduction-custody test` (137, 115 skipped with no server),
  `make test-registry` (unit 320, integration 289, 266 skipped with no server),
  `make test-registry-postgres` (custody 115, registry 266) and
  `change-workflow run pre-commit add-buyer-compute-rfqs` pass.

### Section 6 notes

- **The CI job.** Its `postgres` service starts only for `test-registry-postgres`, since GitHub
  Actions starts no service whose image is the empty string.
- **Not fixed.** The registry's lint fails on unused imports in files this change does not touch.

## 7. The registry composes introduction custody

Delivers the registry as custody's host (D11's worker, D12, D13's keyset rule and
wind-down; "RFQs are served only when switched on" with its keyset, "A registry with RFQs
off winds down", "The registry composes introduction custody", "The registry's custody
workers are operator-controlled", "A restored registry's introductions can be redacted",
the deadline worker's discards of "The deadline worker discards contacts and purges ended
RFQs"). The storefronts' composition is the model: `kit/contact-exchange-storefront`'s
`custody_store.py` (`open_custody_store`, `redact_restored_introductions`), `custody_loops.py`
(`retention_cycle`, `retention_preview`, `retention_drain`, `rekey_cycle`, `custody_status`), and
`kit/storefront/src/market_storefront_kit/lifecycle.py`'s loop controls; custody's `load_keyset`
and `check_stored_keys` (`market_introduction_custody.keys`). Touches `core/registry/src/core_registry/`
(`config.py`, `main.py`, a new Alembic revision, a new `custody.py` composing custody, a new
`rfq_deadline.py` worker, `api/admin_routes.py`, `migrate.py`), `core/registry/pyproject.toml`
(depending on `arkhai-kit-introduction-custody` and `arkhai-kit-introduction-custody-contracts`, kits
below the registry's layer, held by `make check-architecture`), and `core/registry/tests/`.

- [x] 7.1 Add the Alembic revision creating custody's tables from `schema_statements(<dialect>)`, never restating them, on SQLite and PostgreSQL (D12). Verify with `test_migrations.py` on both databases through the gate.
  Done: revision `20261209_002_registry_introduction_custody` runs
  `schema_statements(bind.dialect.name)` through `exec_driver_sql`, its downgrade refusing;
  `alembic/env.py`'s comparison leaves custody's tables (`CUSTODY_TABLES`) to custody.
  `test_migrations.py` (library integration, both databases).
- [x] 7.2 Read `REGISTRY_INTRODUCTION_CUSTODY_KEYSET_FILE`, a file the registry's profile names, as it reads its other credentials; with RFQs on, refuse startup naming the setting when it is missing or unusable, and naming the key ids when a stored contact names a key the keyset lacks; with RFQs off read no keyset (D12, D13). Verify with application-integration cases in a new `core/registry/tests/integration/test_rfq_custody.py`: RFQs on with no keyset, an unusable keyset and a keyset lacking a stored key each refusing startup naming the setting or key id; RFQs off with no keyset starting; and a unit case in `test_config_profiles.py` for `indefinite` retention refused naming the setting.
  Done: superseded in its keyset by "Triage of implementation review 40" (42 O3, O1): the keyset is
  the setting `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` in the secret profile, validated by the
  settings. Built here: `open_registry_custody` in `custody.py`, a keyset lacking the key a stored
  contact names refusing startup naming the key id.
  `core/registry/tests/integration/test_rfq_custody.py` (application integration through the
  lifespan, both databases): the refusals naming the setting and never the keyset, the missing key
  id, RFQs off with no keyset starting with two loops; `test_config_profiles.py` (unit).
- [x] 7.3 Compose the workers — `introduction_retention` (custody's `IntroductionRetentionSweep`), `introduction_rekey` (`IntroductionRekey`, only with RFQs on) and `rfq_deadline` (new, every five minutes by default, `REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS`, discarding through custody's `discard` the held contact of every pending response whose RFQ's deadline passed, in the transaction marking it) — each on its own timer reading the process time source, with `pause`, `resume`, `run-cycle` and `preview` under `/admin/lifecycle/<loop>/` behind the administrator key and its status in `/admin/status` (D11, D12, D23's "worker seam patching a class attribute": tests step the worker only through these controls). With RFQs on, run the retention sweep until nothing is eligible and one `rfq_deadline` cycle before any RFQ route answers; with RFQs off start whatever custody holds and keep running `introduction_retention` and `rfq_deadline` with their controls, and not `introduction_rekey` (D13). Verify in `test_rfq_custody.py` under injected time (`POST /admin/time`): `rfq_deadline` paused, the clock set past a deadline with a held contact seeded through custody's `hold` and a pending row through the service module, one `run-cycle` discarding it and `/admin/status` reporting the cycle; `preview` of `introduction_retention` reporting and changing nothing; a registry restarted with RFQs off and no keyset redacting an introduction once its window passes; a registry restarted with RFQs on after a window passed redacting before the first RFQ read answers.
  Done: `custody.py` composes `introduction_retention`, `introduction_rekey` (RFQs on only) and
  `rfq_deadline` (`rfq_deadline.py`, a worker with custody's gate, lock, preview and status;
  `REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS`, 300 by default), each on its own timer; an unknown loop
  is answered 404 naming those running. Startup with RFQs on drains the sweep, then runs the
  deadline worker, before serving. The deadline cycle locks each due RFQ as RFQ writes do. The
  registry client gains `pause_loop`, `resume_loop`, `run_loop_cycle`, `preview_loop`,
  `delete_introduction` and `AdminStatusResponse.loops`. Differs from the plan: the pending response
  is seeded as a row, since responding is section 9's. `test_rfq_custody.py` (application
  integration through the lifespan and the typed client, under injected time, both databases): the
  task's cases, the three loops with RFQs on, a wrong key 401; the client's unit tests and
  `test_client_parity.py`.
- [x] 7.4 Add `registry-migrate --redact-restored-introductions [--preview]`, through custody's `preview_restored` and `redact_restored`, closing every pending response as a takedown does, in one transaction, reading no keyset, and `DELETE /admin/introductions/{id}` through custody's deletion (D12). Verify in `test_rfq_custody.py` and the migrate command's tests: on a seeded database the redaction leaving no contact and no pending response, `--preview` reporting and changing nothing, run with no keyset configured; one introduction deleted by the administrator route.
  Done: `registry-migrate --redact-restored-introductions [--preview]` refuses a database not at
  the head, then runs custody's `redact_restored` and closes every pending response `closed`, in one
  transaction; `DELETE /admin/introductions/{id}` redacts through custody's `redact` and converges.
  `test_rfq_custody.py` (command integration through `migrate.main`, both databases; the deletion,
  application integration); `tests/unit/test_migrate_arguments.py` (unit).
- [x] 7.5 Verification point: `make test-registry` and `make test-registry-postgres` pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: `e2e_buyer_rfq` (section 11) runs against a registry composing custody. None is owed beyond section 6's CI job, which now covers this section's suite on PostgreSQL.
  Done: `make test-registry` (unit 328, integration 302, 279 PostgreSQL-skipped),
  `make test-registry-postgres` (custody 115, registry 279) and
  `change-workflow run pre-commit add-buyer-compute-rfqs` pass.

### Section 7 notes

- **Recorded, not fixed.** `RfqDeadline` repeats custody's lifecycle gate, since custody's
  `LifecycleWorker` is private; publishing it is custody's to decide, and no change owns it. A
  failed cycle is logged and not kept in the status, and `pause` answers `paused` while a timer
  cycle finishes (the status's `at_gate` says when it has).

## 8. The registry chart, the development keyset, and the stacks

Delivers D13's deployment: RFQs on by default in the chart with the keyset mounted from a
Secret, refused at render without one, and a committed public development keyset for
local values, the compose stacks and the lanes ("The registry chart enables RFQs").
Touches `helm/charts/registry/` (`values.yaml`, a new `values.schema.json`,
`templates/configmap.yaml`, `templates/deployment.yaml`, `tests/test_render.py`), the umbrella's
`helm/values.yaml`, `helm/values.schema.json` (`registryInstance`) and `helm/local-values.yaml`,
`helm/scripts/topology-secrets.sh`, `helm/tests/test_release_topology.py`, a new keyset under
`dev-env/registry/` documented beside the storefronts' in `dev-env/identities/README.md`, the
registry profiles in `dev-env/registry/`, and the compose files running a registry
(`compose/registry.yml`, `compose/registry.dev.yml`, `compose.vms-lane.yml`, `compose.vms-local.yml`,
`compose.apicredits-lane.yml`, `compose.apicredits-local.yml`, `compose.bare-metal.yml`,
`compose.bare-metal-local.yml`, `domains/*/compose.yml`, `core/registry/docker-compose.yml`).

- [x] 8.1 Commit a public development keyset under `dev-env/registry/` (generated through `arkhai-keyset-aead`'s tooling, labelled as never for a public network) mount it read-only in every compose stack's registry service, and name it with `REGISTRY_RFQS_ENABLED=true` in the registry profiles those stacks load (D13). Verify with `scripts/tests/test_lane_compose.py` and the compose stacks' other tests, asserting each stack's registry mounts the keyset and enables RFQs.
  Done: superseded in part by "Triage of implementation review 40" (42 O3): the development keyset
  is the secret profile `dev-env/registry/config-introduction-custody.env` (primary key id
  `951380458`), which the compose stacks layer, documented in `dev-env/identities/README.md`'s "The
  introduction custody keysets". Every registry profile (`registry-a`, `registry-b`,
  `compute-registry`, `api-credits-registry`, `bare-metal-registry`) turns RFQs on, both filter
  specifications deriving a declaration. `scripts/tests/test_committed_stack_values.py` (static
  configuration). Differs from the plan: the base files (`domains/*/compose.yml`,
  `compose.bare-metal.yml`) bind nothing, as `compose-stacks.md` requires, and the operator-facing
  `compose/registry.yml`, `compose/registry.dev.yml` and `core/registry/docker-compose.yml` keep the
  application's default, RFQs off.
- [x] 8.2 Give the registry chart `rfqs.enabled: true` and `rfqs.keysetSecret` (an existing Secret's name and key), render `REGISTRY_RFQS_ENABLED` into the ConfigMap and mount the Secret's key read-only as the file `REGISTRY_INTRODUCTION_CUSTODY_KEYSET_FILE` names; refuse `rfqs.enabled` true with no `rfqs.keysetSecret` in a new values schema of the registry chart's, so the chart rendered alone refuses it, and in `helm/values.schema.json`'s `registryInstance`, so the release does; create the development keyset's Secret in `helm/scripts/topology-secrets.sh` and point `helm/local-values.yaml` at it (D13; [`chart-render-tests.md`](../../../../docs/guidance/repository/chart-render-tests.md)). Verify with `helm/charts/registry/tests/test_render.py`: RFQs rendered on by default with the mount; enabled without a keyset Secret refused at render naming the value; disabled rendering no mount; and `helm/tests/test_release_topology.py` rendering the release with local values.
  Done: superseded by "Triage of implementation review 40" (42 O3): the chart passes
  `config.rfqsEnabled` (default true), the keyset travels in the registry's secret profile, and the
  chart's `rfqs` block, keyset mount and values schema and the umbrella's `registryRfqs` are
  removed. Chart 0.4.0, umbrella 0.8.0. `helm/charts/registry/tests/test_render.py` (chart render);
  `helm/tests/test_release_topology.py` (chart render, the local release);
  `scripts/tests/test_change_build_and_helm_targets.py` (release tooling: what
  `topology-secrets.sh` writes).
- [x] 8.3 Verification point: `make test-deployment-packaging` (the chart render and compose tests) passes, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: every lane's registry starts with RFQs on and the keyset, so every scenario runs against it; `e2e_buyer_rfq` (section 11) uses it. The `helm` evidence kind renders and deploys the chart with local values.
  Done: `make test-deployment-packaging` (1539, and every chart render check) and
  `change-workflow run pre-commit add-buyer-compute-rfqs` pass.
  `docs/development/DEPLOYMENT_AND_CONFIG.md` and `docs/guidance/repository/chart-render-tests.md`
  describe the keyset's delivery and the render tests.

### Section 8 notes

- **For closeout.** `docs/operator-handbook.md`'s "Upgrading a deployment" takes the bullet 12.9
  names for chart 0.4.0 and umbrella 0.8.0, which turn RFQs on by default.

## 9. Responses, consent, selection, and introductions

Delivers the respondent's side and the introduction (D10, D11, D16's consent records,
D18 for these routes; "RFQ writes grant to accounts under fixed roles" for respond and
withdraw, "One pending response per respondent", "Consent is bound to what each party was
shown", "Selection completes a private introduction", "A pending response settles exactly
once", "Response contacts live in introduction custody", "Each party lists its own RFQs
and responses" for `rfq.responses.list_own`, "Each RFQ route declares its exact retry",
the consent record of "An RFQ write's request is kept for the administrator"). Touches
`core/registry/src/core_registry/` (a new `rfq_responses.py` service module, `rfqs.py`,
`rfq_records.py`, `api/rfq_routes.py`), `core/registry-client/src/registry_client/`, and
their tests.

- [x] 9.1 Implement respond, `RECORDED` under the role `seller` with accounts granted, and withdraw and dismiss, `RECORDED`: a response carries `counterparty`, `consent` (the literal `true`), `disclosed` (custody's retention disclosure and `latest_respond_by`), a contact (custody's validator) and an optional `node_count` at most the RFQ's, or any or none when the RFQ states none; the owner may not respond; a changed counterparty is refused `rfq_counterparty_changed` and a changed disclosure `stale_disclosure`, holding nothing; `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` (default 100) is checked in the creating transaction; the one-pending rule is the partial unique index, an insert's conflict refused, never a check before the insert; the contact is held through custody's `hold` under the response id; the consent record is written in the same transaction; the recorded answer carries no contact; withdrawal (by the respondent) and dismissal (by the owner) `discard` the contact in the transaction settling the response; close (section 4) now discards every pending response's contact in its transaction; a pending response reads `expired` once the deadline passes (D10, D11, D16, D19). Verify with application-integration cases in a new `core/registry/tests/integration/test_rfq_responses.py` through the typed client: a partial response accepted; a response to an RFQ stating no count with none; the owner's response refused; both stale-consent refusals holding no contact; two concurrent responses from one respondent creating exactly one, contended from two sessions on SQLite and through the gate on PostgreSQL (D23's "one-pending rule never contended"); dismissal and close leaving custody holding no contact; a pending response reading `expired` past the deadline; the respond retry's recorded answer with no contact; a principal that never published a listing responding; a deadline move naming the version read before a response arrived applied, not stale; after a close naming a replacement, each respondent reading `closed`, its own response and the replacement, while a non-party reads the RFQ as unknown.
  Done: `rfq_responses.py`'s `RfqResponses` holds respond, withdraw, dismiss, select, the
  respondent's list and the introduction's read and end; `rfqs.py` gains the response states, the
  reader-scoped views and `settle_pending`; `rfq_records.py` writes the consent records (signer
  principal, account, request id, signing time, counterparty, disclosure). Respond locks the RFQ and
  refuses in order: the owner 403 `rfq_owner_may_not_respond`; an RFQ not open 409 `rfq_not_open`
  to a past respondent, 404 to anyone else; `rfq_counterparty_changed`; `stale_disclosure`; a count
  above the RFQ's 422. It then locks the principal's stripe for the cap and inserts, a conflict on
  `ux_rfq_responses_one_pending` answered 409 `rfq_response_pending`, before `hold` and the record.
  Close and the deadline worker settle pending responses through `rfq_deadline.settle_responses`.
  Differs from the plan: withdraw and dismiss are
  `POST /rfqs/{rfq_id}/responses/{reference}/withdraw|dismiss`, addressed by the respondent
  reference, the one handle both parties hold; the consent record's `disclosed` is the request's,
  verified equal to the current disclosure before it is written.
  `core/registry/tests/integration/test_rfq_responses.py` (application integration through the
  typed client, both databases): the task's cases, each refusal leaving no response, record or held
  contact, both consent records read back field by field; library integration:
  `test_two_responses_racing_from_one_respondent_create_exactly_one` and
  `test_two_responses_racing_at_the_pending_cap_create_exactly_one`; `test_write_admission.py`
  (application integration: a gated respond admitted on an account, its record naming the
  certificate's issuer and subject); `tests/unit/test_rfq_wire_models.py` and
  `test_config_profiles.py` (unit).
- [x] 9.2 Implement `rfq.responses.list_own`, `RERUN`: the respondent's responses in every state until purge, paged, each entry the response id, RFQ id, state, node count, creation time and `request_id` from the consent record, only to the respondent; and the owner's view of responses in the RFQ detail with each respondent's reference, a respondent seeing only its own (D3, D18). Verify in `test_rfq_responses.py`: an uncertain respond resolved by its request ID; another principal never seeing `request_id`; a non-party's detail with no response.
  Done: `GET /rfqs/responses/own`; the RFQ detail gains `responses`: every response for the owner,
  the reader's own for a respondent, none for anyone else; a respondent reads an RFQ it responded to
  in any state. `test_rfq_responses.py` (application integration):
  `test_an_uncertain_respond_is_resolved_by_its_request_id`,
  `test_each_reader_sees_the_responses_its_part_allows` and
  `test_respondents_read_a_closed_rfq_naming_its_replacement_and_a_non_party_does_not`; library
  integration, since the typed client's models drop a field they do not name:
  `test_the_owner_s_detail_carries_no_request_id`.
- [x] 9.3 Implement select, `RERUN` under the role `buyer`: it names the respondent's reference, `consent`, `disclosed` and the buyer's contact, and promotes the held contact through custody's `promote` into an introduction beside the buyer's, the introduction's id the RFQ introduction's id, in one transaction with the response's state and the consent record; the owner may select several respondents and the RFQ stays open; a repeat is answered as applied from custody's introduction record before any check governing a new selection, the deadline included (D10, D11, D18). Selection, withdrawal, dismissal, close and takedown settle a response exactly once. Verify in `test_rfq_responses.py`: two selections making two introductions, each readable only by its pair, the RFQ open; selection racing withdrawal, dismissal and close, each from two sessions, exactly one applying; a withdrawn response's selection refused with no introduction; a selection's exact retry after the deadline answered as applied; the identity specification's rerun test — select, the respondent ends the introduction, the selection's exact retry finds it ended.
  Done: `POST /rfqs/{rfq_id}/select`: a response already selected is answered from custody's
  `promote` before any other check (a redacted outcome read as applied, a conflict 409); otherwise,
  under the RFQ's lock, open, pending and the disclosure are checked, then `promote` beside the
  state, the introduction id and the consent record. `test_rfq_responses.py` (application
  integration): the task's cases and three runs of `request_replay`'s double-dispatch harness (the
  respondent's end, the deadline passing, the retention disclosure changing); library integration:
  selection racing withdrawal, dismissal and close. `test_publisher_rotation.py`'s guard over
  `RERUN` routes names `rfq.select` and `rfq.introduction.end`.
- [x] 9.4 Implement introduction read and end, `RERUN`, admitting either role, through custody's read and `end`; a reveal carries custody's retention disclosure; only the pair may read or end it (D10, D11, D14). Verify in `test_rfq_responses.py`: each of the pair reading the other's contact and the disclosure; a third principal refused; an end by either making a later read answer ended; the rerun test for end.
  Done: `GET /rfqs/introductions/{introduction_id}` and `POST …/end`, under `buyer` or `seller`;
  anyone but the pair is answered 404 `rfq_introduction_not_found`; the read carries the other
  party's contact, `revealed_at` and the disclosure; after an end both read 410
  `introduction_payloads_deleted`, the storefronts' deleted outcome. `test_rfq_responses.py`
  (application integration), the end through the double-dispatch harness.
- [x] 9.5 Add the client methods for respond, withdraw, dismiss, select, `rfq.responses.list_own`, and introduction read and end. Verify with `core/registry-client/tests/` (unit) covering each method's models.
  Done: `respond_to_rfq`, `withdraw_rfq_response`, `dismiss_rfq_response`, `select_rfq_response`,
  `list_own_rfq_responses`, `get_rfq_introduction` and `end_rfq_introduction` on both clients, with
  `RfqResponseView`, `RfqResponseOwnList`, `RfqIntroduction`, `RfqIntroductionEnded` and
  `RfqDetail.responses`. `core/registry-client/tests/test_rfqs.py` and `test_auth.py` (unit);
  `core/registry/tests/unit/test_client_parity.py` (unit).
- [x] 9.6 Verification point: `make test-registry`, `make test-registry-client` and `make test-registry-postgres` pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: `e2e_buyer_rfq` (section 11) responds, selects and reads introductions. None is owed beyond section 6's CI job.
  Done: `make test-registry` (unit 355, integration 339 on SQLite), `make test-registry-client`
  (166), `make test-registry-postgres` (custody 115, registry 316), `make -C core/buyer test` (313)
  and `change-workflow run pre-commit add-buyer-compute-rfqs` pass.

### Section 9 notes

- **Dependencies.** The registry declares `arkhai-kit-introduction-custody-contracts`, whose
  contact validator the wire model calls and whose deleted-outcome code the 410 carries, as
  `docs/guidance/repository/published-packages.md` states.

## 10. Takedown, the administrator's read, and the purge

Delivers D17 and D19's purge ("An operator can take an RFQ down", "An operator can read
an RFQ's state and records", the purge of "The deadline worker discards contacts and purges
ended RFQs", "The RFQ flow ends at the introduction"). Touches
`core/registry/src/core_registry/` (`rfqs.py`, `rfq_deadline.py`, `api/admin_routes.py`,
`config.py`), `core/registry-client/src/registry_client/`, and their tests.

- [x] 10.1 Implement `POST /admin/rfqs/{rfq_id}/takedown` (empty body, `RECORDED`, behind the administrator key): close every pending response and `discard` its contact in one transaction, leave introductions as they are, set the state `taken_down`, increment `version`, set `ended_at`, free the owner's open slot; final, a repeat answered as applied changing nothing; no reason recorded (D17). And `GET /admin/rfqs/{rfq_id}`: the RFQ, its responses' states, the create's request record and each consent record, never a contact. Add both to the registry client. Verify with application-integration cases in a new `core/registry/tests/integration/test_rfq_takedown.py` through the typed client: a takedown with one pending response and one introduction — the response closed without a contact, the introduction still read by its pair, the owner reading `taken_down`, a non-party reading unknown; a repeat changing nothing; a takedown racing a selection settling one outcome; the administrator's read carrying the create record (verifying against the stored body), a selected response's consent record naming the respondent's principal, the buyer reference and the disclosure, and no contact; a respondent's own read carrying neither record.
  Done: `rfq_administration.py`'s `RfqAdministration.take_down` and `read` behind
  `POST /admin/rfqs/{rfq_id}/takedown` and `GET /admin/rfqs/{rfq_id}` in `api/admin_routes.py`,
  served whether or not RFQs are offered and listed among the admission core's unauthenticated
  paths. The takedown locks the RFQ, settles its pending responses through `settle_pending`
  (`closed`, or `expired` once the deadline has passed), sets `taken_down_at`, `ended_at` (the
  deadline, when it had passed) and `version + 1`, and answers the administrator's read: the RFQ,
  its stored body, the create's request record, and each response's principal, reference, state and
  consent records. Client: `take_down_rfq`, `get_admin_rfq`, `RfqAdministratorView`,
  `RfqAdministratorResponse` and `RfqConsentRecordView`. Differs from the plan: the takedown
  converges on the RFQ's state rather than being `RECORDED`, an administrator route being unsigned
  (D18, as amended by 40 takedown-retry). `core/registry/tests/integration/test_rfq_takedown.py`
  (application integration through the typed client, both databases; library integration for the
  race with a selection and the two services' whole answers);
  `core/registry-client/tests/test_admin_time.py` and `test_client_parity.py` (unit).
- [x] 10.2 Add the purge to `rfq_deadline`: a closed, expired or taken-down RFQ, its responses and its records are deleted once `REGISTRY_RFQ_RETENTION_SECONDS` (default 90 days; startup refuses a value below `REGISTRY_INTRODUCTION_RETENTION_SECONDS`, naming both) have passed since it ended and every introduction it authorizes is redacted or deleted, and not before (D19, 20 F6). Verify in `test_rfq_takedown.py` under injected time through the workers' controls: an RFQ past its retention with its introductions redacted purged in one cycle; with `introduction_retention` paused and an unredacted introduction, the RFQ, its responses and the introduction remaining and the pair still reading it, then purged after the sweep resumes; and the startup refusal of a short retention naming both settings.
  Done: `REGISTRY_RFQ_RETENTION_SECONDS` (default 7,776,000), refused by a settings validator below
  `REGISTRY_INTRODUCTION_RETENTION_SECONDS` naming both, passed to `RfqDeadline`. Each cycle purges
  a batch of ended RFQs (closed, taken down, or expired at `respond_by`) once the retention has
  passed, with no response pending and no introduction custody holds unredacted, read through
  custody's keyless predicate `is_unredacted`, so the registry names no custody table. It deletes
  the consent records, responses, create record and RFQ, clears a retained RFQ's `replacement`
  naming it, and reports `purged`; `preview` lists `purgeable`. `test_rfq_takedown.py` (application
  integration, stepped through `/admin/lifecycle/*` and `/admin/time`): the task's cases, an expired
  RFQ counted from its deadline, an unsettled response holding the purge, a purged replacement
  cleared; `kit/introduction-custody/tests/integration/test_introductions.py` (library integration,
  both databases): `is_unredacted`. Differs from the plan: the short-retention refusal is a settings
  case in `test_config_profiles.py` (unit), not in `test_rfq_takedown.py`.
- [x] 10.3 Verify the flow ends at the introduction (D21): an application-integration case in `test_rfq_responses.py` asserting a completed introduction leaves no deal, reservation or payment state in the registry's tables, which hold none.
  Done: `test_a_completed_introduction_leaves_no_deal_reservation_or_payment` in
  `test_rfq_responses.py` (application integration): only the RFQ tables, custody's and the replay
  table change, and no table is named for a deal, reservation, payment, escrow, settlement or
  provisioning.
- [x] 10.4 Verification point: `make test-registry`, `make test-registry-client` and `make test-registry-postgres` pass, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: no scenario takes an RFQ down or purges; none is owed, since both run on the registry's injected time in its integration suite.
  Done: `make test-registry` (unit 358, integration 355 on SQLite), `make test-registry-client`
  (171), `make test-registry-postgres` (registry 332), `make -C kit/introduction-custody test` (138)
  and `change-workflow run pre-commit add-buyer-compute-rfqs` pass.

### Section 10 notes

- **For closeout.** The operator handbook takes the takedown's procedure (D17); the capability's
  `configuration.md` takes `REGISTRY_RFQ_RETENTION_SECONDS` and
  `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` (12.9); custody's documents take
  `is_unredacted`. The purge leaves custody's tombstones of redacted introductions to custody's own
  retention.

## 11. The respondent's and introduction commands, and the RFQ lane

Delivers the respondent's half of the CLI and the lane D22 names (the respondent's and
the buyer's consent of "The CLI confirms what a party consents to"; D10, D22). Touches
`core/buyer/src/core_buyer/rfq_cli.py` and its tests, `e2e-tests/pyproject.toml`, `e2e-tests/Makefile`
(`E2E_MODULE`, which selects the VM lane's markers), a new scenario under
`e2e-tests/tests/e2e/roles/scenarios/vms/`, the lane's respondent identities under
`dev-env/identities/`, and `e2e-tests/config/config-vms-lane.yml` where the lane names its
buyer and the account double.

- [x] 11.1 Add `market rfq respond`, `withdraw`, `responses` (`rfq.responses.list_own`), `dismiss`, `select` and `introduction show|end`: `respond` and `select` read the descriptor's `rfqs.retention` and the RFQ's `buyer_reference` and `latest_respond_by` (or the response's reference), show the counterparty, the disclosure and the contact, and ask to confirm; without a terminal they take `--counterparty`, `--contact-file` and `--consent`, echo the disclosure they read, refuse sending anything when an input is missing, naming it, and answer in JSON with `--json`; a stale-consent refusal is explained, naming what changed (D10, D14). Verify with unit tests in `core/buyer/tests/unit/test_rfq_cli.py`: the interactive preview's content; a non-interactive respond without `--consent` sending nothing and naming it; `--json` output; and an application-integration case driving respond, select and `introduction show` against the composed registry.
  Done: `respond`, `withdraw`, `responses`, `dismiss`, `select` and an `introduction` group with
  `show` and `end` in `core/buyer/src/core_buyer/rfq_cli.py`. The respondent's commands sign as
  `seller`, the owner's as `buyer`, and `introduction show|end` under `--role buyer|seller` (default
  `buyer`), since each party reads an introduction under its own part; `select` names the response
  by `--counterparty`, its respondent reference. A terminal is stdin and stdout both being one
  (`interactive()`, a predicate seam beside the factories). A `stale_disclosure` refusal names the
  part of the disclosure that changed. `core/buyer/tests/unit/test_rfq_cli.py` (unit);
  `core/buyer/tests/integration/test_rfq_commands.py` (application integration: create, a partial
  respond, select and `introduction show` by both parties against the composed registry with
  custody and the development keyset).
- [x] 11.2 Add the lane scenario `e2e_buyer_rfq` (marker in `e2e-tests/pyproject.toml`, selected in `E2E_MODULE`, scenario `test_buyer_rfq.py` in `e2e-tests/tests/e2e/roles/scenarios/vms/`, the shape of the abandoned branch's two scenarios, placed in the VM lane's scenarios and not under `scenarios/core/`, D23): against `registry-b`, whose write gate is on and which pins the account double's issuer, a buyer and two respondents each log in through `tools/account-lane-double` with `market login` (respondent identities and their registry read key added beside the lane buyer's); the buyer creates an RFQ from the CLI; a respondent finds it by `region` and `start_from`; both respond, one with a partial count; the buyer selects both; and each pair reads the other's contact (D22). Verify by running the scenario against the local VM lane.
  Done: `e2e-tests/tests/e2e/roles/scenarios/vms/test_buyer_rfq.py`, marker `e2e_buyer_rfq`, taking
  the VM lane's holds and cleanup: each party signs in with `market login` through
  `AccountLoginStages.code_login`, its principal its account's key; the buyer's `market rfq create`
  carries a note `show` renders; a respondent's `search --query 'region=DE start_from>=<latest start>'`
  finds it with no note; responses of 2 and 4 nodes; both selected; each pair reads the other's
  contact, a non-party refused `rfq_introduction_not_found`; the RFQ closed. Differs from the plan:
  no respondent identity or registry read key is committed. Each party signs with the key its login
  writes and presents the stack's write-scoped bootstrap key, since `registry-b` gates reads and a
  write sending a read-scoped key is refused rather than falling back to the account; the lane's
  writes are granted by that key, and an account-granted write is proven only in
  `test_write_admission.py` (5.2's create, 9.1's respond). `make test-e2e-unit` (unit) admits the
  module under the lane-hold, cleanup-order and no-pause checks.
- [x] 11.3 Verification point: `make test-core` and `make test-e2e-unit` pass, `e2e_buyer_rfq` passes against the local VM lane, and `change-workflow run pre-commit add-buyer-compute-rfqs` reports no failure. End-to-end: `e2e_buyer_rfq` in the VM lane, gathered by the `pipeline` evidence kind on every validation; the `helm` kind reports it not run against Helm, which does not serve it.
  Done: `make test-core` (the core buyer 328) and `make test-e2e-unit` (1775) pass; the system-level
  run `make -C e2e-tests test-e2e-vm E2E_MODULE=e2e_buyer_rfq E2E_VMS_PROJECT=add-buyer-compute-rfqs-vm`
  built the lane from this checkout and passed (12 passed); `change-workflow run pre-commit
  add-buyer-compute-rfqs` passed.

### Section 11 notes

- **The lane's grants.** Every lane registry either gates reads, so every request sends a key, or
  leaves writes open; a lane proving an account-granted write needs a registry gating writes with
  reads open, or a client sending its key on reads alone, neither in this change's design.
- **For closeout.** 12.9's `docs/buyer-quickstart.md` "## 8. Request compute" takes the
  respondent's and introduction commands, `select --counterparty`, `introduction show|end` under
  `--role buyer|seller`, and `--counterparty`, `--contact-file`, `--consent` and `--json` for a run
  without a terminal; `TESTING.md`'s "Private Service Dependencies" names `e2e_buyer_rfq`, its
  parties signed in through the account double and their writes granted by the stack's write key.

### Triage of implementation review 40

The round's fixes, from the triage of review 40, validation 41 (passed) and the owner's notes 42.
They supersede the completed notes of 7.2, 8.1 and 8.2 where those describe the keyset file, its
Secret and the chart's schema, and of 4.1 and 4.2 where they describe a lock row per principal.

- **42 O3 and O1: the keyset in the secret profile, validated by the settings (sections 7, 8).**
  `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` carries the keyset's Tink JSON text (`repr=False`);
  `Settings.custody_keyset()` loads it through custody's `load_keyset`, and a model validator calls
  it, so with RFQs on a missing or unusable keyset refuses the settings naming the setting, never
  the text. `main.py` passes `keyset=settings.custody_keyset()` to `open_registry_custody`, and the
  stored-keys check stays at startup. The chart passes `config.rfqsEnabled` (default true) and
  nothing else for RFQs; `local-values.yaml` points the API-credit alias at the registry's
  `arkhai-registry-runtime` secret profile; `topology-secrets.sh` appends the committed profile's
  keyset line to that Secret's `config-admin.env`. The compose stacks layer
  `dev-env/registry/config-introduction-custody.env`
  (`ACTIVE_PROFILES=<registry>,introduction-custody[,…]`), the one copy of the development keyset.
  `keyset: Any` stays, since custody's `Keyset` type is `keyset_aead`'s, which the registry does not
  declare. Chart render:
  `test_every_local_registry_offering_rfqs_layers_the_secret_profile_carrying_the_keyset`.
- **40 F1: the typed client requires the declaration's ETag (section 5).** Both `search_rfqs` take
  `etag` as a required keyword; the registry keeps listing search's rule. A library-integration
  case proves a search with no ETag evaluated under the current declaration, and a stale one 412.
- **40 F2: fixed lock stripes (sections 4, 9).** `20261209_001_registry_rfqs`, edited in place,
  seeds `LOCK_STRIPES` (1,024) rows of `rfq_principal_locks(stripe)`; `lock_principal` takes the
  stripe `lock_stripe` maps the principal to (the first eight bytes of its SHA-256 digest, modulo
  the count). `core/registry/tests/unit/test_rfq_lock_stripes.py` (unit) and a library-integration
  case on the table; the two cap races pass unchanged.
- **40 takedown-retry (section 10).** Documents only: D18 and the delta's "Each RFQ route declares
  its exact retry" say the takedown converges as an unsigned administrator route.
- **40 F3: the lanes hold their registries' loops (section 11).**
  `compute_deal.registry_loops_held` pauses every loop a registry's `/admin/status` reports until
  each is at its gate and resumes them in a `finally`; each compute lane's `registry_loops_held`
  fixture holds every registry its `lane_time` section names (`registry-a` and `registry-b` in the
  VM lane, `bare-metal-registry` in the bare-metal lane), taken by all 69 modules the two lanes
  select. `test_scenario_lane_holds.py` requires it, and the no-pause check refuses the client's
  `pause_loop` and `resume_loop` and a raw `/admin/lifecycle/<loop>/pause|resume`.
  `deterministic-tests.md` and a `test-compatibility` delta name the registry's loops; closeout
  promotes the companion (12.9).
- **Evidence.** `make test-registry` (unit 364, integration 356 on SQLite),
  `make test-registry-postgres` (custody 116, registry 333), `make test-registry-client` (173),
  `make -C core/buyer test` (328), `make test-deployment-packaging` (1541, and the chart render
  checks) and `make test-e2e-unit` (unit 1779, integration 8) pass, as does
  `change-workflow run pre-commit add-buyer-compute-rfqs`. At `b6457897`'s source the
  required-`etag` client case, `test_rfq_lock_stripes.py` and the stripes integration case fail.
  System level: `make -C e2e-tests test-e2e-vm E2E_MODULE=e2e_buyer_rfq E2E_VMS_PROJECT=add-buyer-compute-rfqs-vm`
  built the lane from this tree and passed (12 passed), the registries reading the keyset from the
  layered profile and held by `registry_loops_held`.

## 12. Closeout

- [x] 12.1 Comment hygiene: run `make check-comment-hygiene` and confirm the comments the change added describe the current system and name no change, task, review or change document; anything to rewrite returns the change to implementation.
  Done: `change-workflow check change-names` and `check task-references` passed, and `make
  check-comment-hygiene` found no change-ID, task-number or change name outside `openspec/`. The
  comments and docstrings the change added (`git diff 2a8e2631e..HEAD -- '*.py'`) were read for
  history wording and references to a review or migration; none needs rewriting.
- [x] 12.2 Import placement: confirm the imports the change added in `core/registry`, `core/registry-client`, `core/buyer`, `kit/introduction-custody`, `kit/resource-pools-contracts`, the storefronts and `e2e-tests` are at module level; one that should move returns the change to implementation.
  Done: no import the change added sits below module level. The two `importlib` loads it added are
  in tests and load what no import statement can name: the region generator script by path
  (`core/registry/tests/unit/test_regions.py`) and the revision module whose name starts with a
  digit (`test_rfq_lock_stripes.py`).
- [x] 12.3 Documentation compliance: re-check D1–D23 against the workflow's placement rules and the repository's placement table (`AGENTS.md`, "Documentation placement"; `openspec/README.md`, "Documentation placement"), and confirm each permanent document written at 12.9 describes the current state with no wording relative to the change.
  Done: each decision's destination checked against the workflow's placement table and the
  repository's: the capability's rules go to its `spec.md` by the archive; rationale and rejected
  alternatives go to its new `architecture.md` as facts about the system; settings go to its
  `configuration.md`; how it is tested goes to its `testing.md`; the cross-system map goes to
  `ARCHITECTURE.md`; procedures go to the operator handbook and the buyer quickstart; rules that hold in any
  repository go to the engineering guidance, each with a neutral example. Each document 12.9 wrote describes the current
  state with no wording relative to the change; `make check-doc-citations` confirms no
  specification, guidance, architecture or handbook names a change. The registry-discovery
  companion's "Query-semantic concurrency" still described `If-Match` as the listing query's
  precondition; it now describes the signed `filter_spec_etag`, as the specification has it.
- [x] 12.4 Narrative compression: shorten completed-task notes in this file to final behaviour, material validation evidence, deferred work and destinations, moving any rationale not already in `design.md` there first.
  Done: the completed-task notes of sections 1–11 and the round's triage were shortened to the
  final behaviour, the proving tests and their levels, deviations from the plan, deferrals and
  destinations, with pass counts kept at each verification point, from about 19,300 words to
  11,200; the handoffs between sections and the compliance checks' fixed-and-declined lists were
  dropped. Decisions made in implementation that the design did not record moved first to
  `design.md`, "Settled in implementation".
- [x] 12.5 Roadmap currency: in `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to sellers who can supply it", update the current state (a buyer posts a structured RFQ from the CLI to a registry that grants RFQ writes to accounts, respondents answer, and selected pairs read each other's contact; the registry composes introduction custody behind `REGISTRY_RFQS_ENABLED`); remove `add-buyer-compute-rfqs`' open-gap row; reword `search-rfqs-in-the-database`'s row to D7's region (listings name regions as free text while RFQs carry country, area and opaque region values); and reword the "Private notes revealed with an introduction" item, since an RFQ now carries a public note shown in its detail (D5) while nothing is revealed only after both consents; name the update in the design-promotion record.
  Done: Goal 9's current state now describes RFQs, account-granted RFQ writes, the registry's
  custody composition and the lane; the change's open-gap row was removed;
  `search-rfqs-in-the-database`'s row now names country, M49 area and opaque region values; and the
  private-notes item says an RFQ's note is public, so only the contacts are revealed with an
  introduction. Named in the design-promotion record.
- [x] 12.6 Campaign index currency: set the row of `add-buyer-compute-rfqs` in `openspec/changes/README.md` to its closeout state and its Notes to what it delivered, leave dependents' `Depends on` (`search-rfqs-in-the-database`, `rotate-registry-account-principals`) for archive cleanup, keep "Unowned work found by `add-buyer-compute-rfqs`" current, run `make check-change-index`, and name the update in the design-promotion record.
  Done: the row is `in closeout`, its Notes saying what the change delivered and where it was
  promoted; dependents' `Depends on` and the campaign's graph are unchanged, left for archive
  cleanup. "Unowned work found by `add-buyer-compute-rfqs`" gained four rows the notes left for
  closeout: no lane proves an account-granted write; specification text behind the code
  (`cli-query-language`'s value types, the declaration derived only with RFQs on, the buyer
  capability's `listing_schema_ids`); custody's private `LifecycleWorker`; and the filter grammar
  in the registry's `api/` with the registry's pre-existing lint failures. `make
  check-change-index` passed. Named in the design-promotion record.
  Closeout review 67's triage (F1) removed the row for specification text behind the code, once
  it promoted that text (12.9), and named the promotion in the change's Notes.
- [x] 12.7 Packaging: run `make check-packaging` and resolve every failure; run `make check-architecture-change CHANGE=add-buyer-compute-rfqs` and confirm the change owns no architecture exception or override row; run `make check-agent-skills` only if the diff touches `.agents/`, `.claude/` or `.codex/`, and confirm whether it does.
  Done: `change-workflow run pre-archive add-buyer-compute-rfqs` passed, exit 0: `make
  check-packaging` (every lock, layer, scope, dependency and kind rule, and the release
  declaration) and `make check-architecture-change CHANGE=add-buyer-compute-rfqs` ("owns no
  architecture row"). The diff touches nothing under `.agents/`, `.claude/` or `.codex/`, so
  `make check-agent-skills` was not owed; `run pre-commit`'s default skills check passed.
- [x] 12.8 End-to-end pipeline: record the run the latest passing validation gathered, its result, and the result of `e2e_buyer_rfq` in the VM lane, from that validation's record, with the CI evidence section 6 owes (`ci tests.yml`, job `test · test-registry-postgres`); dispatch no run.
  Done, from validation 65, which passed at `55795a7e0`, the merged `HEAD` this closeout commit
  is built on. Closeout changes no code, so that evidence describes the code the commit carries,
  and no waiver applies. Pipeline run 48566481974 concluded success on every lane: `e2e-vm` 1258
  passed with `e2e_buyer_rfq` among its modules (its own lines not isolated in the log),
  `e2e-apicredits` 4 passed, and `e2e-bare-metal` and the native Ansible gate succeeded. The run
  covers every registry starting with RFQs on, and the registries' loops held, across the lanes.
  An earlier attempt was environmental: GitHub's API answered HTTP 500 to `gh run watch`, and a
  new attempt ran on the owner's word. Owed by section 6: `ci tests.yml` run 48563053636, job `test ·
  test-registry-postgres` passed (333 passed, no PostgreSQL variant skipped), with no job failing.
  The Helm kind passed; it does not serve `e2e_buyer_rfq`. No run was dispatched.
- [x] 12.9 Promotion: write the permanent documents and complete the design-promotion record:
  - `openspec/specs/buyer-compute-rfqs/spec.md`, `openspec/specs/registry-discovery/spec.md`, `openspec/specs/introduction-custody/spec.md`, `openspec/specs/storefront-publication/spec.md` and `openspec/specs/test-compatibility/spec.md` by the archive's merge of the deltas (D1–D19, D21, and 40 F3's lane holds);
  - a new `architecture.md` beside the capability's `spec.md` (D1–D8, D10, D11, D13–D19, D21: the declaration's derivation, readers' views and party references, region and containment, consent binding, custody stages, the switch and wind-down, records, takedown, retries, bounds and purge, with each decision's rejected alternatives as facts about the system), a new `configuration.md` there (D12, D13, D19: `REGISTRY_RFQS_ENABLED`, `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` (in the secret profile), `REGISTRY_INTRODUCTION_RETENTION_SECONDS`, `REGISTRY_RFQ_MAX_HORIZON_SECONDS`, `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL`, `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL`, `REGISTRY_RFQ_RETENTION_SECONDS`, the workers' intervals, the chart's `config.rfqsEnabled` value and the development keyset's secret profile), and a new `testing.md` there (D22: the typed-client proof of account-granted writes, the races proven on both databases, the lane), each guidance file carrying `tags` frontmatter; a row for the capability in `openspec/specs/README.md`, "Capabilities";
  - `openspec/specs/registry-discovery/architecture.md`: "Discovery-schema authority" (D4: the RFQ declaration derived from the listing schema; D9: version 10's asking-rate asset pattern, mechanism assets left to their mechanisms, and `sla_min`), "Query-semantic concurrency" (D8: `utc_instant` and `region`, containment, the compiler passing `region` as `in`), "Self-description boundary" (D14: `rfqs`), "Write admission" (D2: the RFQ routes as the routes granting to accounts), and "Retained publication documents", its current limit (D20: the body read whole by `tools/request-replay`'s `read_body` ahead of admission, on every authority);
  - `openspec/specs/registry-discovery/configuration.md`: "Registry descriptor configuration" (D14: `rfqs` from `REGISTRY_RFQS_ENABLED` and the introduction retention), pointing at the new capability's configuration for the RFQ settings;
  - `openspec/specs/introduction-custody/architecture.md`, "The schema and the store" (D12: PostgreSQL as a dialect custody ships, the trigger function, the gate), and `openspec/specs/introduction-custody/configuration.md`, "The development keysets" (D13: the registry's under `dev-env/registry/`);
  - `openspec/specs/storefront-publication/architecture.md`, "Asking rates" (D9: the asset pattern the asking-rate contract declares, checked before publication);
  - `docs/development/ARCHITECTURE.md`, "### Terms" (RFQ, respondent, buyer reference, region; D1, D4, D7), "### One name per concept" (region, never `locations`), and a new "### Requests for compute" under "## Major lifecycle flows" (the RFQ flow as a short sequence: post, search, respond, select, introduction);
  - `docs/development/DEPLOYMENT_AND_CONFIG.md`: the registry's RFQ settings, the keyset in the registry's secret profile and the chart's `config.rfqsEnabled` default (D12, D13), in "Kubernetes: ConfigMap and Secret mounting";
  - `docs/development/TESTING.md`, "Private Service Dependencies" (D22: `e2e_buyer_rfq` in the VM lane, the buyer and two respondents logged in through the account double) and "### 2. Integration Tests" (D12: the registry's PostgreSQL gate, `make test-registry-postgres` and its CI job);
  - `docs/operator-handbook.md`: a new "## RFQs on a registry" with "### Switching RFQs on and off" (D13: wind-down), "### Reading custody's status and stepping the workers" (D12), "### Taking an RFQ down" (D17), "### Ending one introduction" (D12) and "### Redacting a restored backup" (D12), and a bullet in "Upgrading a deployment" for chart 0.4.0 and umbrella 0.8.0, which turn RFQs on by default: an upgraded release's registry secret profile, and the API-credit alias's where it is enabled, carries `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`, or its values set `config.rfqsEnabled: false`, else the registry fails to start naming the setting (D13, 42 O3);
  - `docs/buyer-quickstart.md`: a new "## 8. Request compute" (D3, D5, D10, D15: posting, searching as a seller, responding, selecting, reading an introduction, non-interactive consent flags);
  - `docs/guidance/engineering/implementation.md`, "Operator lifecycle controls" (D13: a subsystem switched off winds down with reduced function, keeps running the cleanup that needs no secret, and never refuses to start over state it left behind), with a neutral example;
  - `docs/guidance/engineering/messaging.md`: a new section "Values travel in canonical units" (D6: values are stored and exchanged in canonical units such as seconds, and the units people think in are the clients' presentation), with a neutral example;
  - D22's lane in `TESTING.md` as above; D23: no permanent destination, as the proposal records;
  - `openspec/specs/test-compatibility/architecture.md`, "Lane time and the doubles' controls" (40 F3: every compute lane holds the lifecycle loops of each registry it runs, beside its storefront's and provisioning's timers);
  Run `make check-spec-index CHANGE=add-buyer-compute-rfqs`.
  Done: written as listed, the design-promotion record naming each location by heading: the new
  `buyer-compute-rfqs/architecture.md`, `configuration.md` (tagged `repository, configuration`) and
  `testing.md` (tagged `repository, testing`), and its row in `openspec/specs/README.md`; the
  registry-discovery companion's five sections and its configuration; introduction custody's
  companion and configuration; storefront publication's "Asking rates"; test compatibility's "Lane
  time and the doubles' controls"; `ARCHITECTURE.md`'s terms, "One name per concept" (now six
  concepts) and "Requests for compute"; `DEPLOYMENT_AND_CONFIG.md`; `TESTING.md`'s two sections;
  the operator handbook's "RFQs on a registry" and its upgrade bullet, placed in "What the upgrade
  from v0.3.0 changes", the list of what an upgrade changes; the buyer quickstart's "8. Request
  compute"; `implementation.md`'s and `messaging.md`'s rules. `make check-spec-index
  CHANGE=add-buyer-compute-rfqs` passed; no capability the change touches has an `index.md`. Not
  promoted, for the closeout review: `cli-query-language`'s DSL requirement lists value types
  without `utc_instant` and `region`, and no specification states the buyer capability's
  `listing_schema_ids`; each needs a specification change no delta carries, and is an unowned row
  (12.6).
  Promoted at closeout review 67's triage (F1), by hand after the archive: `cli-query-language`'s
  "Common comparison grammar" lists `utc_instant` and `region` among its value types;
  `buyer-compute-rfqs`' "The RFQ declaration is derived from the listing schema" derives the
  declaration at startup with RFQs on and none with them off, with a scenario for each; and
  `market-composition`'s new "A buyer capability names the listing schemas it reads" states
  `listing_schema_ids` and the RFQ commands' match against it. The archived deltas are left as
  the archive merged them.
- [x] 12.10 Guidance placement: read the guidance this change added or rewrote — `implementation.md`'s and `messaging.md`'s sections and the new capability's `testing.md` and `configuration.md` — against the layer test, adjacency and exception placement, move anything misplaced and re-point its citations within the inert paths, and run `make check-guidance`.
  Done: `messaging.md`'s "Values travel in canonical units" and `implementation.md`'s wind-down
  paragraph hold without the workflow or this repository and carry neutral examples (a booking's
  term, a messaging feature), so they are engineering; the capability's `configuration.md` and
  `testing.md` pertain to the one capability and sit beside its specification. Nothing moved. `make
  check-guidance` and `change-workflow check guidance add-buyer-compute-rfqs` passed.
- [x] 12.11 Documentation citations: run `make check-doc-citations CHANGE=add-buyer-compute-rfqs` and resolve every match, then `change-workflow openspec validate add-buyer-compute-rfqs --strict`.
  Done: `make check-doc-citations CHANGE=add-buyer-compute-rfqs` and `make check-citations
  CHANGE=add-buyer-compute-rfqs` passed, and `change-workflow openspec validate
  add-buyer-compute-rfqs --strict` reported the change valid. `change-workflow run pre-commit`
  before the archive failed one check, as expected: the capability index links
  `buyer-compute-rfqs/spec.md`, which only the archive creates. Every other check passed, and the
  run after the archive is the one that must pass (12.12).
- [x] 12.12 Archival: `change-workflow openspec archive add-buyer-compute-rfqs -y`, creating `openspec/specs/buyer-compute-rfqs/spec.md` and merging the deltas into `openspec/specs/registry-discovery/spec.md`, `openspec/specs/introduction-custody/spec.md`, `openspec/specs/storefront-publication/spec.md` and `openspec/specs/test-compatibility/spec.md`, as the last step.
  Done: archived as `openspec/changes/archive/2026-12-10-add-buyer-compute-rfqs/`, the deltas
  merged, since no permanent spec held them: `buyer-compute-rfqs/spec.md` created (35
  requirements, its placeholder Purpose replaced by the capability's), and into
  `registry-discovery` (5 added, 1 modified), `introduction-custody` (1 added),
  `storefront-publication` (1 added, 1 modified) and `test-compatibility` (1 modified). Each
  merged requirement reads once, as its delta stated it, and nothing else in those specs changed.
  The index row links the archived directory, and `change-workflow run pre-commit` passed after
  the archive.
