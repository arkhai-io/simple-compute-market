## Why

Two more concerns are duplicated per storefront beneath the shell.

Authentication: the VM storefront carries a full scheme-neutral v2 middleware set —
seller authentication for listing mutations, administrator identity, buyer
body-bound authentication, and service-peer authentication with signed responses
(1,631 lines across four modules) — over core's `identity_authority` and `auth`.
API credits and bare metal each carry a 146- and 149-line `response_auth` and reach
the rest through core directly, so the three storefronts authenticate the same routes
by three arrangements.

The arrangements already disagree on the wire. API credits' administrator
dependency, `require_admin_principal`, derives the signed operation from the route's
name and the resource from the full request path, while the canonical storefront
client signs explicit contracts: `admin_advance_negotiation` over
`<listing_id>/<negotiation_id>`, and `admin_pause_listing` and `admin_resume_listing`
over `<listing_id>`. The canonical client therefore cannot authenticate to API
credits' negotiation-advance, listing-pause, or listing-resume routes, and the kit's
route services do not own the signed contracts their routes are called under.

Persistence: core's domain-neutral SQLite client and migrations (4,824 and 2,062
lines) own listings, negotiations, escrows, claims, and publications, yet each
storefront keeps its own client and migrations beside them (VM 1,845 lines, bare
metal 1,723, API credits 252). Part of each is domain tables; part reimplements
access to core-owned market state, and the boundary between the two is not stated.

API credits' storefront authentication and its persistence client are the api
family's: `StorefrontAdmission` in `domains/api/selling/src/arkhai_api_selling/admission.py`
and `StorefrontSQLiteClient` in `persistence.py`, which API credits composes.
This change also owns the `layer` exception row for `arkhai-api-selling` on
`arkhai-core-storefront` in `docs/development/ARCHITECTURE.toml`. The row's
reason names authentication, persistence, and wire models, so the carve-out of
core's hook shapes into `kit/storefront-contracts` retires it only once
`selling` no longer imports the core storefront for those as well.

## What Changes

- Move the v2 authentication middleware set — seller, administrator, buyer,
  service-peer, and signed responses — into core or kit as one set the shell applies,
  with the domain contributing nothing but the principals its configuration names.
- State the persistence boundary: core owns market state; a domain's client holds
  only tables the domain's contract introduces. Reduce each storefront's client and
  migrations to that, moving any core-state access it reimplements into core.
- Compose all three domains and remove every domain-local copy in this change.
- Authenticate every administrator route against the operation and resource the
  canonical client signs for it, declared once with the route rather than derived
  from a route name or a request path, so API credits' advance, pause, and resume
  routes accept the canonical client.
- Record, per concern, where the copies diverged and which behavior was chosen.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `market-composition`: request authentication and market-state persistence are
  core- or kit-owned; a domain's persistence is its own tables only.

## Non-Goals

- Do not change any authentication scheme, principal model, or wire signature; the
  same requests authenticate the same way, except API credits' advance, pause, and
  resume routes, which today refuse the canonical client's correctly signed requests
  and accept it once they check the contracts it signs.
- Do not migrate persisted data; the boundary is stated and code moves, tables stay.
- Do not extract the shell or the lifecycles — sibling changes.

## New paths

The paths this change creates, each marked possible where its design decides whether it does:

- `kit/storefront-contracts`

## Impact

- Code: VM `middleware/{seller_auth,admin_identity,service_peer_auth,buyer_auth}.py`,
  API-credit and bare-metal `response_auth.py`, API credits'
  `middleware/admin_auth.py` and the administrator routes in its
  `controllers/listings_controller.py` and `controllers/negotiations_controller.py`; every storefront's `utils/sqlite_client.py`
  and `utils/migrations.py`; core's `auth.py` and `sqlite_client.py`.
- Tests: middleware and persistence suites collapse into core or kit suites plus
  per-domain table coverage.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — authority boundaries and package layers.
- [x] Existing subsystem specification — `openspec/specs/market-composition/spec.md`.
- [ ] New subsystem specification

### Knowledge to promote

- Request authentication is one core- or kit-owned middleware set; a domain's
  persistence is its own tables only — `openspec/specs/market-composition/spec.md`.

## Dependencies and Related Changes

- Depends on `kit-owned-storefront-shell`, which applies the middleware set and
  mounts the routes it protects.
- Independent of `kit-owned-listing-and-fulfillment-lifecycles`; either order.
