# Tasks

The preserved functional draft is input to implementation, not accepted completed
work. These tasks replace the unregistered external draft against the reviewed
D1–D3 design; no completed task is removed. Runtime Helm readiness remains an
external validation dependency and changes none of the source work below.

## 1. Apply and verify the additive V2 registry vocabulary

Deliver schema-driven acceptance and exact discovery of the three omitted models,
implementing D1 and the modified Schema-driven listing validation requirement;
retain D2 rollback limits and D3's branch-candidate verification boundary.

- [ ] 1.1 Verify the preserved draft changes only `core/registry/src/core_registry/filter-spec.yaml`, `core/registry/tests/integration/test_filter_spec.py`, `core/registry/pyproject.toml` and `core/registry/uv.lock`; compare against the deployed V2 base and confirm runtime dependencies, protocol, migrations and API-credit schema are unchanged (D1, D3).
- [ ] 1.2 Apply exactly B300, A30 and RTX PRO 6000 Blackwell to the packaged compute enum; parse the YAML and verify the prior 39 names and all other schema fields, identity/version and aliases remain unchanged (D1; Schema-driven listing validation).
- [ ] 1.3 Retain the authenticated typed-client application-integration regression in `core/registry/tests/integration/test_filter_spec.py`; verify signed publication, unchanged readback and exact-model discovery for all three names plus H200, and unknown-model 422 rejection. Preserve causal failure against the earlier schema and run the affected registry suites through `make test-registry` (D1; Schema-driven listing validation).
- [ ] 1.4 Retain registry distribution 0.6.2 and its normal self-lock refresh; verify package metadata availability, use the normal scoped `make lock PROJECTS=core/registry` procedure if a refresh is needed, and confirm no dependency version or other lock changes (D1; repository versioning and lock obligations).
- [ ] 1.5 Verify the built wheel ships the exact source schema and retain the signed API-credit regression cases; run normal `change-workflow run pre-commit backport-nvidia-gpu-vocabulary-v2 --base <V2-base>` with the qualified toolchain and preserve its exact-tree local receipt and closing line. Do not relabel the earlier failed local attempts, focused tooling success or inconclusive Helm evidence as full qualification (D1, D3; repository functional-commit obligation).
- [ ] 1.6 Confirm the D2 withdrawal-before-old-schema-rollback rule and D3 clean reviewed source, complete-set loading risk, unchanged OCI chart, immutable pins, backup/rollback and separate operator-action boundaries are recorded in the design-promotion record; verify every D1–D3 destination is covered by closeout below. Source acceptance authorizes no artifact loading or deployment.

Verification: application integration through the real typed registry client and
in-process application, plus registry unit tests for schema loading/compilation;
normal packaging and complete functional checks prove the exact staged tree.
Implementation review and normal validation remain required before acceptance.

End-to-end: existing `roles_layer_registry` and `multi_registry` pipeline markers
exercise surrounding publication/discovery wiring; the three new names are proven
by the application-integration regression, not a claimed GPU-specific system test.
The required Helm kind runs its served `contracts`, `e2e_alkahest_escrow_codecs`
and `e2e_alkahest_trusted_oracle` scenarios; report other markers as not served,
never as a Helm pass. No additional GPU-specific system scenario is owed.

Owed by validation (ci tests.yml): jobs `test · test-registry` and
`test · test-deployment-packaging` must pass on the exact reviewed commit, showing
registry unit/application-integration suites and normal required tool/packaging
contracts; every other failed job is diagnosed under the CI guide, with no missing
baseline treated as an inherited pass. The required `pipeline` kind runs all
three E2E lanes on that same branch commit. Capture automatic Public content
results separately, including the initial-push baseline, before operator loading.

## 2. Closeout

Complete the workflow's closeout parts in order, with the repository's packaging
and end-to-end parts before promotion; implement D1–D3's permanent destinations.
This is the last section, performed only after implementation review/validation,
pre-closeout review and the normal advancing gates.

- [ ] 2.1 Comment hygiene: run `make check-comment-hygiene` and confirm the touched regression comments describe current behavior; return any code correction to implementation (workflow Closeout: Comment hygiene).
- [ ] 2.2 Import placement: confirm imports added or touched by the regression are at module level under the engineering import rule; record the result without editing code at closeout (workflow Closeout: Import placement).
- [ ] 2.3 Documentation compliance: check the proposal, design, delta and planned destinations against the repository placement table and current-state writing rule; verify every factual citation resolves (workflow Closeout: Documentation compliance).
- [ ] 2.4 Narrative compression: retain final behavior, material source-bound evidence and unresolved Helm/operator dependencies in completed task notes; keep detailed alternatives and diagnostics in design/history (workflow Closeout: Narrative compression).
- [ ] 2.5 Roadmap currency: record explicitly that this vocabulary correction closes no directional roadmap goal or separately owned gap, unless implementation evidence shows an affected existing entry; verify against `docs/development/ROADMAP.md` (workflow Closeout: Roadmap currency).
- [ ] 2.6 Campaign index currency: update only this change's row/link and campaign state, then run `make check-change-index`; release no dependents here (workflow Closeout: Campaign index currency).
- [ ] 2.7 Repository packaging: run `make check-packaging` and `make check-architecture-change CHANGE=backport-nvidia-gpu-vocabulary-v2`; record results and resolve every failure before promotion (repository OpenSpec guide: Packaging).
- [ ] 2.8 Repository end-to-end pipeline: record the exact commit-bound passing validation's three-lane pipeline and the section 1 markers it actually ran; record the required Helm result and served/unserved scenarios separately, preserving failed attempts. Dispatch no new pipeline at closeout (repository OpenSpec guide: End-to-end pipeline).
- [ ] 2.9 Promotion: merge the verified delta into `openspec/specs/registry-discovery/spec.md` through archival; add D1's additive-vocabulary compatibility rationale under `Discovery-schema authority` in `openspec/specs/registry-discovery/architecture.md`; add D2's withdrawal/history/immutable-image rollback procedure under a new `Rolling back a compute vocabulary addition` heading in `docs/operator-handbook.md`; add D3's explicit bounded DEV branch-candidate procedure under a new `Bounded DEV branch candidates` heading in `docs/release-handbook.md`. Preserve its formal main-based release flow, no SCM mainline merge, clean reviewed source, exact Tests/E2E/automatic Public content, complete-set mutable-tag loading risk, immutable pins, retained OCI chart, verified backups and rollback. Confirm the design-promotion record names all three results (workflow Closeout: Promotion; F1).
- [ ] 2.10 Guidance placement: verify promoted operator procedures stay in the handbooks, rationale stays in the companion and normative acceptance stays in the spec; run `make check-guidance` and record the result (workflow Closeout: Guidance placement).
- [ ] 2.11 Documentation citations: run `make check-doc-citations CHANGE=backport-nvidia-gpu-vocabulary-v2` and strict OpenSpec validation, resolving every citation introduced by this change (workflow Closeout: Documentation citations).
- [ ] 2.12 Archival: archive this change last through the normal OpenSpec command with its spec merge enabled, verify its archived path/index link and merged requirement, and retain review history; candidate loading, publication and live rollout remain separately coordinated operator gates (workflow Closeout: Archival).
