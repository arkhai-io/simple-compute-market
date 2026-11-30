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

- Application integration: the new focused test failed before the enum edit on
  B300 publication (HTTP 422), then passed after the edit. The complete registry
  application-integration suite passes: 173 tests. Registry unit suite: 167 passed.
- A parsed-schema comparison confirms exactly 42 agreed models, exactly three
  additions, every old model retained, no duplicates, and all non-enum schema
  values and aliases unchanged. The built registry 0.7.1 wheel contains that schema.
- `make lock` passed; only the registry's own lock entry changed, from 0.7.0 to
  0.7.1. Full required functional/precommit checks passed, including clean
  packaging (83.1 seconds), every default unit/integration suite through
  `make test` (3132.8 seconds), and the workflow/repository closing checks.
- The local receipt describes tree `93d74547ed3c907d58ddf37d4d8b82703d1cc2c4`,
  attempt `20261130T083143.013849Z`; its before/after tree checks passed. Only inert
  completion and promotion notes were edited afterwards. This is not a receipt
  for the resulting commit tree; normal validation assesses that commit separately.
  Default native/external-process skips remain skips; no physical qualification is
  claimed.
- Independent fresh-context diff check against `fbe4f835a` found no unintended
  dependency, shape, ABI, environment or guidance change; full-check evidence was
  explicitly still pending at that check and subsequently passed as recorded above.
  No findings were declined.
- End-to-end coverage and the owed `ci tests.yml` line remain as planned; neither
  pipeline nor Helm is claimed to exercise the three exact added names.

## 2. Closeout

The workflow's Closeout parts and this repository's own closeout parts, in order;
this section changes only inert paths and the archive's specification merge.

- [ ] 2.1 Comment hygiene: confirm the section's schema/test comments describe current behavior and run `make check-comment-hygiene`; a code correction returns to implementation.
- [ ] 2.2 Import placement: confirm only the test imports added by section 1 follow module-level import guidance; a required code correction returns to implementation.
- [ ] 2.3 Documentation compliance: reconcile D1–D3 against the proposal's permanent destinations and ensure the registry specification describes schema behavior rather than hardware availability.
- [ ] 2.4 Narrative compression: retain final behavior, material evidence and any unproven deployment/physical-delivery boundary in section notes, removing redundant work history.
- [ ] 2.5 Roadmap currency: record that this bounded vocabulary correction has no roadmap-goal or gap-map change; do not imply a hardware capability or deployment.
- [ ] 2.6 Campaign index currency: update this change's Registry productionization row and archive link, leaving unrelated dependencies unchanged, and run `make check-change-index`.
- [ ] 2.7 Packaging: run `make check-packaging` and `make check-architecture-change CHANGE=expand-nvidia-gpu-vocabulary`; resolve every failure, and run `make check-agent-skills` only if agent guidance paths were touched.
- [ ] 2.8 End-to-end pipeline evidence: record the latest passing validation's pipeline run and scenarios, its Helm coverage limits and CI comparison; dispatch no new run during closeout and claim no new-model or physical-delivery scenario the evidence did not exercise.
- [ ] 2.9 Promotion: complete the design-promotion record. Archive merges D1's scenario into `openspec/specs/registry-discovery/spec.md` under Schema-driven listing validation; D2 and D3 follow existing contracts and need no additional permanent rule or architecture edit.
- [ ] 2.10 Guidance placement: record whether any guidance was added and run `make check-guidance`; keep this correction out of unrelated capability guidance.
- [ ] 2.11 Documentation citations: run `make check-doc-citations CHANGE=expand-nvidia-gpu-vocabulary`, resolve all citations and validate the active change strictly.
- [ ] 2.12 Archival: archive last with `change-workflow openspec archive expand-nvidia-gpu-vocabulary -y`, merging its delta once, and prepare the archived change for closeout review.
