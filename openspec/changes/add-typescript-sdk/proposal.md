# Add a TypeScript SDK for registry discovery

## Why

A TypeScript application has to reconstruct the registry's request formats,
signing rules and response checks. A server change can therefore reach a
consumer before anyone notices that the two disagree. For example,
`GET /listings` returns `total_after_filter`, while the Python page adapter reads
`total`. The untyped success response in the generated OpenAPI document cannot
tell a new client which name to use.

## What changes

- Describe the registry descriptor, filter specification, listing page and
  individual listing accurately in FastAPI. Export their OpenAPI definitions
  and generate the TypeScript bindings from them.
- Deliver one npm package with registry and identity exports for Node.js.
  Callers supply their signer and choose which registry to trust. The SDK
  preserves source identity on each result, verifies answers and automatically
  retries only eligible signed reads under the original request identity.
  Mirror the registry's handling of representable search inputs.
- Check the generated interface, the protocol in both languages and an installed
  archive in the regular test suite. Exercise a real registry in the isolated
  end-to-end pipeline.

This is the first independently usable stage of full registry and storefront
coverage. The [campaign index](../README.md#lesser-goal--package-and-release-readiness)
keeps the later stages and distribution work separate.

## Capabilities

### Modified Capabilities

- `registry-discovery` adds a typed consumer for existing reads and repeatable
  checks of the descriptions from which it is built.

## Impact and boundaries

The registry HTTP descriptions, TypeScript package, build and test targets,
CI matrix and end-to-end scenarios change. The existing identity protocol,
permissions, stored records and response bodies stay the same. The Python
clients remain in service. This change makes no writes to the market, introduces
no key store, publishes no package and requires no downstream application change.
A consumer can install a tested archive directly after this stage.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: Record the supported discovery operations in the registry discovery specification and its architecture companion.
- D2: Describe FastAPI export, generation and response consistency in the registry discovery companion. Explain integer precision and JSON serialization in the SDK README.
- D3: Explain Python interoperability and the shared protocol checks in the registry discovery companion.
- D4: Document signer responsibilities, HTTPS, exact retries and verified results in the registry discovery specification and companion.
- D5: Place the SDK in the package map in `docs/development/ARCHITECTURE.md` and document authority, filter semantics, input errors and public imports in the SDK README.
- D6: Document the supported Node.js runtime, clock injection and platform boundaries in the SDK README.
- D7: Document supported service revisions, version changes and upgrade expectations in the SDK README.
- D8: Document local archive installation in the SDK README and the build boundary in `docs/guidance/repository/published-packages.md`.
- D9: Describe the Git comparison, conformance suite and real-registry exercise in `docs/development/TESTING.md` and their commands in `docs/development/VALIDATION_RUNBOOK.md`.
- D10: no permanent destination — review rounds and sequencing belong to this change.

## New paths

- `sdk/typescript/` contains the package, generated bindings, exporter, shared traces and installed consumer tests.
