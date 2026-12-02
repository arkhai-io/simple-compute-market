# Tasks

## 1. Accept the missing canonical GPU model names

Delivers D1–D3 and the registry-discovery delta's schema-driven listing validation:
three additional exact GPU names, unchanged existing acceptance and registry carriers.

- [x] 1.1 Extend `core/registry/tests/integration/test_filter_spec.py` through the authenticated typed `RegistryClient` to publish, read back and exactly filter B300, A30 and RTX PRO 6000 Blackwell alongside an existing H200 listing, and reject an unknown model. Add only the three names to `core/registry/src/core_registry/filter-spec.yaml`; verify the focused application-integration case fails before the schema edit and passes afterwards, and that all original enum values, aliases, schema identity and version remain unchanged (D1, D2; registry-discovery delta).
- [x] 1.2 Bump `arkhai-core-registry` in `core/registry/pyproject.toml` from 0.7.0 to 0.7.1 and refresh required `uv.lock` files through `make lock`; verify the built registry wheel carries the expanded schema and packaging checks pass (D3; package-versions and locks guidance).
- [x] 1.3 Run registry unit and application-integration suites through their Make targets, then the required functional/precommit hooks including `make check-packaging` and all local suites. Record evidence, check the complete section diff in fresh context, and record the handoff and design-promotion destinations before committing (repository functional-check and implementation obligations).

End-to-end: no existing system scenario selects these three exact names. No new
system scenario is owed for an enum-only validation correction, whose full changed
boundary is covered by authenticated registry application integration. The always
required pipeline and Helm evidence remain regression evidence for ordinary
publication/discovery and deal composition, without claiming they prove these names.

Owed by validation (ci tests.yml): dispatch the permitted tests workflow for the
implemented commit and compare each job with the workflow's current dev baseline,
as `.agents/evidence/ci.md` requires.

### Section 1 evidence and handoff

- The authenticated registry test rejected B300 before the enum correction and
  subsequently passed with all three added names, prior H200 and an unknown-name
  refusal. The packaged schema contains all 42 agreed model names with its
  existing schema identity and aliases.
- The registry wheel and its self-lock are 0.7.1. The implementation review
  found no code or dependency issue and the combined code passed full validation
  at 345cd1867.

## 2. Closeout

The workflow's Closeout parts and this repository's own closeout parts, in order;
this section changes only inert paths and the archive's specification merge.

- [x] 2.1 Comment hygiene: confirm the section's schema/test comments describe current behavior and run `make check-comment-hygiene`; a code correction returns to implementation.
- [x] 2.2 Import placement: confirm only the test imports added by section 1 follow module-level import guidance; a required code correction returns to implementation.
- [x] 2.3 Documentation compliance: reconcile D1–D3 against the proposal's permanent destinations and ensure the registry specification describes schema behavior rather than hardware availability.
- [x] 2.4 Narrative compression: retain final behavior, material evidence and any unproven deployment/physical-delivery boundary in section notes, removing redundant work history.
- [x] 2.5 Roadmap currency: record that this bounded vocabulary correction has no roadmap-goal or gap-map change; do not imply a hardware capability or deployment.
- [x] 2.6 Campaign index currency: update this change's Registry productionization row and archive link, leaving unrelated dependencies unchanged, and run `make check-change-index`.
- [x] 2.7 Packaging: run `make check-packaging` and `make check-architecture-change CHANGE=expand-nvidia-gpu-vocabulary`; resolve every failure, and run `make check-agent-skills` only if agent guidance paths were touched.
- [x] 2.8 End-to-end pipeline evidence: record the latest passing validation's pipeline run and scenarios, its Helm coverage limits and CI comparison; dispatch no new run during closeout and claim no new-model or physical-delivery scenario the evidence did not exercise.
- [x] 2.9 Promotion: complete the design-promotion record. Archive merges D1's scenario into `openspec/specs/registry-discovery/spec.md` under Schema-driven listing validation; D2 and D3 follow existing contracts and need no additional permanent rule or architecture edit.
- [x] 2.10 Guidance placement: record whether any guidance was added and run `make check-guidance`; keep this correction out of unrelated capability guidance.
- [x] 2.11 Documentation citations: run `make check-doc-citations CHANGE=expand-nvidia-gpu-vocabulary`, resolve all citations and validate the active change strictly.
- [x] 2.12 Archival: archive last with `change-workflow openspec archive expand-nvidia-gpu-vocabulary -y`, merging its delta once, and prepare the archived change for closeout review.


### Closeout evidence

- The vocabulary headings describe the current schema. The GPU test uses the
  registry test module's existing module-level imports. Comment, specification
  index, campaign index, guidance and citation checks passed.
- The registry specification owns the accepted-model scenario. The existing
  schema and versioning rules cover the other decisions. No roadmap goal,
  dependency edge, architecture exception or guidance rule changed.
- Packaging and the architecture-change check passed.
- Validation of 345cd1867 passed the full local suite,
  [hosted Tests](https://github.com/arkhai-io/simple-compute-market/actions/runs/46544873868)
  (DEV baseline 46532506361),
  [Compose E2E](https://github.com/arkhai-io/simple-compute-market/actions/runs/46544641879)
  and [hosted Helm](https://github.com/arkhai-io/simple-compute-market/actions/runs/46551094338).
  Helm passed the 14 default-chart scenarios and the payments and mediation
  checks. Signed registry integration tests cover the three new model names.
