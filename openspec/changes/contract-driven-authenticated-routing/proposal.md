## Why

`redesign-authenticated-requests` moves every authority onto one admission core in
two forms (its design's D3): a middleware form for the authorities that route by a
contract table — the provisioning service and the site kit — and a request-dependency
form for those that authenticate inside each route — the registry, the storefront
controllers and deal-servicing. Its design review 16, finding F2, showed that the
dependency form cannot see what no route runs: a path or method no route serves is
answered by the router before any dependency, so it cannot be signed, and a core
reached only through the routes that call it cannot refuse to start over a route that
forgot to. That change closes both gaps with an application-level fallback and a route
inventory checked at startup.

The owner judged the cleaner long-term solution to be one form: every authenticated
route on every authority served by a router driven by its route contract, so the
admission core sees every route, routes and authenticates in one place, and needs
neither the fallback nor the inventory. It rewrites the routing of seven arrangements,
which is too large for `redesign-authenticated-requests`, so it is this change.

## What Changes

To be settled by its design:

- Every authenticated route on the registry and deal-servicing is declared in a route
  contract table and served through the admission core's contract-driven form, as the
  provisioning service and the site kit already are.
- The storefronts' routes are declared in a route contract table by
  `kit-owned-storefront-shell`, which took that share of this change on 2026-12-11.
  Which admission form those routes use until this change lands is open in that
  change's design (its Q3); this change serves the storefronts through the
  contract-driven form over that table if they are not yet in it.
- The request-dependency form, the unmatched-request fallback and the route inventory
  that `redesign-authenticated-requests` adds are retired once no authority uses them.

## Capabilities

### Modified Capabilities

- `marketplace-identity`, `registry-discovery`, `storefront-publication` — as its
  design finds.

### New Capabilities

None expected.

## Non-Goals

- The version 3 profile, the replay component and the admission core's behaviour,
  which `redesign-authenticated-requests` owns.
- Declaring the storefronts' routes in a route contract table and binding them from
  it, which is `kit-owned-storefront-shell`'s; this change's design settles how it
  meets that table.

## Dependencies and Related Changes

- Follows `redesign-authenticated-requests`, whose admission core and contract-driven
  form it extends to every authority.
- Related to `kit-owned-storefront-shell`, which owns the storefronts' route contract
  table and the binder that builds their routes from it. Neither change waits for the
  other: landed after it, this change hands the admission core the table that
  exists; landed before it, that change declares its table in the form this one
  serves.
- Related to `buyers-use-the-storefront-client`, the calling side of a route's
  contract: production buyers reach a storefront through typed clients alone. This
  change is the serving side, and the two share no code.

## Impact

The registry's route modules, deal-servicing's routes, how each storefront's
application installs the admission core, and `kit/authenticated-requests`.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — as its design finds
- [x] Existing subsystem specification — as its design finds
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

To be named by its design.
