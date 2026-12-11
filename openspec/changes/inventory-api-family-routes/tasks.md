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
      `20261206_001_routes`, after `grant_terms` in the authority's chain.
      The same migration creates `definition_document_imports`, the digest
      table 1.5's once-per-digest apply needs, which this task did not name.
      Library integration: `domains/api/authority`'s `test_migrations.py`
      (chain order, the chain's tables equal the models', rerun, startup
      check) and `domains/apicredits/service`'s `test_migrations.py`, whose
      floor-adoption tests pass unchanged; 40 passed with its route tests.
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
      `RouteResource`, the base the family's contracts now hold
      (`arkhai_api_contracts.models`), naming `KIND` and `service_identity`;
      `CapacityProfile.route_resource` carries the domain's model. Unit:
      `domains/inference/tests/test_route_resource.py` (24 passed),
      `domains/apicredits/tests/test_route_resource.py` (8 passed).
      Differs from the plan: the base lives in the contracts package, so
      both domain packages and the authority bind one type; the API-credits
      service root now depends on `arkhai-apicredits-domain` for its block.
      The API-credits block's kind is `apicredits.v1`, as D2's example
      spells it, which is not the listing kind `api_credits.v1`: for the
      owner to confirm before a storefront reads the view (section 4).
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
      Done: `RouteRegistry` (`arkhai_api_authority.routes`). `kit/site` is
      unchanged: a registration reads the stored declarations through the
      ledger's public `list_resources` before it opens its session, holds
      the key service's lock and then `ledger.serialized()` through its
      commit (the order issuance takes them), and writes through
      `declaration_change_in_session` and
      `register_declaration_in_session`. Refusals:
      `route_resource_invalid`, `route_service_taken`,
      `route_service_changed`, `route_service_unrecorded`,
      `route_pool_unknown`, `route_declaration_conflict`. The address is
      checked in the wire model (`RouteEndpoint`), so a bad one is a 422
      before the registry. Library integration:
      `tests/integration/test_routes.py` (33 passed) over a file-backed
      database, the real ledger and key service, one case registering one
      identity from eight threads at once. A second route's identity
      is held only by a declaration with an endpoint record. Until section 6
      a seller's capacity declaration can still replace a route's
      declaration. Left as written: a document's entries are judged in
      order against the stored routes and the entries before them, so one
      that withdraws a route and enables another with its identity applies
      only with the withdrawal first; D4 does not say, and the operator
      handbook (9.2) or a design note should.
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
      Done: three declarations in `AUTHORITY_ROUTES` (the two writes
      `recorded`, naming no role), wire models, `ProviderRouteService`,
      a `routes_controller.py` in each root, and `register_route`,
      `import_route_definitions`, `list_routes` on both clients. A refused
      applying import answers 422 with every problem, which the client
      raises as `route_definitions_refused`. A route identity is one path
      segment of letters, digits and `._:-`, since a request binds it
      unescaped; a registration answers the route as stored. Unit:
      contracts 82 passed, client 46 passed, the authority's
      `test_route_services.py`.
      Application integration through the typed client:
      `domains/apicredits/service/tests/integration/test_routes.py` (11)
      and `domains/inference/service/tests/integration/test_routes.py` (6),
      which also show an exact retry of a registration answered from its
      record, and an existing quota resource adopted with its grants kept.
- [x] 1.5 Apply a route-definitions document at startup from a configured
      path, once per document digest, stopping when it cannot be applied and
      reporting healthy only afterwards (D5); a configuration key in each
      service root, unset by default. Application integration tests: an
      unchanged document leaves a route changed by request; a changed one
      replaces it; a refused entry stops startup.
      Done: `route_definitions_path` in both `settings.toml`, read as
      `resolved_route_definitions_path`; `container.init()` applies the
      document last and the lifespan calls it before it yields, so health
      answers only afterwards by construction; no test reads health around
      an apply. Library integration: `TestTheStartupDocument`.
      Application integration: the three scenarios in the credits service's
      `test_routes.py` and a mounted document in the inference service's,
      each start being the composition's `container.init()`; only the
      refused document is driven through the lifespan, in both.
- [x] 1.6 Re-record the api contracts' and the API-credits service's
      baselines for the added routes and refusal names (D10; `api-credits`,
      "API credits composes the api family kit"). Proven by both
      `test_compat_baseline.py` suites.
      Done: `routes.json`, `openapi.json`, `route_contracts.json` and the
      service's `configuration.json` and `schema.json` re-recorded with
      `--write`; each only gained entries (462 lines added, none removed).
      `refusals.json` is byte-identical: its composition trusts no
      operator, so it records no registration, and the registration
      refusals are held by `test_route_services.py` and the service tests.
      The configuration capture now skips the settings accessor.
      `test_compat_baseline.py` passes in the credits service (143 passed
      in the suite); the contracts' unit tests read the same fixtures.
- [x] 1.7 Verification. Unit and library integration: `make -C
      domains/api/authority test`, `make -C domains/api/contracts test`,
      `make -C domains/api/client test`, `make -C domains/inference test`,
      `make -C domains/apicredits test`. Application integration: `make -C
      domains/inference/service test`, `make -C domains/apicredits/service
      test`. Then the pre-commit run.
      End-to-end: none exercises a route yet; `e2e_credits_deal`,
      `e2e_credits_payment_deal` and `e2e_inference_deal` show nothing a lane
      does today is refused, and section 8's exercise the routes.
      Done, at this section's own tree: authority 157 passed, contracts
      82, client 46; `make -C domains/inference test` 205 + 55 + 92 + 22 +
      45 passed (domain, service, storefront, buyer, gateway service);
      `make -C domains/apicredits test` 24 + 143 + 297 + 73 + 13 passed.
      Versions stepped once: contracts 0.6.0, authority 0.4.0, client
      0.2.0, inference domain 0.3.0 and service 0.2.0, API-credits domain
      0.12.0 and service 0.10.0 (each one step from `origin/dev` where the
      package exists there; the other five are not on `dev`, and are
      stepped as each earlier change on this branch stepped them).
      The pre-commit run's local `make test` stops at
      `domains/bare_metal/provisioning/iac`, which needs Linux, so the
      suites after it ran here only as named above.
      End-to-end: confirmed that no scenario registers or reads a route;
      the three lanes were not run in this session, so that nothing a lane
      does today is refused rests on the suites above and on validation's
      pipeline.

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
      Done: `route_resource_inventory` (`arkhai_api_authority.resource_inventory`)
      over `list_offered_resources` and the endpoint records, read together
      under the ledger's serialization. A route's row loses `api_resource`
      and gains the view under the block's kind; a declaration with no
      endpoint record is returned as the ledger gives it, an `api_resource`
      attribute a seller wrote included. Library integration:
      `tests/integration/test_resource_inventory.py` (5 passed), read
      through the site kit's `SiteProjectionService`; the unreadable block
      is produced by replacing a route's declaration through the ledger.
      The capacity-bucket projection is built by the site kit from the
      ledger itself, so its grouping attributes still carry `api_resource`,
      as D2 accepts for the served facts.
- [x] 2.2 Mount the hook in both service roots. Application integration
      test per root through the site client: the resource-pool projection of
      a service holding one route carries the domain's view.
      Done: `get_resource_inventory` in both `main.py`. Application
      integration through `SiteCapacityClient.resource_pool_projection`,
      each answer held to the site client's
      `validate_resource_pool_projection`: one test in each service's
      `tests/integration/test_routes.py`; the credits one also shows a
      plain quota declaration beside the route projecting no view.
- [x] 2.3 Verification. `make -C domains/api/authority test`, `make -C
      domains/inference/service test`, `make -C domains/apicredits/service
      test`, the pre-commit run.
      End-to-end: none exercises the view yet; section 8's do.
      Done: authority 161 passed, credits service 144, inference service
      56; the full `make -C domains/inference test` and `make -C
      domains/apicredits test` pass, their storefront suites reading the
      projection unchanged. No package version moves: section 1 stepped
      these. End-to-end: confirmed none reads a publication view; lanes
      not run in this session.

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
      Done: `grant_addresses` (`GrantAddress`), keyed by the grant, by
      migration `20261206_002_grant_addresses`, last of the authority's
      own. Library integration: the authority's and the credits service's
      `test_migrations.py`; the service's `schema.json` re-recorded, 29
      lines added and none removed.
- [x] 3.2 Return the route's `base_url` in the issuance result when the
      resource has an endpoint record, outside the request digest; a repeat
      and a read of the issuance return the recorded address whatever the
      route's has become; the result comparison ignores it (D8). Library
      integration tests: the address returned; a repeat after the address
      changed; a repeat after the route was withdrawn; a resource with no
      endpoint record answers as it does today.
      Done in `KeysService`: the endpoint record is read under the key
      service's lock, which a registration also holds, and the address is
      written in the grant's commit; a repeat, a read, and a top-up's own
      repeat return the recorded row. That ordering against a registration
      rests on the one in-process lock and has no concurrent test. The address is omitted, not null, where none is
      recorded, in the service's result and in both wire models, so a
      plain quota resource's answer has the fields it had. Neither
      comparison reads it: the authority's replay check compares the stored
      grant's inputs, shown by the repeat after the address moved; the
      selling library's `result_mismatch` compares named fields, by reading
      only, since no selling test passes it a result with an address until
      section 6. Library integration:
      `tests/integration/test_issuance_address.py` (5 passed).
      Found, outside the plan and not changed here: the storefront
      `marketplace-v0.4.0` shipped parses an issuance result with unknown
      fields forbidden (`CreditIssuanceResult`, read at that tag), so
      between an authority upgraded with its route document and its
      storefront's upgrade, an issuance over a registered route is answered
      with a field that storefront refuses. What that storefront then does
      with the purchase was not traced. D8 and D10 assume the released
      storefront keeps issuing in that window; the owner decides whether
      D10's order, the handbook (9.2) or the upgrade proof (8.3) changes.
- [x] 3.3 Carry the address through the client's result model, and re-record
      the contracts' baseline. Unit test of the client's parse.
      Done: `IssuanceResult.base_url` in the family vocabulary
      (`arkhai_api.issuance`, which holds the client's result model; the
      plan named only the contracts) and `IssuanceResponse.base_url` in the
      contracts, each omitted when unset. `openapi.json` re-recorded, 11
      lines added. Unit: the address case in the client's
      `test_request_binding.py`, and the vocabulary's and the contracts'
      model tests. `arkhai-api` stepped to 0.3.0, the contracts and the
      client requiring it. Left for section 6: the selling library and both
      storefronts still declare `arkhai-api>=0.2.0` or lower and parse the
      result with unknown fields forbidden, so each raises its bound to
      0.3.0 when it first reads the address.
- [x] 3.4 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, the two
      service suites, the pre-commit run.
      End-to-end: none reads the address yet; `e2e_credits_deal` and
      `e2e_inference_deal` do from section 8.
      Done: vocabulary 80 passed, authority 167, contracts 82, client 47,
      selling 239 (its source unchanged);
      `make -C domains/inference test` 205 + 57 + 92 + 22 + 45; `make -C
      domains/apicredits test` 24 + 146 + 297 + 73 + 13. Application
      integration: an issuance over a route, its repeat after the address
      moved and its read, and a plain quota resource answered with no
      address, in the credits service's `test_routes.py`, all through the
      typed client; that the field is absent and not null is unit level, in
      the vocabulary's and the contracts' model tests; one issuance over a route in the
      inference service's. The pre-commit run stops at the Linux-only
      bare-metal suite, as in section 1. End-to-end: confirmed none reads
      the address; lanes not run in this session.

### Review round 1

Fixes accepted at the triage of implementation review 03
(`reviews/03-implementation.triage.md`), in the packages sections 1–3 touched.

- [x] R1.1 **Route identities (F1).** Admit as a route's identity what the
      site admits as a resource's, one to 255 characters with no `/`, and
      escape it in the client's request path (D2). Unit tests of the model
      and the client's path; a library integration test registering a route
      over an existing declaration whose identity the earlier pattern
      refused.
      Done: `Route.route_id` is one to 255 characters with no `/` — `.`,
      `..` and control characters included, as the site admits them, which
      a path cannot address reliably: for the review — and the
      client escapes each path parameter as one segment, signing the
      identity itself. Unit: the contracts' `test_models.py` and the
      client's `test_request_binding.py`. Library integration: a route
      registered over a declaration named `weather quota #1 (eu)?`
      (`test_routes.py`). Not exercised over HTTP with such an identity.
- [x] R1.2 **The address rule (F2).** Refuse an address holding whitespace
      or a control character, credentials, a query, a fragment, or a port out
      of range, keeping the string as given (D2). Unit tests of each refused
      form and of an IPv6 literal, a percent-encoded path, and
      `http://inference-gateway:8090/v1` admitted unchanged.
      Done in `RouteEndpoint`; the string is kept as given, and a colon
      with no port is refused too. Unit: seven admitted forms and
      twenty-two refused in the contracts' `test_models.py`.
- [x] R1.3 **The service identity (F8).** One type in the contracts package
      for a block's service identity, one to 255 characters, used by both
      domains' blocks; refuse surrounding whitespace and control characters
      only where no grant on the resource records the identity (D4). Unit
      tests, and a library integration test adopting a resource whose grants
      record a service with surrounding whitespace.
      Done: `ServiceIdentity` in `arkhai_api_contracts.models`, used by
      both blocks; the registry refuses surrounding whitespace and
      unprintable characters, as `route_resource_invalid`, only where no
      grant on the resource records the identity. Unit: both domains'
      `test_route_resource.py`. Library integration: five refused new
      identities, and a resource whose grant records ` Weather API `
      adopted under it.
- [x] R1.4 **The block kinds.** `inference.route.v1` and
      `api_credits.route.v1`, each defined once in its domain's package and
      naming the block's own contract (D2). Update the tests and the view
      key they assert.
      Done: `INFERENCE_ROUTE_KIND` and `API_CREDITS_ROUTE_KIND`, each the
      one definition its block's `kind` and `KIND` read; tests and view
      keys updated.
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
      (`arkhai_api_authority.route_ledger`) subclasses the site's ledger
      and overrides `register_resource`, the one method the site's
      capacity route calls, refusing a resource with an endpoint record as
      a `CapacityConflictError` under the key service's lock and then the
      ledger's serialization; both roots compose it. Library integration:
      `TestTheSitesCapacityDeclaration`. Application integration: a 409
      through the site's admin client in each service's `test_routes.py`,
      signed as the seller, whom the declaration still admits until
      section 6. The inventory tests write the unreadable block with SQL.
      Only that method is guarded: the ledger's in-session registration,
      which the registry alone calls in these roots, is not, so D4's
      "every path" holds by what the roots compose. The subclass refuses
      what its base performs, which `implementation.md` warns against; the
      base already raises the same error for its own conflicts.
- [x] R1.6 **A document is judged as a whole (F6).** Judge one enabled route
      per service identity of the routes as the whole document leaves them,
      reporting each named entry in a collision and no collision that names
      none; a single registration keeps its check (D5). Library integration
      tests: both orders of a withdrawal and an enabling apply alike; two
      routes exchange pools in one document; two enabled entries of one
      identity are refused in either order with nothing written; the
      validating mode reports the same.
      Done: a document's entries are written without the per-entry
      identity check, then every named entry left sharing an identity with
      another enabled route of its pool is reported. Library integration:
      the move, the exchange and the two-entry collision each in both
      orders, the collision in the validating mode too, and, in one order,
      an entry colliding with a stored route the document does not name.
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
      digest; `IssuanceResult` and `IssuanceResponse` admit both versions,
      the second carrying `base_url` and the first never. The key service
      records an address only for a caller accepting version 2, and on
      such a caller's repeat of a grant with none recorded. A caller
      accepting version 2 over a resource with no endpoint record is
      answered version 1 until section 6 refuses it. The replay taken on a
      concurrent duplicate insert is by reading only. Unit: one
      digest with and without the field, equal to the recorded pin
      (`domains/api/tests/unit/test_issuance_pins.py`). Library
      integration: `test_issuance_address.py` (10 passed). Application
      integration per root, and the baselines re-recorded (`openapi.json`
      alone changed).
      Two readings the design does not state, for the review: the client
      names versions only when constructed with `result_versions`, so no
      storefront asks for version 2 until 6.3 passes it; and the read,
      `GET /api/v1/issuance/{id}`, takes the accepted version as the query
      `result_version`, answers version 2 only where an address is
      recorded, and records nothing.
      Read at `marketplace-v0.4.0`: its request names no version, so its
      answer is version 1 with no unknown field; not run against that
      release's client.
      *Correction (review 04, F3):* the client does not ask for `v2` of
      itself: it reads both versions and names versions only when composed
      with `result_versions`, which no composer passes until task 6.3. The
      duplicate-insert branch is not by reading only: it replays through the
      repeat, which may rotate an unused new key's secret and, for a caller
      accepting `v2`, record the route's address.
- [x] R1.8 **Absent, not null (F7).** Assert through the typed client that a
      `v1` answer's fields do not include the address, for an issuance and
      its read.
      Done: both services assert `"base_url" not in
      answer.model_fields_set` on a version 1 issuance and its read.
- [x] R1.9 **Controlled interleavings (F5).** Replace the thread race in the
      routes' integration tests with a registration paused after its
      declaration is written and a second, of the same identity, held at the
      lock, on the site ledger tests' pattern, with bounded waits and durable
      rows asserted; add the same for an issuance against a registration,
      and for R1.5's refusal against a registration.
      Done: `test_route_interleavings.py` replaces the thread race. A
      test-only ledger subclass pauses the registering thread after its
      declaration is written; the registration resumes only once the second
      actor has asked for the lock, each wait bounded at ten seconds, and
      the final rows show the order. The tests replace the instances'
      lock attributes with a reporting lock, as the site ledger's do. Three cases: a second registration, an issuance,
      and the site's declaration.
- [x] R1.10 **Verification.** `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, `make
      -C domains/inference test`, `make -C domains/apicredits test`, the two
      service suites, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` show a storefront naming no result version is
      answered as before, since no storefront asks for `v2` until section 6.
      Done: vocabulary 81 passed, authority 192, contracts 106, client 50,
      selling 239 (source unchanged); `make -C domains/inference test` 207
      + 59 + 92 + 22 + 45; `make -C domains/apicredits test` 27
      + 149 + 297 + 73 + 13. No
      version moves: each package was stepped once for this change in
      sections 1 and 3. The pre-commit run reports only the four accepted
      `owner` lines; its local `make test` stops at the Linux-only
      bare-metal suite. End-to-end: the lanes were not run in this session,
      so that a storefront naming no version is answered as before rests on
      the application tests and on validation's pipeline.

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
      Done: `select_result_version` in the key service, called first by
      an issuance and by a read; `result_version_unsupported` answers 422
      with `supported_result_versions` in its body. The read takes repeated
      `result_versions`, which the client signs and sends as it sends them
      on a request. Library integration: `test_issuance_address.py` (18
      passed), the refusals asserted on the database file's bytes.
      Application integration: one refused request and read through the
      typed client in the credits service, its read of a fulfilment never
      granted; the body's `supported_result_versions` is asserted at unit
      level and through the refusal's detail. `openapi.json` re-recorded for
      the read's parameter. A read naming an unsupported version of an
      issuance that does not exist is refused 422, not 404, since the
      selection comes first.
- [x] R2.2 **Identities a request cannot carry (F4).** Refuse `.`, `..` and
      any control character as a route's identity; have the client refuse,
      by an error of its own naming the identity, one a signed request cannot
      carry (D2). Unit tests of the model and the client; a library
      integration test that a document registers a non-ASCII identity.
      Done: `Route.route_id` refuses `.`, `..` and any control character;
      the client raises `UnaddressableRouteIdentity`, naming the identity,
      for one that is not ASCII or has surrounding whitespace, and for
      `.`, `..` and a control character, before it sends. Unit: the contracts' and the client's tests. Library
      integration: a document registers `天気` and ` padded `, and one
      naming `.`, `..` or a tab is refused.
- [x] R2.3 **The interleavings prove the lock (F5).** Before each test
      releases its paused holder, assert that the lock the holder took cannot
      be acquired and that the second actor has no outcome; correct the
      docstrings to say what orders each pair.
      Done: before the paused registration resumes, each test asserts
      that neither the key service's lock nor the ledger's serialization
      can be taken without blocking and that the second actor has no
      outcome, and first that the lock the second actor asks for is the
      key service's. The issuance case is now a repeat of a grant with no
      recorded address, which performs no ledger operation before it reads
      the endpoint record, so the key service's lock alone orders it. The
      docstring says so, and that the ledger's serialization alone would
      order a second registration and the site's declaration. The ledger's
      own lock is read through its private attribute, as the site kit's
      tests read it. With a lock that failed to exclude, "no outcome"
      could still pass by timing; the final rows then show it.
- [x] R2.4 **An escaped identity through an application (F6).** In the
      API-credits service's route tests, register, read, change and withdraw,
      as the operator through the typed client, a route whose identity needs
      escaping.
      Done: `weather quota #1 (eu)? 100%` is registered, read by the
      seller, changed and withdrawn through the typed client, and its
      endpoint row asserted, in the credits service's `test_routes.py`.
- [x] R2.5 **Documents and code agree (F3, F7).** Correct the route ledger's
      docstring to what it guards. The delta and D4 are corrected by the
      triage.
      Done: the docstring names `register_resource` as the one guarded
      method and says why the in-session writers are not.
- [x] R2.6 **Verification.** `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, the two
      service suites, `cd domains/api && uv run pytest`, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, whose storefronts name no result version.
      Done: authority 205 passed, contracts 113, client 57, credits
      service 151, inference service 59, `cd domains/api && uv run pytest`
      81. The pre-commit run reports only the four accepted `owner` lines;
      its local `make test` stops at the Linux-only bare-metal suite.
      Not rerun: the two domains' storefront, buyer and gateway suites and
      the selling library, whose sources and tests this round does not
      touch. End-to-end: lanes not run in this session.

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
      point below U+0020 or U+007F in place of Unicode category `Cc`. The
      client already refuses every non-ASCII identity, so U+0085 is refused
      there as not ASCII and registered by document. Unit: the contracts'
      `test_models.py` (U+0085 and U+009F admitted, U+001F and U+007F
      refused) and the client's `test_request_binding.py`. Library
      integration: a document registers `a\u0085b`, and one naming U+007F is
      refused (`test_routes.py`). Neither package's version moves: section 1
      stepped both for this change.
- [x] 4.1 Read offers from configuration as a validated model keyed by
      service identity — display name, price terms, settlement clauses or
      escrows — refusing an offer that states a served fact, and a second
      offer for one service identity, naming the route (D3). Unit tests.
      Done: `read_offers` (`arkhai_api_selling.offers`) returns `Offers`:
      each `Offer` by service identity, and an `OfferProblem` per refused
      entry (`offer_states_served_fact`, `offer_duplicate`,
      `offer_unreadable`), naming keys and never a value. What a domain's
      listings derive from is one optional contribution, `RoutePublication`
      (`contributions.py`): the view's kind, the identity field, the served
      facts an offer may not state, and the mapping. Unit:
      `tests/unit/test_offers.py` (15 passed).
      Readings the design does not state: the library reads only the
      identity, `settlement_clauses` and `accepted_escrows` of an offer and
      keeps every other key as the domain's `terms`, so a display name and
      price are validated by the domain's mapping, not here. The first offer
      for an identity stands and later ones are refused. A duplicate is known
      when the table is read, where no route is; the cycle reports each
      refused entry under the route its identity serves (4.2), and one for an
      identity no route serves is reported only in `Offers.problems`.
- [x] 4.2 Hold the authority's site projections in the publication kit's
      projection state and derive, on each change, one candidate per enabled
      projected entry that carries the domain's view and whose service
      identity an offer names, through a per-domain mapping in the selling
      contributions; nothing for a route without an offer or an offer without
      a route; a listing whose offer cannot be read held (D3). Library
      integration tests against a doubled projection, one per scenario.
      Done: `ListingDerivation` (`arkhai_api_selling.derivation`). One cycle
      reads each site's held resource-pool generation from the kit's
      `SiteProjectionState`, joins its routes with the offers, and drives
      core's publication runner through the kit's `PublicationCycleDriver`,
      `RefusedCandidates`, `PublicationRuntime`, `converge_registries` and
      `retire_unheld_listings`. `kit/site` and `kit/capacity-publication`
      are unchanged, and the design's unverified note is settled: the
      runner's database handling fits the selling library's client, whose
      callbacks ignore the path and use the async client through the driver.
      `step` polls and runs a cycle; `reconciler` runs one on a capacity
      event's availability. Composed by no storefront: neither bundle sets
      `route_publication`. "On each change" is not wired: the projection
      state's wake is section 7's, and the tests call `step` themselves.
      Library integration: `tests/integration/test_derivation.py` (32
      passed) over the real store, projection state, driver and publication
      runtime, with the authority and one registry doubled
      (`tests/routed.py`, built from the site client's projection fixtures).
      It covers each scenario of the requirement but "A request asks for a
      listing" (section 7) and "A seller reopens their own close" (5.3). No
      test produces the `pool_unavailable` refusal.
      Readings the design does not state, for the review:
      - A candidate's escrows, options and demands come from an injected
        builder, `settlement_terms`; the library has none of its own, and
        the tests program it. Section 7 composes it from the settlement
        composition, with the wait on an unknown mechanism.
      - A site decides nothing unless its generation is loaded: one never
        read, or whose last poll failed, derives, closes and reopens
        nothing. The compute storefronts derive from a stale generation;
        this is stricter, for D6's "closes and reopens nothing".
      - Availability is read from the authority once per cycle, or taken
        from the capacity event; where it cannot be read the cycle decides
        nothing. The cycle closes an exhausted backed listing and reopens
        it, so a storefront composes `ListingDerivation.reconciler` in place
        of `QuotaPublication.reconciler`, not beside it: the latter knows no
        offer and would reopen a listing whose offer was removed.
      - "Cannot be read" is an entry stating a served fact, one whose
        settlement terms are no list of tables, one naming no identity, and
        an offers value that is no list. The last two may be any listing's
        offer, so they hold every listing no readable offer names.
      - An offer removed closes its listing through reconciliation and
        reopens it when the offer returns; D3 says only that it publishes
        nothing.
      - A listing the domain's mapping, schema or guards refuse is reported
        `listing_unbuildable`, and an open listing under its identity held.
      - A derivation's identity is its site, pool, route and service
        identity: a binding's pool never changes, so a route moved to
        another pool derives another listing.
      - A cycle publishes no listing its seller closed, republishes no
        open paused one, and keeps both's stored terms current, so a resume
        publishes what a cycle would. A paused listing that reconciliation
        closed reopens with its route as it was: published where a registry
        had accepted it, and otherwise opened locally with no registry
        told, its close having told none either.
      Not done: a preview of a cycle (the compute cycles' dry run).
- [x] 4.3 Read the projected route's own `enabled` on the declared side of
      the source check: a route not enabled, or no longer projected with its
      view, closes its listing as a withdrawn source, backed or not, and
      refuses an acceptance as a declared mismatch; exhaustion stays the
      availability close of a backed listing; a withdrawn route's listing
      reopens when enabled again unless its seller closed it; an unreachable
      authority closes and reopens nothing (D6; `api-credits`, "An API-credit
      listing is rechecked against its source"). Library integration tests,
      including an unbacked route withdrawn.
      Done: one pure judgement, `route_source_verdict`
      (`quota_listing.py`), read by the acceptance check's declared side
      (`build_listing_source_check`), by `QuotaPublication`'s source
      reconciliation (`_bound_pools`), and by the cycle. It judges nothing
      for a bundle with no `route_publication`, so both storefronts
      reconcile as before. Library integration, in `test_derivation.py`: a
      backed and an unbacked route withdrawn, closed and reopened under the
      same listing; a member, and a view, leaving the projection; the
      seller's close kept; an unreachable authority; exhaustion closing a
      backed listing and no unbacked one; an acceptance refused as a
      declared mismatch, the check called directly over the real store, not
      through a negotiation; `close_on_source_mismatch` and
      `reopen_after_capacity_change` reading the route. Unit: the verdict's
      cases and `projected_routes` in `tests/unit/test_quota_listing.py` (23
      passed).
      A reading the design does not state: a route whose view the site could
      not build (`publication_view_problems`) holds its listing, and an
      acceptance against it is unverifiable, as a bare-metal resource with
      view problems is held; the delta's "no longer carries with its view"
      is read as a route with neither view nor problems. A disabled route
      closes whatever its problems.
- [x] 4.4 Verification. `make -C domains/api/selling test` (unit and library
      integration), the two storefront suites unchanged, the pre-commit run.
      End-to-end: none; no storefront composes the derivation until
      section 7.
      Done, on the round's whole tree: selling 319 passed, contracts 116,
      client 60, authority 207, selling-alkahest 36,
      selling-arkhai-payments 9, the inference storefront 92 and the
      API-credits storefront 297, both as before, the inference service 59,
      the API-credits service 151, `cd domains/api && uv run pytest` 81.
      `arkhai-api-selling` stepped once to 0.8.0; wheels rebuilt and locks
      refreshed (selling, its two mechanism libraries, both storefronts).
      End-to-end: confirmed none; no lane was run in this session.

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
      Done: `prepare_route_listing_binding` binds under the bundle's
      listing-source kind at `schema_version` 2
      (`ROUTE_LISTING_SOURCE_SCHEMA_VERSION`), its payload the site, pool,
      route and service identity; version 1 stays the request-created
      listing's. No storage changes, so no migration. Where a bundle
      contributes `route_publication`, `route_source_verdict` answers
      `bound_before_routes` for a version 1 listing: the cycle closes it
      once the site is read, reconciliation's reopen and the resume route
      refuse it, and the source check answers a declared mismatch.
      `QuotaPublication`'s own source reconciliation leaves it as
      unconfirmed, so only the cycle, which carries its seller's state
      first, closes it. Library integration:
      `tests/integration/test_earlier_listings.py` (17 passed with 5.2's),
      its earlier listings written directly with `prepare_listing_binding`.
      Differs from the plan: the envelope version was written with section
      4's derivation, which needs an identity to bind under; section 4's
      commit carries the binding and this one the earlier listings' rule.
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
      Done: `carry_over_seller_state` (`arkhai_api_selling.carryover`), a
      module of the family's own that copies nothing from the VM one and
      alters no successor that exists. `ListingDerivation.carry_over` is the
      startup step: it polls the authority once and binds each successor
      that carries state; `carry_over_report` answers which earlier listings
      have a successor, which carry nothing and why (no route for its
      resource, another service, no offer), and which are held. Library
      integration, in `test_earlier_listings.py`: each scenario of the
      requirement but the refused seed (section 7), the restart being a
      second derivation over the same database file.
      Readings and departures, for the review:
      - Every cycle runs the same carry-over before it closes anything. A
        startup that cannot read the authority carries nothing, and the
        design names no later moment; without this an open, paused
        predecessor would close before its pause was carried.
      - A successor bound here records no settlement terms. The cycle that
        follows writes them without publishing. A resume before a cycle has
        built them would publish a listing with no settlement option;
        nothing guards that.
      - A predecessor is matched by site, resource and service name, not
        pool. An earlier listing is held, not closed, while its site is
        unread, its route's view or its offer cannot be read, or its
        successor's listing cannot be built; the hold on an unreadable view
        has no test. One whose route's pool is disabled or unresolvable is
        closed with nothing carried, a fourth reason beside the delta's
        three.
      - The report is not in any storefront's status yet: section 7
        composes the step and the status field.
      - The startup step makes one poll of the authority before the loops
        start, where a storefront's startup waits on no authority today. How
        long an unanswered poll takes was not measured.
- [x] 5.3 Let the storefront's resume route reopen a listing its seller
      closed, as the VM and bare-metal routes do (D3;
      `storefront-publication`, "A seller's close is durable"). Library
      integration test of the route service.
      Done: `ListingRoutes.resume` reopens a seller-closed listing through
      `QuotaPublication.reopen` (the kit runtime's reopen as the seller),
      republishes an open one, and refuses one reconciliation closed with
      409 `listing_closed_by_reconciliation`, as the bare-metal route
      answers; that the code matches the bare-metal route's was read, not
      tested. It refuses a seller-closed listing bound before routes, 409
      `listing_bound_before_routes`. Library integration:
      `tests/integration/test_listing_resume.py` (3 passed) and one case in
      `test_earlier_listings.py`, the route service over the real store and
      publication runtime with the registry doubled. Unit: two cases in
      `test_route_services.py`. A resume does not check the source: a
      seller-closed listing whose route is withdrawn reopens, and the next
      cycle that reads the authority closes it.
      This is live in both storefronts now, unlike the rest of the round:
      before, a resume of a closed listing cleared its pause and republished
      it while it stayed closed locally. No storefront test exercised that.
- [x] 5.4 Verification. `make -C domains/api/selling test`, the two
      storefront suites unchanged, the pre-commit run.
      End-to-end: none; no storefront composes this until section 7.
      Done: the suites and counts of 4.4, run on the round's whole tree. No
      version moves: section 4 stepped the selling library. End-to-end:
      confirmed none exercises an earlier listing, the carry-over or the
      seller's reopen; no lane was run in this session.
      The fresh-context check of sections 4 and 5 found the resume route
      reopening an earlier listing, a paused listing republished on its
      reopen, source reconciliation closing an earlier listing before its
      state was carried, an offer's refusal unreported, and three test names
      claiming an acceptance; each is fixed and tested. Its two citations of
      delta headings in docstrings were removed.
      For section 7: compose `ListingDerivation` with the storefront's
      `QuotaPublication`, one `SiteProjectionState` over
      `QUOTA_CAPACITY`'s aggregate client, `read_offers` over the `offers`
      setting, and a `settlement_terms` built from the settlement
      composition; register `carry_over` as a startup step, `step` as a
      loop step, and `reconciler` as the capacity reconciler; set each
      bundle's `route_publication`, which is also what turns the earlier
      listings' rule on.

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
      Done: `QuotaPublication.resume` (`publication.py`), which the resume
      route calls after its two conflicts. It runs the acceptance's own
      source check, built over the same capacity client, so neither
      storefront's composition changes. The backstop is in the publication
      hook's candidate check (`records_settlement_terms`), which every
      publish, reopen and registry repair passes through. The route answers
      `registry_status` `published`, `closed`, `held` or `withheld`.
      Library integration: `tests/integration/test_listing_resume.py` (25
      passed), the route service over the real store and publication
      runtime, each outcome for a deriving bundle and for one publishing
      from quota, including a listing with accepted escrows and no
      settlement option. A listing bound before routes is refused whatever
      its status, before anything is written.
      Readings the design does not state:
      - Where the source cannot be verified, a seller-closed listing becomes
        closed by reconciliation, answered `held`: left open, the registry's
        record of its close would have convergence publish it unchecked. An
        open, paused one is left open and is not republished.
      - A route whose view the site could not build is held the same way,
        though the source check answers it a declared mismatch (R3.3): the
        delta has such a route hold its listing. A derived listing whose
        pool does not resolve is closed by reconciliation, as the cycle
        closes it.
      - A seller's close is turned into a reconciliation close by two
        writes, an open as the seller and then a close; the store keeps a
        seller's close on any other close. No registry is told between
        them. Where the second fails the seller's close is restored and the
        resume fails, which a test shows; nothing holds the listing across
        them, and a process stopped between them leaves it open.
      - The pause is cleared only once the source is judged. A local close
        that fails fails the resume.
      - A withheld listing skips the source check; the cycle judges it.
      - An open, paused listing whose source does not support it is closed
        by reconciliation at every registry.
      - The backstop made two existing fixtures state an accepted escrow
        (`test_publication.py`, `test_reconcile_order.py`): they published
        listings recording no term, which no path creates.
      - `storefront_client`'s comment on `registry_status` names three
        values; the new ones are not added there (`core/storefront-client`
        is outside this round).
- [x] R3.2 **The resume through each storefront (F4).** One application
      integration test per storefront, through its client, over a listing
      published from quota: a seller's close then a resume publishes it
      again with its close cleared; a listing reconciliation closed answers
      409 `listing_closed_by_reconciliation` and stays closed; an exhausted
      seller-closed one is resumed into a reconciliation close.
      Done: `tests/integration/test_listing_resume.py` in each storefront (3
      passed each), through the seller's and the administrator's
      `StorefrontClient` over the composed application and its lifespan,
      the site and the registry doubled at the seams the harnesses already
      use (`QUOTA_CAPACITY.runtime`, the publication's registry). Each
      asserts the answer, the stored status and who closed it, and what the
      registry was sent. The inference harness gained an administrator
      client and the site double the calls the source check makes.
      Seen once in the API-credits suite and not on two reruns:
      `test_exact_retries.py`'s close case compares `updated_at`, which a
      retry crossing a second changes. It is not this round's and is not
      fixed here.
- [x] R3.3 **A view the site could not build (F3).** An acceptance against a
      listing whose route the projection carries with a view problem is
      refused as a declared mismatch naming the site's problem; the listing
      is still held (D6). Correct the source check and its test.
      Done: the source check answers every route verdict as a declared
      mismatch, its reason carrying the site's problems; the cycle, source
      reconciliation and a resume still hold the listing. Library
      integration: the corrected case in `test_derivation.py`, the check
      called directly and not through a negotiation.
- [x] R3.4 **An earlier listing's pool (F3).** An earlier listing whose
      route's pool cannot be resolved is held; one whose pool is disabled or
      no longer advertises the mode closes with nothing carried (D10).
      Library integration tests of both, the first with a paused listing
      whose successor is bound paused once the pool resolves. Check whether a
      listing keeps its pause once closed; where it does, read a
      predecessor's pause from a reconciliation-closed listing too, and say
      in the note what was found.
      Done: `quota_pool` raises `QuotaPoolUnresolvable`, a kind of
      `QuotaPoolUnavailable`, for declarations that do not resolve; the
      cycle reports that route refused (`pool_unresolvable`) and the
      carry-over holds its earlier listings, while a disabled or
      unadvertising pool closes them as `pool_unavailable`. Library
      integration, in `test_earlier_listings.py` (25 passed): both, the
      first with a paused listing whose successor is bound paused once the
      pool resolves.
      Found: a listing keeps its pause when reconciliation closes it (the
      store's status update does not touch the flag; shown by a derived
      listing closed and reopened still paused). So a predecessor's pause
      is read from any paused predecessor its seller did not close, open or
      reconciliation closed, with a test of each and of a seller-closed
      paused one carrying none. A derived listing whose pool does not
      resolve still closes, as before; only earlier listings are held.
- [x] R3.5 **A stale projection (F3).** A site whose refresh fails keeps
      deriving from its last complete generation, as the publication kit's
      state reports it; a site never loaded decides nothing (D3). Correct
      the tests that pin the earlier reading.
      Done: a cycle reads a site's held generation while the kit's state
      reports it loaded or stale, and holds a site with none.
      `kit/capacity-publication` is unchanged. Library integration: a site
      whose poll failed refreshes its listing from the generation it holds,
      on a capacity event's availability; a site never read derives
      nothing. A cycle that reads availability itself still decides nothing
      while the authority does not answer; one run on a capacity event's
      availability derives from the stale generation.
- [x] R3.6 **Carry-over in the cycle only (F3).** Remove the startup
      carry-over and its poll; every cycle carries first (D10). Correct its
      tests and the report's wording.
      Done: `ListingDerivation.carry_over` and its poll are removed; a cycle
      carries first, keeps its report for `carry_over_report`, and logs each
      earlier listing with no successor once, which a test shows. Tests
      drive cycles only. A cycle that cannot read availability carries
      nothing and leaves the last report as it was.
- [x] R3.7 **Untested branches (F8).** Library integration tests of the
      `pool_unavailable` refusal of a candidate and of the carry-over's hold
      on a view problem.
      Done, library integration: a route whose pool is disabled, or does
      not advertise the mode, is refused `pool_unavailable` and publishes
      nothing (`test_derivation.py`, 34 passed); an earlier listing is held
      while the site cannot build its route's view, and carried once it can
      (`test_earlier_listings.py`).
- [x] R3.8 **Verification.** `make -C domains/api/selling test`, `make -C
      domains/inference/storefront test`, `make -C domains/apicredits/storefront
      test`, `make -C domains/api/selling-alkahest test`, `make -C
      domains/api/selling-arkhai-payments test`, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, whose storefronts publish from quota; none calls
      the resume route.
      Done: selling 354 passed, the inference storefront 95, the API-credits
      storefront 300, selling-alkahest 36, selling-arkhai-payments 9. No
      version moves: section 4 stepped the selling library, and the
      storefronts change in tests only. The pre-commit run reports only the
      four accepted `owner` lines; its local `make test` stops at the
      Linux-only bare-metal suite. End-to-end: no lane was run in this
      session.
      A fresh-context check of the fixes found a resume closing an open
      listing bound before routes, a resume closing a listing whose route's
      view could not be built, the two-write conversion failing open, a
      failed close answered as closed, and three test names claiming more
      than they show; each is fixed and tested. It was not run again after
      those fixes. Left as it found them: the API-credits resume test
      imports helpers and a fixture from sibling test modules, as
      `test_exact_retries.py` there does.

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
      Done: `QuotaPublication.resume` runs the source check first and
      raises `ResumeRefused` where it does not match, before any write; the
      route answers it 503 `listing_source_unavailable` with its hint, or
      409 `listing_source_unsupported` with the check's reason. The
      conversion of a seller's close and the `_bound_pools` pre-check are
      gone, and the answers `closed` and `held` with them. Library
      integration: `tests/integration/test_listing_resume.py` (31 passed):
      each refusal leaves the stored row equal to what it was and tells no
      registry, for a seller-closed and for a paused listing, under a
      deriving bundle and one publishing from quota; a refused resume
      followed by the two quota passes and a cycle, the source readable
      again, keeps the seller's close, and likewise the pause; a second
      resume after the source returns publishes. The candidate is checked by
      the publication hook before the pause is cleared; no test reaches that
      check failing after the source check passed, the two refusing alike.
      A registry that fails after the listing is opened leaves it open and
      unpaused, for convergence, as every publish does. Unit: the
      route's mapping of the refusal (`test_route_services.py`).
      Application integration, through each storefront's `StorefrontClient`:
      a seller's close resumed and published, a reconciliation close
      answered 409, an exhausted listing answered 409 and an unreadable
      site 503, each of the last two leaving a seller-closed row as it was
      (4 tests in each storefront's `test_listing_resume.py`); a paused
      listing's refusal is shown at library level only.
      Readings: the 409 names the source check's reason, which the check
      writes for the seller's log; the resume route admits the
      administrator alone. That an exact retry replays the 503 is the
      route's recorded declaration and has no test here. A view problem
      answers 409 because the check answers it a declared mismatch (R3.3).
- [x] R4.2 **The open predecessor's pause decides (rule 1).** In
      `carryover.py`, bind the successor paused when any open predecessor
      was paused or, where none is open, when any predecessor its seller did
      not close was paused. Library integration tests for an open, unpaused
      predecessor beside a reconciliation-closed, paused one (published,
      unpaused), and for reconciliation-closed predecessors only (paused)
      (D10).
      Done in `carried_state`. Library integration, in
      `test_earlier_listings.py` (27 passed): an open, unpaused predecessor
      beside a reconciliation-closed, paused one publishes the successor
      unpaused; reconciliation-closed predecessors alone, one paused, bind
      it paused and unpublished.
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
      Done: the cycle's close reason catches `QuotaPoolUnresolvable` first
      and decides nothing; `_bound_pools` keeps it and the source problem
      reads it as unconfirmed, so `close_on_source_mismatch` closes
      nothing and `reopen_after_capacity_change` reopens nothing. The
      exhaustion pass reads the pools of the listings it would close and
      leaves those whose declarations do not resolve, as the `api-credits`
      delta's scenario asks, exhausted or not; the task named only the
      source problem. That pass now reads the site for the listings it
      would close; a site that cannot be read leaves them to close as
      before. One API-credits test installed its site double only after
      calling the pass, and now installs it first. Library integration: a derived listing held with five
      units and with none, its row unchanged and the source check still a
      declared mismatch (`test_derivation.py`, 36 passed); the three quota
      passes over a pool that does not resolve (`test_publication.py`),
      of which the reopen's assertion held before the fix too. A disabled
      or unadvertising pool still closes in the cycle
      (`test_derivation.py`), and an unadvertising one in the quota pass
      (`test_publication.py`); no quota-pass test disables a pool.
      For the owner: the hold comes before the route is read, so a derived
      listing whose route is not enabled stays open while its pool does
      not resolve, against the `api-credits` delta's close of a route not
      enabled. Left as the task states it.
      This corrects deployed behaviour: `marketplace-v0.3.0` and `0.4.0`
      closed an API-credit listing whose pool's declarations did not
      resolve. An API-credits storefront test shows the source and the
      exhaustion pass closing nothing (`test_publish_reconcile.py`); it
      calls the composed publication's passes directly, not a client.
- [x] R4.4 **The reopen pass skips a listing recording no term (F4).** In
      `reopen_after_capacity_change`, pick candidates only where
      `records_settlement_terms(row)` beside the guards' refusal; this also
      covers the failure policy's capacity release in both storefronts. One
      library integration test: a pass over a reconciliation-closed listing
      recording no term reopens the others and finishes.
      Done. Library integration: with one of 250 closed listings recording
      no term, the pass reopens the other 249 and leaves that one closed
      (`test_publication.py`, 10 passed).
- [x] R4.5 **The client comment names the current values (F5).** Correct the
      `registry_status` comment in
      `core/storefront-client/src/storefront_client/models.py`: the registry
      outcome, and a quota-backed storefront also answers `withheld`. No
      further version step: the branch already steps
      `arkhai-core-storefront-client` above `origin/dev`'s.
      Done: the comment says the registry outcome, absent on pause, and
      that a quota-backed storefront also answers `withheld`.
- [x] R4.6 **Checks.** The selling library, both storefronts,
      selling-alkahest and selling-arkhai-payments suites, a test-before run
      of each new test where it should fail, the pre-commit run, and a
      fresh-context check of the diff; record each.
      Done: selling 366 passed, the inference storefront 96, the API-credits
      storefront 302, selling-alkahest 36, selling-arkhai-payments 9, the
      storefront client 120. Test-before at the earlier fix commit, selling
      tests only: `test_listing_resume.py` 18 failed, `test_earlier_listings.py`
      1, `test_publication.py` 2, `test_derivation.py` 2, run before the
      fresh-context fixes; the storefront tests were not run that way,
      since they need the selling wheel rebuilt from that commit. The
      pre-commit run reports only the four accepted `owner` lines; its
      local `make test` stops at the Linux-only bare-metal suite. No
      version moves. No lane was run.
      The fresh-context check found an exhausted listing in an unresolvable
      pool still closed by the quota exhaustion pass, the pause cleared
      before the publication hook's check, and four notes overstating their
      tests; each is settled above. It was not run again afterwards.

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
      Done: the cycle's close reason and `_bound_pools` each read the
      route's verdict before the pool and take it there only where it is
      `route_withdrawn`. An unreadable view and a listing bound before
      routes are judged after the pool, as before, and an earlier listing's
      carry-over already read a disabled route before its pool. Library
      integration: a cycle closes such a listing as `route_withdrawn`
      (`test_derivation.py`, 37 passed); `close_on_source_mismatch` closes
      it (`test_publication.py`, 11 passed). Test-before at `bd54217d3`:
      each new test fails there, the rest of both files passing.
      Checks: selling 368 passed, the inference storefront 96, the
      API-credits storefront 302, selling-alkahest 36,
      selling-arkhai-payments 9, the storefront client 120. The pre-commit
      run reports only the four accepted `owner` lines; its local `make
      test` stops at the Linux-only bare-metal suite. No lane was run, and
      no fresh-context check of this commit.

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
      Done: `capacity_route_contracts()` (`admission.py`) is the site's
      capacity contracts with `capacity_resource_put` admitting the operator
      alone; `route_table()` serves it. `kit/site` is unchanged. Unit:
      `test_declarations.py` (the table, and that only that contract differs
      from the site's). Application integration, through
      `SiteCapacityAdminClient` signed as the seller: 403 and nothing declared,
      then the operator declares (`test_a_seller_declares_no_capacity` in each
      service's `test_routes.py`).
      Fixtures that declared capacity as the seller now sign as the operator:
      the credits service's `capacity_client`, the inference service's
      `_capacity_admin`, and the gateway service's authority double, which now
      trusts an operator. The credits service's baseline composition trusts no
      operator, so it declares its quota through the composed ledger, and its
      `route_contracts` capture reads the contracts the root serves;
      `route_contracts.json` is re-recorded here, its one change the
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
      Done in `KeysService.issue`: for a caller answered `v2`, after the
      repeat lookup and before the key, `_judge_route` refuses
      `route_unavailable` where the ledger holds no declaration,
      `route_not_registered` where it holds one and no endpoint record,
      `route_unavailable` where the declaration is not enabled and the
      purchase holds no live quota hold (`_live_hold`, the lookup the quota
      commit already made, now shared), and `route_service_mismatch` where the
      request's service is not the stored block's identity. The names are in
      `arkhai_api_contracts.refusals` (`ISSUANCE_ROUTE_REFUSALS`), answered
      503, 409 and 409. A repeat resolves its address before a secret is
      rotated and refuses `route_not_registered`, writing nothing, where its
      grant records none and the resource has no endpoint record.
      Library integration, `test_issuance_address.py` (31 passed), each
      refusal asserted on the database file's bytes: a declared resource
      awaiting its route, its hold kept and granted under it once registered;
      no declaration; a withdrawn route with no hold; a hold placed while
      enabled committing after withdrawal; another service; a top-up naming
      another service, refused as a mismatch and not out of scope; a repeat
      before the route is registered, nothing written, then answered once
      registered; a repeat after withdrawal answered its address. A caller
      naming no version meets none of the refusals over a route awaiting
      registration or naming another service; over a withdrawn route it is
      refused `quota_exhausted`, as a disabled declaration offered no quota
      before routes. Unit: the three statuses (`test_route_services.py`).
      Application integration through the typed client in the credits
      service: 503 `route_not_registered` over a plain quota resource, nothing
      granted, the earlier caller then answered `v1`; 409
      `route_service_mismatch`.
      Readings: the refusals are judged in the D8 table's order — no
      declaration, no endpoint record, withdrawn without a hold, the service —
      so a withdrawn route with no hold naming another service answers
      `route_unavailable`. A purchase's hold is found by its fulfillment
      identity or the reservation it names, live while `reserved` or
      `leased`; a hold that does not match the purchase is refused by the
      quota commit as before. The declaration is read through the ledger's
      public `list_resources`, a scan, as the registry reads it. Tests that
      issued `v2` over a declaration with no route now issue as the earlier
      caller (`test_issuance_address.py`, `test_route_interleavings.py`).
      After the fresh-context check: a withdrawn route admits only a live
      hold backed by its own resource, and a stored block its domain cannot
      read serves no service, refused `route_service_mismatch`, each with a
      library integration test (`test_issuance_address.py`, 33 passed).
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
      Done: `prepare_issuance_request` names `ACCEPTED_RESULT_VERSIONS`, the
      addressed version alone, on the request itself, outside its digest, so
      neither storefront's client composition changes. An issuance refused
      `route_not_registered` answers pending, with no failure action,
      whatever `retry_uncertain` says; both mechanisms re-drive a pending
      deal. The delivery's credentials and connection payload carry the
      result's `base_url`, and `persist_delivery` records it in the public
      result, from which `project_progress` serves it. A result with no
      address, though only the addressed version was asked for, is a grant
      whose delivery cannot be made: answered as a grant unknown, as a result
      answering another request is. `IssuanceSubject` has no `endpoint`;
      `issuance_subject` refuses, as `UnfitIssuanceSubject`, a subject that is
      not exactly the subject type or carries an attribute beyond its fields,
      before any issuance is requested. Both domains' projections no longer
      name an address. Bounds: the selling library `arkhai-api>=0.3.0`,
      `arkhai-api-client>=0.2.0`, and a new dependency on
      `arkhai-api-contracts>=0.6.0` for the refusal's name; both storefronts
      `arkhai-api-client>=0.2.0` and `arkhai-api-selling>=0.8.0`, the
      inference storefront `arkhai-api>=0.3.0` and the credits storefront's
      test-only `arkhai-api>=0.3.0`.
      Library integration, the Alkahest stage over the real storefront store,
      settlement runtime and evidence service, the authority doubled at the
      family client (`selling-alkahest` `test_delivery.py`, 40 passed): an
      issuance awaiting its route defers twice, its hold row kept and no
      failure policy run, then is granted under one fulfillment identity,
      each request naming `[2]`, and delivers the route's address where the
      accepted listing states another; a delivery read after the route's
      address changed serves the address issued; the attested evidence body
      states no address and the answer the stage continues with is the one
      the authority returned; a projection carrying an address fails the
      deal before any request. Unit: the request's versions and the payload
      (`test_issuance.py`). Application integration through each storefront's
      `StorefrontClient`: the inference storefront's escrow deal delivered
      with the route's address, read again after it moved
      (`test_delivered_address.py`); the credits storefront's paid deal over
      the payment-settlement harness with the storefront's own fulfillment,
      pending while the route awaits registration, then delivered with its
      address and read again after it moved (`test_delivered_address.py`).
      Authority doubles in the storefront and mechanism tests now answer the
      addressed version.
      Readings, for the review:
      - "Retain the authority's signed answer as received": the family client
        verifies the authority's signature and returns the parsed result; it
        exposes no signed bytes, the design's unverified note. The library
        keeps that result unaltered as the delivery's `issuance` and records
        its address; it stores no copy of the signed response. Keeping the
        bytes needs the client to expose them and a table to hold them.
      - The refusal of an addressed subject is by type and attributes, since a
        projection returns a frozen dataclass that has no address field.
      Versions: the inference storefront 0.1.0 to 0.2.0 and the credits
      storefront 0.24.3 to 0.25.0, one minor step from `origin/dev`'s 0.24.2
      for the interfaces this change removes; the selling library stays at
      0.8.0 (section 4) and the two mechanism libraries change in tests only.
      After the fresh-context check: a result answering no address is shown
      at unit level to deliver nothing, the grant left standing and no failure
      action run (`test_issuance.py`). The credits storefront's third call is
      a second settle, answered the address issued, not a status read. The
      inference test settles by a raw signed request, as that suite's other
      settles do: the typed `settle_evm` sends no chain, which its Alkahest
      settle requires. Test comments now state what the listing states rather
      than when it was accepted.
- [x] 6.4 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/selling test`, `make -C domains/api/selling-alkahest test`,
      `make -C domains/api/selling-arkhai-payments test`, the two service and
      two storefront suites, the pre-commit run.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal`, once section 8 registers their routes; they are
      expected to fail between this section and that one.
      Done: authority 224 passed, contracts 116, client 60, selling 368,
      selling-alkahest 40, selling-arkhai-payments 9, the API-credits service
      153, the inference service 60, the inference storefront 97, the
      API-credits storefront 303, the gateway service 45. The wheels and locks
      were rebuilt (`make dist-clean && make dist && make lock`). The pre-commit
      run reports only the four accepted `owner` lines; its local `make test`
      stops at the Linux-only bare-metal suite.
      End-to-end: confirmed that `e2e_credits_deal`, `e2e_credits_payment_deal`
      and `e2e_inference_deal` exercise this section once section 8 registers
      their routes: from this section their storefronts ask for the addressed
      result, and their seeded quota resources have no route, so issuance is
      refused `route_not_registered` and the deals stay pending; the seeds'
      capacity declarations, signed as the seller, are refused too. The lanes
      are not run between this section and section 8.
      After the fixes: authority 226 passed, selling 369; the rest as above.
      The fresh-context check of the section's diff found history-phrased
      test comments, the two untested branches, a hold on another resource
      admitted for a withdrawn route, and a note calling a settle a read; each
      is fixed above. Declined: the raw settle (the typed client cannot send
      the chain), and the credits test's composition swap and its fixture
      imported from a sibling module, as that harness already does. For the
      owner: the signed answer is kept parsed, not as received (6.3's
      reading). The check was not run again after the fixes.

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
      Done: both storefronts compose `ListingDerivation` (`container.py`):
      the authority's projections in a kit `SiteProjectionState` the lifespan
      builds over `QUOTA_CAPACITY`'s aggregate client, the offers read from
      `[[offers]]` (`offers_settings`), the candidate's settlement terms from
      `OfferSettlementTerms` (`listings.py`) over the settlement composition,
      and a `SiteDerivationLog` that logs each refusal or hold once as it
      appears and that the status read serves as `publication_derivation`.
      A `listing_derivation` loop and step (`lifecycle.py`, route
      `listing-derivation`) polls and derives, its first pass as its timer
      starts and then at the capacity poll's interval. The capacity
      reconciler is the derivation's `reconciler`, and the failure policy's
      `reopen_listings` its `reopen`. `QuotaPublication`'s three passes, its
      reconciler and their helpers are removed, with `quota_listing`'s
      `QuotaListingSource`, `stale_open_listing_ids` and
      `reopenable_listing_ids`. The cycle judges exhaustion before the reasons
      it holds a listing for, except an unresolvable pool. `reopen` derives,
      closes what does not stand and reopens only closed listings bound under
      a candidate's derivation key, returning them, with no carry-over, no new
      listing, no refresh and no convergence. A pass reads availability, and
      `step` polls the projections, before taking a per-event-loop
      `asyncio.Lock` (`_pass_lock`); `run` and `reopen` take it and call the
      unlocked bodies `_run` and `_reopen`; a resume takes none. The cycle
      reports, per site, each earlier listing with no successor
      (`no_successor`, with the carry-over's reason) and each refused offer
      entry no route there serves. The builder refuses a candidate with
      `NoSettlementOption` naming as unknown each mechanism the offer uses and
      the pool admits that is not yet reached, or the composition while it is
      not built, which holds the listing and publishes none; one the
      configuration rules out, which closes it; and raises for an offer whose
      configuration fails (an unconfigured chain), which derives nothing and
      is logged once. Composing options reads again an unread registry first
      (`publication_artifacts`).
      Library integration, the selling library (365 passed): in
      `test_derivation.py`, a listing held for an unreadable offer, an
      unbuildable view or an unbuildable listing closes at zero units, while
      an unresolvable pool stays held; the reopen entry reopens an exhausted
      listing and returns it, carries no seller state, publishes no new
      listing and leaves closed one whose offer was removed; two passes and
      two carry-overs interleaved under control (pass A paused by a test
      store after its first derivation-binding read, pass B shown waiting at
      the lock, the lock held, then one listing and one successor), and the
      same on two event loops in turn; a cycle reporting `no_successor`; every
      cycle converging then sweeping the registries, and the reopen entry
      doing neither. Each interleaving test fails with a fresh lock per pass
      or one shared lock (checked by a probe, since removed). Unit: the
      builder (`test_listings.py`, 8 cases), the loop step
      (`test_storefront_loops.py`), the status field (`test_system.py`).
      Application integration through each storefront's `StorefrontClient`
      over the composed application: two routes and two offers publish two
      listings (the inference storefront's
      `test_publish_reconcile.py::test_two_routes_and_two_offers_publish_two_listings_each_serving_its_route`,
      the credits storefront's `test_derived_listings.py`); a storefront
      started before its authority holds, reports the hold in its status, and
      publishes once the authority answers, with no restart (both).
      Verdict-level, each storefront's `test_listing_source_check.py`: a
      route registered as not enabled is a declared mismatch; the inference
      one calls `build_listing_source_check` over the storefront's real store,
      not a negotiation. The storefronts' tests that published through the
      route or the seed, or called the removed passes, take their listings
      from a route and an offer, the authority doubled at the capacity seams
      the suites already use (inference 106 passed, credits 295).
      Readings and departures, for the review:
      - The reopen entry takes the lock and calls the unlocked body; the
        task's "calling the unlocked body" is read as not re-entering `run`.
      - `route_publication` stays optional in `SellingContributions`: unset,
        a storefront derives no listing and judges none against a route; the
        library's own test bundles leave it unset.
      - `SellingContributions.publication_mapping`, `QuotaSource`,
        `ListingService` and `SettlementMechanismUnreachable` are removed with
        the routes they served; `ListingRoutes.close` closes through the
        publication directly.
      - Holds name an error's type, never its text, so the status read never
        carries the authority's address.
      - The derivation step's interval is the capacity poll's; no setting of
        its own is added.
      - The Alkahest library's seed escrow helpers are the offer's
        (`OFFER_ESCROW_SETTINGS`, `offer_accepted_escrows`), returning none
        for an offer naming no `token`; `arkhai-api-selling-alkahest` steps to
        0.3.0 and both storefronts require it.
      - Observed by the credits test rewrite: a pass reads the seller's
        identity before it can hold, so a storefront with no `[identity]`
        fails a pass that would hold; a clause offer cannot be shown publishing
        against the fake chain, so escrow offers prove publication.
      Corrections after the fresh-context check: the claim above that one
      shared lock fails each interleaving test overstates them; a single
      lock per derivation passes the two single-loop tests, which show one
      pass at a time, and only the two-loop test shows a lock made for each
      event loop. Neither probe was run again here. The credits
      storefront's start-before-the-authority test reads the derivation
      step's holds, not the status read; the inference one reads both.
      The check also found the reopen entry able to close an open listing
      bound before routes before its seller's state was carried (D10): the
      entry now leaves every such listing to a cycle, shown by
      `test_earlier_listings.py`'s reopen case, which fails without the fix
      (28 passed). Fixed too: the storefronts' lower bounds on their domain
      packages (`arkhai-inference-domain>=0.3.0`,
      `arkhai-apicredits-domain>=0.12.0`) and on
      `arkhai-kit-capacity-publication` (`>=0.11.0`, where `SiteDerivationLog`
      first appears), import order, a comment, the raw requests to the removed
      route commented as such, and `deterministic-tests.md`'s loop table,
      which named `listing-seed`. Declined: the interleaving tests patch the
      derivation module's convergence calls and its private lock and cycle
      methods, the narrow seam that shows the lock's effect, as the authority's
      interleaving tests do; and the credits storefront's derivation tests
      drive the container's composed derivation, as the file they replace did.
- [x] 7.2 Remove `POST /api/v1/listings/publish-from-quota`, the storefront
      CLIs' publish command, and the startup seed with its quota
      registration; refuse to start on a configuration stating `[seed]`,
      naming the offers and the route-definitions document, through each
      storefront's retired settings (D3, D10). Rewrite or remove the tests
      that publish through the route or the seed, taking their listings from
      a registered route and an offer. Application integration tests: the
      route answers as absent; a configuration with `[seed]` refuses startup.
      Done: `POST /api/v1/listings/publish-from-quota` is removed from the
      selling library (`publish_route.py` deleted, its admission declaration
      and route service with it) and both storefronts' controllers; the CLIs'
      `publish` command is removed and `listings` reads through the running
      storefront's client. The seed (`ListingSeed`, `ListingSeedProgress`,
      `seed_site`, `seed_settings`) is removed. `[seed]` and
      `capacity.seed_site` are each storefront's retired settings, refusing
      startup naming `[[offers]]` and the route-definitions document.
      Application integration through the typed client: the route answers as
      absent (404 or 405), and a configuration stating `[seed]` refuses
      startup naming both, in each storefront (the inference storefront's
      `test_publish_reconcile.py` and `test_startup_refusal.py`, the credits
      storefront's `test_derived_listings.py`). Unit: no `publish` command in
      either CLI; `capacity.seed_site` refused (credits
      `test_server_composition.py`). The tests that published through the
      route or the seed are removed or rewritten (7.1).
- [x] 7.3 Remove `endpoint` from the inference model card and add
      `api_style` beside its other served facts, every served fact taken from
      the route's view and refused in an offer; a candidate carrying an
      address is refused (D2, D9). Remove `base_url` from the API-credits
      listing resource, publishing the route's `openapi_url`. Update the
      gateway service's card fixtures; its selection by resource and served
      name is unchanged. Unit tests in both domain packages and the gateway
      service.
      Done: `InferenceModelCard` has no `endpoint` (`InferenceEndpoint` is
      gone) and requires `api_style` (`openai.v1`); a card stating an
      `endpoint` or a `base_url` is refused by the model, which forbids
      unknown fields. The inference storefront's `model_card.route_model_card`
      builds the card from the route's view, every served fact the view's
      (`SERVED_FACTS`, the route block's fields but its kind and identity),
      the offer's other keys but its escrow settings beside them; an offer
      stating a served fact is refused by `read_offers` before it. The
      API-credits storefront's `_route_listing_resource` takes the service and
      `openapi_url` from the view and an optional `description` from the
      offer, refusing any other offer key; a publication guard refuses a
      listing stating `base_url`. Unit: the domain's `test_listing_models.py`
      (the address refused, `api_style` pinned and required; 209 passed), the
      gateway service's card fixtures (45 passed, `offering.py` unchanged,
      since its selection by resource and served name reads no address).
      Reading: the API-credits listing resource keeps `base_url` as an
      optional field, as D10 has it, so a stored earlier listing still reads;
      the guard and the mapping are what keep a derived listing from stating
      one. The buyer CLIs still print a listing's address where one is
      stated; their commands are section 9's.
- [x] 7.4 Drop the required `endpoint` from the inference filter
      specification, require `api_style`, and set its specification version
      to `2`, the schema identity and its version unchanged (D10;
      `registry-discovery`'s rule on a removed required field). Proven by the
      registry's inference specification load tests.
      Done: `domains/inference/registry/filter-spec.yaml` at specification
      version 2, requiring `api_style` (`const: openai.v1`) in place of
      `endpoint`; the schema identity and its version are unchanged.
      Library integration: `core/registry`'s `test_inference_spec.py` (18
      passed), the identity and version asserted, a card with no `api_style`
      and one with another refused in the dry run. `core/registry` changes in
      tests only, so its version does not move.
- [x] 7.5 Re-record the api contracts' and the API-credits storefront's and
      service's baselines (D10). Proven by the `test_compat_baseline.py`
      suites.
      Done: the API-credits storefront's `routes`, `openapi`, `authentication`
      and `configuration` records re-recorded with `--write`; each change is a
      removal of the publish route and its request model, and the
      configuration's `seed`, `capacity.seed_site` and their variables
      replaced by `offers` (2 lines added, 173 removed); `refusals` and
      `health` are byte-identical. The api contracts' and the credits
      service's records change nothing in this section: section 6
      re-recorded `route_contracts.json`, and sections 1 and 3 the rest.
      Proven by both `test_compat_baseline.py` suites.
- [x] 7.6 Verification. `make -C domains/api/selling test`, `make -C
      domains/inference test`, `make -C domains/apicredits test`, `make -C
      domains/inference/storefront test`, `make -C
      domains/apicredits/storefront test`, `make -C
      domains/inference/gateway-service test`, `make -C core/registry test`,
      the pre-commit run.
      End-to-end: `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal`, once section 8 has mounted their route
      documents and offers.
      Done: selling 365 passed, selling-alkahest 41, selling-arkhai-payments
      9; `make -C domains/inference test` 209 + 60 + 106 + 22 + 45; `make -C
      domains/apicredits test` 27 + 156 + 295 + 73 + 13; `make -C
      core/registry test` 202 + 245 (its filter-specification unit test
      updated for version 2). The wheels and locks were rebuilt. Versions:
      `arkhai-api-selling-alkahest` 0.2.0 to 0.3.0; the selling library,
      both storefronts and the inference domain were stepped by earlier
      sections of this change.
      The storefronts' and the selling library's tests were rewritten by
      three subagents, each confined to one package's tests, from a brief
      naming the source changes; their reports are summarized above, and
      every suite was run again here.
      End-to-end: `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal` exercise this section once section 8 mounts
      their routes and offers; not run between the sections.
      The first pre-commit run found both storefronts importing
      `arkhai-kit-capacity-publication` undeclared, now a runtime dependency of
      each (the credits storefront's test-only declaration moved), the selling
      library declaring `arkhai-kit-site-client` it no longer imports, now
      test-only, and the permanent `storefront-publication` specification
      citing the deleted `test_publish_reconcile.py` three times, now citing
      `test_listing_derivation.py`, which holds each behaviour cited (the
      sweep, a seller's close kept, the registry's document). Wheels and
      locks rebuilt; the three suites pass as above.
      After the fresh-context fixes, wheels and locks rebuilt again: selling
      366 passed; the inference and API-credits suites as above (the credits
      service 153). The check was not run again after these fixes.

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
      Done: each api-family base file names its service's route-definitions
      document by its container path (`INFERENCE_ROUTE_DEFINITIONS_PATH`,
      `APICREDITS_ROUTE_DEFINITIONS_PATH`, `/etc/arkhai/routes.yaml`) and binds
      no file; the development overlays bind the stack's document
      (`domains/inference/routes.inference.yaml`, one route for the stub at
      the gateway's address; `domains/apicredits/routes.credits.yaml`, the
      sample app's route), and the inference lane's overlay binds its own over
      it (`routes.inference.lane.yaml`, the stack's route and a second
      model's). The four storefront configurations state `[[offers]]` in
      place of `[seed]` and drop `capacity.seed_site`. Each storefront already
      started only once its service reported healthy. Unit:
      `test_domain_stack_configuration.py` (34 passed): the document
      mounted at the named path in the development and lane layerings, every
      route it registers offered by the storefront the same layering mounts,
      the start ordered after the service's health, no configuration stating a
      seed, and the lane's second route at the gateway's address.
      `scripts/tests/test_lane_compose.py` (59 passed): in the rendered
      inference and API-credits lanes and the full stack, each authority's
      named path mounts the document its stack layers.
      Reading: the inference storefront's two configurations stay equal but
      for the lane's time, as a unit test holds them, so the development stack
      states an offer for `other-instruct`, which no route of that stack
      serves and which therefore publishes nothing.
- [x] 8.2 Move the inference scenario's second listing into the lane's route
      document and offers as a second route with its own served name at the
      gateway's address, so both listings exist at startup and the scenario
      waits on no duration; assert the delivered base URL is the route's and
      that a key for the other route is refused at the shared address (D9).
      Update the API-credits scenarios to read the delivered address as the
      route's.
      Done: the inference scenario no longer registers quota or publishes as
      the seller: the lane's second route (`other-instruct-quota`,
      `other-instruct`) and its offer derive both listings at startup, so the
      scenario waits on nothing before discovery. It asserts the delivered
      base URL is the route's (the gateway's) for the first key, and the same
      address for the key bought under the other route, which the gateway
      refuses as before. The API-credits scenarios step a derivation pass in
      place of the seed and assert the open listing derived for `weather-api`
      states no `base_url`, and each asserts the delivered base URL is the
      sample app's route address. Not run until 8.4's lanes.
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
      Done. Application integration, the credits service
      (`tests/integration/test_upgrade_to_routes.py`, 3 passed): a database
      holding a quota declaration, two grants on one key and their balance, as
      a caller naming no result version leaves them, started again with a
      mounted document naming the resource, adopts it as a route with its
      address, every key and grant row unchanged; a document naming a service
      no grant records stops the start (`route_service_unrecorded`, naming the
      recorded service), every row unchanged and no endpoint record written;
      after the upgrade, a caller naming no result version is answered the
      first version with no address, and the upgraded storefront's repeat of
      an earlier grant is answered the addressed version with the route's
      address and the same key. Application integration, the credits
      storefront (`tests/integration/test_upgrade_to_routes.py`, 298 passed
      in the suite), through its `StorefrontClient` over the composed app and
      lifespan: an open, paused earlier listing and a seller-closed one, each
      stating a `base_url`, close (the first by reconciliation, the second
      staying its seller's) with their rows and earlier bindings kept, and a
      derivation pass binds each route's successor carrying seller state
      (paused and unpublished; seller-closed), neither stating an address; a
      resume then publishes the paused one, and a second pass changes nothing.
      A paid purchase over a listing bound under the earlier envelope, its
      first answer lost, stays provisioning while the authority answers
      `route_not_registered`, its hold kept and no failure action run, then is
      delivered with the route's address under one fulfillment identity, each
      request naming `[2]`. Library integration, the Alkahest settlement
      coordinator over the storefront's real store: the same for an escrowed
      purchase, deferred while the route is unregistered, then fulfilled and
      attested once with the route's address. Written by a subagent confined
      to the storefront's tests; run again here.
      Departures: the escrowed purchase's listing is bound to its route, not
      under the earlier envelope, since the suite produces an Alkahest
      acceptance only by negotiating, and a negotiation against an earlier
      listing is refused; its accepted listing still states the earlier
      address. In both mechanisms the lost answer is the current storefront's
      first request; a request from an earlier-release storefront naming no
      version is shown at the service.
- [x] 8.4 Verification. `make -C e2e-tests test-unit` for the stack and lane
      configuration suites, `make test-release-tooling
      TESTS="scripts/tests/test_lane_compose.py"`, the two service and two
      storefront suites, the pre-commit run.
      End-to-end: `e2e_inference_deal` (two routes derived at startup, the
      delivered address, the out-of-scope refusal), `e2e_credits_deal` and
      `e2e_credits_payment_deal` (a derived listing bought and its address
      delivered, under each mechanism).
      Done: `make -C e2e-tests test-unit` 1710 passed, its two failures the
      known macOS ones (`test_scenario_lane_holds.py`'s two cases; its
      `test_vm_guest_isolation.py` cannot be collected here); the stack and
      lane-time configuration suites within it pass; `make
      test-release-tooling TESTS="scripts/tests/test_lane_compose.py"` 59
      passed; the credits service 156, the credits storefront 298, the
      inference service 60 and storefront 106.
      End-to-end, `bash run-lanes.local.sh` on this section's tree: VM PASSED
      (1246 passed), bare metal PASSED (628), inference PASSED (1:
      `e2e_inference_deal`, both routes' listings derived at startup, the
      delivered address the gateway's, the other route's key refused there),
      API credits failed 1 of 4: `test_credits_full_deal` asserted the derived
      listing had no `base_url` key, where the listing resource states it null
      (the optional field D10 keeps). The assertion now reads it null; the
      API-credits lane alone was run again (the lane script limited to that
      lane) and PASSED, 4 passed: `e2e_credits_deal` and
      `e2e_credits_payment_deal`, a derived listing bought and its route's
      address delivered under each mechanism. The other three lanes were not
      run again after that change, which touches only the credits scenario,
      the configuration comments, and the inference lane's offers (the second
      offer moved from the development stack's file to the lane's).
      A fresh-context check of the section found: the development stack
      offering the lane's second model (moved to the lane file, the test
      allowing it); a comment naming settlement clauses the stack's credits
      configuration does not have (corrected); two unwrapped comment lines;
      and these, recorded rather than changed:
      - The inference scenario does not pause and step the storefront's loops
        before discovery: both listings come from one derivation pass, the
        same pass its first listing already waited on through the timer, and
        the inference conftest has no administrator to step it. Left for
        the owner: no row records it.
      - 8.1's suites check that each route the stacks register is offered,
        not that the documents or offers parse; the lanes show both do.
      - 8.2: only the credits full-deal scenario steps a derivation pass and
        reads the listing; the payment scenario asserts the delivered address
        alone.
      - 8.3: the service database is written by the current code (its
        declaration by the operator), not the earlier schema with a
        seller-declared quota; the earlier release's schema adoption is the
        migration-floor tests'. The storefront test covers a paused and a
        seller-closed predecessor; an open, unpaused one's published
        successor is shown at library level (`test_earlier_listings.py`).
      - A document the authority cannot apply restarts it under the stacks'
        `restart: unless-stopped`; it never reports healthy, so the storefront
        waiting on its health does not start. No stack-level test shows it.
      - Declined: the credits scenarios state the sample app's route address
        as a constant, since the lane's configuration holds it only as a
        double's control entry; the storefront upgrade test records the
        failure policy through the container's resolved policy, restored by
        `monkeypatch`.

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
      Done: the listed lower bounds raised in nine `pyproject.toml` files with
      no version step; `make lock` changed only those requirement specifiers
      (16 lines in 9 locks), and a comparison of every locked `version =` line
      before and after shows none moved.
- [x] R5.2 **The derivation lock is not held across the authority's reads
      (F3a).** One parametrized library integration test in
      `domains/api/selling/tests/integration/test_derivation.py`: with
      `step` blocked in its poll, and with `run` blocked in its availability
      read (each gated on an `asyncio.Event` patched onto the store's
      instance), the reopen entry completes within the bounded wait; the
      blocked pass is then released and finishes. No sleeps (D3).
      Done: `test_a_pass_reading_the_authority_holds_no_other_back`
      (`test_derivation.py`, library integration, parametrized): the
      authority double's `resource_pool_projection_version`, for `step`'s
      poll, or its `availability`, for `run`'s read, is held on an
      `asyncio.Event` patched onto the double's instance before the storefront
      harness is composed (which binds the availability read); while the pass
      waits there, the reopen entry finishes within the bounded wait, then the
      pass is released and finishes, the lock free. No sleeps. Selling 368
      passed. Fails-first: no `test-before` run, since the code it pins is
      unchanged; a probe holding the lock across each read failed both cases,
      and passed once restored.
- [x] R5.3 **The inference failure policy reopens through the derivation
      (F3c).** An integration test in `domains/inference/storefront/tests/
      integration/`, mirroring the API-credits storefront's
      `test_settlement_fulfillment.py`, driving a refused issuance and
      asserting `LISTING_DERIVATION.reopen` was awaited with the database and
      the capacity double's availability.
      Done: `tests/integration/test_failure_reopen.py` in the inference
      storefront: a refused issuance through `fulfill_inference_obligation`,
      the storefront's failure policy built over its real store with the
      capacity runtime and the authority doubled, releases the hold by its
      reservation and awaits `LISTING_DERIVATION.reopen` once with the database
      and the double's availability. Integration over the storefront's own
      binding, not through its client, as the API-credits test it mirrors
      (107 passed). A probe wiring the policy's reopen to anything else failed
      it.
- [x] R5.4 **Inference discovery waits on a stepped derivation pass (F4).**
      In the inference end-to-end scenario, step the storefront's
      `listing-derivation` loop through its administrator before discovery,
      as the API-credit scenario does (an admin fixture and
      `advance_storefront`).
      Done: the inference scenario's `inference_storefront_admin` fixture
      (`conftest.py`), the storefront's administrator, its seller principal
      with the lane's committed Anvil 0 development credential, steps
      `alkahest-chain-probe` and then `listing-derivation` through
      `advance_storefront` before discovery, and asserts both routes' listings
      are open and state no `endpoint`. The lane configuration's comments on
      the two keys it no longer uses for a second listing are corrected. Not
      run here: the inference lane, which the fix commit's validation runs.
- [x] R5.5 **Each storefront waits for a healthy authority (F4).** A
      parametrized static test in `scripts/tests/test_lane_compose.py`
      asserting each api-family storefront depends on its authority with
      `condition: service_healthy`, in the inference, API-credit and full
      stacks. Correct `test_delivered_address.py`'s docstring, which claims a
      typed-client settle; its raw settle is an unowned row.
      Done: `test_each_api_family_storefront_starts_once_its_authority_is_healthy`
      (`scripts/tests/test_lane_compose.py`, 63 passed), over the rendered
      inference, API-credit and full stacks. It describes configuration
      already in place, so it passes at the round's commit too.
      `test_delivered_address.py`'s docstring says its settle is a raw signed
      request.
- [x] R5.6 **One service-identity rule at the authority (F5), one marker
      (F6).** Make `keys_service`'s copy public (the attribute name and the
      reading of a stored block's service identity) and use it from
      `routes.py` (and `resource_inventory.py`'s constant), deleting the
      copy in `routes.py`, with no change of behaviour. Drop the second
      `# noqa: E402` at `inference_storefront/server.py:418`.
      Done: `keys_service.API_RESOURCE_ATTRIBUTE` and
      `keys_service.stored_service_identity(route_resource, block)` are the
      one rule; the key service's route judgement and `RouteRegistry` (whose
      `_service_identity` now calls it) use both, `resource_inventory` the
      attribute, and
      `routes.py`'s constant and copy are gone. The two copies were identical,
      so no behaviour changes: the authority's suite passes unchanged (226),
      as do both services (60, 156). The doubled `# noqa: E402` at
      `inference_storefront/server.py:418` is one.
- [x] R5.7 **Checks.** The suites of every package touched, a test-before
      run of the new tests where they should fail, the stack-config and
      lane-compose suites, the pre-commit run, and a fresh-context check of
      the diff; record each. R5.4 is proven by the inference lane, which the
      fix commit's validation runs; a local run of that lane is optional.
      Done: authority 226 passed, selling 368, selling-alkahest 41,
      selling-arkhai-payments 9, buying 70, buying-arkhai-payments 10;
      `make -C domains/inference test` 209 + 60 + 107 + 22 + 45; `make -C
      domains/apicredits test` 27 + 156 + 298 + 73 + 13; the e2e unit suite
      1710 passed with its two known macOS failures (the stack-configuration
      and lane-time suites within it); `scripts/tests/test_lane_compose.py` 63
      passed. Wheels rebuilt; locks as R5.1 says. Fails-first: R5.2 and R5.3
      by probes, as their notes say; R5.4 and R5.5 describe behaviour already
      in place. The pre-commit run reports only the four accepted `owner`
      lines; its local `make test` stops at the Linux-only bare-metal suite.
      A fresh-context check of the diff found R5.6 an exact move, no locked
      version moved, and nothing beyond the tasks; fixed from it: R5.2's
      pending pass awaited on every path, a docstring wrap, an import order,
      and two note wordings. Left as the API-credits sibling does: R5.3 patches
      the fulfillment module's imported names, and R5.4 steps the loop without
      holding the storefront's loops. Not run: the inference lane (R5.4),
      which the fix commit's validation runs.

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
      Done: the inference plugin's listing details show `Interface`, the
      card's `api_style`, in place of `Base URL`; the API-credits plugin's
      drop `Base URL` and keep `OpenAPI URL`, the interface description. Each
      reads no address from a listing, so one an earlier listing still states
      is not shown. The credentials view (`arkhai_api_buying.common`) is
      unchanged. Unit: each plugin's `test_listing_helpers.py`, including an
      earlier card or listing stating an address shown without it (inference
      buyer 23 passed, API-credits buyer 74). No version moves:
      `arkhai-inference-buyer` is not on `origin/dev`, and the branch already
      steps `arkhai-apicredits-buyer` above `origin/dev`'s 0.9.1.
- [x] 9.2 Write the operator's procedure in `docs/operator-handbook.md`:
      under "Definition documents", route definitions — the document, its
      path, the validating import before a release, that a changed document
      replaces a route changed by request; under "Upgrading a deployment",
      the API-credit pair's upgrade to routes — offers in place of `[seed]`,
      a route per existing quota resource, and that a resource's service is
      the earlier listing's `service_name` (D5, D10).
      Done: "Route definitions" under "Definition documents" (the document and
      each domain's resource block, `route_definitions_path` and its two
      variables, an entry replacing its route whole, a changed document
      replacing a route changed by request, the validating import, one enabled
      route per service judged of the whole document, the address registered
      being the gateway's, who may register, read and export), with a row in
      the chapter's validate-and-apply table; "Upgrading an API-credit pair to
      routes" under "Upgrading a deployment" (a route per existing quota
      resource, its service the earlier listing's `service_name` and how the
      grants hold it, `[seed]`'s keys mapped onto the route and the offer,
      the service upgraded first with the document mounted, rolled back
      together, and what the storefront then does with earlier listings and
      purchases in flight). The mapping of `[seed]`'s keys was read from
      `storefront.credits.toml` at `marketplace-v0.4.0`. 1.3's note asked the
      handbook to say a document's entries are judged in order; R1.6 made them
      judged as a whole, which is what it says. No Helm chart deploys these
      services, so the section names none.
- [x] 9.3 Add the earlier issuance result version the authority still
      answers to `docs/release-handbook.md`, "Compatibility to retire" (D8),
      and rewrite
      `docs/cookbooks/vllm-apicredits-seller.md`'s seed and `base_url` steps
      as a route and an offer (D3).
      Done: one row, `First released in` left for the cut; the first result
      version retires at the release after it, as D8 says ("retired with the
      release that follows"). The `[seed]` refusal is permanent current
      behaviour, as the delta requirement states it: retiring it would leave
      `[seed]` silently ignored, which `retiring-compatibility.md` refuses
      (implementation review 16, F1). The cookbook's `[seed]` is an `[[offers]]` entry beside a
      route document the credits service mounts, its flow and Compose sketch
      name the route, its non-local notes set the route's address to the
      gateway's, and the buyer's call goes to the base URL issued with the key.
      Readings: the cookbook's other settings were left as they were; the
      repeat recording an address for a grant with none has no row, since D8
      settles it as current behaviour.
- [x] 9.4 Describe the stacks in
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack
      composition" — the route-definitions document, its configuration key,
      and the storefront's offers table — and in
      `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)", that the api-family lanes mount a route document and
      offers (D5).
      Done: a paragraph after the stack list (the path each base file names,
      `route_definitions_path` and its variables, the overlay binding the
      document, the start after the service's health, `[[offers]]` keyed by
      the service identity) and the overlays' rows naming the documents each
      binds; in `TESTING.md`, the API-credit and inference lanes' bullets name
      the document each mounts, the offers, and what the scenarios assert of
      the delivered address. Description only; the procedures are 9.2's.
- [x] 9.4a Serve `GET /api/v1/routes/definitions/export` to the operator
      alone, answering a route-definitions document that applies unchanged,
      with its route declaration, client method and re-recorded baselines;
      say in the operator handbook that it holds registered routes only and
      cannot write an upgrade's first document (D5). Application integration
      test: an export applied leaves every route unchanged; a seller is
      refused.
      Done: `ROUTE_DEFINITIONS_EXPORT` in `AUTHORITY_ROUTES`, naming no role
      and `rerun`, as a read; `RouteDefinitionsExportResponse` (`yaml_text`);
      `RouteRegistry.export_definitions` over `dump_route_definitions`
      (`arkhai_api_authority.routes`), which writes `list_routes` as YAML with
      every character beyond printable ASCII escaped and no line folded: with
      characters left unescaped, U+0085 and U+2028 in an identity were read
      back as line breaks, which a probe showed; `ProviderRouteService` and a
      `GET /definitions/export` in both roots' routes controllers;
      `export_route_definitions` on both clients, returning the text an
      import takes. The handbook's "Route definitions" says what 9.4a asks.
      Unit: the declaration's roles and exact retry (contracts
      `test_routes.py`, the authority's `test_declarations.py`), the
      client's binding (`test_request_binding.py`), and the document's round
      trip (the authority's `test_route_document.py`, 34 cases): route and
      service identities a document must quote or escape (surrounding
      whitespace, non-ASCII, U+0085, U+2028, U+00A0, YAML indicators and
      quotes, `yes`, `off`, `null`, `007`, `1.5`, 255 characters), a withdrawn
      route, an IPv6 address with a trailing slash, nested and null resource
      fields, a long value kept on one line, and no route. Library
      integration, the authority's `test_routes.py` (`TestTheExport`): routes,
      one holding U+0085 and one withdrawn in another pool, exported and
      applied over the real database, every route and declaration unchanged;
      a declaration with no endpoint record not exported; no route, an empty
      document that validates. Application integration through the typed
      client: in the credits service, routes registered by request, one
      whose identity needs escaping, and by document, one non-ASCII and one
      later withdrawn by request, beside a quota declaration that is no route,
      exported and applied by the operator, each named unchanged and the
      routes read equal; the seller and the gated application refused 403. In
      the inference service, two routes with full model blocks, one with the
      optional fields, likewise; the storefront and the gateway refused 403.
      Baselines: `routes.json`, `openapi.json` and `route_contracts.json`
      re-recorded with `--write` (50 lines added, none removed);
      `refusals.json`, `version.json` and `configuration.json`
      byte-identical. No version moves: section 1 stepped the contracts, the
      authority, the client and both service roots for this change.
- [x] 9.5 Verification. `make -C domains/api/authority test`, `make -C
      domains/api/contracts test`, `make -C domains/api/client test`, `make
      -C domains/inference/buyer test`, `make -C
      domains/apicredits/buyer test`, `make -C domains/api/buying test`,
      `make check-doc-citations CHANGE=inventory-api-family-routes`, the
      pre-commit run.
      End-to-end: none exercises a buyer's listing view; `e2e_inference_deal`
      and `e2e_credits_deal` read the credentials view's base URL.
      Done: authority 264 passed, contracts 116, client 60, the inference
      buyer 23, the API-credits buyer 74, buying 70, and, for 9.4a's
      controllers, the credits service 158 and the inference service 62.
      `make check-doc-citations` passes. Wheels rebuilt and locks refreshed;
      no lock changed. The pre-commit run reports only the four accepted
      `owner` lines; its local `make test` stops at the Linux-only
      bare-metal suite, and `make check-repository` passes.
      Test-before at `123f8006d`: each buyer's `test_listing_helpers.py`
      fails by assertion (2 failed in each: the details naming an address);
      the authority's `test_route_document.py` fails as it is collected, the
      dump not existing there; the service tests were not run that way.
      End-to-end: confirmed none exercises the listing view or the export;
      the credentials view's base URL is unchanged, so the lanes were not run.
      The fresh-context check of the section found: the handbook's chapter
      introduction still covering three documents; its claim that a
      storefront does not start before its service, which only the stacks'
      Compose dependency makes so; the upgrade's interval overstated, since
      an earlier storefront's seed declaration is refused by the upgraded
      service; both retirement rows naming no document; the export's escaping
      tested only at library level (now a unit test, the library and
      application tests one case each); and two 9.4a wordings. Each is fixed
      above. The owner's question on the `[seed]` row is settled by
      implementation review 16: the refusal is permanent and the row is
      removed. The check was not run again after the fixes.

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
      `grant_addresses` row, or None, read at each call; `SystemRouteService`
      takes the key service, and both containers pass theirs; the status
      answers it as `last_unaddressed_issuance_at`. The refusal of named
      versions none supported adds advice naming the side to upgrade (see the
      correction below). Status docstrings, the client's, and the contracts'
      `openapi.json` description re-recorded (that line alone changed); both
      services' `test_system_time` assertions carry the field, null.
      Unit: the status with a doubled key service, null and then a time
      (`test_route_services.py`). Library integration
      (`test_issuance_address.py`, under injected time): none issued, then a
      `v2` issuance, leave it null; a `v1` issuance's instant, kept over a
      later `v2` one and replaced by a later `v1` one; a `v2` repeat that
      records an address clears it; an adjustment is no issuance; the
      refusal's text. Application integration, the credits service's
      `test_routes.py` through the typed client: the operator's status null
      before, then the issued grant's `granted_at`, in UTC, after a request
      naming no version; null after that grant's `v2` repeat; the refusal's detail.
      Readings: the read is of grants, so it reports when the grant was made,
      not when a later repeat or read of it was answered; every grant the
      release before routes made has no address row, so after an upgrade the
      field already names the last of them, which the handbooks now say; a
      grant answered `v1` and later repeated by a caller accepting `v2`
      records an address, so it no longer counts. The read takes the key
      service's lock, as its other reads do.
      Correction, on the owner's "Yes, fix it first": the refusal names the
      side to upgrade only where it is known. Where every named version is
      older than those supported it advises upgrading the storefront; where
      every one is newer, upgrading the issuing service to a release supporting one;
      otherwise, a mix or none named, it names the supported versions alone
      (`_upgrade_advice` beside `select_result_version`). Unit:
      `tests/unit/test_result_versions.py`, each case and the version
      answered. The library test (`[3]` advising the issuing service, `[0, 7]` no
      upgrade) and the credits service's test (`(3,)`) now assert that. The
      release handbook's v1 row is unchanged: its refusal is of a caller
      naming no version once version 1 is retired, which the storefront's
      upgrade cures, and no handbook quotes this advice.
      Checks: authority 279 passed, the credits service 158, the inference
      service 62; wheels and locks rebuilt, no lock changed; the pre-commit
      run reports only the four accepted `owner` lines and stops its local
      `make test` at the Linux-only bare-metal suite. Test-before at
      `158188ffc`: `test_result_versions.py` 4 failed (the newer and the mixed
      cases); `test_issuance_address.py` 2 failed (`[3]` and `[0, 7]`); the
      credits service's `test_routes.py` 1 failed, with the wheels rebuilt
      from that commit (`TEST_BEFORE_DIST=dist-domains`). No fresh-context
      check was run of this correction.
- [x] R6.2 **The status names each earlier listing still owed its carry-over
      (F7a).** In the derivation cycle's carry-over report, record each held
      earlier listing as a `report` with reason `successor_unknown` and its
      held reason as detail, and add the listing's `closed_by` and `paused` to
      those entries and to the existing `no_successor` ones. Record nothing
      for a carried listing. One status assertion per storefront: a held entry
      appears, and clears once its successor is bound (D10).
      Done: `SUCCESSOR_UNKNOWN` in `derivation.py`; `CarryOverReport` keeps
      each earlier listing it read (`earlier`), from which the cycle reports
      each held listing as `successor_unknown` and each not carried as
      `no_successor`, both with `detail`, `closed_by` and `paused`; a carried
      listing is reported by neither. The site comes from the earlier
      listing's binding, as `listing_source` gave it before. A listing whose
      site is not loaded is reported too, its detail `authority_unread`.
      Library integration (`test_derivation.py`): the `no_successor` entry
      with its close and pause, and a seller-closed, paused listing in an
      unresolvable pool reported `successor_unknown` and then nothing once
      carried; `test_earlier_listings.py`: a listing at a site never read
      reported `successor_unknown`, `authority_unread`.
      Reading: whether a listing was carried is told each cycle from the
      candidate its route and offer yield, so a carried listing whose route
      later yields none (its offer removed, its pool disabled or unresolved)
      is reported again, as a `no_successor` listing already was; no record of
      carried listings is kept, as the triage chose. The comment and both
      handbooks say so. D10 and the `api-family` delta now say the status reports at every cycle
      that reads the authority (implementation review 18, F1). Application integration, each storefront through its
      administrator's client: the API-credits storefront's
      `test_upgrade_to_routes.py` (a pool that does not resolve, then does)
      and the inference storefront's `test_publish_reconcile.py` (an offer
      stating a served fact, then a readable one), each a held entry in
      `publication_derivation`'s `reports`, then none once the successor is
      bound.
- [x] R6.3 **The export puts `route_id` first (F3); the test's characters are
      escaped (F4).** In `dump_route_definitions`, emit each route with
      `route_id` first and the rest in model order; assert the exported text
      starts `routes:\n- route_id: a\n`. Write the raw U+2028 and U+00A0 in
      `test_route_document.py` as escapes.
      Done: `dump_route_definitions` writes each entry's `route_id` first
      and the rest in `Route`'s dump order. Unit: the text starts
      `routes:\n- route_id: a\n  pool_id: default\n` and the second entry
      starts `- route_id: b` (`test_route_document.py`); its two characters
      are escapes, and its round-trip cases pass as before.
- [x] R6.4 **Checks.** The suites of every package touched, a test-before run
      of the new tests, the pre-commit run, and a fresh-context check of the
      diff; record each. Confirm the handbook rows' and sections' wording
      matches what R6.1 and R6.2 built, and correct it if the status names
      differ.
      Done: authority 269 passed, contracts 116, client 60, selling 369,
      selling-alkahest 41, selling-arkhai-payments 9, the credits service 158,
      the inference service 62, the credits storefront 299, the inference
      storefront 108; `make check-doc-citations` passes. Wheels rebuilt and
      locks refreshed; no lock changed. The pre-commit run reports only the
      four accepted `owner` lines; its local `make test` stops at the
      Linux-only bare-metal suite, and `make check-repository` passes.
      Test-before at `e980451c1`: the authority's `test_route_services.py`
      (4 failed: the status and the constructor), `test_route_document.py`
      (1 failed: the order), and `test_issuance_address.py` (5 failed: the
      read and the refusal's text) fail by assertion; the selling library's
      `test_derivation.py` and `test_earlier_listings.py` fail as they are
      collected, `SUCCESSOR_UNKNOWN` not existing there. The services' and
      storefronts' tests were not run that way.
      The handbooks' names are those built: `last_unaddressed_issuance_at`,
      `successor_unknown` and `no_successor`, with `detail`, `closed_by` and
      `paused`.
      The fresh-context check found: the comment and both handbooks claiming
      a carried listing is never reported, and the status time described as
      the last answer where it is the last grant, the earlier release's
      included (both corrected, R6.1's and R6.2's readings); the new read
      without the key service's lock (taken); the handbook naming `reason`
      where the why is in `detail` (corrected); a hand-written double beside
      the file's (now a `MagicMock`); an import misplaced; the application
      test not showing UTC; and the `authority_unread` report untested (each
      fixed). Declined at first, both since settled: the new status entries
      were in no delta or decision, now stated in the `api-family` delta and
      D10 (implementation review 18, F1); the refusal's advice to upgrade the
      storefront whatever was named, now naming the side to upgrade where it
      is known (R6.1's correction). It was not run again after the fixes.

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
      carry-over, the cycle's sites and then, sorted, every other site of an
      earlier listing the carry-over held, read from
      `CarryOverReport.earlier`; a cycle whose availability could not be read
      logs its own sites alone. `kit/capacity-publication` is unchanged. The
      test storefront `routed.Storefront` takes an optional `derivation_log`
      and `earlier_listing` a `site_id`.
      Departure: the task names the sites of listings held or not carried.
      Only held ones can add a site: the carry-over holds, as
      `authority_unread`, every earlier listing at a site it has no
      projection of, so one not carried is always at a configured site; the
      fresh-context check found the second half unreachable, and it was
      dropped. Library integration
      (`test_derivation.py`, `test_an_earlier_listing_at_a_site_no_longer_configured_is_logged_under_its_own_site`):
      a seller-closed, paused earlier listing at `retired-site` is logged
      there as `successor_unknown`, `authority_unread`, `closed_by` `seller`,
      `paused`; after a cycle whose authority does not answer, the entry
      stands and the configured site holds `availability_unknown`.
      Reading: a site no longer configured is logged only while it holds an
      entry, so its log never clears; the listing there is never carried, so
      its entry stands as long as the listing does.
- [x] R7.2 **The refusal names the issuing service (F4).** Advise a caller
      naming only newer result versions to "upgrade the issuing service to a
      release supporting one"; update the three assertions (the authority's
      unit and integration tests, the API-credits service's routes test).
      Done: `_upgrade_advice` answers "; upgrade the issuing service to a
      release supporting one"; the three assertions match it.
- [x] R7.3 **Checks.** The selling, authority, both services' and both
      storefronts' suites, a test-before run of the new tests, the
      pre-commit, and a fresh-context check of the diff; record each.
      Done: selling 370 passed, authority 279, the credits service 158, the
      inference service 62, the credits storefront 299, the inference
      storefront 108. Wheels and locks rebuilt; no lock changed. The
      pre-commit run reports only the four accepted `owner` lines; its local
      `make test` stops at the Linux-only bare-metal suite.
      The fresh-context check found the unreachable half of R7.1's sites
      (dropped, R7.1's departure), a comment's "too" (reworded), and the note
      calling the test storefront a double (corrected); after those, selling
      370 passed and both storefronts as above. Left for the owner, as the
      triage's documents state them: the operator handbook's "Correct what it
      names" meets `authority_unread` at a site no longer configured, which
      names an unread projection, not a missing configuration; its "the status
      adds a hold to each site" while availability is unread holds of the
      configured sites, a site no longer configured keeping its entries with
      no hold; and the release handbook's v1 row still says "the last grant
      answered with no address", where the delta now says the latest grant
      made by issuance that records no address. Not exercised: an open earlier
      listing at a site no longer configured.
      A later history-wording report of the reworded comment was corrected
      and `make check-repository` passed again; the rest of the pre-commit
      ran on the tree before that one-comment change.
      Test-before at `3bcb11696`: the selling library's `test_derivation.py`
      1 failed (the new test), the authority's `test_result_versions.py` 2
      failed and `test_issuance_address.py` 1 failed (the advice's text), and
      the credits service's `test_routes.py` 1 failed with the wheels rebuilt
      from that commit (`TEST_BEFORE_DIST=dist-domains`).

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
      no entry of the same list in the current derivation has its
      `_entry_key`, so the current one, with its current `error`, stands; the
      docstring says a previous entry the cycle derived again is not repeated.
      `arkhai-kit-capacity-publication` stays 0.14.1. Unit
      (`kit/capacity-publication/tests/unit/test_cycle.py`,
      `TestSiteDerivationLog`): a site hold and a report recorded four times
      leave one report in the status, and the report is logged once, which
      the log's key sets already ensured; a refusal recorded beside a site
      hold twice with another `error` stands once with the later one. Library
      integration (`test_derivation.py`): a seller-closed, paused earlier
      listing at the configured site, its projection never polled, leaves
      after three cycles one `successor_unknown` report beside the
      `site_projection_unknown` hold; only the status after the third cycle is
      asserted. Wheels rebuilt before every dependent suite.
- [x] R8.2 **The new scenarios are proven as written (F2).** Run
      `test_derivation.py`'s no-successor test over two cycles through a
      `SiteDerivationLog`, asserting the same single `no_successor` report
      after each; in the API-credits service's
      `test_one_is_adopted_keeping_its_rows_and_ends_as_a_fresh_one`, give
      the 0.3.0 grant a `fulfillment_id` and a fixed `granted_at`, and after
      the chain assert `last_unaddressed_issuance_at()` through a
      `KeysService` built as the service's container builds it.
      Done: `test_an_earlier_listing_with_no_successor_is_reported_by_every_cycle`
      runs two cycles through a `SiteDerivationLog`; each reports, and the log
      holds, one `no_successor` entry. Reading: the entry is not the same in
      both, as the task has it: the first cycle reports the open listing and
      then closes it, so the second reports `closed_by` `reconciliation`; the
      test asserts each as the code produces it. The API-credits service's
      migration test gives the 0.3.0 grant `fulfillment_id` `f1` and
      `granted_at` `2026-01-02 03:04:05`, and after the chain a `KeysService`
      over `create_session_factory`, `build_capacity_ledger` and the service's
      `authority_config` answers `2026-01-02T03:04:05+00:00` (library
      integration of the migration chain, no application served).
- [x] R8.3 **Checks.** The kit's, the selling library's, the API-credits
      service's, both storefronts', and the VM and bare-metal storefronts'
      suites that use the kit; a test-before run of the new tests; the
      pre-commit; a fresh-context check of the diff; record each.
      Done: the kit 143 passed, selling 371, the credits service 158, the
      credits storefront 299, the inference storefront 108, the VM storefront
      744, the bare-metal storefront 786. Wheels and locks rebuilt; no lock
      changed. The pre-commit run reports only the four accepted `owner`
      lines; its local `make test` stops at the Linux-only bare-metal suite.
      The fresh-context check found no defect in the code and confirmed the
      version claim (`origin/dev` 0.14.0, no release tag carrying 0.14.x);
      fixed from it: the selling test's name claiming each cycle, a test
      comment phrased as history, and the notes on what the kit test's log
      assertion and the selling test show. Left for the owner: the operator
      handbook's note on entries beside a hold follows the
      `availability_unknown` sentence, though a cycle that cannot read
      availability reports nothing; the case it describes is the
      `site_projection_unknown` hold earlier in that paragraph. The
      `storefront-publication` companion and configuration documents state
      the standing rule without the new sentence, for closeout's promotion.
      The check was not run again after its fixes; those changed a test name,
      a test comment and these notes, after which the selling library's and
      the credits service's suites passed again and `make check-repository`
      passed.
      Test-before at `26103cf21`: the kit's `test_cycle.py` 2 failed (both new
      tests); the selling library's `test_derivation.py` 1 failed (the
      three-cycle test) with the kit's wheel rebuilt from that commit
      (`TEST_BEFORE_DIST=dist-kits`), and passed against the current wheels;
      the credits service's `test_migrations.py` passed there, as expected:
      it adds evidence for code that commit already held.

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
      Done: the kit's suite, library unit and integration, 143 passed, run
      again after the last docstring edit. No new test, so no test-before.
      The pre-commit (`--base origin/dev`) ran `make lock` (no lock moved),
      `make validate-local`, which failed only at the Linux-only
      `domains/bare_metal/provisioning/iac` suite, and `make check-repository`,
      whose closing line was "OK: every check of inventory-api-family-routes
      passed"; its only report was the change-names check's four accepted
      `ARCHITECTURE.toml` lines. After the fresh-context check's three
      cosmetic fixes (a docstring naming which entry stands, two rewrapped
      paragraphs), `scripts/openspec validate --strict` and `make
      check-repository` passed again. A fresh-context check of the diff
      found every new sentence true of the code and nothing beyond the
      remedies.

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
      Done: the selling library's suite, library unit and integration, 372
      passed. The pre-commit (`--base origin/dev`) ran `make lock` (no lock
      moved), `make validate-local`, which failed only at the Linux-only
      `domains/bare_metal/provisioning/iac` suite, and `make
      check-repository`, closing "OK: every check of
      inventory-api-family-routes passed"; its only report was the
      change-names check's four accepted `ARCHITECTURE.toml` lines. A
      fresh-context check found every statement 10.9 asserts true at HEAD and
      the diff confined to the remedies; its one formatting point, a long
      line in 10.9, was rewrapped. The merged HEAD's validation covers this
      code, as a pre-closeout triage's fixes are validated after the merge.

## 10. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's
parts in `openspec/README.md#this-repositorys-closeout-parts`, in that
guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [ ] 10.1 **Comment hygiene.** `change-workflow check change-names
      inventory-api-family-routes --base origin/dev`, `change-workflow check
      task-references inventory-api-family-routes --base origin/dev`, and
      `make check-comment-hygiene`. The change-names check may report only
      the four accepted `owner` lines (workflow log seq 1); any other report
      stops the step.
- [ ] 10.2 **Import placement.** Every import sections 1–9 and their review
      rounds added is module-level, or its note records why not.
- [ ] 10.3 **Documentation compliance.** Re-check D1–D10 against the
      placement rules and the destinations 10.9 names; the deltas state
      current behaviour and record no decision history.
- [ ] 10.4 **Narrative compression.** Shorten the notes of sections 1–9 and
      their review rounds to what a later reader needs.
- [ ] 10.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s inference
      goal, remove this change's gap row and absorb its result into the
      goal's current state: what a listing is derived from, who registers a
      route, and that a card's served facts are the provider's; name the
      update in the design-promotion record in `design.md`.
- [ ] 10.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, and the inference
      goal's graph lines; `change-workflow check index`; name the update in
      the design-promotion record in `design.md`.
- [ ] 10.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=inventory-api-family-routes`; the
      change owns no exception row.
- [ ] 10.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, with `e2e_inference_deal`, `e2e_credits_deal` and
      `e2e_credits_payment_deal` as the scenarios that exercise the change.
- [ ] 10.9 **Promotion.** Write the permanent documents:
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
- [ ] 10.10 **Guidance placement.** Read the change's one guidance edit,
      `docs/guidance/repository/deterministic-tests.md` (the API-credit
      storefront row of the loop table and the `listing-derivation`
      paragraph), against the layer test and adjacency; record the reading,
      and run `make check-guidance`.
- [ ] 10.11 **Documentation citations.** `make check-doc-citations
      CHANGE=inventory-api-family-routes` and `make check-citations
      CHANGE=inventory-api-family-routes CHANGE_BASE=origin/dev`.
- [ ] 10.12 **Archival.** `change-workflow openspec archive
      inventory-api-family-routes`, merging the six deltas into `api-family`,
      `inference`, `api-credits`, `storefront-publication`,
      `deployment-state` and `settlement-configuration`.
