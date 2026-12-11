# Tasks — inventory-api-family-routes

Decisions are `design.md`'s (`D1`–`D10`); requirements are the deltas' under
`specs/`. The change lands on `dev`, so every command taking a base takes
`origin/dev`. `change-workflow run --base origin/dev pre-commit
inventory-api-family-routes` runs the repository's functional checks before
each commit; it may report only `dev`'s own row of
`openspec/changes/README.md` in the index check and the `owner` fields of the
four exception rows of `docs/development/ARCHITECTURE.toml` (287, 295, 303,
311), which the owner accepted for this change (workflow log seq 1). A section
that changes a package's source steps that package's version once against
`origin/dev` when it is the first section to change it, incompatibly where
the section removes or changes an interface, and rebuilds the wheelhouse and
locks (`make dist-clean && make dist && make lock`).

## 1. Routes at the authority

Delivers the route record and its registration at the family's authority,
with nothing a lane does today refused. Implements D1, D2, D4, D5 and
`api-family`, "The authority holds the provider's routes", except its
operator-only capacity declaration (section 6).

Touches `domains/api/authority` (`models.py`, `migrations.py`,
`route_services.py`, `admission.py`, `initialization.py`, a routes module),
`domains/api/contracts` (`routes.py`, `models.py`, `refusals.py`),
`domains/api/client`, the two service roots (`domains/inference/service`,
`domains/apicredits/service`: configuration, container, `main.py`), and each
domain's vocabulary package for its resource block (`domains/inference/src`,
`domains/apicredits/src`).

- [x] 1.1 Add the endpoint record: a table of the authority keyed by route
      identity holding `base_url`, with its migration in the authority's
      chain after the existing baselines (D2). Proven by the authority's
      migration-chain tests, and by the API-credits service's floor-adoption
      test still adopting a v0.3.0 database (`deployment-state`, "A v0.3.0
      API-credit database is adopted").
      Done: `route_endpoints` (`RouteEndpointRecord`) by migration
      `20261206_001_routes`, after `grant_terms`; it also creates
      `definition_document_imports`, the digest table 1.5 needs. Library
      integration: the authority's and the credits service's
      `test_migrations.py`, floor adoption unchanged; 40 passed.
- [x] 1.2 Add each domain's resource block as a validated model selected by
      `kind` — inference: `model_id`, `served_model_name`, `artifact_ref`,
      `artifact_digest`, `api_style`, `context_length`,
      `max_completion_tokens`, `quantization`, `architecture`,
      `supported_parameters`, `provenance`; API credits: `service`,
      `openapi_url` — each naming its service identity, and pass the domain's
      validator to the authority through its profile (D2). Unit tests per
      domain, including a block of another domain's kind refused.
      Done: `InferenceRouteResource` (`arkhai_inference.routes`) and
      `ApiCreditsRouteResource` (`arkhai_apicredits.routes`), each a
      `RouteResource` naming `KIND` and `service_identity`;
      `CapacityProfile.route_resource` carries it. Unit: inference 24
      passed, API credits 8. Differs from the plan: the base lives in
      `arkhai_api_contracts.models`, so both domains and the authority bind
      one type, and the credits service root depends on
      `arkhai-apicredits-domain`. The credits block's kind is
      `apicredits.v1`, as D2 spells it, not the listing kind
      `api_credits.v1`: for the owner to confirm (section 4).
- [x] 1.3 Register a route in one transaction under the ledger's
      serialization: the capacity declaration with the block as the single
      attribute `api_resource`, and the endpoint record; the address checked
      as an absolute `http` or `https` URL and never probed (D2). Refuse a
      second enabled route with one service identity in a pool, a changed
      service identity against the stored declaration's `api_resource`, and,
      where the stored declaration states none, a service no issuance grant
      on the resource names, naming those recorded; admit one of several;
      check nothing with no grant (D4). Library integration tests for each
      scenario of the requirement that names a registration.
      Done: `RouteRegistry` (`arkhai_api_authority.routes`), `kit/site`
      unchanged: it reads stored declarations through `list_resources`,
      then holds the key service's lock and `ledger.serialized()` (issuance's
      order) through its commit. Refusals: `route_resource_invalid`,
      `route_service_taken`, `route_service_changed`,
      `route_service_unrecorded`, `route_pool_unknown`,
      `route_declaration_conflict`; a bad address is a 422 in the wire model
      (`RouteEndpoint`). Library integration: `tests/integration/
      test_routes.py` (33 passed), one case registering one identity from
      eight threads. Until section 6 a seller's capacity declaration can
      still replace a route's. Left as written: a document's entries are
      judged in order, so withdrawing a route and enabling another with its
      identity applies only with the withdrawal first; D4 does not say, and
      the operator handbook (9.2) or a design note should.
- [x] 1.4 Serve `PUT /api/v1/routes/{route_id}` and
      `POST /api/v1/routes/definitions/import`, with its validating mode, to
      the operator alone, and `GET /api/v1/routes` to the seller and service
      roles, as route declarations in `domains/api/contracts` with client
      methods (D2, D5). An import replaces each named route whose stored form
      differs, keeps each it does not name, applies nothing when an entry is
      refused, and answers with the routes created, updated and unchanged
      (D5, `docs/guidance/engineering/definition-documents.md`). Application
      integration tests through the typed client: the operator registers, a
      seller is refused, a service reads, a validating import changes nothing.
      Done: three declarations in `AUTHORITY_ROUTES`, `ProviderRouteService`,
      a `routes_controller.py` per root, and `register_route`,
      `import_route_definitions`, `list_routes` on both clients. A refused
      import answers 422 with every problem (`route_definitions_refused`).
      A route identity is one path segment of letters, digits and `._:-`.
      Unit: contracts 82 passed, client 46. Application integration: the
      credits service's `test_routes.py` (11) and the inference service's
      (6), including an exact retry answered from its record and an existing
      quota resource adopted with its grants kept.
- [x] 1.5 Apply a route-definitions document at startup from a configured
      path, once per document digest, stopping when it cannot be applied and
      reporting healthy only afterwards (D5); a configuration key in each
      service root, unset by default. Application integration tests: an
      unchanged document leaves a route changed by request; a changed one
      replaces it; a refused entry stops startup.
      Done: `route_definitions_path` in both `settings.toml`;
      `container.init()` applies the document last, before the lifespan
      yields, so health answers only afterwards by construction. Library
      integration: `TestTheStartupDocument`. Application integration: the
      three scenarios in the credits service and a mounted document in the
      inference service; the refused document is driven through the
      lifespan in both.
- [x] 1.6 Re-record the api contracts' and the API-credits service's
      baselines for the added routes and refusal names (D10; `api-credits`,
      "API credits composes the api family kit"). Proven by both
      `test_compat_baseline.py` suites.
      Done: `routes.json`, `openapi.json`, `route_contracts.json`,
      `configuration.json` and `schema.json` re-recorded, entries only
      added. `refusals.json` is unchanged: its composition trusts no
      operator, so the registration refusals are held by
      `test_route_services.py` and the service tests. Credits service 143
      passed.
- [x] 1.7 Verification. Unit and library integration: `make -C
      domains/api/authority test`, `make -C domains/api/contracts test`,
      `make -C domains/api/client test`, `make -C domains/inference test`,
      `make -C domains/apicredits test`. Application integration: `make -C
      domains/inference/service test`, `make -C domains/apicredits/service
      test`. Then the pre-commit run.
      End-to-end: none exercises a route yet; `e2e_credits_deal`,
      `e2e_credits_payment_deal` and `e2e_inference_deal` show nothing a lane
      does today is refused, and section 8's exercise the routes.
      Done: authority 157 passed, contracts 82, client 46; `make -C
      domains/inference test` 205 + 55 + 92 + 22 + 45; `make -C
      domains/apicredits test` 24 + 143 + 297 + 73 + 13. Versions stepped
      once: contracts 0.6.0, authority 0.4.0, client 0.2.0, inference domain
      0.3.0 and service 0.2.0, API-credits domain 0.12.0 and service 0.10.0.
      The local `make test` stops at `domains/bare_metal/provisioning/iac`,
      which needs Linux. End-to-end: no scenario registers or reads a route;
      the lanes were not run in this session.

## 2. The publication view

Delivers a route's served facts to a storefront reading the authority's
projection, and no address. Implements D2 and `api-family`, "A route's served
facts reach the storefront as a publication view".

Touches `domains/api/authority` (a resource-inventory module) and the two
service roots' `main.py`.

- [x] 2.1 Supply the site router's resource-inventory hook from the family
      authority, built from the ledger's offered resources: withhold
      `api_resource` from each row's attributes and publish it as the row's
      `publication_views` entry under the block's `kind`, only for a
      declaration with an endpoint record; a block no view can be built from
      projects `publication_view_problems` (D2). Library integration tests:
      a route's row carries the view, no repeated attribute and no address;
      a declaration no route registered carries its own `enabled` and no
      view.
      Done: `route_resource_inventory`
      (`arkhai_api_authority.resource_inventory`), reading offered resources
      and endpoint records under the ledger's serialization; a declaration
      with no endpoint record is returned as the ledger gives it. Library
      integration: `test_resource_inventory.py` (5 passed). The site kit's
      capacity-bucket projection still groups by `api_resource`, as D2
      accepts.
- [x] 2.2 Mount the hook in both service roots. Application integration
      test per root through the site client: the resource-pool projection of
      a service holding one route carries the domain's view.
      Done: `get_resource_inventory` in both `main.py`; one test per
      service's `test_routes.py` through
      `SiteCapacityClient.resource_pool_projection`, validated; the credits
      one also shows a plain quota declaration projecting no view.
- [x] 2.3 Verification. `make -C domains/api/authority test`, `make -C
      domains/inference/service test`, `make -C domains/apicredits/service
      test`, the pre-commit run.
      End-to-end: none exercises the view yet; section 8's do.
      Done: authority 161 passed, credits service 144, inference service
      56; both domains' full `make test` pass. No version moves. Lanes not
      run in this session.

## 3. The address in an issuance result

Delivers the route's address in the authority's issuance result, recorded
with the grant, where the resource has an endpoint record. Implements D8's
recorded address and `api-family`, "Issuance resolves and records the route's
address", its last paragraph; the refusals are section 6's.

Touches `domains/api/authority` (`keys_service.py`, `models.py`,
`migrations.py`, `route_services.py`), `domains/api/contracts` (`models.py`),
`domains/api/client`.

- [x] 3.1 Record the address returned beside the grant, in a table keyed by
      the grant as the grant's terms are, with its migration (D8). Proven by
      the migration-chain tests.
      Done: `grant_addresses` (`GrantAddress`) by migration
      `20261206_002_grant_addresses`. Library integration: both
      `test_migrations.py`; the service's `schema.json` re-recorded,
      entries only added.
- [x] 3.2 Return the route's `base_url` in the issuance result when the
      resource has an endpoint record, outside the request digest; a repeat
      and a read of the issuance return the recorded address whatever the
      route's has become; the result comparison ignores it (D8). Library
      integration tests: the address returned; a repeat after the address
      changed; a repeat after the route was withdrawn; a resource with no
      endpoint record answers as it does today.
      Done in `KeysService`: the endpoint record is read under the key
      service's lock and the address written in the grant's commit; a
      repeat, a read and a top-up's repeat return the recorded row. The
      address is omitted, not null, where none is recorded. Neither the
      authority's replay check nor the selling library's `result_mismatch`
      reads it. Library integration: `test_issuance_address.py` (5 passed).
      Found outside the plan: the released `marketplace-v0.4.0` storefront
      parses an issuance result with unknown fields forbidden, so between
      an authority's upgrade and its storefront's, an issuance over a route
      answers a field that storefront refuses; for the owner to decide
      (D10's order, 9.2 or 8.3). R1.7's result versions answer it.
- [x] 3.3 Carry the address through the client's result model, and re-record
      the contracts' baseline. Unit test of the client's parse.
      Done: `IssuanceResult.base_url` in `arkhai_api.issuance` (which holds
      the client's result model; the plan named only the contracts) and
      `IssuanceResponse.base_url`, each omitted when unset; `openapi.json`
      re-recorded. `arkhai-api` stepped to 0.3.0, required by the contracts
      and the client. Left for section 6: the selling library and both
      storefronts raise their `arkhai-api` bound to 0.3.0 when they first
      read the address.
- [x] 3.4 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, the two
      service suites, the pre-commit run.
      End-to-end: none reads the address yet; `e2e_credits_deal` and
      `e2e_inference_deal` do from section 8.
      Done: vocabulary 80 passed, authority 167, contracts 82, client 47,
      selling 239; `make -C domains/inference test` 205 + 57 + 92 + 22 +
      45; `make -C domains/apicredits test` 24 + 146 + 297 + 73 + 13.
      Application integration: an issuance over a route, its repeat after
      the address moved, its read, and a plain quota resource with no
      address, in the credits service; one issuance over a route in the
      inference service. Pre-commit stops at the Linux-only bare-metal
      suite. Lanes not run in this session.

### Review round 1

Fixes accepted at the triage of implementation review 03
(`reviews/03-implementation.triage.md`), in the packages sections 1–3 touched.

- [x] R1.1 **Route identities (F1).** Admit as a route's identity what the
      site admits as a resource's, one to 255 characters with no `/`, and
      escape it in the client's request path (D2). Unit tests of the model
      and the client's path; a library integration test registering a route
      over an existing declaration whose identity the earlier pattern
      refused.
      Done: `Route.route_id` is one to 255 characters with no `/` (R2.2
      narrows it), and the client escapes each path parameter as one
      segment, signing the identity itself. Unit: the contracts'
      `test_models.py`, the client's `test_request_binding.py`. Library
      integration: a route over `weather quota #1 (eu)?`.
- [x] R1.2 **The address rule (F2).** Refuse an address holding whitespace
      or a control character, credentials, a query, a fragment, or a port out
      of range, keeping the string as given (D2). Unit tests of each refused
      form and of an IPv6 literal, a percent-encoded path, and
      `http://inference-gateway:8090/v1` admitted unchanged.
      Done in `RouteEndpoint`, a colon with no port refused too. Unit: seven
      admitted forms and twenty-two refused.
- [x] R1.3 **The service identity (F8).** One type in the contracts package
      for a block's service identity, one to 255 characters, used by both
      domains' blocks; refuse surrounding whitespace and control characters
      only where no grant on the resource records the identity (D4). Unit
      tests, and a library integration test adopting a resource whose grants
      record a service with surrounding whitespace.
      Done: `ServiceIdentity` in `arkhai_api_contracts.models`; the registry
      refuses such an identity as `route_resource_invalid`. Unit: both
      `test_route_resource.py`. Library integration: five refused, and
      ` Weather API ` adopted from its grant.
- [x] R1.4 **The block kinds.** `inference.route.v1` and
      `api_credits.route.v1`, each defined once in its domain's package and
      naming the block's own contract (D2). Update the tests and the view
      key they assert.
      Done: `INFERENCE_ROUTE_KIND` and `API_CREDITS_ROUTE_KIND`.
- [x] R1.5 **A route's declaration is the route's (F4).** Resolve, in both
      service roots, a ledger whose capacity resource declaration refuses, as
      a conflict, a resource that has an endpoint record, taking the key
      service's lock before the ledger's serialization as a registration
      does; a resource with none is declared as before (D4). Library
      integration tests: a route's declaration unchanged after a refused
      declaration; a resource that is no route still declared. Application
      integration test per root: the site's capacity declaration answers 409
      for a route. Seed the unreadable block of the resource-inventory tests
      in the database directly.
      Done without a `kit/site` change: `RouteLedger`
      (`arkhai_api_authority.route_ledger`) overrides `register_resource`
      to refuse a resource with an endpoint record as a
      `CapacityConflictError`; both roots compose it. Only that method is
      guarded; the in-session registration, called by the registry alone,
      is not. The subclass refuses what its base performs, which
      `implementation.md` warns against; the base raises the same error for
      its own conflicts. Library integration:
      `TestTheSitesCapacityDeclaration`; application integration: a 409 per
      service.
- [x] R1.6 **A document is judged as a whole (F6).** Judge one enabled route
      per service identity of the routes as the whole document leaves them,
      reporting each named entry in a collision and no collision that names
      none; a single registration keeps its check (D5). Library integration
      tests: both orders of a withdrawal and an enabling apply alike; two
      routes exchange pools in one document; two enabled entries of one
      identity are refused in either order with nothing written; the
      validating mode reports the same.
      Done: entries are written without the per-entry check, then every
      named entry sharing an identity with another enabled route of its pool
      is reported. Library integration: each case in both orders, and an
      entry colliding with a stored route the document does not name.
- [x] R1.7 **The result's version (F3).** A result carrying an address is
      `issuance-result.v2`; the request keeps its version and digest and
      names, outside the digest, the result versions its caller accepts; the
      authority answers `v2` with the address only to a caller accepting it
      and `v1` otherwise; the family's client accepts both and asks for `v2`;
      a repeat of a grant with no recorded address, from a caller accepting
      `v2`, records and returns the route's address (D8). Unit tests of the
      models and digests, including that a request with and without the
      accepted versions has one digest; library integration tests of each
      case; an application integration test per root that a request naming
      no version is answered `v1` over a route. Re-record the baselines.
      Done: `IssuanceLabel.addressed_issuance_result_schema`;
      `IssuanceRequest.result_versions`, omitted when unset and in no
      digest; only version 2 carries `base_url`. The read,
      `GET /api/v1/issuance/{id}`, records nothing and answers version 2
      only where an address is recorded. Differs from the plan (review 04,
      F3): the client reads both versions but names versions only when
      composed with `result_versions`, which no composer passes until 6.3;
      a concurrent duplicate insert replays through the repeat, which may
      rotate an unused key's secret and record the address. Unit: one
      digest with and without the field (`test_issuance_pins.py`). Library
      integration: `test_issuance_address.py` (10 passed). Application
      integration per root; `openapi.json` re-recorded. Not run against
      `marketplace-v0.4.0`'s client; read at that tag, it names no version.
- [x] R1.8 **Absent, not null (F7).** Assert through the typed client that a
      `v1` answer's fields do not include the address, for an issuance and
      its read.
      Done in both services' tests.
- [x] R1.9 **Controlled interleavings (F5).** Replace the thread race in the
      routes' integration tests with a registration paused after its
      declaration is written and a second, of the same identity, held at the
      lock, on the site ledger tests' pattern, with bounded waits and durable
      rows asserted; add the same for an issuance against a registration,
      and for R1.5's refusal against a registration.
      Done: `test_route_interleavings.py`, a test-only ledger pausing the
      registration until the second actor asks for the lock, waits bounded
      at ten seconds, final rows asserted; three cases: a second
      registration, an issuance, the site's declaration.
- [x] R1.10 **Verification.** `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, `make
      -C domains/inference test`, `make -C domains/apicredits test`, the two
      service suites, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` show a storefront naming no result version is
      answered as before, since no storefront asks for `v2` until section 6.
      Done: vocabulary 81 passed, authority 192, contracts 106, client 50,
      selling 239; `make -C domains/inference test` 207 + 59 + 92 + 22 +
      45; `make -C domains/apicredits test` 27 + 149 + 297 + 73 + 13. No
      version moves. Pre-commit reports only the four accepted `owner`
      lines and stops at the Linux-only suite. Lanes not run in this
      session; the claim rests on the application tests and validation's
      pipeline.

### Review round 1, second review

Fixes accepted at the triage of implementation review 04
(`reviews/04-implementation.triage.md`).

- [x] R2.1 **The version answered (F1).** Answer the highest result version
      the authority supports among those a request or read names, chosen
      from the names alone, through one selection both use; refuse, before
      any write, one naming none supported, as `result_version_unsupported`
      (422, final), its body naming those supported; the read takes the same
      repeated `result_versions` the request takes, and the client sends it
      (D8). Library integration tests: a request and a read naming only an
      unsupported version are refused with nothing written; one naming an
      unsupported and a supported version is answered the supported one; one
      naming both versions is answered as the later alone. Re-record the
      baselines.
      Done: `select_result_version`, called first by an issuance and a read;
      the refusal carries `supported_result_versions`. Library integration:
      `test_issuance_address.py` (18 passed), refusals asserted on the
      database file's bytes. Application integration: a refused request and
      read in the credits service. `openapi.json` re-recorded. A read naming
      an unsupported version of a missing issuance is 422, not 404.
- [x] R2.2 **Identities a request cannot carry (F4).** Refuse `.`, `..` and
      any control character as a route's identity; have the client refuse,
      by an error of its own naming the identity, one a signed request cannot
      carry (D2). Unit tests of the model and the client; a library
      integration test that a document registers a non-ASCII identity.
      Done: `Route.route_id` refuses them; the client raises
      `UnaddressableRouteIdentity` before sending for a non-ASCII or padded
      identity, `.`, `..` or a control character. Library integration: a
      document registers `天気` and ` padded `.
- [x] R2.3 **The interleavings prove the lock (F5).** Before each test
      releases its paused holder, assert that the lock the holder took cannot
      be acquired and that the second actor has no outcome; correct the
      docstrings to say what orders each pair.
      Done: each test asserts that neither lock can be taken and the second
      actor has no outcome, and that it waits on the key service's lock. The
      issuance case is a repeat of a grant with no recorded address, ordered
      by the key service's lock alone; the docstrings say so.
- [x] R2.4 **An escaped identity through an application (F6).** In the
      API-credits service's route tests, register, read, change and withdraw,
      as the operator through the typed client, a route whose identity needs
      escaping.
      Done: `weather quota #1 (eu)? 100%`, its endpoint row asserted.
- [x] R2.5 **Documents and code agree (F3, F7).** Correct the route ledger's
      docstring to what it guards. The delta and D4 are corrected by the
      triage.
      Done.
- [x] R2.6 **Verification.** `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, the two
      service suites, `cd domains/api && uv run pytest`, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, whose storefronts name no result version.
      Done: authority 205 passed, contracts 113, client 57, credits service
      151, inference service 59, `domains/api` 81. Pre-commit as in R1.10.
      Not rerun: the storefront, buyer and gateway suites and the selling
      library, untouched. Lanes not run in this session.

## 4. Derivation in the selling library

Delivers listing derivation from routes and offers inside the family's
selling library, composed by no storefront yet. Implements D3, D6 and
`api-family`, "Api-family listings are derived from registered routes",
except the removal of the request-created listing (section 7).

Touches `domains/api/selling` (`publication.py`, `quota_listing.py`,
`capacity.py`, `contributions.py`, new offers and derivation modules) and its
tests.

- [x] 4.0 A route's identity refuses the ASCII control characters,
      U+0000–U+001F and U+007F, and admits those beyond ASCII as it admits any
      non-ASCII character, by document; the client's own refusal follows the
      same rule (D2). In `domains/api/contracts` and `domains/api/client`.
      Unit tests of the model and the client, and a library integration test
      in `domains/api/authority` that a document registers an identity holding
      U+0085.
      Done: `Route.route_id` and the client's `_route_put` test for a code
      point below U+0020 or U+007F, not Unicode category `Cc`; the client
      refuses U+0085 as not ASCII. Unit: the contracts' `test_models.py`
      (U+0085, U+009F admitted; U+001F, U+007F refused) and the client's
      `test_request_binding.py`. Library integration: a document registers
      `a\u0085b` and refuses U+007F.
- [x] 4.1 Read offers from configuration as a validated model keyed by
      service identity — display name, price terms, settlement clauses or
      escrows — refusing an offer that states a served fact, and a second
      offer for one service identity, naming the route (D3). Unit tests.
      Done: `read_offers` (`arkhai_api_selling.offers`) returns `Offers`, an
      `Offer` per identity and an `OfferProblem` per refused entry
      (`offer_states_served_fact`, `offer_duplicate`, `offer_unreadable`),
      naming keys and never a value; a domain contributes
      `RoutePublication` (`contributions.py`). The library reads only the
      identity and settlement terms, the rest being the domain's `terms`;
      the first offer for an identity stands. Unit: `test_offers.py` (15
      passed).
- [x] 4.2 Hold the authority's site projections in the publication kit's
      projection state and derive, on each change, one candidate per enabled
      projected entry that carries the domain's view and whose service
      identity an offer names, through a per-domain mapping in the selling
      contributions; nothing for a route without an offer or an offer without
      a route; a listing whose offer cannot be read held (D3). Library
      integration tests against a doubled projection, one per scenario.
      Done: `ListingDerivation` (`arkhai_api_selling.derivation`) reads each
      site's generation from `SiteProjectionState`, joins routes with
      offers, and drives core's publication runner through the kit's
      `PublicationCycleDriver`; `kit/site` and `kit/capacity-publication`
      are unchanged, and the runner's database handling fits the selling
      library's client. `step` polls and runs a cycle; `reconciler` runs one
      on a capacity event, in place of `QuotaPublication.reconciler`;
      settlement terms come from an injected `settlement_terms` builder. Its
      readings of what D3 left unstated are now D3's. Library integration:
      `test_derivation.py` (32 passed), the authority and one registry
      doubled (`tests/routed.py`), every scenario but "A request asks for a
      listing" (section 7) and "A seller reopens their own close" (5.3). No
      test produces `pool_unavailable`. Not done: a preview of a cycle.
- [x] 4.3 Read the projected route's own `enabled` on the declared side of
      the source check: a route not enabled, or no longer projected with its
      view, closes its listing as a withdrawn source, backed or not, and
      refuses an acceptance as a declared mismatch; exhaustion stays the
      availability close of a backed listing; a withdrawn route's listing
      reopens when enabled again unless its seller closed it; an unreachable
      authority closes and reopens nothing (D6; `api-credits`, "An API-credit
      listing is rechecked against its source"). Library integration tests,
      including an unbacked route withdrawn.
      Done: one pure judgement, `route_source_verdict` (`quota_listing.py`),
      read by the acceptance check (`build_listing_source_check`),
      `QuotaPublication`'s source reconciliation and the cycle; it judges
      nothing for a bundle with no `route_publication`. A route with view
      problems holds its listing, as D6 now states. Library integration in
      `test_derivation.py`: each case of the task, the acceptance refused by
      calling the check directly over the real store. Unit:
      `test_quota_listing.py` (23 passed).
- [x] 4.4 Verification. `make -C domains/api/selling test` (unit and library
      integration), the two storefront suites unchanged, the pre-commit run.
      End-to-end: none; no storefront composes the derivation until
      section 7.
      Done: selling 319 passed, contracts 116, client 60, authority 207,
      selling-alkahest 36, selling-arkhai-payments 9, inference storefront
      92 and API-credits storefront 297 as before, inference service 59,
      API-credits service 151, `domains/api` 81. `arkhai-api-selling`
      stepped to 0.8.0; wheels and locks rebuilt. No lane run.

## 5. Earlier listings and seller state

Delivers the new listing source envelope, the closing of listings bound under
the earlier one, the carry-over of seller state, and the seller's reopen.
Implements D3's reopen, D10's "Listings bound before routes", and
`api-family`, "A listing bound before routes is closed and succeeded", except
the refused seed (section 7).

Touches `domains/api/selling` (`quota_listing.py`, `publication.py`,
`route_services.py`, a carry-over module, `migrations.py` if the binding's
storage changes) and its tests.

- [x] 5.1 Bind derived listings under a new listing source envelope version
      whose derivation identity is the route and its offer; never reopen a
      listing bound under the earlier version, close one through source
      reconciliation while open, keeping its row and binding, and hold it
      while the authority cannot be reached (D10). Library integration tests
      that build earlier-envelope listings directly, as the VM carry-over
      test does.
      Done: `prepare_route_listing_binding` binds at `schema_version` 2
      (`ROUTE_LISTING_SOURCE_SCHEMA_VERSION`), its payload the site, pool,
      route and service identity; no storage change, so no migration.
      `route_source_verdict` answers `bound_before_routes` for a version 1
      listing: the cycle closes it once its seller's state is carried;
      reopen and resume refuse it; the source check answers a declared
      mismatch. Library integration: `test_earlier_listings.py` (17 passed
      with 5.2's). Differs from the plan: the envelope version was written
      with section 4's derivation, which needs an identity to bind under.
- [x] 5.2 Carry seller state before any lifecycle loop, only as a successor
      is first bound: a route's predecessors are the earlier listings of its
      resource whose recorded service name is its service identity; the
      successor is bound seller-closed and unpublished only when every
      predecessor was seller-closed, and paused when any open predecessor was
      paused; an earlier listing with no successor carries nothing and is
      reported in the storefront's startup status with its reason; an
      existing successor is never altered (D10). Library integration tests,
      one per scenario of the requirement, including a resumed successor
      across a restart.
      Done: `carry_over_seller_state` (`arkhai_api_selling.carryover`), the
      family's own module, never altering an existing successor, and
      `carry_over_report`. Differs from the plan: the carry-over runs at the
      head of every cycle, since a startup that cannot read the authority
      carries nothing (D10 now says so). Library integration in
      `test_earlier_listings.py`: each scenario but the refused seed
      (section 7), the restart a second derivation over the same database
      file. The hold on an unreadable view had no test here.
- [x] 5.3 Let the storefront's resume route reopen a listing its seller
      closed, as the VM and bare-metal routes do (D3;
      `storefront-publication`, "A seller's close is durable"). Library
      integration test of the route service.
      Done: `ListingRoutes.resume` reopens a seller-closed listing through
      `QuotaPublication.reopen`, republishes an open one, and refuses with
      409 `listing_closed_by_reconciliation` and
      `listing_bound_before_routes`. Library integration:
      `test_listing_resume.py` (3 passed) and one case in
      `test_earlier_listings.py`; unit: two cases in
      `test_route_services.py`. Live in both storefronts at once: before, a
      resume of a closed listing republished it while it stayed closed
      locally. R3.1 and R4.1 add the source check.
- [x] 5.4 Verification. `make -C domains/api/selling test`, the two
      storefront suites unchanged, the pre-commit run.
      End-to-end: none; no storefront composes this until section 7.
      Done: the suites and counts of 4.4. No version moves. No lane run.
      The fresh-context check of sections 4 and 5 found five defects, each
      fixed and tested.

### Review round 2

Fixes accepted at the triage of implementation review 08
(`reviews/08-implementation.triage.md`), in the selling library and the two
storefronts' tests. The cycle-alone rule, the failure policy's reopen entry
and the single-pass lock are task 7.1's.

- [x] R3.1 **A resume records intent; reconciliation decides (F1, F6).**
      The resume route clears the seller's close and the pause, then
      reconciles the listing at once: it publishes it where the source check
      an acceptance runs supports it; closes it by reconciliation, publishing
      nothing, where that check answers a declared mismatch or unavailable;
      holds it where the check cannot verify the source; and withholds it
      from every registry, answering so, while it records neither a
      settlement option nor an accepted escrow. A resume of a listing
      reconciliation closed, or bound before routes, stays a conflict. The
      publish path refuses, as a backstop, a listing recording neither a
      settlement option nor an accepted escrow, and no other (D3). Library
      integration tests for each case, for a bundle with and without
      `route_publication`, including a listing published with accepted
      escrows and no settlement option, which still publishes.
      Done: `QuotaPublication.resume` (`publication.py`), running the
      acceptance's own source check; the backstop is the publication hook's
      `records_settlement_terms`, which every publish, reopen and registry
      repair passes. Two fixtures (`test_publication.py`,
      `test_reconcile_order.py`) now state an accepted escrow. Library
      integration: `test_listing_resume.py` (25 passed). R4.1 reverses the
      rule: a resume now writes nothing unless it publishes.
- [x] R3.2 **The resume through each storefront (F4).** One application
      integration test per storefront, through its client, over a listing
      published from quota: a seller's close then a resume publishes it
      again with its close cleared; a listing reconciliation closed answers
      409 `listing_closed_by_reconciliation` and stays closed; an exhausted
      seller-closed one is resumed into a reconciliation close.
      Done: `test_listing_resume.py` in each storefront (3 passed each),
      through `StorefrontClient` over the composed application, asserting
      the answer, the stored row and what the registry was sent. Not fixed
      here: `test_exact_retries.py`'s close case in the API-credits suite
      compares `updated_at` and failed once when a retry crossed a second.
- [x] R3.3 **A view the site could not build (F3).** An acceptance against a
      listing whose route the projection carries with a view problem is
      refused as a declared mismatch naming the site's problem; the listing
      is still held (D6). Correct the source check and its test.
      Done: the source check answers every route verdict as a declared
      mismatch carrying the site's problems; the cycle, reconciliation and
      a resume still hold the listing. Library integration:
      `test_derivation.py`.
- [x] R3.4 **An earlier listing's pool (F3).** An earlier listing whose
      route's pool cannot be resolved is held; one whose pool is disabled or
      no longer advertises the mode closes with nothing carried (D10).
      Library integration tests of both, the first with a paused listing
      whose successor is bound paused once the pool resolves. Check whether a
      listing keeps its pause once closed; where it does, read a
      predecessor's pause from a reconciliation-closed listing too, and say
      in the note what was found.
      Done: `quota_pool` raises `QuotaPoolUnresolvable` (a
      `QuotaPoolUnavailable`); the cycle refuses that route as
      `pool_unresolvable` and holds its earlier listings, while a disabled
      or unadvertising pool closes them as `pool_unavailable`. Found: a
      reconciliation close keeps the pause, so a predecessor's pause is read
      from any one its seller did not close. Library integration:
      `test_earlier_listings.py` (25 passed).
- [x] R3.5 **A stale projection (F3).** A site whose refresh fails keeps
      deriving from its last complete generation, as the publication kit's
      state reports it; a site never loaded decides nothing (D3). Correct
      the tests that pin the earlier reading.
      Done, `kit/capacity-publication` unchanged. A cycle reading
      availability itself still decides nothing while the authority does
      not answer; one run on a capacity event's availability derives from
      the stale generation. Library integration in `test_derivation.py`.
- [x] R3.6 **Carry-over in the cycle only (F3).** Remove the startup
      carry-over and its poll; every cycle carries first (D10). Correct its
      tests and the report's wording.
      Done: `ListingDerivation.carry_over` removed; a cycle carries first,
      keeps its report, and logs each earlier listing with no successor
      once. A cycle that cannot read availability leaves the last report.
- [x] R3.7 **Untested branches (F8).** Library integration tests of the
      `pool_unavailable` refusal of a candidate and of the carry-over's hold
      on a view problem.
      Done: `test_derivation.py` (34 passed) and
      `test_earlier_listings.py`.
- [x] R3.8 **Verification.** `make -C domains/api/selling test`, `make -C
      domains/inference/storefront test`, `make -C domains/apicredits/storefront
      test`, `make -C domains/api/selling-alkahest test`, `make -C
      domains/api/selling-arkhai-payments test`, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, whose storefronts publish from quota; none calls
      the resume route.
      Done: selling 354 passed, inference storefront 95, API-credits
      storefront 300, selling-alkahest 36, selling-arkhai-payments 9. No
      version moves. Pre-commit reports only the four accepted `owner`
      lines and stops at the Linux-only suite. No lane run. A fresh-context
      check found five defects, each fixed and tested, and was not rerun.
      Left as found: the API-credits resume test imports helpers from
      sibling test modules.

### Review round 2, second review

Fixes accepted at the triage of implementation review 10
(`reviews/10-implementation.triage.md`), which reverses review 08's resume
rule: a resume writes nothing unless it publishes.

- [x] R4.1 **A resume writes nothing unless it publishes (F1, F2).**
      `QuotaPublication.resume` runs the acceptance's source check before
      any write. Supports: clear the seller's close and the pause, publish
      or reopen as the seller, answer `published`. Cannot confirm: refuse
      503 `listing_source_unavailable` with a hint to send a new request
      (the route records its outcome, so an exact retry is answered the
      same), writing nothing. Declared mismatch, unavailable, or a view
      problem: refuse 409 `listing_source_unsupported` naming the reason,
      writing nothing. No terms: unchanged (open, unpaused, `withheld`).
      Reconciliation-closed or bound before routes: unchanged 409s. Drop the
      `_bound_pools` pre-check from `resume` and the two-write conversion.
      Correct the docstrings of `resume` (`publication.py`) and the resume
      route (`route_services.py`). Library integration tests: each outcome
      writes what it says and nothing else, for a bundle with and without
      `route_publication`; a refused resume followed by a pass and a cycle
      leaves the close and the pause; a second resume after the source
      returns publishes. Update the selling and both storefronts' existing
      resume tests, and add one application integration test per storefront
      of a refusal through its `StorefrontClient` (D3).
      Done: `resume` raises `ResumeRefused` before any write, answered 503
      or 409 as the task states; the answers `closed` and `held` are gone.
      A registry failing after the listing opens leaves it for convergence.
      Library integration: `test_listing_resume.py` (31 passed), each
      refusal leaving the row unchanged and no registry told. Unit: the
      route's mapping (`test_route_services.py`). Application integration:
      4 tests per storefront's `test_listing_resume.py`; a paused listing's
      refusal is library level only. The exact retry's replay of the 503
      has no test.
- [x] R4.2 **The open predecessor's pause decides (rule 1).** In
      `carryover.py`, bind the successor paused when any open predecessor
      was paused or, where none is open, when any predecessor its seller did
      not close was paused. Library integration tests for an open, unpaused
      predecessor beside a reconciliation-closed, paused one (published,
      unpaused), and for reconciliation-closed predecessors only (paused)
      (D10).
      Done in `carried_state`; `test_earlier_listings.py` (27 passed).
- [x] R4.3 **An unresolvable pool holds its listing (rule 2).** Hold only on
      `QuotaPoolUnresolvable`; a pool that is disabled, no longer advertises
      the mode, or no longer holds the resource still closes. In
      `derivation.py`'s close reasons, hold a derived listing whose pool's
      declarations do not resolve, exhausted or not. In quota publication's
      passes (`publication.py`, the source problem the close and reopen read),
      hold such a listing rather than close it as a mismatch, and reopen
      none. The acceptance's refusal as a declared mismatch is unchanged.
      Library integration tests for a derived listing, exhausted and not,
      and for a quota pass; an API-credits storefront test that a pass over
      an unresolvable pool closes nothing, recorded in the task note as a
      correction to deployed behaviour (D3, the `api-credits` delta).
      Done: the cycle and `_bound_pools` read `QuotaPoolUnresolvable` as
      unconfirmed, so neither `close_on_source_mismatch` nor
      `reopen_after_capacity_change` acts; the exhaustion pass too leaves
      such listings (the task named only the source problem), and a site it
      cannot read leaves them to close as before. Library integration:
      `test_derivation.py` (36 passed), `test_publication.py`; no quota-pass
      test disables a pool. This corrects deployed behaviour:
      `marketplace-v0.3.0` and `0.4.0` closed such a listing; shown by
      `test_publish_reconcile.py`, calling the passes directly. R4.7
      settles a disabled route in such a pool.
- [x] R4.4 **The reopen pass skips a listing recording no term (F4).** In
      `reopen_after_capacity_change`, pick candidates only where
      `records_settlement_terms(row)` beside the guards' refusal; this also
      covers the failure policy's capacity release in both storefronts. One
      library integration test: a pass over a reconciliation-closed listing
      recording no term reopens the others and finishes.
      Done: one of 250 closed listings records no term; the other 249
      reopen (`test_publication.py`, 10 passed).
- [x] R4.5 **The client comment names the current values (F5).** Correct the
      `registry_status` comment in
      `core/storefront-client/src/storefront_client/models.py`: the registry
      outcome, and a quota-backed storefront also answers `withheld`. No
      further version step: the branch already steps
      `arkhai-core-storefront-client` above `origin/dev`'s.
      Done.
- [x] R4.6 **Checks.** The selling library, both storefronts,
      selling-alkahest and selling-arkhai-payments suites, a test-before run
      of each new test where it should fail, the pre-commit run, and a
      fresh-context check of the diff; record each.
      Done: selling 366 passed, inference storefront 96, API-credits
      storefront 302, selling-alkahest 36, selling-arkhai-payments 9,
      storefront client 120. Test-before, selling tests only: 23 failed
      across four files; storefront tests not run that way (they need the
      selling wheel rebuilt). Pre-commit as in R3.8. No version moves. No
      lane run. The fresh-context check's three findings are settled above;
      not rerun.

- [x] R4.7 **A withdrawn route closes whatever its pool (owner, after R4.3).**
      A listing whose route is registered as not enabled closes as a
      withdrawn source even while its pool's declarations do not resolve.
      In `derivation.py`'s close reason and `publication.py`'s
      `_bound_pools`, take the route's verdict first only where it answers
      `ROUTE_WITHDRAWN`; an unreadable view and a listing bound before routes
      keep their order, and the unresolvable hold applies to an enabled
      route. Library integration tests: a cycle over a derived listing whose
      route is disabled and whose pool does not resolve closes it as
      withdrawn; `close_on_source_mismatch` closes the same case. Run the
      R4.6 suites and checks again and record them (D3, D6).
      Done: both read the route's verdict before the pool, taking it only
      where it is `route_withdrawn`. Library integration:
      `test_derivation.py` (37 passed), `test_publication.py` (11);
      test-before at `bd54217d3`, each new test failing. Checks: selling
      368 passed, others as R4.6. No lane run, and no fresh-context check of
      this commit.

## 6. The authority's route rules take effect

Delivers the operator-only capacity declaration, the three issuance refusals,
and the delivery that records the address issued. Implements D5, D7, D8 and
`api-family`, "Issuance resolves and records the route's address" and "A
delivery records the address its issuance returned".

Touches `domains/api/authority` (`admission.py`, `keys_service.py`,
`route_services.py`), `domains/api/contracts` (`refusals.py`, `models.py`),
`domains/api/selling` (`issuance.py`, `contributions.py`,
`evidence_store.py`), `domains/inference/storefront` (`issuance.py`),
`domains/apicredits/storefront` (`container.py`).

- [x] 6.1 Admit the operator alone on the site's capacity resource
      declaration in the family authority's own route table, leaving the
      site kit's contracts as they are (D5). Application integration test
      per service root: a seller's declaration is refused.
      Done: `capacity_route_contracts()` (`admission.py`), served by
      `route_table()`, admits the operator alone on `capacity_resource_put`;
      `kit/site` unchanged. Unit: `test_declarations.py`. Application
      integration: `test_a_seller_declares_no_capacity` in each service, 403
      and nothing declared. Fixtures that declared as the seller sign as the
      operator; `route_contracts.json` re-recorded, its one change the
      declaration's `allowed_roles` (`["seller"]` to `[]`).
- [x] 6.2 Judge the route in issuance, for a caller accepting the result
      version that carries an address, after the repeat lookup and before the
      key: `route_not_registered` (503) for a declaration with no endpoint
      record, the hold kept; `route_unavailable` (409) for no declaration, and
      for a route not enabled with no live hold, a hold placed while enabled
      committing; `route_service_mismatch` (409) for another service than the
      route's (D8). A repeat is not judged as a route: before any rotation of
      a secret, a repeat of a grant with no recorded address over a resource
      with no endpoint record is refused `route_not_registered`, nothing
      written, and one over an endpoint record is answered with its address
      whatever the route's enabled state or service. Library integration
      tests, one per scenario, including a top-up naming another service, a
      repeat after withdrawal, and a repeat before the route is registered.
      Done in `KeysService.issue` (`_judge_route`, `_live_hold`), in D8's
      table order, so a withdrawn route with no hold naming another service
      answers `route_unavailable`; names in `ISSUANCE_ROUTE_REFUSALS`. A
      withdrawn route admits only a live hold on its own resource, and a
      stored block its domain cannot read serves no service
      (`route_service_mismatch`). A caller naming no version meets none of
      the refusals, but over a withdrawn route is refused `quota_exhausted`,
      as before routes. Library integration: `test_issuance_address.py` (33
      passed), each refusal asserted on the database file's bytes. Unit: the
      three statuses (`test_route_services.py`). Application integration in
      the credits service: 503 `route_not_registered` then `v1` to the
      earlier caller; 409 `route_service_mismatch`.
- [x] 6.3 In the selling library, ask for the result version that carries
      an address, raising the library's and both storefronts' bound on the
      family vocabulary to the release that defines it; retry an issuance
      refused as a route not registered with no failure action, for as long as the purchase is
      re-driven; deliver and record, as the address issued, the address the
      result carried, serving it from that record; keep no copy of the
      authority's signed answer; state no address in signed issuance
      evidence; refuse an issuance subject carrying an address (D7, D8).
      Remove `endpoint` from the issuance subject and from both domains'
      projections. Library integration tests for each scenario of the two
      requirements; an application integration test per storefront of a
      purchase settled to a delivery carrying the route's address.
      Done: `prepare_issuance_request` names `ACCEPTED_RESULT_VERSIONS`
      (`[2]`) on the request, outside its digest. `route_not_registered`
      answers pending with no failure action, whatever `retry_uncertain`
      says. The delivery carries the result's `base_url`, recorded by
      `persist_delivery` and served by `project_progress`; a result with no
      address is answered as a grant unknown, delivering nothing, no failure
      action run. `IssuanceSubject` has no `endpoint`; `issuance_subject`
      refuses (`UnfitIssuanceSubject`) a subject not exactly its type or
      carrying an extra attribute. The parsed result is kept, not the signed
      bytes, which the client does not expose. Bounds: the selling library
      `arkhai-api>=0.3.0`, `arkhai-api-client>=0.2.0`,
      `arkhai-api-contracts>=0.6.0`; both storefronts
      `arkhai-api-client>=0.2.0`, `arkhai-api-selling>=0.8.0`, and
      `arkhai-api>=0.3.0` (test-only in credits). Library integration:
      `selling-alkahest` `test_delivery.py` (40 passed) over the real store,
      settlement runtime and evidence service. Unit: `test_issuance.py`.
      Application integration: `test_delivered_address.py` in each
      storefront, the inference escrow deal settled by a raw signed request
      (the typed `settle_evm` sends no chain). Versions: inference storefront
      0.2.0, credits storefront 0.25.0.
- [x] 6.4 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/selling test`, `make -C domains/api/selling-alkahest test`,
      `make -C domains/api/selling-arkhai-payments test`, the two service and
      two storefront suites, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, once section 8 registers their routes; they are
      expected to fail between this section and that one.
      Done: authority 226 passed, contracts 116, client 60, selling 369,
      selling-alkahest 40, selling-arkhai-payments 9, API-credits service
      153, inference service 60, inference storefront 97, API-credits
      storefront 303, gateway service 45; wheels and locks rebuilt.
      Pre-commit reports only the four accepted `owner` lines and stops at
      the Linux-only suite. End-to-end: the three lanes' seeded resources
      have no route, so their deals stay pending until section 8; not run
      in between. The fresh-context check's findings are fixed above; not
      rerun.

## 7. Storefronts derive their listings

Delivers the cut-over of both storefronts to derived listings and a listing
that states no address. Implements D3, D9, D10's refused seed and filter
specification, and `inference`, "One listing is one served model",
"Quota-backed publication" and "The issuance projection names the served
model and pins the accepted terms"; `api-credits`, "Quota-backed
publication"; `storefront-publication`, "Api-family listing derivation waits
for an unreachable authority or mechanism" and "An Alkahest listing
advertises its release conditions"; `settlement-configuration`, "A storefront
reads again a registry whose recommendations it could not read".

Touches `domains/api/selling` (`listings.py`, `lifecycle.py`,
`publish_route.py` removed, `route_services.py`, `admission.py`),
`domains/inference/src` (`listings/models.py`, `schema.py`),
`domains/inference/storefront`, `domains/inference/gateway-service`
(`offering.py` and fixtures), `domains/inference/registry/filter-spec.yaml`,
`core/registry` (its inference specification load tests),
`domains/apicredits/src` (`listings/models.py`),
`domains/apicredits/storefront`.

- [x] 7.1 Compose derivation in both storefronts as a lifecycle loop step
      that waits while the authority cannot be reached or a mechanism an
      offer uses is unknown, logs once and derives nothing for an offer whose
      configuration fails, and reads again an unread registry at each pass
      (D3). The derivation cycle alone closes and reopens a deriving
      storefront's listings: compose `ListingDerivation.reconciler` in place
      of quota publication's in both containers, and remove quota
      publication's three reconciliation passes once no bundle is left
      without `route_publication`; have the cycle judge exhaustion before
      the reasons it holds a listing for; give `ListingDerivation` an entry
      that only closes and then reopens existing listings on the
      availability it is given, returning those reopened, and wire it as the
      failure policy's `reopen_listings` in both storefronts'
      `fulfillment_service.py`; run one pass at a time under a lock made for
      the running event loop, taken before the pass snapshots its
      projections, not held across the poll of the authority and not taken
      by a resume, with the reopen entry calling the unlocked body (D3).
      Library integration tests: a held listing closes at zero units; the
      reopen entry reopens an exhausted listing, carries nothing, publishes
      no new listing and leaves closed one whose offer was removed; a
      controlled interleaving of two passes, of two carry-overs, and of the
      lock met on two event loops in turn, the paused pass shown to hold the
      lock. Build each candidate's settlement terms from the storefront's
      settlement composition. Report the cycle's no-successor listings in the
      storefront's status. A verdict-level case in each storefront's
      listing-source tests that a listing whose route is registered as not
      enabled is refused as a declared mismatch (`api-credits`, "The route
      is withdrawn"). Application integration tests per storefront: two routes and two
      offers publish two listings; the storefront starts before its
      authority and publishes once it answers.
      Done: both storefronts compose `ListingDerivation` (`container.py`)
      over a kit `SiteProjectionState` on `QUOTA_CAPACITY`'s aggregate
      client, `[[offers]]` (`offers_settings`), `OfferSettlementTerms`
      (`listings.py`) over the settlement composition, and a
      `SiteDerivationLog` logging each refusal or hold once and served by
      the status read as `publication_derivation`. A `listing_derivation`
      loop step (`lifecycle.py`) runs at the capacity poll's interval, with
      no setting of its own. The capacity reconciler is the derivation's
      `reconciler`, the failure policy's `reopen_listings` its `reopen`.
      `QuotaPublication`'s three passes and reconciler are removed, with
      `QuotaListingSource`, `stale_open_listing_ids` and
      `reopenable_listing_ids`; also `publication_mapping`, `QuotaSource`,
      `ListingService` and `SettlementMechanismUnreachable`.
      `route_publication` stays optional: unset, a storefront derives and
      judges nothing against a route. `reopen` reopens only closed listings
      under a candidate's derivation key, with no carry-over, new listing,
      refresh or convergence, and leaves every listing bound before routes
      to a cycle. Availability and the projections are read before the
      per-event-loop `_pass_lock`; `run` and `reopen` take it and call
      `_run` and `_reopen`; a resume takes none. The cycle reports
      `no_successor` listings and refused offer entries per site. The
      builder raises `NoSettlementOption` naming each unknown mechanism
      (held), or one ruled out (closed), and raises for an offer whose
      configuration fails (derives nothing, logged once); an unread registry
      is read again first (`publication_artifacts`). Holds name an error's
      type, never its text, so the status never carries the authority's
      address. A pass reads the seller's identity first, so a storefront
      with no `[identity]` fails a pass that would hold. The Alkahest
      library's escrow helpers are the offer's (`OFFER_ESCROW_SETTINGS`,
      `offer_accepted_escrows`); `arkhai-api-selling-alkahest` 0.3.0.
      Library integration, selling (365 passed): each case of the task in
      `test_derivation.py`; the interleavings pause pass A after its first
      binding read and show B waiting at a held lock; the two-loop test
      alone shows a lock per event loop; the reopen case in
      `test_earlier_listings.py` (28 passed). Unit: `test_listings.py`,
      `test_storefront_loops.py`, `test_system.py`. Application integration
      through each `StorefrontClient`: two routes and two offers publish two
      listings (inference `test_publish_reconcile.py`, credits
      `test_derived_listings.py`); a storefront started before its authority
      holds and publishes once it answers, with no restart (the credits test
      reads the step's holds, the inference one the status too).
      Verdict-level: each `test_listing_source_check.py`, a disabled route a
      declared mismatch. Clause offers cannot publish against the fake
      chain, so escrow offers prove publication. Lower bounds:
      `arkhai-inference-domain>=0.3.0`, `arkhai-apicredits-domain>=0.12.0`,
      `arkhai-kit-capacity-publication>=0.11.0`. Inference 106 passed,
      credits 295.
- [x] 7.2 Remove `POST /api/v1/listings/publish-from-quota`, the storefront
      CLIs' publish command, and the startup seed with its quota
      registration; refuse to start on a configuration stating `[seed]`,
      naming the offers and the route-definitions document, through each
      storefront's retired settings (D3, D10). Rewrite or remove the tests
      that publish through the route or the seed, taking their listings from
      a registered route and an offer. Application integration tests: the
      route answers as absent; a configuration with `[seed]` refuses startup.
      Done: the route is removed from the selling library
      (`publish_route.py`) and both controllers; the CLIs' `publish` is
      removed and `listings` reads through the client. The seed
      (`ListingSeed`, `ListingSeedProgress`, `seed_site`, `seed_settings`)
      is removed; `[seed]` and `capacity.seed_site` are retired settings
      refusing startup naming `[[offers]]` and the route-definitions
      document. Application integration: the route absent (404 or 405) and
      the `[seed]` refusal in each storefront (inference
      `test_publish_reconcile.py`, `test_startup_refusal.py`; credits
      `test_derived_listings.py`). Unit: no `publish` command; credits
      `test_server_composition.py`.
- [x] 7.3 Remove `endpoint` from the inference model card and add
      `api_style` beside its other served facts, every served fact taken from
      the route's view and refused in an offer; a candidate carrying an
      address is refused (D2, D9). Remove `base_url` from the API-credits
      listing resource, publishing the route's `openapi_url`. Update the
      gateway service's card fixtures; its selection by resource and served
      name is unchanged. Unit tests in both domain packages and the gateway
      service.
      Done: `InferenceModelCard` has no `endpoint` and requires `api_style`
      (`openai.v1`), forbidding unknown fields. `model_card.route_model_card`
      takes every served fact (`SERVED_FACTS`) from the view and the offer's
      other keys beside them. The credits storefront's
      `_route_listing_resource` takes the service and `openapi_url` from the
      view and an optional `description` from the offer; a publication
      guard refuses a listing stating `base_url`, which the resource keeps
      optional so a stored earlier listing reads (D10). Unit: the domain's
      `test_listing_models.py` (209 passed), the gateway service (45 passed,
      `offering.py` unchanged). The buyer CLIs' address printing is section
      9's.
- [x] 7.4 Drop the required `endpoint` from the inference filter
      specification, require `api_style`, and set its specification version
      to `2`, the schema identity and its version unchanged (D10;
      `registry-discovery`'s rule on a removed required field). Proven by the
      registry's inference specification load tests.
      Done: `filter-spec.yaml` at version 2, requiring `api_style` (`const:
      openai.v1`). Library integration: `core/registry`'s
      `test_inference_spec.py` (18 passed). `core/registry` changes in tests
      only, so no version move.
- [x] 7.5 Re-record the api contracts' and the API-credits storefront's and
      service's baselines (D10). Proven by the `test_compat_baseline.py`
      suites.
      Done: the credits storefront's `routes`, `openapi`, `authentication`
      and `configuration` records, the publish route and `seed` removed and
      `offers` added; `refusals` and `health` unchanged. The contracts' and
      the credits service's records do not change here (sections 1, 3, 6).
- [x] 7.6 Verification. `make -C domains/api/selling test`, `make -C
      domains/inference test`, `make -C domains/apicredits test`, `make -C
      domains/inference/storefront test`, `make -C
      domains/apicredits/storefront test`, `make -C
      domains/inference/gateway-service test`, `make -C core/registry test`,
      the pre-commit run.
      End-to-end: `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal`, once section 8 has mounted their route
      documents and offers.
      Done: selling 366 passed, selling-alkahest 41,
      selling-arkhai-payments 9; `make -C domains/inference test` 209 + 60
      + 106 + 22 + 45; `make -C domains/apicredits test` 27 + 156 + 295 +
      73 + 13; `make -C core/registry test` 202 + 245. Wheels and locks
      rebuilt. Both storefronts now declare
      `arkhai-kit-capacity-publication` at runtime; `arkhai-kit-site-client`
      is test-only in the selling library; `storefront-publication`'s spec
      cites `test_listing_derivation.py` for the deleted
      `test_publish_reconcile.py`. End-to-end: not run before section 8.
      The fresh-context check's findings are fixed in 7.1; not rerun.

## 8. Stacks, lanes, and the upgrade

Delivers the stacks and lanes on route documents and offers, and the upgrade
of a deployed API-credit pair. Implements D5's stacks, D9, D10 and
`deployment-state`, "Api-family stacks register routes by document" and "A
deployed API-credit pair is upgraded to routes".

Touches `domains/inference/compose.yml` and its overlays,
`domains/apicredits/compose.yml`, the four storefront configuration files
(`storefront.inference.toml`, `storefront.inference.lane.toml`,
`storefront.credits.toml`, its lane file), new route-definitions documents
beside them, `e2e-tests` (`compose.inference-lane.yml`,
`compose.apicredits-lane.yml`, `config/`, the three scenario files,
`tests/unit/test_domain_stack_configuration.py`),
`scripts/tests/test_lane_compose.py`.

- [x] 8.1 Mount a route-definitions document in each api-family service and
      state offers in each storefront's configuration, in the development
      stacks and the lanes; order each storefront's start after its
      authority reports healthy (D5). The inference stack's route registers
      the gateway's address (D9). Proven by the stack-configuration and
      lane-compose unit suites.
      Done: each api-family base file names its document's container path
      (`INFERENCE_ROUTE_DEFINITIONS_PATH`,
      `APICREDITS_ROUTE_DEFINITIONS_PATH`, `/etc/arkhai/routes.yaml`) and
      binds no file; the development overlays bind
      `domains/inference/routes.inference.yaml` (the stub at the gateway's
      address) and `domains/apicredits/routes.credits.yaml` (the sample
      app), and the inference lane binds `routes.inference.lane.yaml` (a
      second model's route too), its second offer in the lane's
      configuration alone. The four storefront configurations state
      `[[offers]]` in place of `[seed]` and drop `capacity.seed_site`; each
      storefront already started after its service's health. Unit:
      `test_domain_stack_configuration.py` (34 passed): the document mounted
      at the named path, every route offered by the storefront of the same
      layering, no seed, the lane's second route at the gateway's address.
      `scripts/tests/test_lane_compose.py` (59 passed): each authority's
      path mounts its stack's document. These suites do not parse the
      documents or offers; the lanes show both do.
- [x] 8.2 Move the inference scenario's second listing into the lane's route
      document and offers as a second route with its own served name at the
      gateway's address, so both listings exist at startup and the scenario
      waits on no duration; assert the delivered base URL is the route's and
      that a key for the other route is refused at the shared address (D9).
      Update the API-credits scenarios to read the delivered address as the
      route's.
      Done: the lane's second route (`other-instruct-quota`,
      `other-instruct`) and its offer derive both listings at startup; the
      scenario no longer registers quota or publishes, asserts the delivered
      base URL is the gateway's for both keys, and the other route's key is
      refused there. The credits full-deal scenario steps a derivation pass
      and asserts the derived listing's `base_url` is null; both credits
      scenarios assert the delivered address is the sample app's route.
- [x] 8.3 Prove the upgrade at application-integration level for the
      API-credits pair: a service database holding quota declarations, grants
      and keys as a release without routes wrote them, with a route document
      naming each resource, adopts each as a route with every key, grant and
      balance unchanged; a document naming a service none of a resource's
      grants records stops the service; a storefront database holding earlier
      listings closes each with its row kept and publishes a derived
      successor, with seller state carried; a purchase the earlier service
      granted, its answer lost, is repeated by the upgraded storefront and
      delivered with its route's address, under each mechanism, staying
      pending while its resource has no route; a request
      naming no result version is issued and answered as the earlier service
      answered it (D8, D10).
      Done. Application integration, the credits service's
      `test_upgrade_to_routes.py` (3 passed): adoption with every key and
      grant row unchanged; `route_service_unrecorded` stopping the start
      with nothing written; a caller naming no version answered `v1`, and
      the upgraded storefront's repeat of an earlier grant answered `v2`
      with the route's address and the same key. The credits storefront's
      `test_upgrade_to_routes.py` (298 passed in the suite), through its
      `StorefrontClient`: an open, paused and a seller-closed earlier
      listing close with rows and bindings kept, and successors carry their
      state with no address; a resume publishes the paused one; a paid
      purchase under the earlier envelope stays provisioning while
      `route_not_registered`, then is delivered with the route's address
      under one fulfillment identity. Library integration, the Alkahest
      coordinator: the same for an escrowed purchase. Departures: the
      escrowed purchase's listing is bound to its route, since a negotiation
      against an earlier listing is refused; the lost answer is the current
      storefront's first request, the earlier storefront's request being
      shown at the service; the service database is written by the current
      code, the earlier schema's adoption being the migration-floor tests';
      an open, unpaused predecessor is shown at library level only.
- [x] 8.4 Verification. `make -C e2e-tests test-unit` for the stack and lane
      configuration suites, `make test-release-tooling
      TESTS="scripts/tests/test_lane_compose.py"`, the two service and two
      storefront suites, the pre-commit run.
      End-to-end: `e2e_inference_deal` (two routes derived at startup, the
      delivered address, the out-of-scope refusal), `e2e_credits_deal` and
      `e2e_credits_payment_deal` (a derived listing bought and its address
      delivered, under each mechanism).
      Done: `make -C e2e-tests test-unit` 1710 passed, with the two known
      macOS failures in `test_scenario_lane_holds.py`; `test_lane_compose.py`
      59 passed; credits service 156, credits storefront 298, inference
      service 60 and storefront 106. End-to-end, `bash run-lanes.local.sh`:
      VM PASSED (1246), bare metal PASSED (628), inference PASSED
      (`e2e_inference_deal`), API credits PASSED (4) once
      `test_credits_full_deal` read the derived listing's `base_url` as
      null (D10's optional field); the other three lanes were not rerun
      after that change. Not shown at stack level: a document the authority
      cannot apply restarts it under `restart: unless-stopped`, never
      healthy, so its storefront does not start. The credits scenarios
      state the sample app's address as a constant.

### Review round 3

Fixes accepted at the triage of implementation review 13
(`reviews/13-implementation.triage.md`). F1's document edits (the delta, D8,
task 6.3's text, the index row) are made with them.

- [x] R5.1 **Lower bounds admit only versions the code runs on (F2).** Raise,
      with no version step: the inference gateway service's
      `arkhai-inference-domain>=0.3.0`; the selling library's
      `arkhai-kit-capacity-publication>=0.12.0`,
      `arkhai-kit-negotiation-runtime>=0.7.0`, `arkhai-kit-policy>=0.7.0` and
      `arkhai-core>=0.6.0`; the inference storefront's
      `arkhai-kit-alkahest>=0.11.0`; `buying-arkhai-payments`'
      `arkhai-api-buying>=0.4.0`; `arkhai-core>=0.5.0` in the inference
      storefront, `buying-arkhai-payments`, `selling-alkahest`,
      `selling-arkhai-payments`, the api buying library and both domains'
      buyers; `selling-alkahest`'s `arkhai-kit-alkahest>=0.12.0` and
      `arkhai-kit-settlement-runtime>=0.5.0`. Relock; the locks already
      resolve above every new floor, so no locked `version` line may move —
      if one does, stop and report it. The lowest-versions check is an
      unowned row.
      Done in nine `pyproject.toml` files; `make lock` changed only those
      specifiers (16 lines in 9 locks), no locked `version =` line moved.
- [x] R5.2 **The derivation lock is not held across the authority's reads
      (F3a).** One parametrized library integration test in
      `domains/api/selling/tests/integration/test_derivation.py`: with
      `step` blocked in its poll, and with `run` blocked in its availability
      read (each gated on an `asyncio.Event` patched onto the store's
      instance), the reopen entry completes within the bounded wait; the
      blocked pass is then released and finishes. No sleeps (D3).
      Done: `test_a_pass_reading_the_authority_holds_no_other_back`, the
      gate patched onto the authority double's
      `resource_pool_projection_version` or `availability`. Selling 368
      passed. Fails-first by a probe holding the lock across each read,
      which failed both cases.
- [x] R5.3 **The inference failure policy reopens through the derivation
      (F3c).** An integration test in `domains/inference/storefront/tests/
      integration/`, mirroring the API-credits storefront's
      `test_settlement_fulfillment.py`, driving a refused issuance and
      asserting `LISTING_DERIVATION.reopen` was awaited with the database and
      the capacity double's availability.
      Done: `test_failure_reopen.py`, over the storefront's real store with
      the capacity runtime and authority doubled: the hold released by its
      reservation and `reopen` awaited once (107 passed). Fails-first by a
      probe wiring the reopen elsewhere.
- [x] R5.4 **Inference discovery waits on a stepped derivation pass (F4).**
      In the inference end-to-end scenario, step the storefront's
      `listing-derivation` loop through its administrator before discovery,
      as the API-credit scenario does (an admin fixture and
      `advance_storefront`).
      Done: `inference_storefront_admin` (`conftest.py`), signing with the
      lane's committed Anvil 0 development credential, steps
      `alkahest-chain-probe` then `listing-derivation` before discovery, and
      both routes' listings are asserted open with no `endpoint`. Proven by
      the fix commit's inference lane, not run here.
- [x] R5.5 **Each storefront waits for a healthy authority (F4).** A
      parametrized static test in `scripts/tests/test_lane_compose.py`
      asserting each api-family storefront depends on its authority with
      `condition: service_healthy`, in the inference, API-credit and full
      stacks. Correct `test_delivered_address.py`'s docstring, which claims a
      typed-client settle; its raw settle is an unowned row.
      Done: `test_each_api_family_storefront_starts_once_its_authority_is_healthy`
      (63 passed), passing at the round's commit too; the docstring
      corrected.
- [x] R5.6 **One service-identity rule at the authority (F5), one marker
      (F6).** Make `keys_service`'s copy public (the attribute name and the
      reading of a stored block's service identity) and use it from
      `routes.py` (and `resource_inventory.py`'s constant), deleting the
      copy in `routes.py`, with no change of behaviour. Drop the second
      `# noqa: E402` at `inference_storefront/server.py:418`.
      Done: `keys_service.API_RESOURCE_ATTRIBUTE` and
      `stored_service_identity(route_resource, block)`, used by the key
      service, `RouteRegistry` and `resource_inventory`; the copies were
      identical. Authority 226 passed, services 60 and 156 unchanged.
- [x] R5.7 **Checks.** The suites of every package touched, a test-before
      run of the new tests where they should fail, the stack-config and
      lane-compose suites, the pre-commit run, and a fresh-context check of
      the diff; record each. R5.4 is proven by the inference lane, which the
      fix commit's validation runs; a local run of that lane is optional.
      Done: authority 226 passed, selling 368, selling-alkahest 41,
      selling-arkhai-payments 9, buying 70, buying-arkhai-payments 10;
      `make -C domains/inference test` 209 + 60 + 107 + 22 + 45; `make -C
      domains/apicredits test` 27 + 156 + 298 + 73 + 13; e2e unit 1710 with
      its two known macOS failures; `test_lane_compose.py` 63. Fails-first:
      R5.2 and R5.3 by probes; R5.4 and R5.5 describe behaviour in place.
      Pre-commit reports only the four accepted `owner` lines and stops at
      the Linux-only suite. The fresh-context check's findings are fixed.
      Not run: the inference lane.

## 9. Buyer commands and operating documents

Delivers what a buyer is shown and what an operator and a seller read.
Implements D7's buyer side, D5 and D10's operating procedure, and
`inference`, "The buyer plugin discovers by model card under the inference
schema".

Touches `domains/inference/buyer`, `domains/apicredits/buyer`,
`domains/api/buying`, `domains/api/authority`, `domains/api/contracts`,
`domains/api/client`, `docs/operator-handbook.md`,
`docs/release-handbook.md`, `docs/cookbooks/vllm-apicredits-seller.md`,
`docs/development/DEPLOYMENT_AND_CONFIG.md`, `docs/development/TESTING.md`.

- [x] 9.1 Stop showing a base URL from a listing in both buyer plugins'
      listing views, showing the interface style or the interface
      description the card publishes; the credentials view keeps the base URL
      issued (D7). Unit tests of both plugins' views.
      Done: the inference plugin shows `Interface` (`api_style`) in place of
      `Base URL`; the API-credits plugin drops `Base URL` and keeps
      `OpenAPI URL`; neither reads an address from a listing. The
      credentials view (`arkhai_api_buying.common`) is unchanged. Unit: each
      `test_listing_helpers.py`, including an earlier listing stating an
      address (inference buyer 23 passed, API-credits buyer 74). No version
      moves.
- [x] 9.2 Write the operator's procedure in `docs/operator-handbook.md`:
      under "Definition documents", route definitions — the document, its
      path, the validating import before a release, that a changed document
      replaces a route changed by request; under "Upgrading a deployment",
      the API-credit pair's upgrade to routes — offers in place of `[seed]`,
      a route per existing quota resource, and that a resource's service is
      the earlier listing's `service_name` (D5, D10).
      Done: "Route definitions" under "Definition documents", with a row in
      its validate-and-apply table, and "Upgrading an API-credit pair to
      routes" under "Upgrading a deployment"; `[seed]`'s keys mapped from
      `storefront.credits.toml` at `marketplace-v0.4.0`. It states R1.6's
      whole-document judgement, settling 1.3's note. No Helm chart deploys
      these services, so none is named.
- [x] 9.3 Add the earlier issuance result version the authority still
      answers to `docs/release-handbook.md`, "Compatibility to retire" (D8),
      and rewrite
      `docs/cookbooks/vllm-apicredits-seller.md`'s seed and `base_url` steps
      as a route and an offer (D3).
      Done: one row, `First released in` left for the cut, the first result
      version retiring at the following release (D8). The `[seed]` refusal
      is permanent current behaviour, so it has no row (implementation
      review 16, F1). The cookbook states an `[[offers]]` entry beside a
      mounted route document, the route's address the gateway's off local,
      and the buyer calling the base URL issued with the key; its other
      settings unchanged.
- [x] 9.4 Describe the stacks in
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack
      composition" — the route-definitions document, its configuration key,
      and the storefront's offers table — and in
      `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)", that the api-family lanes mount a route document and
      offers (D5).
      Done: a paragraph after the stack list and the overlays' rows in
      `DEPLOYMENT_AND_CONFIG.md`; the API-credit and inference lanes'
      bullets in `TESTING.md`.
- [x] 9.4a Serve `GET /api/v1/routes/definitions/export` to the operator
      alone, answering a route-definitions document that applies unchanged,
      with its route declaration, client method and re-recorded baselines;
      say in the operator handbook that it holds registered routes only and
      cannot write an upgrade's first document (D5). Application integration
      test: an export applied leaves every route unchanged; a seller is
      refused.
      Done: `ROUTE_DEFINITIONS_EXPORT` in `AUTHORITY_ROUTES` (a read, `rerun`),
      `RouteDefinitionsExportResponse` (`yaml_text`),
      `RouteRegistry.export_definitions` over `dump_route_definitions`,
      which escapes every character beyond printable ASCII and folds no line
      (unescaped, U+0085 and U+2028 read back as line breaks), and
      `export_route_definitions` on both clients. Unit: the declaration, the
      client's binding, and `test_route_document.py` (34 cases of identities
      a document must quote or escape, a withdrawn route, IPv6, nested and
      null fields, no route). Library integration: `TestTheExport` over the
      real database, every route unchanged, a declaration with no endpoint
      record not exported. Application integration in both services through
      the typed client, an export applied leaving each route unchanged;
      seller, storefront, gateway and gated application refused 403.
      Baselines: `routes.json`, `openapi.json`, `route_contracts.json`
      re-recorded, entries only added. No version moves.
- [x] 9.5 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, `make
      -C domains/inference/buyer test`, `make -C
      domains/apicredits/buyer test`, `make -C domains/api/buying test`,
      `make check-doc-citations CHANGE=inventory-api-family-routes`, the
      pre-commit run.
      End-to-end: none exercises a buyer's listing view; `e2e_inference_deal`
      and `e2e_credits_deal` read the credentials view's base URL.
      Done: authority 264 passed, contracts 116, client 60, inference buyer
      23, API-credits buyer 74, buying 70, credits service 158, inference
      service 62; `make check-doc-citations` and `make check-repository`
      pass; no lock changed. Pre-commit reports only the four accepted
      `owner` lines and stops at the Linux-only suite. Test-before at
      `123f8006d`: each buyer's `test_listing_helpers.py` 2 failed; the
      authority's `test_route_document.py` fails at collection. End-to-end:
      the credentials view's base URL is unchanged, so the lanes were not
      run. The fresh-context check's findings are fixed above; not rerun.

### Review round 4

Fixes accepted at the triage of implementation review 16
(`reviews/16-implementation.triage.md`). Its document edits — the release
handbook's rows, the operator handbook's introduction and upgrade section,
D8, D10, task 9.3, the proposal and the index row — are made with them.

- [x] R6.1 **The authority reports the last issuance answered with no address
      (F2).** The authority's administrator status (`SystemRouteService`,
      given the key service in both service containers) reports the time of
      the last issuance answered with no address, read from storage: the
      latest grant made by issuance with no `grant_addresses` row, or none;
      never a counter kept in memory. A refusal of named result versions none
      of which is supported also says to upgrade the storefront. Update the
      status docstrings and the contracts baseline's description, both
      services' `test_system_time` assertions, and add a unit and an
      integration test (D8).
      Done: `KeysService.last_unaddressed_issuance_at`, the `granted_at`, in
      ISO 8601 UTC, of the latest grant with a fulfillment and no
      `grant_addresses` row, or None, read at each call under the key
      service's lock; `SystemRouteService` takes the key service in both
      containers and answers it as `last_unaddressed_issuance_at`. It
      reports when the grant was made, not a later repeat or read; after an
      upgrade it names the last grant of the release before routes; a `v1`
      grant later repeated by a `v2` caller records an address and no longer
      counts. Correction, on the owner's "Yes, fix it first": the refusal of
      named versions none supported advises upgrading the storefront where
      every one named is older, the issuing service where every one is
      newer, and otherwise names the supported versions alone
      (`_upgrade_advice`). The release handbook's v1 row is unchanged. Unit:
      `test_route_services.py`, `test_result_versions.py`. Library
      integration: `test_issuance_address.py` under injected time.
      Application integration: the credits service's `test_routes.py`, null,
      then the grant's `granted_at` in UTC, then null after its `v2` repeat;
      the refusal's detail. `openapi.json` re-recorded (one description
      line). Authority 279 passed, credits service 158, inference service
      62; no lock changed. Test-before at `158188ffc`: 4, 2 and 1 failed
      (`TEST_BEFORE_DIST=dist-domains` for the service). No fresh-context
      check of the correction.
- [x] R6.2 **The status names each earlier listing still owed its carry-over
      (F7a).** In the derivation cycle's carry-over report, record each held
      earlier listing as a `report` with reason `successor_unknown` and its
      held reason as detail, and add the listing's `closed_by` and `paused` to
      those entries and to the existing `no_successor` ones. Record nothing
      for a carried listing. One status assertion per storefront: a held entry
      appears, and clears once its successor is bound (D10).
      Done: `SUCCESSOR_UNKNOWN` in `derivation.py`; from
      `CarryOverReport.earlier` the cycle reports each held listing as
      `successor_unknown` and each not carried as `no_successor`, with
      `detail`, `closed_by` and `paused`; a listing at a site not loaded has
      detail `authority_unread`. Whether a listing was carried is told each
      cycle from the candidate its route and offer yield, so a carried
      listing whose route later yields none is reported again; no record of
      carried listings is kept, as the triage chose. D10 and the delta say
      the status reports at every cycle that reads the authority
      (implementation review 18, F1). Library integration:
      `test_derivation.py`, `test_earlier_listings.py`. Application
      integration through each administrator's client: the credits
      storefront's `test_upgrade_to_routes.py` and the inference
      storefront's `test_publish_reconcile.py`, a held entry in
      `publication_derivation`'s `reports`, then none once carried.
- [x] R6.3 **The export puts `route_id` first (F3); the test's characters are
      escaped (F4).** In `dump_route_definitions`, emit each route with
      `route_id` first and the rest in model order; assert the exported text
      starts `routes:\n- route_id: a\n`. Write the raw U+2028 and U+00A0 in
      `test_route_document.py` as escapes.
      Done. Unit: `test_route_document.py`, the text starting
      `routes:\n- route_id: a\n  pool_id: default\n`.
- [x] R6.4 **Checks.** The suites of every package touched, a test-before run
      of the new tests, the pre-commit run, and a fresh-context check of the
      diff; record each. Confirm the handbook rows' and sections' wording
      matches what R6.1 and R6.2 built, and correct it if the status names
      differ.
      Done: authority 269 passed, contracts 116, client 60, selling 369,
      selling-alkahest 41, selling-arkhai-payments 9, credits service 158,
      inference service 62, credits storefront 299, inference storefront
      108; `make check-doc-citations` and `make check-repository` pass; no
      lock changed. Pre-commit reports only the four accepted `owner` lines
      and stops at the Linux-only suite. Test-before at `e980451c1`: the
      authority's three files fail by assertion (4, 1, 5); the selling
      library's two fail at collection. The handbooks name what was built:
      `last_unaddressed_issuance_at`, `successor_unknown`, `no_successor`,
      `detail`, `closed_by`, `paused`. The fresh-context check's findings
      are fixed or settled in R6.1, R6.2 and implementation review 18; not
      rerun.

### Review round 4, second review

Fixes accepted at the triage of implementation review 18
(`reviews/18-implementation.triage.md`). Its document edits — the `api-family`
delta's two requirements and scenarios, D10, the release and operator
handbooks, the index row, and the Done notes above — are made with them.

- [x] R7.1 **An earlier listing at a site no longer configured reaches the
      status (F2).** In the derivation cycle's run, where it ran the
      carry-over, record the derivation log for the cycle's sites and also
      the sites of the earlier listings the carry-over reported as held or
      not carried; a cycle that could not read the authority passes only its
      own sites, so a site's standing entries are kept. No kit change. One
      library integration test: an earlier listing at a site the storefront
      does not configure, closed by its seller and paused, is reported in
      the log under its own site as `successor_unknown` with `detail`
      `authority_unread`, its `closed_by` and `paused`, and still stands after
      a cycle that cannot read the authority.
      Done: `ListingDerivation._run` logs, after a cycle that ran the
      carry-over, its own sites and then, sorted, every other site of an
      earlier listing the carry-over held; a cycle whose availability could
      not be read logs its own sites alone; `kit/capacity-publication`
      unchanged. Departure: only held listings can add a site, since one at
      an unprojected site is always held as `authority_unread`, so the
      not-carried half was dropped as unreachable. A site no longer
      configured is logged only while it holds an entry, which stands as
      long as the listing does. Library integration:
      `test_an_earlier_listing_at_a_site_no_longer_configured_is_logged_under_its_own_site`.
- [x] R7.2 **The refusal names the issuing service (F4).** Advise a caller
      naming only newer result versions to "upgrade the issuing service to a
      release supporting one"; update the three assertions (the authority's
      unit and integration tests, the API-credits service's routes test).
      Done.
- [x] R7.3 **Checks.** The selling, authority, both services' and both
      storefronts' suites, a test-before run of the new tests, the
      pre-commit, and a fresh-context check of the diff; record each.
      Done: selling 370 passed, authority 279, credits service 158,
      inference service 62, credits storefront 299, inference storefront
      108; no lock changed. Pre-commit as in R6.4. Test-before at
      `3bcb11696`: 1, 2, 1 and 1 failed. The fresh-context check's findings
      are fixed. Left for the owner: the operator handbook's "Correct what
      it names" meets `authority_unread` at a site no longer configured,
      which names an unread projection, not a missing configuration; its
      "the status adds a hold to each site" holds of configured sites only;
      the release handbook's v1 row says "the last grant answered with no
      address" where the delta says the latest grant made by issuance that
      records no address. Not exercised: an open earlier listing at a site
      no longer configured.

### Review round 4, third review

Fixes accepted at the triage of implementation review 20
(`reviews/20-implementation.triage.md`); the operator handbook's note on
entries standing beside a hold is made with them.

- [x] R8.1 **An entry a held site's cycle derives again is not repeated
      (F1).** In `kit/capacity-publication`'s `_standing`, when the previous
      derivation's entries are kept beside a site hold, skip one whose
      `_entry_key` an entry of the same list in the current derivation has;
      compare previous against current only, so the current entry, with its
      current `error`, stands. One docstring sentence. No version step:
      0.14.1 is this branch's step, released nowhere; no lock moves. Kit unit
      test: a site hold and a report recorded four times give one report,
      logged once; a previous entry differing only in `error` gives the
      current one. Selling library integration test: a seller-closed, paused
      earlier listing at a configured site whose projection is not held,
      over three cycles, gives one report. Rebuild the kit's wheel before the
      selling suite runs.
      Done: `_standing` keeps a previous entry beside a site hold only where
      no current entry of the same list has its `_entry_key`; the docstring
      says so. `arkhai-kit-capacity-publication` stays 0.14.1. Unit:
      `TestSiteDerivationLog` (`kit/capacity-publication/tests/unit/
      test_cycle.py`), one report from four, the later `error` standing.
      Library integration: `test_derivation.py`, three cycles over an
      unpolled projection leaving one `successor_unknown` report beside the
      `site_projection_unknown` hold.
- [x] R8.2 **The new scenarios are proven as written (F2).** Run
      `test_derivation.py`'s no-successor test over two cycles through a
      `SiteDerivationLog`, asserting the same single `no_successor` report
      after each; in the API-credits service's
      `test_one_is_adopted_keeping_its_rows_and_ends_as_a_fresh_one`, give
      the 0.3.0 grant a `fulfillment_id` and a fixed `granted_at`, and after
      the chain assert `last_unaddressed_issuance_at()` through a
      `KeysService` built as the service's container builds it.
      Done: `test_an_earlier_listing_with_no_successor_is_reported_by_every_cycle`,
      one `no_successor` entry per cycle. Differs from the task: the entries
      differ, the second showing `closed_by` `reconciliation` after the first
      cycle closes the listing. The credits service's migration test gives
      the grant `fulfillment_id` `f1` and `granted_at` `2026-01-02 03:04:05`,
      and a `KeysService` built as the container builds it answers
      `2026-01-02T03:04:05+00:00` (library integration of the migration
      chain).
- [x] R8.3 **Checks.** The kit's, the selling library's, the API-credits
      service's, both storefronts', and the VM and bare-metal storefronts'
      suites that use the kit; a test-before run of the new tests; the
      pre-commit; a fresh-context check of the diff; record each.
      Done: kit 143 passed, selling 371, credits service 158, credits
      storefront 299, inference storefront 108, VM storefront 744,
      bare-metal storefront 786; no lock changed. Pre-commit as in R6.4. The
      fresh-context check found no code defect and confirmed the version
      (`origin/dev` 0.14.0, no release carrying 0.14.x); its wording fixes
      made. Left for the owner: the operator handbook's note on entries
      beside a hold follows the `availability_unknown` sentence, though the
      case it describes is the `site_projection_unknown` hold; the
      `storefront-publication` companion and configuration documents lack
      the new sentence, for closeout's promotion. Test-before at
      `26103cf21`: the kit's `test_cycle.py` 2 failed; the selling
      `test_derivation.py` 1 failed with the kit's wheel from that commit
      (`TEST_BEFORE_DIST=dist-kits`); the migration test passed there, as
      expected.

### Review round 4, fourth review

Fixes accepted at the triage of implementation review 22
(`reviews/22-implementation.triage.md`), made by the triage itself on the
owner's word; neither changes behaviour.

- [x] R9.1 **The standing rule is described as the code keeps it (F1).** The
      kit's `SiteDerivationLog` and `_standing` docstrings say every other
      entry of the site's previous record stands beside a site hold — the
      last derivation that read the site and any held cycle's since — once,
      the cycle's own entry standing. Task 10.9 names the
      `storefront-publication` companion's `publication_derivation`
      paragraph and the pair a held site can show for one listing.
      Done: the main spec's "the site's other entries … MUST stand beside
      that hold" is a floor that stays true, so no delta sentence. No
      version step: the kit's 0.14.1 is this branch's, released nowhere.
- [x] R9.2 **A report states the listing as the cycle found it (F2).** The
      `api-family` delta's carry-over requirement and its scenario, and both
      handbooks, say `closed_by` and `paused` as the cycle found it, before
      any close it makes; the operator handbook adds that an open one closed
      as `bound_before_routes` shows `closed_by` `reconciliation` from the
      next cycle, once that close lands.
      Done: the reports are made in the carry-over, before publication
      closes anything; the close writes only `reconciliation` and never
      clears a pause, so the release handbook's detection reads the same.
- [x] R9.3 **Checks.**
      Done: the kit's suite 143 passed after the last docstring edit; no new
      test, so no test-before. The pre-commit (`--base origin/dev`) ran
      `make lock` (no lock moved), `make validate-local`, failing only at the
      Linux-only `domains/bare_metal/provisioning/iac` suite, and `make
      check-repository`, closing "OK: every check of
      inventory-api-family-routes passed", its only report the four accepted
      `ARCHITECTURE.toml` lines. A fresh-context check found every new
      sentence true of the code; after its three cosmetic fixes
      `scripts/openspec validate --strict` and `make check-repository`
      passed again.

### Pre-closeout review

Fixes accepted at the triage of pre-closeout review 24
(`reviews/24-pre-closeout.triage.md`), made by the triage itself on the
owner's word. Its document edits — 10.5, 10.6, 10.9 and 10.10, the proposal's
status and D4 line, the design's Open Questions and its design-promotion
record, and `chart-api-family-domains`' proposal — are made with them.

- [x] R10.1 **A route that is not enabled is named so (F3).** `NO_ROUTE`
      reads "no enabled route is registered for its resource", true of a
      missing route, a disabled one and one naming no service; the carry-over
      module's docstring, D10 and the `api-family` delta's carry-nothing
      sentence say "no enabled route". The no-successor test gains a
      registered, disabled route.
      Done: nothing asserts the string; the selling library is new against
      `origin/dev`, so no version step. The new case passes at the commit
      before as well, the reason being the same constant: it pins the
      disabled route's reason, and the wording is the change.
- [x] R10.2 **Checks.**
      Done: selling 372 passed. The pre-commit ran as in R9.3, with the same
      result. A fresh-context check found every statement 10.9 asserts true
      at HEAD and the diff confined to the remedies; a long line in 10.9
      rewrapped. The merged HEAD's validation covers this code, as a
      pre-closeout triage's fixes are validated after the merge.

## 10. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's
parts in `openspec/README.md#this-repositorys-closeout-parts`, in that
guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [x] 10.1 **Comment hygiene.** `change-workflow check change-names
      inventory-api-family-routes --base origin/dev`, `change-workflow check
      task-references inventory-api-family-routes --base origin/dev`, and
      `make check-comment-hygiene`. The change-names check may report only
      the four accepted `owner` lines (workflow log seq 1); any other report
      stops the step.
      Done: `change-workflow check change-names --base origin/dev` reports
      only the four accepted `ARCHITECTURE.toml` lines (287, 295, 303, 311;
      log seq 1); `check task-references` OK; `make check-comment-hygiene`
      OK with `.claude/worktrees` parked (unparked, it reports only the stale
      agent worktrees' copies of a script, which are not this branch's).
- [x] 10.2 **Import placement.** Every import sections 1–9 and their review
      rounds added is module-level, or its note records why not.
      Done: the change's own commits add no function-local import; the only
      indented imports they add are `if TYPE_CHECKING:` blocks at module level
      in the two storefronts' `container.py`.
- [x] 10.3 **Documentation compliance.** Re-check D1–D10 against the
      placement rules and the destinations 10.9 names; the deltas state
      current behaviour and record no decision history.
      Done: each of D1–D10 has a destination of the kind the placement table
      gives it (requirements in the deltas, descriptions in the companions and
      `ARCHITECTURE.md`, procedures in the handbooks, gaps in the change
      index), named in the promotion record. The deltas and the documents
      sections 8–9 and 10.9 wrote state current behaviour; a search for
      decision or review wording in the deltas finds none.
- [x] 10.4 **Narrative compression.** Shorten the notes of sections 1–9 and
      their review rounds to what a later reader needs.
      Done: the notes of sections 1–9 and review rounds R1–R10 shortened to
      final behaviour, evidence, deferrals and destinations; 2533 to 1704 lines.
      Dropped: debugging and review narratives, fixture plumbing, readings
      that `design.md` holds (D3, D6, D8, D10) or later rounds superseded, and
      owner questions later settled (R1.4, R4.7, D8, implementation review
      16). Kept: test evidence, deferrals, owner's quoted words. Nothing moved
      to `design.md`: what remains of rationale in the notes is implementation
      detail (7.1, R1.5) or already a decision (1.3 as R1.6, 3.2 as D8).
- [x] 10.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s inference
      goal, remove this change's gap row and absorb its result into the
      goal's current state: what a listing is derived from, who registers a
      route, and that a card's served facts are the provider's; name the
      update in the design-promotion record in `design.md`.
      Done: Goal 10's gap row for this change removed; its current state now
      says the operator registers each route at the domain's authority, by
      document or operator-only route, a listing is derived from the route
      and the storefront's offer, a card's served facts are the provider's,
      and issuance returns the route's address, which the delivery records.
      Named in the promotion record.
- [x] 10.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, and the inference
      goal's graph lines; `change-workflow check index`; name the update in
      the design-promotion record in `design.md`.
      Done: the row is `in closeout`, its notes rewritten; the goal's graph
      lines are unchanged, since dependents are released at archive cleanup;
      `change-workflow check index` OK. Named in the promotion record.
- [x] 10.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=inventory-api-family-routes`; the
      change owns no exception row.
      Done: `make check-packaging` passes (worktrees parked); `make
      check-architecture-change` OK, the change owns no architecture row. The
      change touched no `.agents/`, `.claude/` or `.codex/` path.
- [x] 10.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, with `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal` as the scenarios that exercise the change.
      Done: validation 25 of `8a1ff7af4`, the merge of `dev` at `57bfb49bd`:
      pipeline run 48829019583 succeeded (VM 1258, bare metal 628, API
      credits 4, inference 1); `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal` passed and exercise the change (two routes
      derived at startup, the delivered address, the out-of-scope refusal;
      a derived listing bought under both mechanisms). Helm passed; local
      waived by the owner (seq 52, "Yes, waive local"). The closeout commit's
      `HEAD` differs from `8a1ff7af4` only in `docs/` and `openspec/`, so the
      run describes its code. No section owes a validation observation. No
      scenario exercises the routes' export, the carry-over of an earlier
      listing, or the resume route; their packages' suites cover them.
- [x] 10.9 **Promotion.** Write the permanent documents:
      - `openspec/specs/api-family/architecture.md` — "Conceptual model" and
        "Service roots and the capacity profile": the authority holds routes
        (D1, D2, D5); "Contribution bundles": `route_publication` in place of
        `publication_mapping`, filling a listing from its route's view and
        an offer; neither issuance projection states an endpoint, the address
        being the route's, resolved at issuance; API credits' guard refuses a
        listing that states `base_url`; the API-credit buyer shows the
        OpenAPI URL alone; the closing paragraph describes a route
        publication, not a mapping from a quota resource (D2, D3, D7);
        "Negotiation, publication, and lifecycle": derivation
        from routes and offers, the withdrawn source, earlier listings (D3,
        D6, D10), and the pair a held site can show for one listing, its
        `successor_unknown` beside an entry reported before the hold
        (R8.1); "The accepted listing and the issuance projection": the
        address is resolved at issuance and recorded, the three refusals, a
        key bound through its first grant (D7, D8); "Current limits": one
        route per service identity and why several are declined (D4), that a
        buyer has no record of the address's origin (D8);
      - `openspec/specs/inference/architecture.md` — "One listing, one served
        model" and "Role composition over the family kit": served facts come
        from the route, the registered address is the gateway's (D2, D9); the
        storefront derives cards from routes and offers, with no publish
        request, publication mapping, listing seed or `publish` command, and
        derivation waits for the authority (D3); "Composition": a listing is
        bound to its route's pool (D3); "Current limits": the card states no
        `endpoint`, and the rate card's `asset` stays required (D7, D9);
      - `openspec/specs/api-credits/architecture.md` — "Authority boundaries":
        the domain's route resource block `api_credits.route.v1` (`service`,
        an optional `openapi_url`), and no seeded quota or `[seed]`, listings
        being derived by the family's selling library (D2, D3);
        "Implementation composition", "Listing bindings and the bound pool":
        a listing is derived from its route, one per route, and carries
        several settlement options (D3, D4);
      - `openspec/specs/test-compatibility/architecture.md` — "Current
        limits": the API-credit lane steps its storefront's chain probe and
        `listing-derivation`, not a listing seed (D3);
      - `openspec/specs/storefront-publication/configuration.md` and
        `openspec/specs/settlement-configuration/configuration.md`: the
        derivation step in place of the seed (D3);
      - `docs/development/ARCHITECTURE.md` — "Authority boundaries": a row
        for an api-family route and its address, and routes in the
        api-family service root's row; "Runtime service map"; "One name per
        concept", a route beside the quota resource as a publication source
        (D1);
      - `openspec/specs/storefront-publication/architecture.md` — "Autonomous
        publication", the `publication_derivation` paragraph: while a site is
        held, every other entry of its previous record stands beside the hold
        — the last derivation that read it and any held cycle's since — not
        only its pool entries, and one the cycle derives again stands once, as
        now derived (R8.1).
      Then complete `design.md`'s design-promotion record: D1–D10, each with
      its permanent locations, the review rounds' outcomes under D3 and D10;
      an implementation-record row for `last_unaddressed_issuance_at`; and
      the roadmap and campaign index currency rows 10.5 and 10.6 name. Name
      the `spec.md` files the archive writes.
      Done: every passage named above written; `ARCHITECTURE.md` also names
      a route in "One name per concept"; the `storefront-publication`
      companion's `publication_derivation` paragraph also says the api-family
      storefronts share the log and that their capacity events run a
      recording cycle, and its configuration companion's derivation step
      covers inference too. `design.md`'s promotion record lists D1–D10, the
      review rounds' outcomes under D3 and D10, the implementation record,
      the roadmap and index rows, and the six `spec.md` files the archive
      writes. No touched capability has an `index.md`; `make check-spec-index`
      OK.
- [x] 10.10 **Guidance placement.** Read the change's one guidance edit,
      `docs/guidance/repository/deterministic-tests.md` (the API-credit
      storefront row of the loop table and the `listing-derivation`
      paragraph), against the layer test and adjacency; record the reading,
      and run `make check-guidance`.
      Done: the change's one guidance edit is
      `docs/guidance/repository/deterministic-tests.md` (the API-credit
      storefront loops row and the `listing-derivation` paragraph): repository
      guidance spanning several storefronts, beside the other loops' rows, so
      it is placed as the layer test and adjacency ask. `make check-guidance`
      and `change-workflow check guidance --base origin/dev` OK.
- [x] 10.11 **Documentation citations.** `make check-doc-citations
      CHANGE=inventory-api-family-routes` and `make check-citations
      CHANGE=inventory-api-family-routes CHANGE_BASE=origin/dev`.
      Done: `make check-doc-citations` OK (9 documents); `make
      check-citations CHANGE_BASE=origin/dev` OK; `change-workflow openspec
      validate --strict` valid.
- [x] 10.12 **Archival.** `change-workflow openspec archive
      inventory-api-family-routes`, merging the six deltas into `api-family`,
      `inference`, `api-credits`, `storefront-publication`,
      `deployment-state` and `settlement-configuration`.
      Done: the six deltas' ADDED requirements were absent from the permanent
      specifications and the MODIFIED ones held the earlier text, so the
      archive merged them (no `--skip-specs`).
