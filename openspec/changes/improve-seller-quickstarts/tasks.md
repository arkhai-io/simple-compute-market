# Tasks

## 1. VM seller quickstart

Deliver the independently usable real KVM/Ansible VM procedure and its scoped mock-evidence distinction (D2–D4); edit `docs/seller-quickstart.md` only in this section. Target the existing `## 2. Configure`, `## 4. Prepare your KVM hosts`, `## 5. Bring it up`, `## 6. Preview and publish`, `## Offering on-demand and spot`, and `## Common pitfalls` headings. The related public acceptance is the clean KVM-capable Linux VM walkthrough; qualification may use an already qualified, scheduled, or otherwise approved safe venue under its applicable controls.

- [x] 1.1 Update `docs/seller-quickstart.md` with the approved-seller prerequisites and credential ownership, real `compose/seller.yml` SSH/Ansible path, introduction-only offer followed by a reserved TEST rental, buyer discovery, and On-demand/Spot follow-ons including billing, buyer stop, and seller preemption; verify every command and endpoint against its CLI help, route, or source and retain the documented host smoke check as a real Ansible ping. **Note:** the real Ansible path, mock-only command, `pool-override` commands (including required `--site`, `--pool`, and `--mode` arguments), VM introduction command, buyer listing commands, reserved TEST `market buy`, and deal stop commands were checked against source and the buyer/operator guides; the enabled contact profile, priority, per-site contact, and Secret-overlay custody keyset were checked against the capability configuration docs. The mock stack is explicitly scoped to development delivery and its committed identities are not for public networks.
- [x] 1.2 Document safe staging and targeted retirement in `docs/seller-quickstart.md`: start/restart without eligible capacity, pause and confirm lifecycle status, stage inventory, refresh through `POST /api/v1/admin/capacity/projections/refresh`, confirm the configured site and fresh loaded source generation, check effective terms, preview the intended candidate while paused and confirm no candidate was published, then resume and verify its signed listing; on incomplete, stale, invalid, or unavailable inputs remain paused. Include process-local pause/restart behavior, captured seller/listing IDs, authoritative `market listing show` read-back after authenticated targeted close, and preservation checks for other listings and existing deals. Verify these steps against the documented routes, version/status fields, CLI commands, and listing-close controller; do not imply dry-run pauses loops or reports all settlement terms. **Note:** source checks covered lifecycle pause/resume and projection refresh in `domains/vms/storefront/src/market_storefront/controllers/admin_controller.py`, lifecycle fields in `domains/vms/storefront/src/market_storefront/services/system_service.py`, version routes in `kit/site/src/market_site/router.py`, and targeted close/read-back in the controller and buyer CLI. A restart retains existing signed registry records, so the guide compares those by captured ID and only expects an unlisted new candidate to remain absent.
- [ ] 1.3 Independently follow the VM guide from clean preparation through introduction and reserved TEST paths, signed registry read-back, restart, and one targeted close using the supported real KVM/Ansible flow; record step results and venue provenance, or leave live acceptance explicitly open if no already qualified or scheduled venue matches. Keep `PROVISIONING_MODE=mock docker compose -p simple-market-service -f compose.vms.yml -f compose.vms-local.yml up -d` as separately scoped development evidence and verify the guide says it proves mock delivery only, not a real KVM rental. Verify the VM guide's command/source links resolve with `make check-doc-citations CHANGE=improve-seller-quickstarts`. **Note:** all 22 local Markdown links and headings were resolved with a direct filesystem/anchor check; `make check-doc-citations CHANGE=improve-seller-quickstarts` also passed. The public walkthrough is still unrun.

End-to-end: `e2e_vm_real_provisioning` is the related real-provisioning scenario when run in its protected lane; it is not evidence that the public quickstart rehearsal ran. Existing VM mock-mode evidence remains separately scoped and is not a substitute for that rehearsal. Owed by validation: none.

### Section 1 handoff notes

- `e2e_vm_real_provisioning` is related real-provisioning evidence, not a
  rehearsal of this public walkthrough. No live KVM venue was used in this
  section. Task 1.3 remains open until the guide is independently followed on a
  qualified or scheduled KVM venue; keep mock-mode evidence scoped to mock
  delivery only.
- This documentation-only section has no push-only CI evidence obligation.
- The first independent section review found three issues in the frozen draft:
  the override read command lacked required identity flags, introduction
  configuration omitted the enabled/profile/priority/custody details, and the
  restart wording treated existing signed records as expected absent. Those
  points were corrected in the guide; the reviewer is rerunning against the
  refreshed freeze.
- The second independent pass confirmed those repairs and found one remaining
  introduction sequencing gap. The guide now configures contact and custody
  before initial startup, installs the introduction-only override while held
  before first resume, and suppresses newly eligible supply before a
  configuration-changing restart. The same-held sequence remains the next step
  after restart.
- Independent R3 re-verification accepted the section 1 documentation slice.
  The real KVM walkthrough in 1.3 remains open because no qualified or
  scheduled venue has been used.
- A later clean-shell Compose render exposed six required public identity
  fields, two private signer environment-file references, and the missing
  storefront Secret overlay mount in the base seller stack. Section 5 now
  documents those inputs and a local
  read-only overlay for `storefront.secrets.toml`. The inert `config --quiet`
  render parses configuration only; it does not start a container or rehearse
  a host. Tasks 1.3 and 2.3 remain open.
- Reconciled the guide against current `origin/dev` (`e0a8cc3057af287c6e23ec9473e59189f85ee7c5`). The seller Compose file, VM storefront image configuration, and settings schema are unchanged; the updated upstream VM guide's pool-resolved delivery-deadline and site-reclaim wording is carried here. Upstream buyer account-certificate support leaves the documented introduction command unchanged and is described by the buyer quickstart on the current DEV base.
- The first pre-commit attempt picked Anaconda Python 3.10 and failed because
  `tomllib` was unavailable. Rerunning with the workflow tool's Python 3.13
  environment first on `PATH` passed the full pre-commit.

## 2. Bare-metal seller quickstart

Deliver the independently usable real disposable-host procedure and preserve its external acceptance prerequisite (D2–D4); edit `docs/bare-metal-seller-quickstart.md` only in this section. Target the existing `## Prerequisites`, `## Define the selected site`, `## Prepare service credentials`, `## Configure public bindings`, `## Start and inspect`, `## Release-qualified deal evidence`, and `## Operational rules` headings. Mock provisioning cannot satisfy real-host acceptance; qualification may use an already qualified, scheduled, or otherwise approved safe physical-host venue under its applicable controls.

- [x] 2.1 Update `docs/bare-metal-seller-quickstart.md` with approved-seller prerequisites and credential ownership, a disposable whole-host SSH target, dedicated provisioning key and pinned host key, `bare_metal` pool requirement, introduction-only offer followed by a reserved TEST rental, buyer discovery, and On-demand/Spot follow-ons including billing, buyer stop, and seller preemption; verify commands and endpoints against the supported CLI and route sources. **Note:** source verification covers buyer discovery, introduction, reserved `buy`, `delivery`/`end`, seller Spot preemption and payments config/override shape; R4 independent review accepted the command and configuration corrections. Added the optional operator-supplied signed-registry path with the existing local path preserved. Registry response origin/authority/principal must match buyer trust; registry signing material stays with its operator. The external overlay profiles the local registry and resets only the two inherited registry dependency entries. The documented local and external command sequences pass `config --quiet` on Compose v2.24.0 and v5.8.0 without printing resolved settings. Structural graph assertions used only inert synthetic identity values; receipts are under `/tmp/scm427-secret-safe-dec04/` and raw JSON was not emitted. The earlier optional-edge variant also passes both formats on v5.8; reset-only was selected because it removes only those registry edges while preserving the other required health gates. No runtime start was attempted. The actual disposable-host journey remains unrun and open under 2.3.
- [x] 2.2 Document safe staging and targeted retirement in `docs/bare-metal-seller-quickstart.md`: start/restart without an enabled `bare_metal_publication` declaration, pause and confirm lifecycle status, stage inventory, step `POST /api/v1/admin/lifecycle/site-projections/run-cycle` while paused, confirm the configured site and fresh loaded source generation, check effective terms, preview the intended candidate while paused and confirm no candidate was published, then resume and verify its signed listing; remain paused on incomplete, stale, invalid, or unavailable inputs. Include process-local pause/restart behavior, buyer access, teardown and access revocation, captured IDs, authoritative `market bare-metal show` read-back after authenticated targeted close, and preservation checks for other listings and existing deals. Verify steps against route/status/version sources and CLI help; do not imply dry-run pauses loops or reports all settlement terms. **Note:** route/status/version and command mapping was source-checked against bare-metal storefront and buyer sources. `make check-doc-citations CHANGE=improve-seller-quickstarts`, `change-workflow check index`, `change-workflow check tasks improve-seller-quickstarts`, and `git diff --check` pass; R4 review accepted the guide's four corrected findings and all 12 links.
- [ ] 2.3 Independently follow the complete guide on a clean operator-owned disposable physical host through introduction and reserved TEST paths, signed registry read-back, buyer SSH access, teardown, access revocation, restart, and one targeted close; reuse an already qualified or scheduled venue only when commands and criteria match. Record results and venue provenance, or leave live acceptance open until the physical host is available; clean preparation and static checks may still be completed. Verify the guide explicitly excludes mock provisioning as acceptance and its command/source links resolve with `make check-doc-citations CHANGE=improve-seller-quickstarts`.

End-to-end: `e2e_bare_metal_deal` is the related real whole-host lifecycle scenario, and `e2e_bare_metal_introduction` covers the introduction path; the standard pipeline does not supply the disposable-host acceptance. Neither a VM nor mock provisioning run proves this guide's host access, teardown, or revocation.

### Section 2 handoff notes

- The authored procedure and scoped documentation checks do not qualify a
  physical host. No disposable-host rehearsal has been performed; 2.3 remains
  open until a qualified or scheduled operator-owned venue is available.
- The reset-only external-registry overlay was rendered against the exact
  wrapper and documented site bindings on Compose v2.24.0 and v5.8.0. The
  documented `config --quiet` commands emit no resolved configuration. Separate
  `config --format json` graph assertions used only inert synthetic identity
  values and wrote receipts under `/tmp/scm427-secret-safe-dec04/`; raw JSON
  was not emitted. Both graphs contain only
  storefront, provisioning, and Redis; only the required healthy
  Redis-to-provisioning and provisioning-to-storefront edges remain. JSON
  receipts are under `/tmp/scm427-secret-safe-dec04/`. The local control retains all four
  services and the original required registry edges. The inactive-profile-only
  control retains required registry edges while the registry service is
  inactive: v2.24 `config --format json` and `config --quiet` exit zero with
  that graph, while v5.8 rejects both formats. Receipts:
  `/tmp/scm427-doc-negative-v224.json` and
  `/tmp/scm427-doc-negative-v58.err`. The earlier optional-edge graph passes
  both v5.8 formats; its JSON receipt is
  `/tmp/scm427-doc-optional-edge-v58.json`. These are structural render results,
  not startup evidence.
- `e2e_bare_metal_deal` and `e2e_bare_metal_introduction` are related source
  evidence, not a rehearsal of this public guide. Mock provisioning is not a
  bare-metal acceptance substitute.
- Independent R4 review accepted all four reported corrections and the guide's
  12 links. The tested checks were documentation citations, change index,
  task structure, and whitespace only; no live command or rental was run.
- Section 3.1 remains: compare and reconcile shared credential wording, TEST
  configuration and billing language, lifecycle pause/restart semantics,
  preview limits, rerun identity handling, read-back and targeted-close checks.
  Expected domain-specific interfaces remain distinct: VM uses capacity
  projection refresh and `market listing` commands; bare metal uses the
  `site-projections` lifecycle step and `market bare-metal` commands.

## 3. Cross-guide consistency

Reconcile shared terminology and navigation after both guide slices (D1, D5); edit only `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md` in this section, including the exact headings named in sections 1 and 2.

- [x] 3.1 Align the two guides' seller/registry/site/payment credential boundaries, safe rerun identity guidance, lifecycle pause and restart semantics, preview limits, signed registry read-back, timeout handling, troubleshooting cases, and targeted-close preservation checks while retaining each guide's distinct host and evidence scope; verify the complete changed-document set with `make check-doc-citations CHANGE=improve-seller-quickstarts` and `change-workflow check index`.

The implementation review of `7a02af06` identified the storefront CLI context
and bare-metal first-start order. The guides now run the CLI inside its
Compose service and pass host override JSON on standard input. The bare-metal
guide places contact, Arkhai Payments TEST settings, and the Secret overlay
before the first service start. An offline shell check with a stubbed Docker
command passed for the VM and both bare-metal Compose variants. Both
bare-metal TOML examples parsed and the startup order check passed. Native
strict OpenSpec and SCM repository pre-commit checks passed for the guide
edits. These checks used no running storefront. Tasks 1.3 and 2.3 still
require the real rehearsals. The review of `33a7bbb` confirmed the Compose CLI
context and identified one remaining bare-metal startup issue. The TEST recipe
now also removes the public wallet and chain settings and the Secret overlay
wallet input that the runtime refuses without an Alkahest section.

The review of `42726f8` also found an absent and unignored key directory
in the clean VM recipe and an ownership mismatch for non-default
provisioning UIDs. The VM key now lives outside the checkout in a private
directory. Both guides check the mounted key's mode, numeric ownership,
and readability before startup and document the matching-UID build.
A clean scratch checkout reproduced the old key-generation failure and
verified the corrected path and modes. With a cached provisioning image,
network-isolated one-off Compose tests for both services accepted matching
ownership, rejected mismatched ownership, and accepted an aligned
simulated non-default appuser. The build command dry run propagated numeric
UID and GID. The tests neither connected to a host nor started either stack.

End-to-end: `e2e_vm_real_provisioning`, `e2e_bare_metal_deal`, and `e2e_bare_metal_introduction` are related scenarios described above; they do not exercise the two public walkthroughs as a whole. No existing pipeline scenario is evidence of the guide rehearsals, and no CI workflow is owed for this documentation-only slice.

### Section 3 handoff notes

- Independent review of the exact frozen four-file source passed with no findings
  (review receipt SHA-256 `cf621de822c55dc16e2660ba49a3cd755c52e3122662ec6f061e70f1c29ebda8`).
  It accepted the cross-guide consistency and additive VM prerequisite correction
  without replacing the distinct VM/KVM and physical-host procedures.
- `make check-doc-citations CHANGE=improve-seller-quickstarts`,
  `change-workflow check index`, `change-workflow check tasks
  improve-seller-quickstarts`, `change-workflow check round-view`, and
  `git diff --check` passed on the frozen source. No functional tests or live
  seller rehearsal were run for this documentation-only task.
- The end-to-end scenarios named above are related evidence, not full guide
  rehearsals. Tasks 1.3 and 2.3 remain unchecked and open; neither the real KVM
  walkthrough nor the disposable physical-host walkthrough was performed.
- This documentation-only section creates no push-only CI evidence
  obligation.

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
