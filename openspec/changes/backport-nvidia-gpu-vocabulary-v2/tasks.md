# Tasks

Section 1 implements the preserved functional candidate against the reviewed
D1–D3 design. Its completed source tasks retain their evidence; independent
implementation review and normal validation remain acceptance gates. Runtime
Helm remains a separate validation dependency.

## 1. Apply and verify the additive V2 registry vocabulary

Deliver schema-driven acceptance and exact discovery of the three omitted models,
implementing D1 and the modified Schema-driven listing validation requirement;
retain D2 rollback limits and D3's branch-candidate verification boundary.

- [x] 1.1 Verify the preserved draft changes only `core/registry/src/core_registry/filter-spec.yaml`, `core/registry/tests/integration/test_filter_spec.py`, `core/registry/pyproject.toml` and `core/registry/uv.lock`; compare against the deployed V2 base and confirm runtime dependencies, protocol, migrations and API-credit schema are unchanged (D1, D3).
- [x] 1.2 Apply exactly B300, A30 and RTX PRO 6000 Blackwell to the packaged compute enum; parse the YAML and verify the prior 39 names and all other schema fields, identity/version and aliases remain unchanged (D1; Schema-driven listing validation).
- [x] 1.3 Retain the authenticated typed-client application-integration regression in `core/registry/tests/integration/test_filter_spec.py`; verify signed publication, unchanged readback and exact-model discovery for all three names plus H200, and unknown-model 422 rejection. Preserve causal failure against the earlier schema and run the affected registry suites through `make test-registry` (D1; Schema-driven listing validation).
- [x] 1.4 Retain registry distribution 0.6.2 and its normal self-lock refresh; verify package metadata availability, use the normal scoped `make lock PROJECTS=core/registry` procedure if a refresh is needed, and confirm no dependency version or other lock changes (D1; repository versioning and lock obligations).
- [x] 1.5 Verify the built wheel ships the exact source schema and retain the signed API-credit regression cases; run normal `change-workflow run pre-commit backport-nvidia-gpu-vocabulary-v2 --base <V2-base>` with the qualified toolchain and preserve its exact-tree local receipt and closing line. Do not relabel the earlier failed local attempts, focused tooling success or inconclusive Helm evidence as full qualification (D1, D3; repository functional-commit obligation).
- [x] 1.6 Confirm the D2 withdrawal-before-old-schema-rollback rule and D3 clean reviewed source, complete-set loading risk, unchanged OCI chart, immutable pins, backup/rollback and separate operator-action boundaries are recorded in the design-promotion record; verify every D1–D3 destination is covered by closeout below. Source acceptance authorizes no artifact loading or deployment.

- [x] 1.7 Qualify the existing `roles_layer_registry` marker on the isolated normal test topology, with all three tests executed and passed without skips; preserve any actual failure and review a bounded canonical-client test repair if unsigned reads conflict with the current authenticated routes. Retain this named obligation without waiver or authentication relaxation.

Task 1.7 implementation handoff: the registry-layer fixture uses the existing
`SyncRegistryClient` for signed buyer reads, with the configured registry authority
and trusted response identity. Both discovery checks retain their original test
names and use typed listing/publisher responses; the public health check is
unchanged. No production authentication or protocol changes.

The normal isolated VM topology ran the exact `roles_layer_registry` marker and
file on staged tree `03f78cfabdb61b0312876f3101a1849969a013a8` over
`6541f07a1a776012fa56262bac8338c040bdfb86`. The second attempt passed all three
original nodes: `test_registry_reachable`, `test_registry_has_orders_endpoint`
and `test_registry_has_publishers_endpoint`, with 3 passed, 3 warnings, no skips
or failures, in 8.68 seconds. The native command exited 0 and the owned Compose
project was confirmed absent. The retained `attempt2-results.log` has SHA256
`4d3c2d4a9afb933543e2c3bd03e3c9076f5962bdb546ef752e14f0431e30671a`.
This is a targeted system test of public health and signed registry reads, not a
GPU-specific system scenario or deployed catalog acceptance.

The first attempt failed before pytest: public tracked bind-mount profiles had
owner-only reconstruction modes and were unreadable to the container user. Only
case-owned public fixture modes were corrected; source bytes and authentication
were unchanged. The failed attempt remains failed. An optional postprocessing
transport error occurred after the second attempt's recorded test results; it
does not change those results or prove any missing postprocessing completed.

The test file is byte-identical to the tested freeze. Only completion notes changed
after the run; that evidence is not relabelled as testing the later complete tree.
The new functional test edit still requires the normal full pre-commit hook and
fresh-context compliance check before the section commit, then normal exact-source
post-implementation review, validation and owner reading. No hook, commit, push,
artifact loading or rollout is claimed by checking 1.7.

Verification: application integration through the real typed registry client and
in-process application, plus registry unit tests for schema loading/compilation;
normal packaging and complete functional checks prove the exact staged tree.
Implementation review and normal validation remain required before acceptance.

End-to-end: `multi_registry` exercises surrounding publication/discovery wiring
in the standard pipeline. That pipeline does not select `roles_layer_registry`;
its named obligation is separately satisfied by the exact three-test targeted
system run recorded above, without skips. Keep these evidence scopes distinct.
The three new names are proven by the application-integration regression, not a
claimed GPU-specific system test.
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

### Section 1 implementation handoff

The preserved functional candidate is unchanged from tree
`e17cfe8c8a0f6815ff05ccb1b747717c1e622ab7` over planning commit
`b42bc1718b3e4f9098fdb2feac7a6e873eae2f26`. Only the four named functional
paths differ from the deployed V2 base; registry runtime dependencies, request
protocol, migration chain and API-credit schema remain unchanged. A parsed YAML
comparison finds exactly three added enum values, no removals from the prior 39,
and no other parsed change. The distribution and its editable self-lock entry
both read 0.6.2; no dependency or other lock entry changes. The preserved normal
scoped lock rehearsal passed. Package metadata checks found 0.6.2 absent;
availability must be rechecked at any separately authorized publication gate.

The regression is application integration: signed publication through the real
typed registry client, running application and fixture database, followed by
unchanged readback, exact-model discovery for H200 and all three added names, and
unknown-model 422 rejection and absence from open discovery. Historical causal evidence runs this
same regression against the earlier 39-name schema: H200 succeeds and B300 is
refused at publication with 422, rather than failing during collection. The
preserved registry run passed 155 unit and 173 application-integration tests,
including the five API-credit envelope cases. The built registry wheel's packaged
schema equals source. These observations establish their stated source scope,
not a deployed system result.

Exact-tree normal local attempt `20261201T051629.400311Z` passed packaging and the
complete test aggregate, with tree identity checked before and after. Its actual
command is `make validate-local TREE=e17cfe8c8a0f6815ff05ccb1b747717c1e622ab7`.
That receipt alone is not a full pre-commit pass. The later normal full hook
ran `scripts/change-workflow run pre-commit backport-nvidia-gpu-vocabulary-v2
--base 8ff704b8e85e11ceb7383adff8277007f3ecffe4` on the independently reviewed
complete tree `42eead66060a94c53f8f3a6493e9b5a1d3a9d24e`, retaining the same
four functional files. Normal lock, exact-tree local packaging and complete test
aggregate, default checks, strict OpenSpec and repository closing checks passed.
Local attempt `20261201T063347.382750Z` and the controller both ended with exit0;
the protected index and source hashes were unchanged. Its receipt SHA256 is
`a8db782caa8f7cfbba263e29c62eb79e25c70d6d2a18d89b739511bb41f2db27`.
The log contains all three literal passing closing lines at plan HEAD
`b42bc1718b3e4f9098fdb2feac7a6e873eae2f26`: `after-functional-change`,
`pre-commit-functional` and `pre-commit`, each `passed, exit 0`. This completes
1.5. The following completion-note edits are inert and receive affected cheap
checks; they do not relabel that tested tree or change its functional bytes.

Earlier local and Helm failures remain failures. Third Helm attempt
`20261201T060905.998828Z` built and loaded the exact functional images and passed
rendering, then failed deployment before served scenarios. Its owned log export,
normal teardown and cluster deletion succeeded without warnings. The demonstrated
build-context permission mismatch was corrected only in public build-input modes;
the separately owned two-image entrypoint probe passed with unchanged source bytes
and completed cleanup. That result is not a Helm pass. The remaining normal gate
is `make validate-helm CHANGE=backport-nvidia-gpu-vocabulary-v2
TREE=<final-commit-tree> HELM_CONTEXT=<new-owned-kind-context>` on the committed
branch, with its runner and normal receipts bound to that final tree and the
proven context modes. Preserve R3 and all prior attempts independently; its
staged-tree runner is not reused as proof for the final committed branch.

D2's withdrawal-before-old-schema-rollback rule and D3's clean reviewed source,
complete-set load surface, immutable pins, retained OCI chart and backup/rollback
limits remain in the design and its promotion record. Closeout tasks 2.9–2.12
cover the three permanent destinations and archival. No operator action is
performed or authorized by checking these source tasks.

The final reviewed commit b876e50c94701daf2336b720c359a29a2654adac, tree
dd8126afdc73cf1cc0ecbda1ef6b7d3553ce5d86, subsequently passed all four normal
evidence kinds, as recorded in reviews/02-validation.md: local, Helm, hosted
Tests and all three pipeline lanes. Those later passes do not rewrite the earlier
failed attempts above. The pipeline ran `multi_registry`; it did not run
`roles_layer_registry`. At that reviewed commit its tests still used unsigned
reads of listings and publishers. The subsequent test-only repair and passing
three-test targeted run are recorded above; no production authentication was
weakened and the passing pipeline is not presented as having selected this marker.

Automatic Public content run 46596008642 remains failed. The first-push zero-before
fallback scanned pre-existing binary changes in the deployed V2 ancestors.
Separate passing native scans from the deployed V2 base cover only the three
authored commits. The substantive documentation successor 6541f07a1 passed automatic Public content
run 46607631353 on its actual push range, as recorded in reviews/05-validation.md.
That success and the comparison evidence do not rewrite the original failure.
The next implementation commit still needs its actual normal automatic check. No dummy push or workflow
change is required or authorized by these notes. Operator loading remains held
pending release qualification of the actual successor, including its applicable
normal validation and review. All section 1 tasks have their stated evidence; the new test-only section work
still awaits normal full-hook acceptance, compliance review and commitment, then
exact-source review, validation and owner reading. Actual successor qualification
remains required before operator loading.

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
