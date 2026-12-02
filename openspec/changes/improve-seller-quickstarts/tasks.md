# Tasks

## 1. VM seller quickstart

Deliver the independently usable real KVM/Ansible VM procedure and its scoped mock-evidence distinction (D2–D4); edit `docs/seller-quickstart.md` only in this section. Target the existing `## 2. Configure`, `## 4. Prepare your KVM hosts`, `## 5. Bring it up`, `## 6. Preview and publish`, `## Offering on-demand and spot`, and `## Common pitfalls` headings. The related public acceptance is the clean KVM-capable Linux VM walkthrough; qualification may use an already qualified, scheduled, or otherwise approved safe venue under its applicable controls.

- [ ] 1.1 Update `docs/seller-quickstart.md` with the approved-seller prerequisites and credential ownership, real `compose/seller.yml` SSH/Ansible path, introduction-only offer followed by a reserved TEST rental, buyer discovery, and On-demand/Spot follow-ons including billing, buyer stop, and seller preemption; verify every command and endpoint against its CLI help, route, or source and retain the documented host smoke check as a real Ansible ping.
- [ ] 1.2 Document safe staging and targeted retirement in `docs/seller-quickstart.md`: start/restart without eligible capacity, pause and confirm lifecycle status, stage inventory, refresh through `POST /api/v1/admin/capacity/projections/refresh`, confirm the configured site and fresh loaded source generation, check effective terms, preview the intended candidate while paused and confirm no candidate was published, then resume and verify its signed listing; on incomplete, stale, invalid, or unavailable inputs remain paused. Include process-local pause/restart behavior, captured seller/listing IDs, authoritative `market listing show` read-back after authenticated targeted close, and preservation checks for other listings and existing deals. Verify these steps against the documented routes, version/status fields, CLI commands, and listing-close controller; do not imply dry-run pauses loops or reports all settlement terms.
- [ ] 1.3 Independently follow the VM guide from clean preparation through introduction and reserved TEST paths, signed registry read-back, restart, and one targeted close using the supported real KVM/Ansible flow; record step results and venue provenance, or leave live acceptance explicitly open if no already qualified or scheduled venue matches. Keep `PROVISIONING_MODE=mock docker compose -p simple-market-service -f compose.vms.yml -f compose.vms-local.yml up -d` as separately scoped development evidence and verify the guide says it proves mock delivery only, not a real KVM rental. Verify the VM guide's command/source links resolve with `make check-doc-citations CHANGE=improve-seller-quickstarts`.

End-to-end: `e2e_vm_real_provisioning` is the related real-provisioning scenario when run in its protected lane; it is not evidence that the public quickstart rehearsal ran. Existing VM mock-mode evidence remains separately scoped and is not a substitute for that rehearsal.

## 2. Bare-metal seller quickstart

Deliver the independently usable real disposable-host procedure and preserve its external acceptance prerequisite (D2–D4); edit `docs/bare-metal-seller-quickstart.md` only in this section. Target the existing `## Prerequisites`, `## Define the selected site`, `## Prepare service credentials`, `## Configure public bindings`, `## Start and inspect`, `## Release-qualified deal evidence`, and `## Operational rules` headings. Mock provisioning cannot satisfy real-host acceptance; qualification may use an already qualified, scheduled, or otherwise approved safe physical-host venue under its applicable controls.

- [ ] 2.1 Update `docs/bare-metal-seller-quickstart.md` with approved-seller prerequisites and credential ownership, a disposable whole-host SSH target, dedicated provisioning key and pinned host key, `bare_metal` pool requirement, introduction-only offer followed by a reserved TEST rental, buyer discovery, and On-demand/Spot follow-ons including billing, buyer stop, and seller preemption; verify commands and endpoints against the supported CLI and route sources.
- [ ] 2.2 Document safe staging and targeted retirement in `docs/bare-metal-seller-quickstart.md`: start/restart without an enabled `bare_metal_publication` declaration, pause and confirm lifecycle status, stage inventory, step `POST /api/v1/admin/lifecycle/site-projections/run-cycle` while paused, confirm the configured site and fresh loaded source generation, check effective terms, preview the intended candidate while paused and confirm no candidate was published, then resume and verify its signed listing; remain paused on incomplete, stale, invalid, or unavailable inputs. Include process-local pause/restart behavior, buyer access, teardown and access revocation, captured IDs, authoritative `market bare-metal show` read-back after authenticated targeted close, and preservation checks for other listings and existing deals. Verify steps against route/status/version sources and CLI help; do not imply dry-run pauses loops or reports all settlement terms.
- [ ] 2.3 Independently follow the complete guide on a clean operator-owned disposable physical host through introduction and reserved TEST paths, signed registry read-back, buyer SSH access, teardown, access revocation, restart, and one targeted close; reuse an already qualified or scheduled venue only when commands and criteria match. Record results and venue provenance, or leave live acceptance open until the physical host is available; clean preparation and static checks may still be completed. Verify the guide explicitly excludes mock provisioning as acceptance and its command/source links resolve with `make check-doc-citations CHANGE=improve-seller-quickstarts`.

End-to-end: `e2e_bare_metal_deal` is the related real whole-host lifecycle scenario, and `e2e_bare_metal_introduction` covers the introduction path; the standard pipeline does not supply the disposable-host acceptance. Neither a VM nor mock provisioning run proves this guide's host access, teardown, or revocation.

## 3. Cross-guide consistency

Reconcile shared terminology and navigation after both guide slices (D1, D5); edit only `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md` in this section, including the exact headings named in sections 1 and 2.

- [ ] 3.1 Align the two guides' seller/registry/site/payment credential boundaries, safe rerun identity guidance, lifecycle pause and restart semantics, preview limits, signed registry read-back, timeout handling, troubleshooting cases, and targeted-close preservation checks while retaining each guide's distinct host and evidence scope; verify the complete changed-document set with `make check-doc-citations CHANGE=improve-seller-quickstarts` and `change-workflow check index`.

End-to-end: `e2e_vm_real_provisioning`, `e2e_bare_metal_deal`, and `e2e_bare_metal_introduction` are related scenarios described above; they do not exercise the two public walkthroughs as a whole. No existing pipeline scenario is evidence of the guide rehearsals, and no CI workflow is owed for this documentation-only slice.

## 4. Closeout

Complete the workflow closeout parts in their required order, with repository checks after campaign index currency and before promotion; only inert paths, change records, and archive writes are in scope.

### Comment hygiene

- [ ] 4.1 Confirm the change added no code comments requiring cleanup and run `make check-comment-hygiene`; if either check finds change-specific work, return it to implementation rather than editing code at closeout.

### Import placement

- [ ] 4.2 Confirm this docs-only change added or touched no imports.

### Documentation compliance

- [ ] 4.3 Confirm the two guides state current supported procedures, match D1–D4, contain no change-relative or future-state wording, and distinguish preparation from uncompleted live acceptance.

### Narrative compression

- [ ] 4.4 Reduce completed task notes to final guide behavior, material validation evidence, the unresolved or deferred physical-host acceptance prerequisite, and permanent-document destinations; keep design alternatives and review rationale in the change record.

### Roadmap currency

- [ ] 4.5 Reconcile the roadmap goal's current state and gap-to-change mapping for the seller quickstarts; if no roadmap goal or gap is affected, record that disposition in the design-promotion record.

### Campaign index currency

- [ ] 4.6 Update the change's index row and campaign dependency graph to their true post-closeout state, naming the update in the design-promotion record; verify with `make check-change-index`.

### Repository closeout checks

- [ ] 4.7 Run the repository's Packaging checks (`make check-packaging` and `make check-architecture-change CHANGE=improve-seller-quickstarts`) and resolve any change-owned findings before promotion, following the workflow guidance's “Closeout” and `openspec/README.md`, “This repository's closeout parts” and “Packaging”; apply `docs/guidance/repository/packaging-checks.md`, “Checks,” and `docs/guidance/engineering/packaging.md`, “Packaging checks run before a commit.”
- [ ] 4.8 Following `openspec/README.md`, “End-to-end pipeline,” record evidence from the latest passing validation, naming the scenarios and results relevant to this change; if validation did not run the required external VM or disposable-host walkthrough, record that evidence as unrun/open with its cause and do not present mock or standard pipeline evidence as the live guide rehearsal.

### Promotion

- [ ] 4.9 Promote no new system, architecture, or capability requirement: record D1 and D5 as having no permanent destination; confirm D2–D4 are carried under the exact `## 2. Configure`, `## 4. Prepare your KVM hosts`, `## 5. Bring it up`, `## 6. Preview and publish`, and `## Offering on-demand and spot` headings in `docs/seller-quickstart.md`, and the exact `## Prerequisites`, `## Define the selected site`, `## Prepare service credentials`, `## Configure public bindings`, `## Start and inspect`, `## Release-qualified deal evidence`, and `## Operational rules` headings in `docs/bare-metal-seller-quickstart.md`.

### Guidance placement

- [ ] 4.10 Confirm no repository or engineering guidance was added, moved, or rewritten by this change.

### Documentation citations

- [ ] 4.11 Following the workflow guidance's “Closeout” and `openspec/README.md`, “This repository's closeout parts,” run `make check-doc-citations CHANGE=improve-seller-quickstarts` and `change-workflow openspec validate improve-seller-quickstarts --strict`; record that `.openspec.yaml` sets `skip_specs: true`, there are no delta specs, and the change archives with `--skip-specs`.

### Archival

- [ ] 4.12 Archive the change last with `change-workflow openspec archive improve-seller-quickstarts --skip-specs` after all closeout parts pass; preserve the change's review and validation records in the archived directory.
