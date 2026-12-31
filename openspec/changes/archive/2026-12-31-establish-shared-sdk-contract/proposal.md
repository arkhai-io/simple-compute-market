# Specify every service's API once, and generate its controllers and clients from it

## Why

Six services answer 320 operations, and no document states any of their APIs in a form
another language can read. A route is written down by the server, again by its client, and
sometimes a third time by a buyer, in Python each time.

- **Copies drift unseen.** On a page of ten listings out of seventeen matches, the registry
  reports `total_after_filter: 17`, and the Python page adapter reads `total` and loses the
  count. A production buyer and the typed client open a negotiation in two spellings.
- **Another language starts from nothing.** A TypeScript client is wanted soon. Today its
  author would read Python to learn which name to sign, which roles are admitted, and what
  to do when an answer is lost.
- **Admission is declared in two forms.** Some services check a request against a route
  table, others inside each route, with a fallback and an inventory to cover what the
  second form cannot see.

## What Changes

- **Each service ships one complete OpenAPI 3.1 specification** of every operation it
  serves, with two extensions stating how a request is signed and admitted (design D10,
  D11), and under which condition an operation is served where a configuration switches it
  off (D22).
- **Services build their routes from it.** Each handler has its operation's name, every authority
  admits through one route table, and a mismatch refuses startup (D9). Request and response
  classes are generated, with hand-written classes mapped in where they are still needed
  (D8). A generated class refuses an unknown field where its schema is closed, and tells a
  member left out from one that is null (D27).
- **One generated client per service replaces seven hand-written packages** (D12), signing
  through one small shared kit (D20).
- **The API-credit service keeps its mode without an identity**, the one exception to a
  single admission form, until its TypeScript and Rust middlewares sign (D23). Its
  specification declares the signed mode and states the other in its introduction. The
  storefront that calls it always signs.
- **Production buyers use those clients**, and `core_buyer`'s own transport goes (D15).
- **Generated code comes from the build**, is never committed, and is reused until an input
  changes; no image holds a generator (D13).
- **What checks, generates, compares and compiles is a standalone tool**,
  `tools/openapi-build`, which names nothing of this marketplace, so another repository can
  use it, for services in other languages too. This repository's services and its own rules
  are supplied to it by one settings file (D25 to D32). No service depends on the tool.
- **Specifications are versioned and compared** with `dev` and the last release, and tests
  hold every answer to them (D16). Rules and examples move into them (D17).
- **CI compiles a TypeScript client from every specification.** Shipping TypeScript clients
  is `generate-typescript-clients`, which follows.
- **The guidance on contracts and model classes is rewritten**, and generated code gains a
  guidance file and tag (D21).

The registry is converted first, the tool is made from what it proved, and the other five
services follow (D18). What an earlier, narrower design for the registry's four discovery
reads built, and this one does not use, is deleted.

## Capabilities

### New Capabilities

- `service-api-contracts`: what every service's specification states, how a service and its
  clients are held to it, and how it is versioned and generated from.
- `openapi-build`: the standalone tool that checks, generates from, compares and compiles
  OpenAPI specifications, and what a repository supplies to it.

### Modified Capabilities

- `registry-discovery`: the key-issuance contract folds into the registry's specification;
  discovery's behaviour is recorded in examples; the filter specification's `ETag` is its
  body's.
- `physical-provisioning`, `resource-pool-management`, `site-capacity`, `api-credits`: a
  hosted route is declared by the service that hosts it, and one generated client offers all
  of a service's routes.
- `api-credits`: what the credits service does without an identity, and that its storefront
  always signs.
- `storefront-publication`: one pool override is read at a path of its own.
- `contact-exchange-settlement`, `buyer-orchestration`, `deal-lifecycle`: shared code states
  the storefront calls it makes and receives them, and a production buyer reaches a
  storefront only through its client.

`marketplace-identity` governs every exchange without modification.

## Non-Goals

- Shipping TypeScript clients, their signing, or their tests against running services:
  `generate-typescript-clients`.
- Signing in the API-credit middleware's TypeScript and Rust ports:
  `sign-multi-language-credits-middleware`.
- Converging behaviour that differs between storefronts, extracting their route services, or
  their assembly: `kit-owned-storefront-shell`. Each specification describes its storefront
  as it answers.
- The compute buyers' SSH-key rule, early demand check, closed result models and shared run
  shape: `buyers-use-the-storefront-client`.
- Retiring the settle routes: `move-settle-out-of-core`.
- Removing the API-credit service's shared-key mode: `complete-service-identity-lifecycle`.
- Merging the two compute storefronts: `unify-vm-and-bare-metal-storefronts`.
- Moving any package to the path its layer gives it: `align-package-paths-with-layers`.
- Publishing a package. The owner publishes the build tool's wheel to a public store outside this
  repository, as it does `arkhai-build-inventory`'s, and nothing here pushes it (D31).
- Recording the cases that hold a class to its schema as data other languages replay, and
  admitting operation names in another case than snake case: both wait for a repository
  that adopts the tool (the design's open questions).

## Dependencies and Related Changes

- **No dependency.**
- **Absorbs `contract-driven-authenticated-routing` whole**: every authority's routes are
  served through the route-table form, and the per-route form, the unmatched-request
  fallback and the route inventory retire. That proposal is removed.
- **Absorbs `site-route-contracts` whole**: the site's routes are declared in the
  specifications of the two services hosting them, its classes stay the kit's and are
  mapped, and the parity test retires. That proposal is removed.
- **Takes from `kit-owned-storefront-shell`** the declaration of the storefronts' routes and
  their building from it: its D2's table and binder, and its Q2, Q3 and Q4.
- **Takes from `buyers-use-the-storefront-client`** the buyers' move onto clients, the
  deletion of the transport and the tests bound to it: its D1, D2, D3, D6 and D7, and its
  Q1, Q2, Q4, Q5, Q6, Q7, Q9 and Q10. It keeps its D9, the rest of its D8, its Q3 and Q8.
- **`generate-typescript-clients`** is proposed here and waits for this change. The clients it
  ships are a new kind of output in the build tool's settings.
- **`sign-multi-language-credits-middleware`** takes nothing from this change. Its
  TypeScript half waits for the signing transport `generate-typescript-clients` builds.
- **`move-settle-out-of-core`, `unify-vm-and-bare-metal-storefronts` and
  `align-package-paths-with-layers`** meet this change in the packages it replaces, and
  reverify against it if they are designed first.
- **Takes from `complete-service-identity-lifecycle`** the API-credit storefront's shared-key
  path. That change keeps the removal of the service's mode and the Python middleware's, and
  deletes this change's exception with them.
- **`discover-open-ended-compute-listings`** edits the same buyer packages; whichever lands
  second reverifies.
- **Carries over** what `name-unverifiable-responses` gave `core_buyer`'s transport: a
  refusal that says whether an answer was unauthenticated.

## New paths

The paths this change creates, before they exist:

- `openspec/specs/service-api-contracts/`
- `openspec/specs/openapi-build/`
- `tools/openapi-build/`
- `openapi-build.toml`, at the repository's root
- `specification_rules`, a module of `kit/authenticated-requests`
- `generated-code.md`, in `docs/guidance/engineering/`
- `kit/signed-http/`
- `domains/vms/storefront-client/`
- `domains/bare_metal/storefront-client/`
- `domains/apicredits/storefront-client/`
- `domains/apicredits/service-client/`
- `core/registry/src/core_registry/openapi.json`, and one in the package of each other
  service: `compute_provisioning_service`, `market_storefront`,
  `arkhai_bare_metal_storefront`, `apicredits_storefront` and `apicredits_service`

## Impact

- **Wire.** Signed messages are unchanged. Three things break against `marketplace-v0.5.0`,
  the newest release tag, and each takes a minor version and no compatibility path, as
  rules before 1.0.0 allow: five provisioning paths lose their trailing slash; one pool
  override is read at a path of its own; and each `/openapi.json` changes its operation
  names, and lists every operation, those a configuration switches off included. What a buyer
  sends changes in two places, to forms storefronts already accept.
- **Packages.** Removed: `arkhai-core-storefront-client`, the site, resource-pool and
  deal-lifecycle clients, and the VM operator client. Added: `kit/signed-http` and four
  client packages, and the build tool `arkhai-openapi-build`, which is no release component and
  which another repository installs as a published wheel, with no checkout of this one.
  The registry and provisioning clients keep their names and change their interface. The six
  services require pydantic 2.14 or later; a client package and a buyer do not.
- **State.** No table, stored record or run log changes. A service rolls back by deploying
  its previous version.
- **Configuration.** The API-credit storefront's `credits.admin_key` and
  `credits.admin_key_file` retire, ignored where stated, and it refuses to start without
  `credits.expected_authorities`. This breaks a storefront `marketplace-v0.5.0` admits by a
  shared key; it takes a minor version and no compatibility path.
- **Builds.** A machine that builds wheels downloads a pinned generator and Java runtime
  once, about 190 MB, kept in `~/.cache/openapi-build`. Images gain nothing. The Make targets
  keep their names.
- **Contributors.** An API change starts in a service's specification. A route cannot be
  added in code alone. A new service is an entry in `openapi-build.toml`. A handler tests a
  member a caller may leave out against `MISSING`, which is true in a condition.
- **Documentation and checks.** The architecture check's client allowlist, the packaging
  rule for wheels, CI, the guidance D21 lists, and the vLLM seller cookbook, rewritten for a
  credits service with an identity.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [x] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D8: `openspec/specs/service-api-contracts/spec.md`, "A service's classes agree with its specification"; its companion, for the mapping and what it lists.
- D9: `openspec/specs/service-api-contracts/spec.md`, "A service serves exactly the operations its specification declares"; `openspec/specs/marketplace-identity/architecture.md`, "The admission core", which describes one form.
- D10: `openspec/specs/service-api-contracts/spec.md`, "Each service has one complete API specification"; `docs/development/ARCHITECTURE.md`; `docs/guidance/repository/production-code.md`.
- D11: `openspec/specs/service-api-contracts/spec.md`, "A specification declares how each operation is admitted" and "A signed operation states its resource as a template"; its companion, for the fields and why a resource is text alone; `openspec/specs/storefront-publication/spec.md`, "One pool override is read by an operation of its own".
- D12: `openspec/specs/service-api-contracts/spec.md`, "Each service has one generated client"; `docs/development/ARCHITECTURE.md`, its packages.
- D13: `generated-code.md`, new in `docs/guidance/engineering/`; `openspec/specs/openapi-build/spec.md`, "Generated folders are made current by digest"; `docs/guidance/engineering/packaging-hatchling.md`; `openspec/specs/service-api-contracts/spec.md`, "Generated code is built, never committed, and reused by digest" and "No service image holds a code generator".
- D14: no permanent destination — how the services are converted ends with the conversion.
- D15: `openspec/specs/buyer-orchestration/spec.md`, "A production buyer reaches a storefront only through its client", and its companion's "Identity-first execution"; the rest is in the change index.
- D16: `openspec/specs/openapi-build/spec.md`, "An incompatible difference without its version is refused"; `openspec/specs/service-api-contracts/spec.md`, "A specification's version says when it breaks" and "Answers are held to the specification"; `docs/guidance/repository/package-versions.md`; `docs/development/TESTING.md`; `openspec/specs/registry-discovery/spec.md`, the key-issuance requirement.
- D17: the companion of `openspec/specs/service-api-contracts/`; `openspec/specs/registry-discovery/spec.md`, "Discovery's behaviour is recorded in examples".
- D18: no permanent destination — implementation cadence is specific to this change.
- D19: `openspec/specs/physical-provisioning/spec.md`, "The provisioning service's storefront calls fit both compute storefronts"; `openspec/specs/contact-exchange-settlement/spec.md`; `docs/guidance/repository/production-code.md`.
- D20: its table, in the companion of `openspec/specs/service-api-contracts/`; `docs/guidance/repository/package-layers.md` and `docs/development/ARCHITECTURE.toml`, the client allowlist; `openspec/specs/service-api-contracts/spec.md`, "Generated clients sign and verify through one transport" and "A client reports a refusal in one form"; `docs/development/ARCHITECTURE.md`, its kit areas.
- D21: `docs/guidance/repository/python-version.md`, that a build may assume Python; `docs/guidance/engineering/implementation.md` with its diagram, the same new `generated-code.md` with its tag, `docs/guidance/engineering/integration-tests.md`, `docs/guidance/engineering/contract-fixtures.md`, `docs/guidance/repository/production-code.md`, `docs/guidance/repository/package-layers.md` and `docs/guidance/repository/package-versions.md`.
- No decision's, and written with the fixes of round 1's review: `docs/guidance/repository/makefile-targets.md`, new; `docs/guidance/engineering/documentation.md`, "Citations resolve".
- D22: `openspec/specs/service-api-contracts/spec.md`, "A specification declares how each operation is admitted" and "A service serves exactly the operations its specification declares"; its companion, for why a service declares its own conditions.
- D23: `openspec/specs/api-credits/spec.md`, "The credits service without an identity admits by its shared key" and "The API-credit storefront signs every request to its credits service"; `openspec/specs/service-api-contracts/spec.md`, the exceptions in "A specification declares how each operation is admitted", "A service serves exactly the operations its specification declares" and "Answers are held to the specification"; `openspec/specs/api-credits/configuration.md`, the shared admin key; `docs/cookbooks/vllm-apicredits-seller.md`.
- D24: `openspec/specs/service-api-contracts/spec.md`, "Each service has one complete API specification"; its companion, for why a specification names no address.
- D25: `openspec/specs/openapi-build/spec.md`, "A settings file supplies the services" and "A repository's own rules are a module it names"; the tool's `README.md`, for the settings' reference; `docs/development/ARCHITECTURE.md`, that the build's half is a tool of its own; the companion of `openspec/specs/service-api-contracts/`, for what this repository's rules module judges.
- D26: `generated-code.md`, that a service depends on no generator or build tool; `openspec/specs/service-api-contracts/spec.md`, "No service image holds a code generator".
- D27: `openspec/specs/openapi-build/spec.md`, "A generated class keeps its schema's closed and null rules"; `openspec/specs/service-api-contracts/spec.md`, "A service's classes agree with its specification", and its companion, for how a handler reads an omitted member.
- D28: no permanent destination — the order the tool is built in is specific to this change.
- D29: `openspec/specs/openapi-build/spec.md`, "The tool's commands report in one form" and "A specification no client can be made from is refused"; the tool's `README.md`, for its commands.
- D30: `openspec/specs/openapi-build/spec.md`, "The programs the tool runs are pinned with it"; the tool's `README.md`.
- D31: `openspec/specs/openapi-build/spec.md`, "The build tool stands alone" and "A repository's own rules are a module it names"; the tool's `README.md`, for how another repository installs it with its rules; `tools/README.md`; `docs/guidance/repository/package-layers.md`, its standalone components.
- D32: `docs/guidance/repository/package-layers.md`, the one module loaded by name; `docs/development/TESTING.md`, where the tool's tests run; `tools/README.md`.
