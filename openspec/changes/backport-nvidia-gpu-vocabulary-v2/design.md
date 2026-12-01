# V2 GPU vocabulary backport

## Context

Exact deployed image source is 8ff704b8e85e11ceb7383adff8277007f3ecffe4;
marketplace-v0.4.0 is the distinct release record a207d3dc6. The registry wheel is
0.6.1. Schema identity is compute.market@3 with existing filter version 9.
The source file is core/registry/src/core_registry/filter-spec.yaml. The Dockerfile
copies this tracked YAML into the builder, then into the runtime at
/app/filter-spec.yaml. The wheel separately carries the default package resource.
Both packaging paths use this source; changing a legacy copy is insufficient. The additive vocabulary design is the same narrow fix reviewed in
expand-nvidia-gpu-vocabulary; source and validation receipts remain separately bound.

## Decisions

### D1 — Preserve released request protocol and dependencies

Apply only the three enum entries, focused authenticated test, registry 0.6.2
version and normal lock. Do not pull newer registry/client/authentication packages
or imply compatibility by changing descriptor names. Package the exact reviewed
source through the normal candidate procedure after settling release routing.

### D2 — Preserve rollback readiness

Before old-schema rollback, owners withdraw open records using added values and
verify none remains open. Preserve retained listing/deal history. Old validation
refuses new-model writes; do not edit stored records or bypass validation. Pin the
previous immutable image and retain authority/configuration/PVC settings.

## Implementation cadence

One functional implementation slice, followed by the repository's required
implementation review/validation and closeout gates. Existing focused tests are
retained evidence, not substitutes for full functional qualification or Helm.
Check the packaged schema equals source; signed publication/read/exact filtering
must retain H200 and admit the 3 new names, while unknown values remain422.
Normal local, CI/E2E and Helm evidence remain independently identified.

### D3 — Qualify a branch candidate for DEV without a mainline merge

Keep this additive patch on its own V2-compatible candidate branch. Current `main`
is the deployed runtime plus release-handbook records; current `dev` already carries
the same vocabulary in registry 0.7.1 together with incompatible authority changes.
Neither merging this patch to `dev` nor merging SCM mainline is a prerequisite of
this bounded DEV qualification. A formal marketplace release remains separate.

After normal design, planning, implementation, independent review, local and Helm
validation, and a clean reviewed commit, the ordinary guarded push may make the
candidate branch available to the repository's ordinary validation dispatcher.
`make run-ci WORKFLOW=tests.yml` and `make run-e2e` dispatch the current branch.
Their exact commit-bound evidence is owed; dispatch is not a pass. Capture the
automatic Public content workflow separately, including its initial-push baseline
behavior. No missing or uncomparable baseline converts a failure into a pass. The Tests workflow
has no automatic feature-branch push trigger. No publishing workflow is dispatched.

Only after those gates and a verified clean working tree may the operator select the reviewed commit for the existing
`make load-candidate` procedure, which loads HEAD's complete declared component set.
Its implementation identifies bytes by revision and wheelhouse digest and imposes
no branch-name check. The release handbook's ordinary formal-release flow starts
from main. The operator explicitly selects this reviewed V2-compatible branch for
bounded DEV qualification; this selection is a recorded procedure, not an inference
from the loader's lack of a branch-name check. It confers no formal release,
publication, production promotion, or authority to merge mainline. It retains the
normal build, version, digest and component-completeness checks. Loading still
uploads the complete declared set and rewrites mutable bare tags for every image;
coordinate that entire write surface. Deliver only immutable pins. Retain the
existing unchanged digest-pinned OCI chart; generic chart upload does not publish
a replacement OCI chart.

The infrastructure registry procedure consumes pinned revision/digest/chart and
verified backup evidence, not an application branch or working tree. It requires one
shared image for both registries. Thus it can consume the independently qualified
candidate without changing SCM mainline. Actual artifact loading, infrastructure
pin updates, backups, rollout and live acceptance remain separately coordinated
operator actions. No such action is part of this source change.

Alternatives rejected: targeting dev adds no missing vocabulary and pulls a broader
protocol migration; cutting or advancing a release-record branch violates its
immutable-record purpose; changing CI triggers or release tooling adds unnecessary
surface when the repository already dispatches named nonpublishing validation.

## Open Questions

- The runtime Helm venue remains an external readiness dependency. Keep its actual
  failed/inconclusive evidence and obtain a qualified venue; no waiver is assumed.

## Delivery recommendation for owner review

Prefer the documented shared-image delivery procedure over adding per-registry
release tooling. The API-credit schema, runtime code, dependencies and migration
chain remain unchanged; its existing signed publication/read/filter regression
tests cover that boundary. A paired image rollout would still restart both
registry instances and therefore requires explicit operational coordination,
verified backups, exact immutable rollback pins and post-deploy signed readback.
No deployment is part of this source implementation.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — retain protocol compatibility for additive vocabulary | `openspec/specs/registry-discovery/architecture.md` |
| D2 — withdraw new-model open listings before old-schema rollback | `docs/operator-handbook.md` |
| D3 — bounded DEV-only branch selection, preserving the formal release flow | `docs/release-handbook.md` |

D3's handbook procedure states clean reviewed source, exact Tests/E2E and automatic
Public content results, normal local and runtime Helm evidence, complete-set load
risk, immutable revision/image pins, the retained unchanged OCI chart, verified
backups and rollback. It keeps formal releases, later-environment promotion and
SCM mainline merge outside this bounded DEV selection. Promotion is closeout work.
