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

- Start with the registry descriptor, filter specification, listing search and
  listing detail. Export the supported part of FastAPI's OpenAPI document and
  check it against actual registry responses. Preserve the difference between
  the returned page and all matches.
- Make the operation, access, resource binding and retry rules available from
  the declarations that the registry enforces. A client generator should never
  need a second hand-maintained route table.
- Give the language packages a shared set of examples covering public descriptor
  reads, signed reads, refusals, retries, exact values and source identity.
  Distinguish equivalent endpoints of one registry from independent registries
  publishing the same listing. Keep language-specific code with each consumer.
- Check the export and examples against the server and Python transport. Show
  that incompatible changes are caught even after regenerating the SDK input.
  Decide how to report existing adapter differences separately from new drift.

## Capabilities

### Modified Capabilities

- `registry-discovery` owns the exported discovery contract and evidence that
  its descriptions agree with the running service. The existing
  `marketplace-identity` protocol governs exchanges without modification.

## Impact and boundaries

The change affects registry descriptions, shared SDK inputs, repository checks
and CI. It can demonstrate a useful result with the existing Python transport
before any new language package ships. Keep current HTTP responses, permissions,
stored data, deployments and installed clients compatible. No new service,
client migration, package publication, market write or change to key custody.

The TypeScript discovery plan also proposes an exporter and shared examples.
Agree on a single owner for each before implementation. Ruby and TypeScript
consume the same contract independently. Keep Python migration and broader
route coverage separate. Coordinate with
[contract-driven routing](../contract-driven-authenticated-routing/proposal.md)
without requiring a conversion of every registry route for the first four.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- Record discovery guarantees in `openspec/specs/registry-discovery/spec.md`
  and explain export, authority and compatibility in its `architecture.md`.
- Show the producer and client boundaries in `docs/development/ARCHITECTURE.md`.
  Describe the shared checks in `docs/development/TESTING.md` and their invocation
  in `docs/development/VALIDATION_RUNBOOK.md`.
