## Why

No api-family domain can be deployed with Helm: the charts carry the
API-credits registry as an alias of the registry chart and nothing else. An
inference seller or operator on Kubernetes has no supported deployment, and
inference cannot launch without one.

## What Changes

- **Charts for the roles**, as subcharts of the umbrella chart: the
  API-credits storefront and authority; the inference storefront, authority
  (which holds the route inventory), and metering service. Each authority's
  route-definitions document is mounted from the chart's values.
- **Migrations before start**, through each service's packaged migrate
  command.
- **Secrets as files** mounted under the documented role paths.
- **No ingress product assumed**: services are exposed for the deployment's
  own ingress.
- **Local Helm validation** for both domains: render tests and the owned
  validation run, as the compute charts have.

## Capabilities

### Modified Capabilities

- `deployment-state`: the api-family domains' charts and their validation.

## Non-Goals

- No hosted registry deployment.
- No ingress controller or TLS automation.

## Dependencies and Related Changes

- **The API-credits chart depends on nothing open.**
- **The inference chart depends on** `inventory-api-family-routes`, whose
  route documents it mounts, and `meter-inference-usage`, whose metering
  service it deploys. The change may close out
  in two parts, or be split at design.
- `package-inference-seller` no longer has to exclude Kubernetes sellers.
- Whether the maintainers' chart list ("the inference storefront, authority
  and inventory, and the metering service") means an inventory deployed apart
  from the authority is theirs to answer before this design settles.
  `inventory-api-family-routes`' D1 places routes in the authority, and this
  proposal assumes it; a separate inventory reopens D1.

## Impact

- Touched: `helm/` (new subcharts, umbrella values and schema, render tests),
  the validation targets.
- Wire: none. Database: none. Deployment: two new chart-deployed domains.

## Permanent documentation impact

- [x] Existing subsystem specification — `deployment-state`.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the charts.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — rendering and validating
      them.

## Status

Design phase. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
