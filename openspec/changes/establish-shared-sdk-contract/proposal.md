# Share registry discovery contracts across SDKs

## Why

A registry can answer a request successfully while a client silently drops
data. On a page of ten listings out of seventeen matches, the registry reports
`total_after_filter: 17`. The Python page adapter reads `total` and loses the
count. OpenAPI alone also cannot tell a client which registry it should trust
or what to do after a lost response.

Adding another SDK should expose a disagreement like this during the registry's
own checks. Each client needs the same description of the supported operations
and the same examples of how the protocol behaves.

## What changes

- Author one independently versioned OpenAPI 3.1 contract in SCM for the
  public registry descriptor, filter specification, listing search and detail.
  Preserve the released HTTP forms. Treat the running registry as a compatibility
  check while existing routes remain live.
- Give each operation one stable identity. Declare public or signed access,
  roles, resource binding and exact retry behavior in checked metadata.
  Reject missing or contradictory declarations before building a package.
  Document the profile and rules for an independent client implementer.
- Generate operation bindings with a pinned OpenAPI Generator. Demonstrate a
  FastAPI router and admission declarations against the existing handlers
  without switching production routing. Compare with the existing Python
  transport and classify known adapter discrepancies separately.
- Maintain one suite of examples for unmodified signed bytes, refusals,
  retries, runtime filters, missing versus null fields, exact values and
  independent publications. Compare the specification against the release
  baseline even when all generated files have been refreshed.
- Let client implementations consume this input independently. Each SDK
  owns its transport, verification and installation tests.

Discovery begins staged coverage of the complete public SCM API. Verified
consumer usage informs the order of later stages.

## Capabilities

### Modified Capabilities

- `registry-discovery` owns the discovery contract and evidence that
  its descriptions agree with the running service. The existing
  `marketplace-identity` protocol governs exchanges without modification.

## Impact and boundaries

The change affects registry descriptions, shared SDK inputs, repository checks
and CI. It can demonstrate a useful result with the existing Python transport
before any new language package ships. Keep current HTTP responses, permissions,
stored data, deployments and installed clients compatible. No new service,
client migration, package publication, market write or change to key custody.

SCM owns the common checks. Client implementations consume the authored
contract directly. Keep Python migration and broader route coverage separate.
Coordinate with
[contract-driven routing](../contract-driven-authenticated-routing/proposal.md)
without requiring a conversion of every registry route for the first four.

## New paths

The paths the plan creates outside the change, before they exist:

- `sdk/`
- `core/registry/tests/contract_bindings/`
- `core/registry/tests/unit/test_generated_discovery_declarations.py`
- `core/registry/tests/unit/test_mixed_app_composition.py`
- `core/registry/tests/unit/test_discovery_transport.py`
- `core/registry/tests/integration/test_generated_discovery_app.py`
- `core/registry/tests/integration/test_mixed_discovery_app.py`
- `core/registry/tests/integration/test_generated_discovery_client.py`
- `core/registry/tests/integration/test_discovery_examples.py`
- `core/registry/tests/integration/test_discovery_baseline.py`

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: Contract ownership and versioning in the registry discovery architecture companion and `docs/development/ARCHITECTURE.md`.
- D2: The operation identity rules, their requirement and scenarios, in `openspec/specs/registry-discovery/spec.md`; their rationale and compatibility in the registry discovery architecture companion.
- D3: Generated bindings and native protocol responsibilities in the registry discovery architecture companion and `openspec/specs/registry-discovery/spec.md`.
- D4: The admission declaration's fields, refusals and one-admission-path rule, their requirement and scenarios, in `openspec/specs/registry-discovery/spec.md`; their rationale and the migration in the registry discovery architecture companion.
- D5: The common examples' provenance and input traces in `openspec/specs/registry-discovery/spec.md`; release checks and common examples in `docs/development/TESTING.md` and `docs/development/VALIDATION_RUNBOOK.md`.
- D6: Coverage inventory and prioritization in the registry discovery architecture companion.
- D7: no permanent destination — implementation cadence is specific to this change.
