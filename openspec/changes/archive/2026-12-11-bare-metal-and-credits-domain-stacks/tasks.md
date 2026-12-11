# Implementation Tasks

*Archived 2026-12-11 as delivered in part; `proposal.md`'s note gives the whole account.
Every box open at the archive carries a dated disposition below. A box is ticked in this
pass only where the task itself was done; a task another change carried out stays open
and names that change, and no validation or closeout box is ticked, since this pass ran
no suite and no closeout part.*

## 1. Generalize the e2e fixtures

- [x] 1.1 Re-verify that no e2e file references bare metal or API credits, and inventory
      the VM assumptions in shared fixtures and helpers.
- [x] 1.2 Generalize fixtures and helpers away from VM-specific listing shape,
      provisioning, and teardown assumptions.
- [x] 1.3 Keep scenarios thin. Copying the VM scenarios and editing them per domain
      reproduces, one layer up, exactly the duplication this goal removes.

## 2. Recompose API credits

The three extraction changes record the API-credit copies they removed; 2.1 and 2.2
confirm nothing remains rather than repeat that work.


- [ ] 2.1 Remove every remaining local implementation of a concern the kit extractions
      own, so the domain is configuration and codecs over kit.
      *2026-12-11:* done elsewhere. `kit-storefront-composition-seam`,
      `kit-owned-negotiation-runtime` and `kit-owned-capacity-and-publication` each
      removed the API-credit copy of what they extracted; this change found nothing left
      to remove and removed nothing.
- [x] 2.2 Confirm no extracted concern retains an API-credits copy. The domain already
      completes deals with its own implementations, so a passing scenario is not evidence
      of recomposition.
      *2026-12-11:* confirmed by reading, for every concern extracted so far. Under
      `domains/apicredits/storefront/src/apicredits_storefront/`, negotiation is
      `negotiation_runtime.py` over `market_negotiation_runtime`; capacity and
      publication are `capacity_client.py` and `publication_service.py` in its `services`
      package, hooks over `market_capacity_publication`; settlement and the loop controller come
      from `market_settlement_runtime` and `market_storefront_kit` (`server.py`,
      `lifecycle_steps.py`). What remains local is not a copy of an extracted concern and
      is recorded as open gaps in `docs/development/ROADMAP.md`, Goal 4, and in the change
      index: the listing lifecycle, the shell, authentication and persistence, which three
      open changes extract; an unknown-mechanism predicate of its own; and the module
      getter section 4a's note describes.
- [x] 2.3 Add the API-credits end-to-end deal path.
- [x] 2.4 Sequenced first deliberately: there is a working implementation to compare
      against, so a failure here is a recomposition defect rather than an unknown.

## 3. Bare-metal deployable stack

- [x] 3.1 Add the stack definition, following the topology conventions
      `domains/vms/compose.yml` and `domains/apicredits/compose.yml` already use.
      Delivered: `domains/bare_metal/compose.yml`, `compose.bare-metal.yml`, and
      `compose.bare-metal-local.yml` with `dev-env/bare-metal/`, standing up the
      bare-metal end-to-end lane.
- [ ] 3.2 Write it so the deployment shape can change — standalone service or a second
      contract inside a shared storefront process — without rewriting the scenarios.
      *2026-12-11:* moot. The shape is settled: `unify-vm-and-bare-metal-storefronts` makes
      bare metal a registration of the one compute storefront and removes this stack's
      storefront program. `deployment-state`'s "Deployable stack per market domain"
      states the rule in its scenario "A domain's deployment topology changes".
- [x] 3.3 Update `docs/bare-metal-seller-quickstart.md` with standing the stack up.
      *2026-12-11:* done on 2026-08-15 with the stack: the quickstart's "Build the images",
      "Start and inspect" and "Release-qualified deal evidence".
      `unify-vm-and-bare-metal-storefronts` rewrites the file for the one compute
      storefront.
- [ ] 3.4 Confirm the Helm render tests (`helm/charts/bare-metal-storefront/tests/`)
      prove VM-only, bare-metal-only, and combined seller profiles contain no waits or
      references to disabled storefront roles, and add the missing profile if one is.
      *2026-12-11:* done elsewhere, then moot. `share-site-projection-state` added the
      two-release topology's tests in `helm/tests/test_release_topology.py`:
      `test_release_two_runs_only_its_storefront_and_provisioning_service` (bare metal
      alone), `test_release_one_runs_bob_on_its_own_provisioning_service` (VM alone), and
      `test_one_release_running_both_storefronts_on_its_provisioning_service_is_refused`,
      so a combined profile is refused, not rendered. The chart's
      `test_no_release_waits_on_a_dependency_and_the_pod_has_a_startup_probe` holds the
      waits (`deployment-state`'s "A deployment does not wait on a service's
      dependencies"). The chart is removed by `unify-vm-and-bare-metal-storefronts`.
- [ ] 3.5 Add operator configuration examples exposing separately composed VM and
      bare-metal roles through explicit URLs or gateway paths without sharing writable
      state.
      *2026-12-11:* done elsewhere, then moot: `helm/bare-metal-release-values.yaml` (the
      second release of the two-release topology),
      `helm/charts/bare-metal-storefront/examples/production-values.yaml`, and
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Release topology". They go with the
      chart.

## 4. Bare-metal deal path

The static task 4.1 scenario consumes only the accepted `market bare-metal`
public command contract. Its live execution remains blocked on the installed
buyer contribution, sibling storefront's authenticated result/access/teardown
endpoints, selected-site authority, credentials, and real access target.

*2026-12-11:* the first paragraph above no longer holds. The installed buyer contribution and
the storefront's authenticated result, access and end routes exist; what the scenario
waits on is a real host, its credentials and its configuration, without which it skips.

The end-to-end pipeline runs only in GitHub Actions, with no live host inventory, so
the 4.1 scenario cannot run there. The bare-metal deal path that runs on every pipeline
run — mock-provisioned, on the bare-metal lane — is owned by
`bare-metal-mock-provisioned-deal`; 4.1 remains the real-host evidence the protected
lane needs.


- [x] 4.1 Add the end-to-end scenario: discovery, negotiation, settlement, delivery,
      teardown.
- [ ] 4.2 Treat defects this surfaces in bare metal's own behavior as bare-metal
      findings, recorded against its owning change rather than absorbed here.
      *2026-12-11:* a rule for 4.1's findings, not a task. This change recorded none.
- [x] 4.3 Decide and record whether bare-metal teardown semantics differ from VM's, since
      whole-machine release is not VM destruction.

## 4a. Bare metal on the kit

`design.md`'s Context names the files that reimplement what the kit owns.

Composing bare metal onto the kit negotiation runtime moved to
`bare-metal-mock-provisioned-deal` on 2026-10-01, because its pipeline deal needs
multi-round negotiation and force-accept for parity with VM's. Moving the bare-metal
routes onto shared routes and reducing its runtime and server (4a.3 to 4a.6) moved to
`unify-vm-and-bare-metal-storefronts` on 2026-11-27: one compute storefront serves bare
metal, and bare metal's own routes, runtime and server are deleted there, directly if
that change lands first and after `kit-owned-storefront-shell` has composed them onto
the kit's routes if it lands second. Nothing of this section remains here.

Noted 2026-11-27, for Section 2 and for `unify-vm-and-bare-metal-storefronts`, which
took 4a.3 and 4a.5: the bare-metal and API-credits
storefronts still resolve their domain contract through a module getter,
`get_market_domain_contract()` in each one's `domain_runtime.py`. Bare metal's
`build_runtime_from_configuration` (`runtime.py`) and `SQLiteClient` (`sqlite_client.py`)
fall back to it when given no contract, and API credits' `ListingService.publish_from_quota`
(`services/listing_service.py`) calls it on each request. The VM storefront has no such
getter and builds its contract in one place, which
`test_vm_storefront_constructs_contract_only_in_domain_contribution` holds.

*2026-12-11:* still true of both. Bare metal's two fallbacks are
`unify-vm-and-bare-metal-storefronts`'s, which deletes them (its D11). The API-credit
`ListingService` reads the getter in three places
(`domains/apicredits/storefront/src/apicredits_storefront/services/listing_service.py`);
no other change's documents named that half, and it is `kit-owned-storefront-shell`'s
from this archive, whose proposal states it.

- [x] 4a.1 **Migrated** to `bare-metal-mock-provisioned-deal`. Re-verify that `negotiation_service.py`, `negotiation.py`, the
      `/api/v1/negotiate/*` and listing routes in `api.py`, and their thread
      persistence in `sqlite_client.py` are still domain-local copies, and that no
      module in `domains/bare_metal` imports `market_negotiation_runtime`.
- [x] 4a.2 **Migrated** to `bare-metal-mock-provisioned-deal`. Implement bare metal's `NegotiationDomainHooks` for the kit runtime:
      `validate_opening` decoding the closed `bare_metal.v1` demand (positive
      duration, one listed access method, one `ssh-ed25519` public key; refuse
      `access_ref`, private material, and any seller-owned routing or resource field),
      physical selection and exact settlement-option validation as `evaluate_round`
      inputs, `agreement_terms` binding the trusted listing's immutable resource and
      commercial values to the original demand, `build_artifacts` producing the
      accepted obligation the settlement runtime already consumes, and `place_hold`
      as today's hold placement.
- [x] 4a.3 **Migrated** to `unify-vm-and-bare-metal-storefronts`. Route bare-metal negotiation through the shared shell's negotiate routes
      with the contribution registered, and delete the bare-metal negotiate routes in
      `api.py`. No compatibility endpoint may select by URL, payload kind, app
      instance, or module getter. Amended 2026-10-01: serving the existing routes over
      the kit runtime and deleting the parallel service, hook class, and thread
      persistence moved to `bare-metal-mock-provisioned-deal`; this task is the move
      onto the shell's routes.
- [x] 4a.4 **Migrated** to `unify-vm-and-bare-metal-storefronts`. Serve bare-metal listings through the shared shell's listing routes from
      the common binding, and delete the domain-local listing routes.
- [x] 4a.5 **Migrated** to `unify-vm-and-bare-metal-storefronts`. Reduce what remains of `runtime.py` and `server.py` to contribution
      adapters over `StorefrontAppConfig`; record in `design.md` anything that cannot
      reduce and why.
- [x] 4a.6 **Migrated** to `unify-vm-and-bare-metal-storefronts`. Focused tests: the bare-metal e2e lane's negotiation stages pass unchanged
      through the shared routes. Amended 2026-10-01: the conformance matrix under the
      bare-metal contract, opening refusal for each forbidden demand field, and terms
      mismatch refusal moved with 4a.2 to `bare-metal-mock-provisioned-deal`.

## 4b. Bare-metal buyer requirements (verification)

Each task verifies one requirement against the delivered packages and has a delta
in `specs/`; `design.md`'s "Requirement ownership" says why these are here.

- [ ] 4b.1 **Opening carries only buyer-owned demand.** Verified by the refusal
      tests migrated with 4a.2 to `bare-metal-mock-provisioned-deal` and one e2e stage proposing an `access_ref`; both parties derive identical
      terms for a valid SSH demand. (`negotiation-protocol` delta.)
      *2026-12-11:* done elsewhere, by `bare-metal-mock-provisioned-deal`: the provision
      envelope is closed (`domains/bare_metal/src/arkhai_bare_metal/provision_terms.py`)
      and the seller refuses an unlisted access method, a buyer `access_ref` and a missing
      key (`bare_metal_admission_refusal`, with
      `test_policy_rejects_invalid_physical_request`). The end-to-end stage proposing an
      `access_ref` was never written and is not owed: the refusal is proven where it is
      made. The delta is not promoted.
- [ ] 4b.2 **Resume is transcript-exact.** A buyer run interrupted after the seller's
      round resumes against the recorded thread when the registry listing has changed,
      and does not adopt the changed listing. (`negotiation-protocol` delta.)
      *2026-12-11:* dropped, as never built. No `market bare-metal` command resumes an
      interrupted negotiation: `buy --from` re-enters a committed deal's watchdog only.
      What recovery of a committed run does hold is that a changed registry authority,
      publisher or storefront is refused (`_recovered_deal` in
      `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/cli.py`).
- [ ] 4b.3 **Clean wheel.** Install the staged core buyer, bare-metal domain, kit, and
      bare-metal buyer wheels into a clean environment: entry-point discovery registers
      `bare_metal.v1`, the namespace imports, and no undeclared source-checkout
      dependency exists; uninstall the buyer wheel and confirm the namespace disappears
      while other domains start. (`deployment-state` delta.)
      *2026-12-11:* done elsewhere, for every buyer domain: the buyer wheel is a release
      target (`dist-bare-metal-buyer` in `domains/Makefile`) bundled into the release
      binary, which
      `test_this_repository_bundles_its_three_buyer_domains_into_the_core_buyer_cli`
      holds (`deployment-state`'s "The release binary is the buyer CLI with every declared
      buyer domain" and "Installable package boundaries"). No test uninstalls the wheel;
      that check was never run and is not handed on. The delta is not promoted.
- [ ] 4b.4 **No invented seller topology.** The installed buyer configured with remote
      registry/storefront authorities and trust pins completes discovery, negotiation,
      settlement, status, access, and teardown through public authenticated APIs, with
      no compose-only hostname, co-located database, provisioning socket, or bypass
      profile in reach. (`deployment-state` delta.)
      *2026-12-11:* done elsewhere, in the lane and in qualification, not by this change.
      The bare-metal lane buys and ends through the installed `market bare-metal buy` and
      `end` over the storefront's public routes (`test-compatibility`'s "A configured
      bare-metal payment purchase is qualified end to end"), and the real-provisioning
      qualification scenario does the same against a real host
      (`e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_qualification.py`).
- [ ] 4b.5 **Package boundary.** Runtime and type-only import analysis of the built
      buyer wheel reaches no seller, site, fulfillment/provisioning implementation,
      sibling buyer, provider SDK, e2e helper, or test package; a missing accepted
      client surface fails with a prerequisite-version error rather than a local
      transport. (`test-compatibility` delta.)
      *2026-12-11:* superseded by the general check: `make check-architecture` holds every
      project's layer and scope (`docs/guidance/repository/package-layers.md`), and the
      buyer's declared dependencies name no storefront or provisioning implementation
      (`domains/bare_metal/buyer/pyproject.toml`). No suite of the buyer's own was written.
      The delta is not promoted.

Tasks 4b.6–4b.9 were migrated on 2026-10-01 from `bare-metal-mock-provisioned-deal`
(its former 3.1–3.4), with their `buyer-orchestration` delta: they are properties of the
`market bare-metal` command, which that change's typed-client scenario cannot observe.
Its scenario proves the storefront half of 4b.9.

- [ ] 4b.6 **Demand is exact and buyer-bounded.** `market bare-metal buy` with a
      private key, an `access_ref`, or any site/pool/resource/host/executor/price/
      deadline override fails before negotiation and records no run event; a valid
      demand emits the canonical `bare_metal.v1` envelope with no seller-owned field.
      The real-host scenario's forbidden-flag list is the starting point.
      (`buyer-orchestration` delta.)
      *2026-12-11:* part built, part owed. Built: `buy` takes no site, pool, resource, host,
      executor, price or deadline option, and the envelope is closed; its kind is
      `bare_metal.v2`, version 1 (`bare_metal.v1` is the domain's identity). Owed, by
      `buyers-use-the-storefront-client`: the key is checked only as non-empty, so
      private-key material given to `--ssh-public-key` reaches the seller, and the run is
      started before the demand is validated, so an invalid demand leaves a run recorded.
      The rule owed is one buyer-side rule for both compute buyers, since the VM buyer
      checks no more (`resolve_ssh_public_key` in
      `domains/vms/buyer/src/arkhai_vms_buyer/common.py`), with no change to the envelope.
      The delta is not promoted.
- [ ] 4b.7 **A provisioning route offered to the buyer is refused.** A listing,
      response, configuration value, or argument attempting to make a provisioning
      URL, site credential, provider identifier, or direct executor operation
      authoritative is rejected; the buyer uses only the recorded storefront authority.
      (`buyer-orchestration` delta.)
      *2026-12-11:* holds by construction, with no test named for it and none added here. The
      command has no such argument, its configuration is closed
      (`test_config_is_secret_free_and_strict`), and recovery reaches only the run's
      recorded storefront, refusing a listing whose registry authority, publisher or
      storefront has changed. Nothing is handed on.
- [ ] 4b.8 **Result and evidence decode strictly.** Public result/evidence carrying a
      password, bearer token, private key, connection endpoint, raw executor result,
      provider field, or unrecognized property is rejected and never displayed,
      persisted, or captured in a diagnostic; access data returned without a valid
      response proof from the recorded storefront is rejected and not cached.
      (`buyer-orchestration` delta.)
      *2026-12-11:* owed, by `buyers-use-the-storefront-client`. The buyer verifies the
      response proof against the recorded storefront's principals
      (`domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/fulfillment.py`) and then
      prints the `result` and `access` bodies as received: nothing decodes them against a
      closed model. The delta is not promoted.
- [ ] 4b.9 **Teardown is authenticated and idempotent.** Repeating `teardown --from`
      after a lost response resumes or returns the same operation with no second
      physical teardown; status distinguishes requested, running, complete,
      failed/operator-action, and lease-already-expired; a run principal that does not
      authorize the agreement's teardown is refused and not retried elsewhere. The
      command's current options and subcommands differ from the real-host scenario's
      invocations (`--from`, `teardown request`/`status`); reconcile the two first.
      (`buyer-orchestration` delta.) Amended 2026-10-27: the scenario's `result` and
      `access` calls pass `--from … --json` too, where the commands take `--run-id`, and
      `teardown` is one command, not a group; reconcile every call
      (`unbacked-bare-metal-listings` pre-closeout review 176 F3).
      *2026-12-11:* superseded and done elsewhere. `spot-deals-through-arkhai-payments` made
      the verb `end`, registered from the shared buyer half, with `teardown` its
      deprecated alias (`buyer-orchestration`'s "Compute buyers end delivery through the
      canonical lifecycle client"), and `repair-compute-purchase-recovery` reconciled the
      scenario's calls (`e2e-tests/tests/e2e/roles/helpers/bare_metal_access.py`, held by
      `e2e-tests/tests/unit/test_bare_metal_deal_commands.py`). The storefront half is
      `test-compatibility`'s "A deployable domain's deal runs on every end-to-end run",
      scenario "Buyer teardown is repeated". The delta, which names
      `teardown --from <run_id>` and a status vocabulary the command does not print, is
      not promoted.
- [ ] 4b.10 **`buy` and `request-introduction` share one run shape.** Both commands
      repeat the listing read, the advertised option's match, and the run's start, which
      is how they came to carry the same three defects (`unbacked-bare-metal-listings`
      22.7): no advertised option passed to the negotiation, the publisher principals
      recorded as a bare list, and no provision-terms decoder. Give the two commands one
      helper for that shape so a fix reaches both, proven by the commands' existing
      storefront-level tests and by 4b.9's reconciled real-host scenario. Added 2026-10-27
      from `unbacked-bare-metal-listings` pre-closeout review 176 F3.
      *2026-12-11:* owed, by `buyers-use-the-storefront-client`. The three defects are fixed
      in both commands; the listing read, the option match and the run's start are still
      written twice (`buy_bare_metal` and `request_introduction` in
      `domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/cli.py`).

## 5. Validation

External gate: tasks 5.1-5.2 require running API-credit and bare-metal seller
stacks, role-scoped credentials, the selected site/provisioning authority, and a
real whole-host access target. Static scenario/configuration work is not live-deal
evidence. Task 5.3 is intentionally unrun in this delegated lane.

*2026-12-11:* none of this section was run for this change, and this pass ran no suite.


- [ ] 5.1 Run both new end-to-end paths against a live service stack. For bare metal,
      the mock-provisioned deal from `bare-metal-mock-provisioned-deal` is the path that
      runs in the pipeline; real access and revocation remain the protected lane's.
      This repository has
      previously recorded e2e work validated only statically because no stack was
      available; treat a live run as an explicit gate, not a formality.
      *2026-12-11:* never run by this change. The API-credit deal and the mock-provisioned
      bare-metal deal run in their lanes on every pipeline run, nightly and on demand
      (`.github/workflows/e2e.yml`); the change index records passing runs of all three
      lanes under other changes' validations. `e2e_bare_metal_deal` is in no lane, and a
      real-host run is made by the deployment for a release candidate.
- [ ] 5.2 Confirm the goal's completion test: each domain runs a full deal through a
      composed storefront with no domain-local copy of an extracted concern.
      *2026-12-11:* not confirmed as written, and the test has changed: it names API credits
      and the compute storefront (`docs/development/ROADMAP.md`, Goal 4). API credits
      meets it for every concern extracted so far (2.2). The compute storefront's half is
      `unify-vm-and-bare-metal-storefronts`'s and the open extractions'.
- [ ] 5.3 Run `openspec validate --all --strict` against the baseline current at
      implementation time.
      *2026-12-11:* never run for this change. In this pass
      `change-workflow openspec validate bare-metal-and-credits-domain-stacks --strict`
      reports the change valid, and notes that an archive would refuse two of its deltas
      because their requirements already exist; see 6.11.
- [ ] 5.4 Run the bare-metal domain, publication, storefront unit/integration, shared
      core storefront, compute contract, and site capacity suites, and rebuild the
      affected wheels/images with packaging, import-boundary, and migration checks.
      *2026-12-11:* never run for this change.
- [ ] 5.5 **Comment hygiene and import placement, before the pre-closeout review.** Run
      `make check-comment-hygiene` and read the comments this change added for any that
      narrate the review or migration that introduced them; move each import the change
      added to module level unless a verified circular import or a recorded lazy-load
      reason keeps it local. Closeout only confirms both.
      *2026-12-11:* never run for this change.

## 6. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

*2026-12-11:* no closeout part was run. The change was archived in a documentation pass, outside
the workflow's closeout steps and with no closeout review; each part below says what
stands in its place, if anything.

- [ ] 6.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added for any that narrate the review or migration that
      introduced them. Do not edit code here: anything to rewrite returns the change to
      implementation.
      *2026-12-11:* never run.
- [ ] 6.2 **Import placement — confirm.** Check the imports this change added for any
      still local without a recorded reason. One that should move returns the change to
      implementation.
      *2026-12-11:* never run.
- [ ] 6.3 **Documentation compliance.** Re-check this change's accepted decisions
      against `openspec/README.md`'s placement rules, and the permanent documents
      against the code they describe: the per-domain deal path in
      `test-compatibility`, the stack requirement in `deployment-state`, and
      `docs/guidance/repository/deal-scenarios.md`'s statement of what an end-to-end
      deal path proves.
      *2026-12-11:* not run as a part. The archiving pass read the two permanent
      requirements against the deltas and the code and changed neither.
- [ ] 6.4 **Narrative compression.** Compress completed-task notes to final behavior,
      material validation evidence (including whether the live run happened),
      unresolved or deferred work, and permanent-documentation destinations, moving
      durable rationale into `design.md` first.
      *2026-12-11:* never run. The task notes are kept as written, with dated dispositions.
- [ ] 6.5 **Roadmap currency.** Update the affected goal's current state and gap
      mapping in `docs/development/ROADMAP.md`, or record that no goal is affected.
      Here Goal 4's current-state description; if every gap is closed, remove the
      goal, since its durable result belongs in the specs and `ARCHITECTURE.md`.
      *2026-12-11:* not run as a part. Goal 4's gap table holds no row for this change and
      its current state already describes the three composed storefronts; the archiving
      pass adds one sentence to it, that API credits runs a complete deal in a lane of its
      own on every pipeline run.
- [ ] 6.6 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
      *2026-12-11:* not run as a part. The archiving pass rewrites the row as archived,
      marks the change archived in both campaign graphs, and hands each remaining piece
      on by name in the rows of the changes that take it.
- [ ] 6.7 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation).
      *2026-12-11:* never run. The archiving pass changed only documents.
- [ ] 6.8 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun.
      *2026-12-11:* no validation of this change exists, so no run is recorded for it. The
      scenarios it added that a lane selects are `e2e_credits_deal`'s, in the API-credit
      lane.
- [ ] 6.9 **Promotion.** Write the permanent documents this change owes —
      `docs/guidance/repository/deal-scenarios.md` (what an end-to-end deal path
      proves) — and
      complete the design-promotion record below. A `spec.md` the deltas cover — here
      `test-compatibility`, `deployment-state`, `negotiation-protocol`, and
      `buyer-orchestration` — is written by the archive in 6.11, not by hand; the
      record names it all the same.
      *2026-12-11:* not run as a part, and the archive writes no `spec.md`. Promotion was
      made by hand on 2026-08-15 for "Per-domain end-to-end deal path" and "Deployable
      stack per market domain", and for what an end-to-end deal path proves, which is now
      in `docs/guidance/repository/deal-scenarios.md`. Nothing else is promoted; the
      record below says so row by row.
- [ ] 6.10 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=bare-metal-and-credits-domain-stacks` and resolve
      every match, then `openspec validate bare-metal-and-credits-domain-stacks --strict`.
      *2026-12-11:* not run as a part. In this pass the workflow's citation check, run
      for the change against the development branch, reports no unresolved citation in
      this directory, and strict validation is as 5.3 records.
- [x] 6.11 **Archival.** Last, once every other part is checked: `openspec archive
      bare-metal-and-credits-domain-stacks -y` merges the deltas into `openspec/specs/`
      and moves the change under `openspec/changes/archive/`; point the index row at the
      archived directory, and run `openspec validate --specs --strict`.
      *2026-12-11:* done, in another form and with the parts above unrun:
      `change-workflow openspec archive bare-metal-and-credits-domain-stacks -y
      --skip-specs`, so no delta is merged. The archive changed nothing under
      `openspec/specs/`, and `change-workflow openspec validate --specs --strict` then
      passed, 31 of 31; the index row points at this directory. An archive
      that merged them would be refused for "Deployable stack per market domain" and
      "Per-domain end-to-end deal path", which exist, and would add six bare-metal buyer
      requirements that were drafts never settled in a design session (`proposal.md`'s
      note). The delta files stay in the directory as the record.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| An end-to-end deal path is proven per domain, exercising shared fixtures rather than copied scenarios | `openspec/specs/test-compatibility/spec.md` — "Per-domain end-to-end deal path" |
| Every domain intended for deployment has a stack definition | `openspec/specs/deployment-state/spec.md` — "Deployable stack per market domain" |
| What an end-to-end deal path proves | `docs/guidance/repository/deal-scenarios.md` |
| Why API credits is recomposed rather than merely made to pass, and why fixtures generalize instead of scenarios copying | This change's `design.md` |
| A bare-metal opening carries only buyer-owned demand; resume is transcript-exact | `openspec/specs/negotiation-protocol/spec.md` — "Bare-metal negotiation preserves demand and authority ownership" |
| The bare-metal buyer ships as a clean wheel and addresses independently configured authorities | `openspec/specs/deployment-state/spec.md` — "Bare-metal buyer ships as a clean wheel contribution" |
| The bare-metal buyer wheel's dependencies point downward and across public clients only | `openspec/specs/test-compatibility/spec.md` — "Bare-metal buyer dependencies point downward" |
| Composing bare metal onto the kit is composition, not extraction; how bare-metal requirements are split with the mock-provisioned deal | This change's `design.md` |

*2026-12-11:* the first three rows are where they say, the two requirements in fuller text than
the deltas. The three rows naming "Bare-metal negotiation preserves demand and authority
ownership", "Bare-metal buyer ships as a clean wheel contribution" and "Bare-metal buyer
dependencies point downward" name requirements that were never promoted and are not in
the permanent specifications; nor are `buyer-orchestration`'s three.

Archived 2026-12-11 as delivered in part, with `--skip-specs`, in a documentation pass
outside the workflow's closeout steps, with no closeout review and no suite run. Sections
1 and 3 and tasks 2.3 and 4.1 are this change's own work of 2026-08-15. Sections 2 and 4a
and most of 4b were carried out by other changes, which the lines above name. What stays
owed is 4b.6's unbuilt half, 4b.8 and 4b.10, with `buyers-use-the-storefront-client`,
and the API-credit module getter, with `kit-owned-storefront-shell`; 4b.2 is dropped as
never built; sections 5 and 6 were never run, but for the archive itself (6.11).
