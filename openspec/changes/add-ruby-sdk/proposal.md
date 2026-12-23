# Add a Ruby SDK for registry discovery

## Why

A Ruby application should be able to read the market through an ordinary
library. A server-side plugin should not need a second application process
or its own copy of the registry's wire rules. A Ruby worker outside a web
framework should be able to use the same package.

## What changes

- Provide a locally installable Ruby gem for the registry descriptor, filter
  specification, listing search and listing detail. Use the
  [shared discovery contract](../establish-shared-sdk-contract/proposal.md)
  as the input for bindings and the reference for protocol checks.
- Let a caller decide which registry to trust and supply signing without
  giving the library a key store. Distinguish a public descriptor from an
  approved authority. Keep concurrent callers' credentials and results separate.
- Preserve exact result values, filter constraints and result counts. Identify
  the source of each result, including when two registries carry the same
  listing. Verify replies and handle retryable reads under the existing protocol.
- Demonstrate the installed gem from a clean Ruby consumer using the common
  examples and a running registry. Include rejection cases that distinguish
  a verified refusal from a response the client cannot trust.

## Capabilities

### Modified Capabilities

- `registry-discovery` gains a Ruby consumer of the existing registry reads.
  It uses the existing `marketplace-identity` requirements without changing them.

## Impact and boundaries

The gem, build tooling, consumer tests and CI are new. The shared contract
gates implementation. Design can proceed alongside that work. No TypeScript
package or Python migration is required. Keep the library independent of any
particular application, web framework or host. The first stage leaves public
distribution, application integration, storefront operations, requests for
quotes, settlement and writes to separate changes.

No change to HTTP formats, authorization, registry state, deployment or existing
client interfaces. Decide runtime support, generation boundaries, dependency
policy and compatibility evidence during design.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- Record observable discovery guarantees in
  `openspec/specs/registry-discovery/spec.md` and the client boundary in its
  `architecture.md`. Add the package to `docs/development/ARCHITECTURE.md`.
- Describe installation, caller responsibilities and supported versions in
  the gem's README. Explain conformance and installed package checks in
  `docs/development/TESTING.md` and `docs/development/VALIDATION_RUNBOOK.md`.
