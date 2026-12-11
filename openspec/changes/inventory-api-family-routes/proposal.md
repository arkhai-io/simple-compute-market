## Why

An inference listing's model card carries `endpoint.base_url`, an address the
seller types by hand and nothing checks, and issuance delivers it to the buyer
as the address to call; an API-credits listing does the same with `base_url`.
The address a buyer is sent to is a physical fact the provider owns — which
server, reached how, with what capacity — and the storefront holds no physical
authority (the roadmap's Goal 1). Today the storefront publishes that fact,
and every other fact about what is served, as a seller's assertion, and
creates each listing from a request's arguments.

## What Changes

- **The domain's authority holds the provider's routes.** The api family's
  authority library, which each domain's service root already composes over
  the site and resource-pool kits, takes a route as one document from its
  operator: its pool, its capacity, whether it is enabled, the address buyers
  call, and what it serves. It writes a capacity declaration carrying the
  served facts and an endpoint record holding the address. No service is
  added, and the authority takes no position on ingress.
- **The operator registers routes** through a route-definitions document
  imported at startup or through operator-only routes. The storefront
  registers nothing, and the authority admits the operator alone on the site's
  capacity declaration.
- **Listings derived from routes.** The storefront holds its authority's site
  projections and derives one listing per enabled route from the route's
  served facts and an offer in its own configuration: display name, price,
  settlement. A withdrawn route closes its listing. **BREAKING**: the seller
  route `POST /api/v1/listings/publish-from-quota`, the CLI's publish command,
  and the storefront's `[seed]` table are removed for both domains.
- **No address on a listing.** The model card loses `endpoint`, and an
  API-credits listing its `base_url`.
- **The address at issuance.** Issuance refuses a resource with no route —
  retryably while a declared resource awaits its route, finally otherwise —
  and a request naming another service than the route's; it returns the
  route's address, in a new version of the issuance result that a caller
  asks for, and records it with the grant. A storefront of the earlier
  release is answered as before. The delivery
  carries it as the buyer's base URL, and the storefront records it as the
  address issued. The key's secret still travels through the storefront's
  private result; removing that store is
  `deliver-api-family-keys-without-storing`'s.
- **Domain contributions.** Inference contributes its resource block (model
  identity, served name, weights, interface style, limits, quantization,
  architecture, supported parameters, provenance); API credits contributes a
  plain API route naming its service.
- **An upgrade path** for a deployed API-credits stack: the operator names
  each existing quota resource as a route and replaces the seed with offers;
  earlier listings close, with their rows kept, and derived listings succeed
  them.

## Capabilities

### Modified Capabilities

- `api-family`: the authority holds routes; listings are derived from them;
  issuance resolves and records a route's address.
- `inference`: the model card carries no address, and what is served comes
  from the route.
- `api-credits`: a listing is derived from a route and states no address;
  a listing whose pool's declarations do not resolve is held rather than
  closed, correcting deployed behaviour to `storefront-publication`'s rule.
- `storefront-publication`: api-family listings are derived, never created
  from a request; a storefront that checks a seller's resume against the
  source refuses it, writing nothing, where the source does not support the
  listing.
- `deployment-state`: stacks register routes by document; a deployed
  API-credit pair is upgraded to routes.
- `settlement-configuration`: an api-family storefront reads an unread
  registry again at each derivation pass.

## Non-Goals

- No dependency on a gateway or ingress product, and no change to the
  inference gateway beyond the card it validates.
- No exposure through the FRP relay: it carries only TCP with per-reservation
  grants, and a route needs a seller-level lease that does not exist.
- No metering or per-token charging, no request-rate cap, and no check of a
  key against the route a request reaches: `meter-inference-usage`'s.
- No removal of the storefront's stored key secret:
  `deliver-api-family-keys-without-storing`'s.
- No several routes for one served model with placement at issuance.

## Dependencies and Related Changes

- **Depends on** nothing open.
- Amends what `add-inference-domain-contract` and
  `compose-inference-domain-stack` (both archived) left: it removes `endpoint`
  from the model card, owning the change index's row for it.
- `meter-inference-usage` resolves the route and model from these routes.
- `report-api-family-balances-to-buyers` reports a key's current address.
- `chart-api-family-domains` mounts route documents in the charts.
- `deliver-api-family-keys-without-storing` reworks the issuance path this
  change leaves.

## Impact

- Touched: the api family's authority, contracts, client, selling and buying
  libraries; the inference and API-credits domains, storefronts, service
  roots and buyer plugins; the inference gateway's card; both stacks and
  lanes; the registry's inference filter specification.
- Wire: route registration, import, export and read routes; the issuance
  result gains a version carrying the address, the request names the result
  versions it accepts, and issuance gains three refusals; the model card loses `endpoint` and
  gains `api_style`; `publish-from-quota` is removed. Database: the
  authority's endpoint record and the address recorded with a grant; a new
  listing source envelope version at the storefront. Deployment: a
  route-definitions document per authority and offers per storefront.
- Compatibility: read against `marketplace-v0.4.0`, which carries API
  credits. Interfaces take their version bumps; listings, quota
  declarations, keys and grants roll forward. A deployed API-credits
  storefront that closed a listing over an unresolvable pool now holds it,
  and a seller's resume of a listing its source does not support is refused
  rather than reopened.

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family`, `inference`,
      `api-credits`, `storefront-publication`, `deployment-state`,
      `settlement-configuration`, and the companions of the first three.
- [x] `docs/development/ARCHITECTURE.md` — the authority for an api-family
      route and its address; a route among the publication sources.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — route documents and
      offers in the stacks.
- [x] `docs/development/TESTING.md` — lanes mount a route document and offers.
- [x] `docs/development/ROADMAP.md` — the goal's gap row leaves its table and
      its current state says what a listing is derived from.
- [x] `docs/operator-handbook.md` and `docs/release-handbook.md` — the
      API-credit upgrade and the retired seed; the earlier issuance result
      version's and the carry-over's retirement.
- [x] `docs/cookbooks/vllm-apicredits-seller.md` — a route and an offer in
      place of a seed.

### Knowledge to promote

- D1: the domain's authority holds its provider's routes —
  `docs/development/ARCHITECTURE.md`, "Authority boundaries" and "Runtime
  service map"; `openspec/specs/api-family/spec.md` and its companion's
  "Conceptual model".
- D2: a route is a capacity declaration carrying the served facts in one
  attribute and an endpoint record — `openspec/specs/api-family/spec.md` and
  companion; `openspec/specs/inference/spec.md` and
  `openspec/specs/api-credits/spec.md` with their companions, for each
  domain's resource block.
- D3: api-family listings are derived from routes and offers —
  `openspec/specs/api-family/spec.md`,
  `openspec/specs/storefront-publication/spec.md` and its
  `configuration.md`, `openspec/specs/settlement-configuration/spec.md` and
  its `configuration.md`; the `inference` and `api-credits` companions; the
  offers table in `docs/development/DEPLOYMENT_AND_CONFIG.md`;
  `docs/cookbooks/vllm-apicredits-seller.md`.
- D4: one enabled route per service identity in a pool, held to the grants
  recorded on its resource — `openspec/specs/api-family/spec.md`; the reason
  several routes are declined in the `api-family` companion's "Current
  limits"; the `api-credits` companion, which says a resource is sold by one
  listing, its route's, and that a listing carries several settlement
  options.
- D5: the operator registers routes by document and by route, and the
  document is authoritative when submitted —
  `openspec/specs/api-family/spec.md`; `docs/operator-handbook.md`;
  the document's path in `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D6: a disabled route is a withdrawn source —
  `openspec/specs/api-family/spec.md`, `openspec/specs/api-credits/spec.md`
  (publication and the source recheck).
- D7: a delivery records the address issued —
  `openspec/specs/api-family/spec.md` and companion;
  `openspec/specs/inference/spec.md`, the buyer plugin's requirement.
- D8: a key is bound to its route through its first grant, and issuance
  refuses and records by route — `openspec/specs/api-family/spec.md` and
  companion's section on the authority.
- D9: the registered address is the one buyers call —
  `openspec/specs/inference/architecture.md`.
- D10: the upgrade of a deployed API-credit pair —
  `openspec/specs/deployment-state/spec.md`; `docs/operator-handbook.md`,
  including where the service a resource was sold as is read from;
  `docs/release-handbook.md`, "Compatibility to retire", for the earlier
  issuance result version and the carry-over of seller state; the inference filter
  specification's version in `openspec/specs/inference/spec.md`;
  `docs/development/TESTING.md`; `docs/development/ROADMAP.md`.

## Status

Implemented in sections 1–9 and validated; section 10 closes it out.
