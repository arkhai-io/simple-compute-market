# Default compute GPU vocabulary correction

## Context

`core/registry/src/core_registry/filter-spec.yaml` is the canonical packaged compute
schema. `core/registry/Dockerfile` copies it to `/app/filter-spec.yaml`; the wheel
also carries it as the default. The schema at source baseline `8ff704b8e` is
byte-identical to the schema on the branch this change starts from. Each has 39
GPU model strings. The agreed 42-model vocabulary adds exactly B300, A30 and
RTX PRO 6000 Blackwell, and removes nothing.

A registry validates signed publication against its selected schema before writing
listing or publisher state. Registry clients read the schema and cache its ETag;
queries holding a stale ETag receive the existing 412 response. This correction
changes neither the registry's schema-opaque implementation nor stored records.

## Decisions

### D1 — Add the three missing canonical model strings

Extend only `listing_shape.properties.listing_resource.properties.gpu_model.enum`:
B300 under datacenter Blackwell, A30 under datacenter Ampere, and
RTX PRO 6000 Blackwell under workstation Blackwell. Preserve every existing value.
An unconstrained string would discard the curated vocabulary's validation, while
renaming a model or adding an alias would change matching semantics without need.

### D2 — Preserve schema identity and acceptance of existing listings

The fetched release record inspected is `marketplace-v0.4.0` at `a207d3dc6`.
Its bill of materials records `arkhai-core-registry` 0.6.1. The separately verified
source of the existing registry image is `8ff704b8e`; the release-record commit
and the image-source commit are distinct. That release's packaged compute schema,
the image-source schema and the starting branch's schema are byte-identical.
The release's registry database models also match the starting branch: model names
remain string values inside retained JSON documents, not a database enum, and the
existing request and response carriers retain the same wire representation.

Keep the filter-spec version and schema identity unchanged. This is an additive
correction: every previously accepted listing remains accepted, while a listing
whose model is one of the three additions becomes valid. The ordinary content ETag
changes. No database migration, republishing of existing records or compatibility
reader is required. Existing schema-invalid values remain invalid.

Before reverting to a schema that omits the added values, the release operator
requires their owning sellers to withdraw open listings using those values and
verifies that no such listing remains open. The older schema refuses a new
publication or schema-validated update carrying one of those values. Withdrawal
does not delete retained listing history or accepted deal evidence. Existing
listings using older values need no republication; bulk republication is outside
this correction.


The test reaches the real registry through its authenticated typed client. It
publishes and reads the added models, filters them by exact model, retains H200
acceptance and verifies refusal of an unknown model. It proves declaration
acceptance and discovery, not physical delivery of any GPU.

### D3 — Patch version and one implementation round

Treat omitted names in the existing vocabulary as a data correction. The registry
package moves from 0.7.0 to 0.7.1, with required lock refreshes through the normal
build tooling. The same source correction can be separately backported to an older
registry line; a backport owns its own package version and validation. Building or
deploying that backport is not this change's acceptance boundary.

The implementation cadence is one round, one session: the enum, authenticated
registry tests, package version and locks, followed by the normal closeout. No
review or validation is waived. Release preparation and deployment remain the
release operator's separate procedure.

## Open questions

None.

## Design promotion record

| Accepted decision | Classification and permanent location |
|---|---|
| D1 — Accept the three canonical names | Permanent: archive merges the verified scenario into `openspec/specs/registry-discovery/spec.md`, Schema-driven listing validation. |
| D2 — Preserve schema identity and prior acceptance | Follows the existing registry-discovery contract; no additional permanent rule or architecture edit. Withdrawal-before-rollback remains release readiness recorded in this change. |
| D3 — Patch version and implementation cadence | Temporary change execution and existing package-version policy; no additional permanent destination. |
| Roadmap currency | The bounded schema correction has no effect on existing roadmap goals or their gap mapping. |
| Campaign index currency | Registry productionization in `openspec/changes/README.md` records the archived change and its acceptance boundary. No dependency edge changes. |

The implementation changes the packaged vocabulary, its authenticated registry
application-integration coverage, the distribution version and its own lock entry.
It changes no database, wire carrier, schema identity or deployment. The archive carries the D1 scenario into the permanent registry specification.
The existing registry contract and package versioning policy cover D2 and D3.
