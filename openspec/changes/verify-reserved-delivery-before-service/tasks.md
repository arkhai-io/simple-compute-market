# Tasks

Every section's verification ends with the repository's functional checks, which
`change-workflow run pre-commit verify-reserved-delivery-before-service --base dev` runs
before a commit that changes a path outside the inert paths (`make validate-local`:
the wheelhouse cleared, `make check-packaging` — each changed package's version bumped,
its lock current — and every suite). "The functional checks" below names them. Where a
section edits code that an open pull request also touches, the design's "Implementation
cadence" governs: keep that request's contract, integrate none of its draft, and record
in the section's notes what was checked against it.

## 1. Documentation citations admit a change's declared new paths

A repository correction outside the change's scope, which the cadence opens with
(design, "Implementation cadence", round 1; design review 48, the coordinator's point
C2). `make check-doc-citations` accepts, in an unarchived change's own documents, a path
the change declares under `## New paths`, as `make check-citations` already does, so
this change's `openspec/specs/compute-delivery/configuration.md` stops failing the
pre-commit checks before its first validation. Touches `scripts/check_doc_citations.py`
and `scripts/tests/test_check_doc_citations.py`.

- [x] 1.1 Make `scripts/check_doc_citations.py` admit, only in the documents of a change
      that is not archived, a cited path at or beneath a path that change's own
      `proposal.md` declares under `## New paths`, reading the declaration as
      `scripts/check_citations.py`'s `declared_paths` does. A permanent document and an
      archived change stay strict, and nothing else is admitted. Verify with
      `make check-doc-citations CHANGE=verify-reserved-delivery-before-service`, which
      no longer reports `openspec/specs/compute-delivery/configuration.md`.
      Done: `declared_paths(change_directory)` reads the change's own proposal through
      `scripts/new_paths.py`'s `listed_paths`, which `scripts/check_citations.py`'s
      `declared_paths` now reads through too, so both checks parse `## New paths`
      alike. `unresolvable` admits a declared path only for a document inside an
      unarchived change's own directory, in the scoped and the repository-wide views.
      The scoped check passes (10 documents), and the repository-wide one (442).
      `check_citations.py` admits any unarchived change's declarations in any change's
      documents and the change index; this check admits only the change's own, as
      this task asks, so "as `check_citations.py` already does" holds of the reading,
      not of the scope.
- [x] 1.2 Extend `scripts/tests/test_check_doc_citations.py` (unit) with three cases:
      a declared new path cited in its change's own documents is admitted; the same
      path cited from a permanent document is refused; and an undeclared missing path
      cited in the change's documents is refused. Add a fourth: a declared path cited
      from an archived change is refused.
      Done, unit, 16 passed (`make test-release-tooling TESTS=…`). The
      permanent-document case also shows another change's documents refusing the
      path; the undeclared case also shows a bullet outside `## New paths` admits
      nothing. `test-before` at `47fd5512`: all four new cases fail there, each with
      `AttributeError` on `checker.PROPOSAL`, which only this section adds, so it
      shows the cases depend on the new reader and no more; the twelve earlier cases
      pass there.
- [x] 1.3 Verification point: `scripts/tests/test_check_doc_citations.py` passes, and
      `make check-repository CHANGE=verify-reserved-delivery-before-service CHANGE_BASE=dev`
      reports no documentation-citation failure. The functional checks pass.
      End-to-end: none exercises a repository check; none owed.
      Done: no documentation-citation failure. Outside the plan, four findings:
      - The workflow's `check task-references` and `make check-comment-hygiene` both
        refuse a change document's file name written in code, and the first admits
        no exemption but turning it off in `.agents/workflow.toml`. The script
        therefore spells the proposal's name from its OpenSpec artifact,
        `PROPOSAL = f"{PROPOSAL_ARTIFACT}.md"`, its comment saying why, and the tests
        name it through `checker.PROPOSAL`; both checks pass, and
        `scripts/check_comment_hygiene.py`'s docstring says this script reads the
        proposal too. The fresh-context check judged the spelling a way around the
        checks; the alternative is the owner turning `defaults.task-references` off
        and the literal name joining `HISTORY_EXEMPT_FILES`, the owner's call.
      - `openspec/specs/market-change-workflow/README.md`, "The closing checks", now
        states the admission, in the documentation-citations row and paragraph.
      - `make test` stops at `test-deployment-packaging` here: `helm` is not
        installed in this environment (`make -C helm test-render`, exit 127), so the
        suites after it in `make test` did not run in `make validate-local`. Every
        suite before it passed (attempt `20261219T004915.999897Z` under
        `.snapshot/evidence/aeadfcf947f3…/local/`), the scripts' suite among them
        (1544 passed, 5 skipped), and the suites after it were run on their own with
        `make -k` (`test-frp-grant-admission` through `test-account-lane-double`).
        Helm's render tests did not run in this session.
      - `make check-citations` fails in this checkout with
        `scripts/check_citations.py: 1: Syntax error`: the `Makefile`'s
        `CHANGE_WORKFLOW_PYTHON` reads the interpreter from `change-workflow`'s first
        line, which the installed 0.2.0 build makes a `/bin/sh` trampoline. The fix,
        preferring the `python` beside the resolved command, is a `Makefile` edit
        this session's sandbox refused; it is left for the owner. With
        `CHANGE_WORKFLOW_PYTHON` naming the engine's `bin/python` on the command line,
        `make check-repository` passes all eight checks; the pre-commit hook's own run
        of it fails on that check alone, the variable not reaching it. Recorded as an
        unowned row of the change index, "Unowned work with no campaign".

      The fresh-context check's fixes — the shared `scripts/new_paths.py`, the cache
      in `unresolvable`, the comment on `PROPOSAL`, and the companion — came after
      `make validate-local`; for them the scripts' suite was run again whole (1544
      passed, 5 skipped), with each of the workflow's default checks and `make
      check-repository` as above, all passing, and `make validate-local` was not run
      again, since none touches a package.

      Correction, on the owner's disposition (workflow log seq 121, of the
      orchestrator's finding seq 120): the proposal's file is no longer spelled from
      its artifact name.
      - `scripts/openspec_command.py`'s `artifact_files` runs the pinned
        `scripts/openspec status --change <change> --json` in the checkout, through
        `scripts/workflow_command.py`'s `run`, and returns
        `artifactPaths.proposal.existingOutputPaths`. Those are the artifact's files
        that exist, as absolute paths, already expanded where the schema generates a
        glob. The coordinator pointed to `outputPath`, which the same object carries,
        but it is the schema's raw pattern and says nothing of whether the file
        exists. OpenSpec's own instructions for that object
        (`.agents/skills/openspec-update-change/SKILL.md`) direct a reader to the
        concrete files in `existingOutputPaths`.
      - `declared_paths(root, change_directory)` reads the files listed.
        `unresolvable` asks only for a citation in an unarchived change's documents
        that resolves no other way, once per change, so a run whose citations all
        resolve never runs OpenSpec. A refusal ends the check with its reason.
      - `PROPOSAL` is gone. `scripts/check_comment_hygiene.py` is back to its base
        text, which this script no longer contradicts, and `scripts/new_paths.py`
        says the two checks parse the list alike.
      - The companion says the check runs `scripts/openspec status`, and needs
        OpenSpec's runner for it.
      - `scripts/check_citations.py`, older code that the disposition did not name,
        still matches the proposal by its fixed file name. The two checks agreeing
        on which file is the proposal is now an unowned row of the change index, as
        is a repeatable live test of the stand-in.

      Compatibility: the pinned 1.14.0 CLI builds `artifactPaths` in
      `formatChangeStatus` (`core/artifact-graph/instruction-loader.js`), and
      `existingOutputPaths` in `resolveArtifactOutputs` (`outputs.js`). As a
      diagnostic, the CLI was run in place with `node` on its installed
      `bin/openspec.js`, not through `scripts/openspec`'s bunx or npx:
      - given as `artifact_files`'s `command`, it lists this change's proposal at
        its absolute path;
      - with it substituted for `command_of`, `declared_paths` reads
        `openspec/specs/compute-delivery/configuration.md` and
        `tools/ssh-access-probe`, and `unresolvable` finds no problem, scoped or
        unscoped.

      Once the pre-commit hook had run `scripts/openspec validate` itself,
      `scripts/openspec status --change verify-reserved-delivery-before-service
      --json`, run through the pinned runner, lists the same absolute path. `make
      check-doc-citations CHANGE=verify-reserved-delivery-before-service`, which now
      asks OpenSpec for the declarations this change's documents need, passes, and so
      does the unscoped run (442 documents). Before that hook run, bunx could not
      write its cache file under `~/.bun/install/cache` in this session, and the
      runner failed with `EROFS`. The stand-in answers the same field in the same
      form, an absolute path, but no repeatable test checks the two agree.
      Checks, all rerun after the correction: `change-workflow run pre-commit
      verify-reserved-delivery-before-service --base dev` on the tree `aa877a38`.
      - `after-functional-change` (`make lock`) passed.
      - `make validate-local` passed whole: `check-packaging`, and `make test` with
        every suite, the chart render tests among them, `helm` now being on the path.
      - Every engine default check passed, and the strict OpenSpec validation.
      - `make check-repository` failed only on `check-citations`, the `Makefile`'s
        interpreter defect recorded above: its own `CHANGE_WORKFLOW_PYTHON`
        assignment overrides the variable the environment sets. With the pinned
        engine's interpreter given on the command line, `make check-repository
        CHANGE=verify-reserved-delivery-before-service CHANGE_BASE=dev` passes all
        eight checks.
      Tests, `make test-release-tooling TESTS="scripts/tests/test_check_doc_citations.py
      scripts/tests/test_openspec_command.py"`, 30 passed. Both files now run their
      script against a command at the subprocess boundary, so they are integration
      tests against a double rather than the unit tests 1.2 names. The citation cases
      answer through `scripts/tests/openspec_stand_in.py`, which keeps its answer and
      call log outside the test's root, and which lists a proposal file of the test's
      own name, `intent.md`, when it exists. Three citation cases are added:
      - the listed file's declaration is admitted, and one only in another file is
        refused;
      - a refusal ends the check with its reason;
      - OpenSpec is not asked while every citation resolves, by an existing path or
        the local configuration's admission, and is asked once for unresolved
        citations in two of the change's documents.

      The reader's own cases mostly run inline programs through the stand-in's
      `write_command`. They cover the files listed, absolute and relative; an
      artifact with no file yet, and the checkout the command runs in, both through
      the stand-in; a command given in the pinned one's place; a refusal; output that
      is not JSON; a status lacking the list or holding an empty path; and a command
      that cannot run.
      `test-before` at `47fd5512`: both files fail at collection (`openspec_stand_in`
      and `openspec_command` absent), which shows only that the modules are new. 1.2's
      `test-before` note above describes the tests as they were before this
      correction.
      Two independent fresh-context reviews were run on the correction:
      - the first's eleven points were all taken but one, sharing the process call
        with `workflow_command`, which the second review raised again and which is
        now taken;
      - the second's twelve points are taken but two, both recorded as unowned rows:
        a live test of the stand-in, whose skip gate is the owner's, and the second
        check's proposal lookup;
      - not taken from either: splitting the status parsing into a pure function with
        unit tests.

Merge review (82 F2): what `check_doc_citations.py`'s module docstring said of declared
new paths is now beside `declared_paths`.

## 2. Provisioning serves a fulfillment's endpoint identity

Delivers the `compute.endpoint-identity` record, schema version 1, and its read (D25;
`compute-provisioning-contract`, "Provisioning serves each fulfillment's endpoint
identity"), with the version 1 access delivery unchanged. Touches the provisioning
contracts (`provisioning/compute/contracts/src/compute_provisioning_contracts/delivery.py`,
`routes.py`), the typed client
(`provisioning/compute/client/`, whose methods the build now writes from the service's
`openapi.json`; the hand-written client and route table were removed by the base) and the
service (`provisioning/compute/service/src/compute_provisioning_service/`). This
section and section 17 edit the same service as the provisioning callback-retry pull
request (#426); keep its retry contract.

- [x] 2.1 Add the `compute.endpoint-identity` envelope models to the provisioning
      contracts: the fulfillment, its capacity reservation, the endpoints (protocol,
      host, port, user, non-empty OpenSSH `host_keys`, and `source`, either
      `guest_generated_at_create` or `host_connection_pin`), `recorded_at`, and an
      optional gate public key that section 17 fills. The models use `extra="forbid"`
      and have no field for a private key or a credential. Leave
      `ACCESS_DELIVERY_SCHEMA_VERSION` and the access delivery's models untouched.
      Verify with unit tests in the contracts' tests: the envelope round-trips;
      empty `host_keys` and an unknown source are refused; and the access delivery's
      JSON schema is byte-identical to before.
      Done in a module of its own,
      `provisioning/compute/contracts/src/compute_provisioning_contracts/endpoint_identity.py`:
      `IdentifiedEndpoint` (the `AccessEndpoint` fields, non-empty `host_keys`,
      `source`), `EndpointIdentityReport` (what a codec reports: endpoints and an
      optional gate key) and `EndpointIdentity` (the envelope's payload: the
      fulfillment, its reservation, the endpoints, `recorded_at`, the gate key), each
      `extra="forbid"` and frozen. A host or gate key must be one OpenSSH public key
      line, `<type> <base64>` with no comment, whose blob decodes into exactly the
      length-prefixed fields its type holds, the first naming its line's type
      (`openssh_public_key`), so a fingerprint, a private key or a truncated key is
      refused. `delivery.py` is untouched. Unit,
      `provisioning/compute/contracts/tests/unit/test_endpoint_identity.py`, 218 passed in
      the contracts' suite: the round trip, the gate key, empty `host_keys`, an unknown
      source, a fingerprint, a comment, a mismatched type, private-key text and fields,
      a key cut after its type or inside its key, trailing bytes and an RSA key short
      of its modulus refused; RSA and ECDSA keys with their fields admitted; and the
      access delivery's JSON schema, serialized with sorted keys, equal by its SHA-256
      to `47fd5512`'s under the locked pydantic (an equivalence of the schema, not of
      bytes as written). `test-before`: fails at collection there (`ENDPOINT_IDENTITY_KIND`
      absent), which shows only that the module is new.
- [x] 2.2 Add the route and the service's read of an active job-backed fulfillment's
      endpoint identity. It is assembled from the identity facts the service records
      for the fulfillment, and the service answers 404 where none are recorded, never
      an empty or inferred key. Add the matching typed-client method. Persist the
      recorded identity with its migration, under the service's migration-chain tests.
      Verify by application integration through the typed client:
      - a recorded VM identity is answered with the delivery's endpoint repeated exactly;
      - a fulfillment created before identities were recorded is answered 404;
      - the access-delivery read answers schema version 1 unchanged ("A deployed
        storefront reads the delivery").
      Done. The identity is kept on the create's job row, a nullable
      `endpoint_identity` JSON column
      (`ansible_jobs`, migration `20261219_001_ansible_jobs_endpoint_identity` in
      `compute_provisioning.jobs.migrations`), written only in the create's
      transition to `succeeded` from `JobSuccess.endpoint_identity`, which the Ansible
      executor copies from `AnsibleJobInterpretation.endpoint_identity`; its
      `finished_at` is `recorded_at`. `CreateJobResult` is unchanged, so an older
      service reading a newer create's result still parses it. The read,
      `GET /api/v1/fulfillment/{fulfillment_id}/endpoint-identity`
      (`provisioning_fulfillment_endpoint_identity`, rerun, seller and admin), is
      the route service `compute_provisioning.endpoint_identity.EndpointIdentityRouteService`,
      bound in `FulfillmentController.endpoint_identity` through `routed` and composed
      in the container over the fulfillment orchestrator (its state), the site
      authority (the reservation's `create_job_id`) and
      `JobEngine.recorded_endpoint_identity(job_id)`. It reads the create the
      fulfillment's dispatch attached to its reservation, the same job its access
      delivery is read from (`JobFulfillmentProvider.fetch_credentials` reads the
      `create_job_id` that `attach_executor_job` copies onto the reservation), never a
      reservation's jobs searched by kind. It answers 404 `fulfillment_not_found`, or
      404 `endpoint_identity_not_recorded` for a fulfillment not active or whose
      create recorded none. Both typed clients gain
      `get_fulfillment_endpoint_identity`. Versions: contracts 0.20.0, the family kit
      0.32.0, its Ansible package 0.11.0, the client 0.15.0, the service 0.32.0, each
      lower bound raised where it reads the new names.
      Evidence:
      - library integration, `provisioning/compute/tests/integration/test_job_authority.py`
        (the family suite, 648 passed): a create's reported identity recorded with its
        finish and read by its job id; a teardown's, and a create's that
        reported none, stored as SQL NULL, read in SQL; an unknown job reads none; a
        create that succeeded before the column existed reads none.
        `test-before` fails at collection (`ENDPOINT_IDENTITY` absent);
      - the service's migration chain, `test_migration_chain.py`'s
        `test_a_released_create_records_no_endpoint_identity`: a create row written
        under the released schema has no identity once migrated;
      - application integration through the typed client, `test_fulfillment_api.py`'s
        `TestEndpointIdentityQuery`: an unknown fulfillment, and one not yet active,
        answered 404; an active one whose create's run reported none answered 404
        `endpoint_identity_not_recorded` while its access delivery is served as
        `compute.access-delivery` version 1; and an active one whose create's row
        holds an identity — written as service-internal state setup, since no
        codec reports one before section 3 — answered as recorded, in a
        `compute.endpoint-identity` version 1 envelope parsed by the typed client,
        with the fulfillment and its reservation, the stored endpoint, host key,
        source and null gate key, and the create's finish as `recorded_at`. The test
        stores the delivery's own endpoint, so it shows the read serves the record of
        the delivery's create job, not that a codec repeats the delivery's endpoint;
        that is section 3's, end to end through a fake run.
        `test-before` was not run for this file: it imports `EndpointIdentity`, so it
        would fail at collection at the base, which shows only that the names are new.
      The planned case "a fulfillment created before identities were recorded is
      answered 404" is shown by three tests together: the migration-chain test (the
      migration leaves an older create's identity unset), the job-authority test (a
      create with none reads none), and the 404 for an active fulfillment whose create
      recorded none. The access delivery's version 1 schema is shown unchanged by the
      contracts' digest test (2.1); `test_result_on_an_active_fulfillment_includes_live_credentials`
      shows its served fields carry no host keys.
      Two existing migration tests were corrected for the new column:
      `test_migration_chain.py`'s 0.4.0 chain leaves it out as merged after that
      release, and `test_ssh_connection_version_migration.py` expects it null; and
      `test_job_authority.py`'s older-row test now names its migrations rather than
      taking the chain's last by position.
- [x] 2.3 Verification point: the contracts' unit tests, the service's
      application-integration tests of the new read, and its migration-chain test
      pass. The functional checks pass.
      End-to-end: none reads the record until section 21; none owed here.
      End-to-end: confirmed, none reads the record yet; none owed. Suites, each
      through its project's `make test`: contracts 218 passed; the family kit 648
      passed; its Ansible package 255 passed; the client 100 passed; the service's
      unit 758 and integration 726 passed.
      `change-workflow run pre-commit --base dev` on the tree `ecbed66f`:
      `after-functional-change` (the relock) passed; `validate-local`'s
      `check-packaging` passed, and its `make test` ran every suite before
      `test-deployment-packaging` with none failing (the scripts suite 1544 passed, 5
      skipped), then stopped there because `helm` is not installed here, as in
      section 1, so the chart render tests did not run. The suites after it, run with
      `make -k` (`test-frp-grant-admission`, `test-injected-time`, `test-keyset-aead`,
      `test-request-replay`, `test-eventing`, `test-lane-double-controls` and the
      three lane doubles), all passed. Every engine default check passed, and the
      strict OpenSpec validation; `make check-repository` failed only on
      `check-citations`, the Makefile's interpreter defect recorded in section 1, and
      passed 8 of 8 with `CHANGE_WORKFLOW_PYTHON` set to the engine's interpreter.
      Fresh-context checks: the first found ten points, all taken. The read was moved
      into a route service in the family kit, and the identity is read by the
      delivery's create job rather than by a search of the reservation's jobs. A 200
      case was added. The notes' overstatements were corrected, the promotion
      destinations for the column, read and migration were added to 23.9 and the D25
      row, and the comments were reworded. The second check found five points, all
      taken: the key check now refuses a truncated blob, the identity read keeps only
      reachable guards, and a note and two comments were reworded.
      Handoff to section 3:
      - The codecs report through `AnsibleJobInterpretation.endpoint_identity`, an
        `EndpointIdentityReport`. The Ansible executor copies it into
        `JobSuccess.endpoint_identity`, and the engine stores it only on a create's
        success.
      - The service conftest's `fake_create_stdout` renders the VM create fact
        without a host key. Section 3 extends it, and keeps a variant without one
        for `test_an_active_fulfillment_whose_create_recorded_none_is_404`.
      - `test_an_active_fulfillment_serves_the_identity_its_create_recorded` writes
        the row itself. Once the VM codec reports a key, a case through a fake run
        shows the delivery's endpoint repeated exactly.
      - For 3.2, the bare-metal codec already holds the verified connection's pins,
        `InventoryTarget.host_keys`. Copying them there, rather than passing them
        through the grant role into its fact as 3.2 words it, keeps the pin off the
        playbook. Whichever way 3.2 goes, its notes record the choice.
      - The service's suite installs the kit from `.dist`. Rebuild with `make
        dist-compute-provisioning dist-compute-provisioning-ansible` before its `make
        test`, or its collection fails on the new names.

Merge review (82 F2): both `endpoint_identity.py` module docstrings say only what their
module is for; the source meanings sit beside `EndpointIdentitySource`, and the create the
identity is read from beside the read.

## 3. Each domain records its buyer-facing host keys

Delivers where each domain's endpoint identity comes from (D25;
`physical-provisioning`, "A VM guest's host key is generated at create and only its
public half reported" and "A bare-metal grant records its host's pin as the endpoint
identity"):
- VM: a guest host key generated at create on the execution host, reported in the
  create fact;
- bare metal: the host connection's pin, copied at grant.

The codecs carry both into the record section 2 serves. Touches:
- `domains/vms/provisioning/iac/ansible/roles/vm-management/tasks/vm-create.yml` and its
  cloud-init templates;
- `domains/bare_metal/provisioning/iac/ansible/roles/bare-metal-access/tasks/main.yml`;
- both codecs: `domains/vms/provisioning/adapter/src/vm_provisioning_adapter/codec.py`
  and `domains/bare_metal/provisioning/adapter/src/bare_metal_provisioning_adapter/codec.py`;
- the mock profile's default create and grant facts.

- [x] 3.1 In the VM create role, generate an ed25519 host key pair per guest on the
      execution host, beside the tenant pairs it already generates. Write it into the
      guest's cloud-init `ssh_keys`, and report only its public half in the create
      fact. The private half stays only in the guest's seed, which is detached and
      removed after first boot; it enters no job result, credential, log or export.
      Verify with the VM IaC suite's native tests (library integration through real
      `ansible-playbook`): the rendered create fact carries the public half and no
      private key; the seed's removal task follows first boot. Also run
      `make -C domains/vms/provisioning/iac validate-playbooks` and
      `make test-provisioning-iac-native`.
      Done in `vm-create.yml`, on the scratch path, the only one with a seed:
      - "Generate the guest's host key pair into its seed" runs `ssh-keygen` on the
        execution host into the seed's working directory, appends `ssh_genkeytypes:
        []` and `ssh_keys` (the pair) to the user-data, made `0600`, removes both key
        files, and prints only the public line, which "Set the guest's public host
        key" keeps as `guest_host_key`. By design the private half never reaches the
        controller: the task is delegated to the execution host, whose shell reads
        the file into the user-data there. The native tests run with a local
        connection, so they cannot tell the two apart and do not show this.
      - "Create cloud-init ISO" builds the seed under `umask 077`, gives it to
        `libvirt-qemu:kvm` at `0600`, and removes the working directory at once,
        rather than at the play's end.
      - "Detach and remove the guest's seed after its first boot", after "Set VM IP
        from readiness check": cloud-init reads the seed at its local stage, before
        sshd, so a guest answering SSH on the seed's root key no longer needs it.
        It ejects the seed live and from the definition (`virsh change-media
        --eject --live --config`) when the domain lists it, deletes it, and fails
        the create if it remains.
      - Both `vm_creation_data` variants carry `guest_host_key`, empty on the golden
        path.
      Not as planned: a golden-image create has no seed and no cloud-init run, so it
      generates no key and reports none; its fulfillment records no identity, which
      fails closed under the new rule. Recorded as an unowned row of the change
      index. The owner kept it so (workflow log seq 130, relayed by the coordinator):
      paid rentals only where the VM's identity can be verified, the golden path
      failing closed until it is qualified separately; D25 and the
      `physical-provisioning` delta now state the requirement of scratch creates,
      with a scenario for a golden create recording none. The design's "beside the tenant pairs" holds of where (the execution
      host), not how: the tenant pair is `openssh_keypair` under `~/.ssh`, which
      would leave the guest's private half on the host past the seed.
      Evidence, library integration through real `ansible-playbook`:
      `test_vm_management_contracts.py`'s `VmGuestHostKeyNativeTests` runs the
      shipped tasks that write the user-data, generate the pair and render the fact
      against this host. The seed's user-data holds the pair (its private half derives
      the fact's public key), `ssh_genkeytypes` is empty, it is owner-only, no key
      file is left beside it, and neither the fact nor the play's output holds the
      private key. The same class renders the "provided tenant key" fact, the one
      market creates print, with the guest's public key, and both facts of a golden
      create with an empty key. `VmGuestSeedRemovalTests` (structure) holds the removal task after
      the first-boot wait and before both facts, with its eject, delete and check,
      and the seed's mode and the working directory's removal. The VM IaC default
      suite here: 235 passed, 18 skipped (the native ones, without Ansible here).
      `make build-provisioning IMAGE_SUFFIX=-delivery-sec3-final` then `make
      test-provisioning-iac-native` with the same suffix, under the scoped BuildKit
      the coordinator provided, on this section's final tree: the VM gate, which
      runs `validate_playbooks.sh` first (6 playbooks syntax-checked), ran 97 tests,
      OK, the three host-key native tests among them; the family gate 19 run, 0
      failed, 0 skipped. That gate's syntax check stands for `make -C
      domains/vms/provisioning/iac validate-playbooks`, which needs
      `ansible-playbook` on the path, absent here. Earlier in the section, before
      BuildKit was provided, the same gate scripts ran in an earlier change's image
      with this checkout's trees mounted, and the coordinator reported a passing
      build on an earlier tree (workflow log seq 130); the run above supersedes both.
      That the guest presents the seeded key, on its first boot and after, rests on
      cloud-init's documented SSH module and boot stages, which D25 now cites, with
      what they leave unstated; no test here boots a guest.
      `test-before`: the native and structure tests name tasks only this section
      adds, so they fail at the base as tasks absent; not run.
- [x] 3.2 In the bare-metal grant, copy the host connection's `host_keys` into the grant
      fact as the endpoint identity, with the source `host_connection_pin`. A host with
      no pin records no identity. Verify with the bare-metal provisioning adapter's
      tests:
      - a pinned host's grant records its keys;
      - a pin replaced after the grant leaves the deal's recorded keys unchanged;
      - an unpinned host records none.
      Done in the codec, not the grant fact, as section 2's handoff proposed: the
      bare-metal codec's `grant_endpoint_identity` copies `InventoryTarget.host_keys`,
      the pin the executor verified the host against for this run, onto each
      delivered endpoint with the source `host_connection_pin`; the role and its fact
      are unchanged, so the pin never enters the playbook. The service records the
      copy with the grant's success, so a later pin change cannot reach it. A pin of
      a type the record does not carry (DSA) records none.
      The mock executor reads no pin (`physical-provisioning`, "The Ansible
      executor reaches only hosts matching their pinned key"), so a grant under the
      mock records no identity, whatever the host's pin, and fails closed. An
      earlier draft of this section had the mock keep a valid pin; the second
      fresh-context check (its second run) found that against the requirement, and it was reverted,
      the Ansible package unchanged by this section.
      Evidence:
      - unit, `domains/bare_metal/provisioning/adapter/tests/test_bare_metal_codec.py`
        (adapter suite 150 passed): a pinned host's grant reports its keys on its
        delivered endpoint; an unpinned host, a grant with no evidence, and a DSA pin
        report none. `test-before` at `47fd5512`: the pinned case fails, the three
        absent cases pass there, as the base codec reports none.
      - application integration, `provisioning/compute/service/tests/integration/test_bare_metal_endpoint_identity.py`:
        the grant runs through the real executor and the bare-metal codec over an
        `AnsibleRunner` subclass, so the executor reads the registered pin and checks
        the host against it as for a real run; only the SSH connection that check
        makes (`observe_host_key`, answered as a host presenting the pin) and the
        playbook (no process; it prints the bare-metal mock's grant fact) stand in.
        Each deal is made active by service-internal state setup
        (`reservation_state.activate`), as no storefront settlement runs here, and
        each identity is read through the typed client: a pinned host's grant serves
        its pin on the delivered endpoint; a pin replaced through `update_host` after
        the grant leaves the served identity on the old pin while the host now holds
        the new one; an unpinned host's grant is refused before it runs ("pinned:
        none") and its fulfillment answers 404 `endpoint_identity_not_recorded`.
        The replaced-pin case is at this level, not
        the adapter's as planned: the copy is kept by the service's record, which no
        adapter test reaches. `test_bare_metal_mock_profile.py`'s
        `test_a_mocked_grant_of_a_pinned_host_serves_no_identity` shows a pinned
        host's grant under the mock serving none.
- [x] 3.3 Make both codecs read the identity facts and hand them to the service's
      record (section 2), each endpoint built from the same values as the version 1
      `AccessEndpoint`. Make the mock profile's default facts carry the identity its
      role would print ("A mock's default output",
      `docs/guidance/repository/lane-doubles.md`). Verify with codec unit tests: each
      domain's facts yield an identity whose endpoints equal its delivery's, byte for
      byte. Verify with a service application-integration test: a VM create and a
      bare-metal grant through the mock profile serve their identity.
      Done. The VM codec's `create_endpoint_identity` reads the fact's
      `guest_host_key` and binds it to each delivered endpoint with the source
      `guest_generated_at_create`; a create with no evidence, or whose key is empty
      (golden), absent (a role printing no key) or not one OpenSSH public key line, reports
      none. Both codecs build each identified endpoint from the delivery's own
      `AccessEndpoint` (`endpoint.model_dump()`), so the two cannot differ. The VM
      mock's default create fact carries `guest_host_key` for a scratch create, an
      ed25519 key whose 32 bytes are the SHA-256 of the guest's name
      (`mock_guest_host_key`), and an empty one for a golden create, as the role
      prints. Bare metal's mock output is unchanged: its role prints no identity.
      Evidence:
      - `test_vm_codec.py`, under `tests/unit/`: direct and relayed creates, run
        through the executor and the codec over a stand-in runner, as the file's
        other executor cases are, so the report reaches `JobSuccess`, report
        the key on an endpoint equal to the delivery's, and no `guest_host_key` in
        the detail; `create_endpoint_identity` itself reports none for a fact with
        no key field, a golden image's empty key, a fingerprint, a truncated key, no
        fact, and no evidence. `test_vm_mock_output.py`: a scratch create's mocked
        fact is bound by the codec to the delivered endpoint, one guest's key is
        stable and another's differs; a golden create prints an empty key and
        records none. VM adapter suite 312 passed. `test-before` at `47fd5512`, run
        before the absent cases moved to direct calls: the two reporting cases fail
        there, the rest pass.
      - application integration, `test_fulfillment_api.py`'s
        `TestEndpointIdentityFromTheVmMock`: a VM create run by the mock runner with the
        VM adapter's default output, its job awaited through the test controller, serves a
        `compute.endpoint-identity` version 1 whose endpoint equals the access
        delivery's, with the guest's mocked key, the source, no gate key and the
        create's finish as `recorded_at`; the deal is made active by
        `reservation_state.activate`, as 3.2's are. It replaces section 2's
        `test_an_active_fulfillment_serves_the_identity_its_create_recorded`, which
        wrote the row itself because no run reported an identity then. The planned
        bare-metal case through the mock profile is not done as planned: the mock
        executor reads no pin, so a mocked grant records none
        (`test_a_mocked_grant_of_a_pinned_host_serves_no_identity`), and a pinned
        grant's identity is shown over 3.2's pin-checking runner instead.
      The service's `pyproject.toml` raises its adapters' lower bounds to the new
      versions (VM adapter 0.23.0, bare-metal adapter 0.17.0, each raising its own
      bounds to contracts 0.20.0 and the Ansible package 0.11.0).
- [x] 3.4 Verification point: the VM IaC native tests and playbook syntax checks, both
      adapters' tests, the codec tests and the service's identity tests pass. The
      functional checks pass.
      End-to-end: `e2e_deal` and `e2e_bare_metal_deal` run the mock create and grant
      facts carrying the identity. Only `e2e_vm_real_provisioning`, which runs in no
      lane, would exercise the role's real guest key; none of the pipeline's scenarios
      does, and none is owed. The pipeline's `native-ansible-gate` job runs the native
      tests.
      Done. The native gates and the playbook syntax check pass (3.1); the suites
      on the final tree: VM adapter 306 passed, bare-metal adapter 150 passed, VM
      IaC default suite 235 passed and 18 skipped (the native ones, run in the
      gate), and the service's identity modules (`test_bare_metal_endpoint_identity.py`,
      `test_bare_metal_mock_profile.py`, `test_fulfillment_api.py`) 55 passed with
      `ACTIVE_PROFILES=mock`. The functional checks: `change-workflow run
      pre-commit verify-reserved-delivery-before-service --base dev` on this tree:
      the relock, `check-packaging` and `make test` passed (the whole suite, chart
      render tests included now that `helm` is provided, 2898 s, none failing),
      every engine default check and the strict OpenSpec validation passed, and
      `make check-repository` failed only on `check-citations`, the `Makefile`'s
      interpreter defect recorded in section 1; run again with
      `CHANGE_WORKFLOW_PYTHON` naming the engine's interpreter, it passed all 8.
      End-to-end, corrected: the VM lanes create from the scratch image through the
      VM mock, whose default create fact carries `mock_guest_host_key`, so
      `e2e_deal` records an identity; `e2e_bare_metal_deal` records none, since
      the mock executor reads no pin, so the plan's statement that both carry the
      identity holds of the VM lane only. Neither lane reads the identity yet; no
      scenario changes here.
      The fresh-context check ran three times. The first's findings were taken,
      its golden-path one by the owner's decision (workflow log seq 130). The
      second found the mock executor reading pins against the current
      requirement, so that was reverted (3.2), and its test-level, naming,
      shared-helper, comment and evidence findings were taken. The third's were
      taken: the delta and D25 now say a mocked grant records no identity, with a
      scenario; D25 cites cloud-init for the guest's key and says what it leaves
      unstated; the bare-metal identity test checks the pin through the executor
      rather than skipping the check; the notes' level and count claims, the
      adapters' dependency comments and the native tests' duplicated play runner
      were fixed. One finding is handed on, below; one was left: it read the
      addition to `docs/guidance/repository/ansible-gates.md`'s list of what the
      VM native suite runs as description in a rules file, but the list was there
      already and the first check asked for the addition, so the list stays whole.
      Handoff to section 4 and on: the record is served for every VM create from
      the scratch image and every pinned bare-metal grant run by a real executor.
      For section 21: neither mock gives the lane's SSH double a key to present.
      The VM mock's key (`mock_guest_host_key`) is a digest, with no private half
      anyone holds, and a bare-metal grant under the mock records no identity. So
      21.1's double needs the lane's mock to report its key, for instance by a mock
      rule or by a mock key derived from a private seed the double also holds;
      that session decides which, within the mock executor's rule that it reads no
      pin.

Merge review (82 F2): the two codecs' module docstrings lost their endpoint-identity
paragraphs; their identity functions name the `physical-provisioning` heading.

## 4. An SSH access probe

Delivers the standalone probe tool D4 names: an established SSH client that checks a
host's key against pinned keys and asks, without a signature, whether a given public
key would be accepted for a user (RFC 4252, section 7). It never authenticates, opens a
session or holds a private key, so the delivery library gains no SSH dependency (D4).
Creates `tools/ssh-access-probe/` as a package laid out like the other tools: its
`pyproject.toml`, `Makefile`, `README.md`, `LICENSE`, `src` and `tests`.

- [x] 4.1 Create `tools/ssh-access-probe/` with a typed API taking an endpoint (host,
      port, user), the pinned OpenSSH host keys, and a buyer's public key. It returns
      one of these observations:
      - the host key presented and its fingerprint, and whether it matched the pin;
      - the server's answer to the `publickey` query: `USERAUTH_PK_OK`, a refusal, or
        none within its timeout.

      Build it on an established SSH client library. It never sends a signature, opens
      a channel, or accepts an unpinned host key. Verify with unit tests of its result
      mapping.
      Built on asyncssh, whose client sends the unsigned query first and signs only
      after `USERAUTH_PK_OK`. The probe hands it a key pair holding the public half
      alone, whose `sign` records that the server answered and refuses, so no
      signature is ever produced; the server key is checked in the client's
      key-validation callback against the pins, which refuses an unpinned key at key
      exchange. The API is `probe`/`probe_blocking(Endpoint, pinned_server_keys,
      public_key, timeout=)` returning an `Observation` (server key algorithm and
      SHA-256 fingerprint, `pinned`, and a `KeyAnswer` of `ACCEPTED`, `REFUSED`,
      `NO_ANSWER` or `NOT_ASKED`); an unreachable server is a `ProbeError`, a bad key
      line a `KeyFormatError`. Evidence, unit level (`tests/unit`, 32 passed, the
      structure test holding the boundary among them): `test_observe.py` maps what a
      connection did to each observation; `test_unsigned_key_pair.py` shows the key
      pair carries only the public half and that its `sign` records the server's
      acceptance and refuses, so no signature exists to send; and `test_probe_input.py`
      shows the refusals before connecting. Library integration over real loopback
      sockets (`tests/integration`, 2 passed): a closed port, and a listener that
      never speaks, each ending as a `ProbeError`.
- [x] 4.2 Add external-process integration tests that start a real `sshd` on loopback
      with a known host key and an authorized key. They are skipped in the default
      suite where `sshd` is absent, and run in a gate that fails on a skip, as
      `docs/guidance/engineering/test-levels.md` requires of that form. Cover:
      - the authorized key answered `USERAUTH_PK_OK`;
      - another key refused;
      - another host key refused before any query;
      - `sshd`'s log shows no session opened and no authentication completed.

      Evidence, external-process integration (`tests/sshd/test_against_sshd.py`, 5
      passed against the machine's OpenSSH `sshd` on loopback at `LogLevel DEBUG2`):
      the authorized key `ACCEPTED`; another key and another user `REFUSED`; another
      server key `NOT_ASKED`, its reported fingerprint the server's own and the log
      holding no authentication request; a pin among several matching; and every test
      but the unpinned one's own log check reads the log, once the server has logged
      the connection's end, for no `Accepted` line and no session. Skipped where `sshd` is absent; `make test-ssh-access-probe-sshd`
      (the tool's `make test-sshd`) sets `SSHD_GATE=1`, which makes a missing `sshd`,
      a skip or no test a failure, and the Tests workflow's
      `ssh-access-probe-gate` job runs it. That job runs only on a push, so it is
      owed below.
- [x] 4.3 Verification point: the tool's unit and external-process integration tests
      pass. Its README states what a probe proves and what it never does. The
      functional checks pass, `make check-packaging` covering the new package.
      End-to-end: none until section 21; none owed here.
      `change-workflow run pre-commit --base dev`: the relock, `check-packaging`
      (covering the new package) and `make test`, every suite, passed
      (`pre-commit-functional` exit 0); the default checks and the strict OpenSpec
      validation passed; `check-repository` failed `citations` (the `Makefile`'s
      interpreter defect recorded in section 1) and `local imports` (an import
      inside a test function, since moved to module level). The tool's tests were
      reorganised after that run on the reviewer's findings (the unreachable-server
      tests moved from `tests/unit` to `tests/integration`, the key pair's own unit
      test and the log check's wait added), so they, the tool's `make test` and
      `make test-sshd`, were run again, and `check-repository` with
      `CHANGE_WORKFLOW_PYTHON` naming the engine's interpreter passed all 8; the
      whole-suite run was not repeated for edits confined to the new package's tests,
      Makefile and README.
      Fresh-context check: one run found nine points, all taken but none declined: the
      note counts, the log check's wait, a vacuous fingerprint assertion, the
      unit-level socket test and the Makefile target's level.
      Wiring beside the package: the root `Makefile` (`dist-ssh-access-probe` in the
      release set and `dist-ci`, `test-ssh-access-probe` in `test`, and the
      `test-ssh-access-probe-sshd` gate), the Tests workflow (the matrix and the gate
      job), `manifests/release-components.json`, the published-packages table,
      `tools/README.md` and `package-layers.md`.
      Owed by validation (ci tests.yml): job `ssh-access-probe · real-sshd gate` —
      `make test-ssh-access-probe-sshd` passed on the runner's `sshd`, its five tests
      run and none skipped; and job `test · test-ssh-access-probe` passed.

Triage of round 1 (67 F1): the probe asks for the pinned keys' algorithms ahead of its
others, matching a pin exactly as before; a pin of a type the client never offers is
reported unpinned. External-process integration against a real `sshd` holding three
host keys (`test_against_sshd.py`): the RSA and ECDSA pins failed before the fix, which
`test-before` at `a944d227` shows too (2 failed, 7 passed).

Merge review (82 F1): `test_probe_request.py` holds the probe's request and its result for
each library error over a double autospecced from `asyncssh.connect`, as a unit test. It
guards existing behaviour, so no `test-before` applies; with `agent_path=None` removed in a
copy of the tool it failed. Design D4 states what that test alone proves.

## 5. Delivery is verified at the deal's endpoint and recorded as evidence

Delivers:
- the delivery library's verification port;
- the check bound to the deal's pinned allocation and endpoint identity, with the
  retrieval check that reads provisioning directly;
- the immutable evidence item;
- on existing-rule deals, the check as a non-gating diagnostic after availability.

(D4, D9, D16, D22; `compute-delivery`, "Delivery is verified at the deal's own
endpoint", "Verification passes are recorded as immutable evidence" and "An
existing-rule deal's check is a diagnostic after availability".)

Touches:
- `domains/compute/delivery/src/compute_delivery/ports.py`, `path.py` and
  `progress.py`;
- the servicing evidence store in `kit/deal-servicing`;
- both storefronts' `delivery_ports.py`.

- [x] 5.1 Add the verification port to `domains/compute/delivery/src/compute_delivery/ports.py`.
      Given the deal's recorded reservation, fulfillment and signed provision terms, it
      checks:
      - the endpoint identity read (section 2), whose endpoint must equal the version
        1 delivery's;
      - the host key, by the probe (section 4);
      - the tenant user;
      - the buyer's exact public key;
      - that the instructions are retrievable, by reading provisioning's version 1
        delivery and the identity record directly and discarding what they hold.

      It never uses the buyer's credential read (D22). A missing record or an unequal
      endpoint fails closed. Verify with library-integration tests in
      `domains/compute/delivery/tests/integration/` against a doubled port:
      - a pass;
      - the buyer key refused, leaving the deal in progress with no end recorded;
      - another host key;
      - a 404 identity;
      - none of them adds a key, opens a session or records a credential.
      Done: `compute_delivery.verification.DeliveryVerifier` (ports `AccessProbe`,
      `VerificationTarget`, `ProbeObservation`, and `SiteFulfillment`'s endpoint
      identity read). The library holds no SSH dependency (D4): each storefront fills
      `AccessProbe`. The tenant user is the user on the delivered version 1 SSH endpoint,
      which the identity must equal. Library integration
      (`tests/integration/test_verification.py`, a doubled probe and fulfillment): a pass;
      the buyer key refused, no end recorded; another host key; an identity read that fails
      (a doubled error; the client's own 404 mapping is section 2's); a missing
      delivery; an unequal endpoint; and a record that holds digests only. The probe
      double cannot observe a key added or a session opened: the tool's own tests
      (section 4) show it never signs, and here the password is shown absent from the
      progress row and the items.
      Delivery library suite: 162 passed.
- [x] 5.2 Record a pass as one evidence item in the servicing evidence store, classified
      `seller_assertion`. Its body is the exact bytes of the canonical record D9
      lists, with the endpoint, tenant user and buyer key as SHA-256 digests only. Its
      stable identity is negotiation, fulfillment and kind (`delivery_verification` or
      `delivery_arming`), so a retry with changed content is refused. Keep a failed
      attempt's latest reason on the domain's progress row, never as evidence. Verify
      with library-integration tests in `kit/deal-servicing/tests/integration/test_evidence.py`:
      - an equal retry leaves the item and its instant unchanged;
      - a changed retry is refused;
      - no body carries a host, port, user or key in the clear;
      - an item is appended to a case filed for the deal.
      Done: `EvidenceSession.put_assertion` (a `seller_assertion` item, canonical JSON
      body, an equal retry returns the stored item, a changed body or kind raises
      `ValueError`). The evidence id is `delivery_verification:<fulfillment_id>`. A
      failed attempt's reason is the progress row's `verification_failure`, in a new
      column in each storefront's migration chain. Library integration in
      `test_evidence.py` (body bytes, equal retry, changed retry, changed kind) and
      `test_watch_and_seller.py` (an item appended to a filed case). Deviation: the
      "no body carries host, port, user or key in the clear" check lives with the record's
      builder in the delivery library's and both storefronts' tests, since
      `put_assertion` is generic and cannot know which fields are sensitive.
      Deal-servicing is 0.7.0.
- [x] 5.3 Fill the port in both storefronts' `delivery_ports.py` with the probe tool
      and their provisioning clients. Run the check as D16's diagnostic after the
      existing `available` transition on every Arkhai payments compute deal (D8): a pass
      journals a `delivery_verification` item, and a failure stays on the progress
      row. Neither changes availability, billing, the deadline, a filing or a refund.
      Verify by application integration through each storefront's typed client
      (`domains/vms/storefront/tests/integration/test_vm_delivery_path.py`,
      `domains/bare_metal/storefront/tests/integration/test_delivery_path.py`):
      - an existing-rule deal that fails the check keeps exactly the availability,
        billing start, deadline and end it would have had without it, and journals no
        item;
      - one that passes journals its item and nothing else changes.
      Done: each storefront's `access_probe.py` (`SshAccessProbe`, 10 s timeout),
      `verification_target` (the Arkhai payments mechanism only, the buyer key from the
      signed provision terms) and `get_fulfillment_endpoint_identity`, and
      `ComputeDeliveryPath._diagnose`, run in `_converge` after availability. Application
      integration through each storefront's delivery path (VM 17 passed, bare metal 17
      passed): identity 404, buyer key refused, pass. Failing and passing deals keep
      the availability (after activation), the single billing intent, the deadline
      (the term's end) and no end request; a pass
      journals its item. Test seam: `access_probe` on the VM composition and on
      `BareMetalStorefrontRuntime`. Deviation: the comparison with an unverified deal
      is against fixed expectations rather than a with-and-without rig.
      Follow-up left: a VM deal whose tenant key the storefront generates (no buyer
      key) has no verification target and is not checked; versions: both storefronts
      bumped (0.34.0 and 0.35.0), the VM storefront's pin of the bare-metal storefront
      and `e2e-tests`' follow.
- [x] 5.4 Verification point: the delivery library's, deal-servicing's and both
      storefronts' tests above pass. The functional checks pass.
      End-to-end: `e2e_vm_payment_purchase` and `e2e_bare_metal_payment_deal` run
      existing-rule deals through the diagnostic, whose probe has no SSH endpoint in a
      mock lane and so must change nothing. A passing check in a lane is section 21's.

      Suites: delivery library 162 passed; deal-servicing 265 passed; VM storefront
      1946 passed, 1 skipped; bare-metal storefront 810 passed. `make check-packaging`
      passes after `make lock`; `change-workflow run pre-commit` result in 6.3's note. End-to-end:
      not run here; the lanes named run existing-rule deals through the diagnostic, which
      in a mock lane finds no SSH endpoint and records only the progress row's failure
      reason, never an item.
Triage of round 1 (67 F4, F6, F7):
- F4: `ComputeDeliveryPath.diagnose` replaces the check inside `drive`. Each entry that
  can leave a deal available calls it after recording the outcome and releasing its lock
  or claim: VM payment provisioning and the resume pass (after its claims), and bare
  metal's fulfillment hook (after the deal's lock). The Alkahest settlement job calls
  nothing: a deal of that mechanism has no verification target. The caller of a drive
  still waits for the check. A failed check is not promised a repeat. Before the fix,
  the library's blocked-probe drive timed out, and each storefront's blocked-probe test
  failed (VM: still `provisioning`; bare metal: lock held).
- F6: `active_access_delivery` moved from bare metal into `compute_delivery`, and checks
  the result's kind, version, `active` state and both identifiers, then the delivery's
  kind and version; bare metal's readers and the verifier share it. Library integration,
  one mismatch at a time: before the fix the five outer mismatches journaled a pass; the
  delivery-version case already failed closed.
- F7: each storefront's adapter takes its probe callable, with a unit test of the
  mapping (`tests/unit/test_access_probe.py`) and a closed loopback port through the
  real probe (`tests/integration/test_access_probe.py`). These pass before and after
  the other fixes; they hold the adapter, and reproduce no defect.

Merge review (82 F2): `verification.py`'s module docstring says what the module is for,
and `verify` names the requirement; the storefronts' `access_probe.py` docstrings no longer
list the probe's guarantees.

## 6. The service end every classifier reads

Delivers the delivery record's optional paid term beside its immutable `term_end`, and
the service end that end service's term-end recorder, admission, and the site, payment
and terminal-settlement classifiers read wherever they read the term's end today (D1,
"End service's term"; `compute-delivery`, "An immediate paid-term deal's term runs from
durable usable access"). No record carries a paid term until section 16, so every deal
reads as today. Touches:
- `kit/deal-servicing/src/market_deal_servicing/journal.py` and `terminal_settlement.py`;
- the delivery record's schema;
- both storefronts' classifiers (`domains/vms/storefront/src/market_storefront/end_classification.py`
  and the bare-metal storefront's).

- [x] 6.1 Add the paid term to end service's delivery record (mode, readiness
      allowance, duration, and an end written once in the transaction that records
      `available_at`), with its migration. Add the service end: the paid term's end
      where one is recorded, `term_end` otherwise. Verify with library-integration
      tests: the end is written once and a second write with another end is refused; a
      record without a paid term reads its service end as `term_end`; and the
      servicing schema's migration test passes on a database holding existing records.
      Done: `PaidTerm(mode, readiness_seconds, duration_seconds, end)` on
      `DeliveryRecord.paid_term`, `DeliveryRecord.service_end`, and the end written once
      in `EndSession.available()` (`at + duration` for `verified_delivery`,
      `start_at + duration` for `start_utc`); the record's validator holds the end
      within `[start_at, term_end]` and only with `available_at`; `register()` refuses a
      changed paid term. No DDL: the record is one JSON column, so a record stored
      without the key reads with `paid_term` `None`; the migration case is a read-back
      of a stored record with the key removed. Library integration
      (`tests/integration/test_paid_term.py`, 16 tests).
- [x] 6.2 Route every consumer that reads the term's end today through the service end:
      - the term-end recorder;
      - admission;
      - the site-end classifier;
      - the payment classifier;
      - terminal settlement.

      The site's report of a truncated lease ending at the service end plus `b` must
      correlate with that end as `terms`. Verify with library-integration tests in
      `kit/deal-servicing/tests/integration/`:
      - a record whose paid term ends before `term_end` is ended at the service end,
        classified `terms`;
      - a site report at the service end plus `b` correlates as `terms`;
      - an existing record is ended and classified exactly as before.
      Done: the term-end recorder, the unconfirmed-funding comparison, admission,
      the seller and terminal settlement read `service_end`; the payment classifier is
      now called `(event, service_end)` (existing classifier doubles in
      `test_final_stop.py` and `test_unconfirmed_funding.py` changed to match); both
      storefronts' site and payment classifiers take the record's service end; the
      compute-family `classify_site_end` takes `clock_bound` and accepts a lease report
      at the service end or the service end plus `clock_bound` as `terms`
      (`domains/compute/tests/test_end_classification.py`). `arkhai-compute` is 0.6.0.
      Deviation: the `clock_bound` case is tested in the compute family's classifier
      tests, not under `kit/deal-servicing`, and the storefronts pass none yet (it
      stays zero, and no storefront test holds a record with a paid term); section 16
      wires `b` from configuration. Existing records are asserted against fixed
      expectations in `test_paid_term.py`, and the whole existing suites pass.
- [x] 6.3 Verification point: the deal-servicing tests above, its migration test, and
      both storefronts' end-classification tests pass unchanged. The functional
      checks pass.
      End-to-end: `e2e_deal`, `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`
      end existing-rule deals through the same classifiers and must be unchanged.

      Suites: deal-servicing 265 passed, `arkhai-compute` 63 passed, VM storefront 1946
      passed (1 skipped), bare-metal storefront 810 passed, the existing
      end-classification tests unchanged but for the classifier signature.
      End-to-end: `e2e_deal`, `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing`
      carry no paid term, so they must read unchanged; none added here, none run.
      `change-workflow run pre-commit --base dev` on the tree of sections 5 and 6
      together (one run, the sections committed separately afterwards, so section 5's
      commit was not itself suite-tested without section 6): the relock,
      `check-packaging` and `make test` passed (`pre-commit-functional` exit 0), and
      `check-repository` passed 8 of 8 with `CHANGE_WORKFLOW_PYTHON` naming the
      engine's interpreter, `citations` failing otherwise on the `Makefile`'s
      interpreter defect recorded in section 1. After the run, nothing but the
      fresh-context check's findings had changed code: the verification diagnostic
      runs after the continuation, not before, and two import-order fixes in tests.
      Fresh-context check: one run; it found the diagnostic running ahead of the
      continuation (taken), two test import-order nits (taken), the evidence claims
      in 5.1, 5.3, 5.4, 6.1 and 6.3 overstating their tests (corrected), no test of
      `clock_bound` through a storefront (disclosed in 6.2), a duplicated
      `access_probe.py` in the two storefronts (declined: each storefront owns its
      adapter of the shared tool, thirty-five lines, and neither storefront imports
      the other's source), the `access_probe` seams (declined: the `probe=` parameter
      alone cannot reach the path the storefront builds, so the runtime and the
      composition carry it, as their other doubled collaborators do), and the
      dependency order in the two `pyproject.toml` files (declined: neither list is
      ordered).
## 7. A signed delivery read, bound to the deal

Delivers `lifecycle_buyer_delivery_read` (D5; `deal-lifecycle`, "The buyer reads its
deal's delivery record through a signed delivery read"):
- the negotiation, commitment reference and Agreement digest;
- the rule and the paid-term mode;
- the first availability, or `none_recorded`;
- the paid term and the evidence items, endpoint data as digests only;
- the recorded end.

Today's strict read stays unchanged, proven by #345's replay. Sections 16 and 20 fill
the paid-term fields as those deals come to exist. Touches:
- `kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/models.py` and
  `routes.py`;
- `kit/deal-servicing/src/market_deal_servicing/routes.py` and its projection;
- the compute storefront clients (the hand-written lifecycle client was removed by the
  base: the read is now an operation of each storefront's `openapi.json`, called through
  `domains/vms/storefront-client/` and `domains/bare_metal/storefront-client/`);
- the buyer kit (`kit/deal-lifecycle-buyer`);
- both storefronts' route declarations.

- [x] 7.1 Add the delivery read's response models and the route declaration on `GET
      /api/v1/negotiations/{negotiation_id}/lifecycle/delivery`. The models carry
      `rule` (`existing` or `paid_term.v1`), `paid_term_start`, `availability` (a
      `recorded` state with `available_at`, plus `opened_at` for a scheduled deal; or
      `none_recorded` with no instant), the optional `paid_term`, `arming` and
      `verification` items, and `recorded_end`. No field may carry a credential,
      endpoint, port or tenant user. Verify with unit tests in
      `kit/deal-lifecycle-contracts/tests/unit/test_models.py` and `test_routes.py`.
      Done: `LifecycleDeliveryRead`, `DeliveryAvailability` and `PaidTermWindow`, and the
      route `lifecycle_buyer_delivery_read`. The model refuses a paid-term mode outside
      the paid-term rule, availability without its instant, and an evidence item of
      another kind or carrying headers or context. Unit (`test_models.py`,
      `test_routes.py`): contracts 78 passed.
- [x] 7.2 Serve it from deal-servicing's routes, admitted as `lifecycle_buyer_read` is
      and refused to any principal but the Agreement's buyer. Answer from the journal's
      retained first availability and evidence, never from the outcome. Add the typed
      client's call and the buyer kit's read. Mount the route in both storefronts.
      Verify by application integration through the typed client
      (`kit/deal-servicing/tests/integration/test_routes.py` and both storefronts'
      route-declaration tests):
      - a deal ended at its deadline with nothing available answers signed,
        `none_recorded`, with its recorded end and Agreement digest;
      - a deal with a journaled pass carries the item with digests only;
      - another principal is refused.
      Done: `read_delivery_record` in `market_deal_servicing/delivery_read.py`, a module
      of its own because `projection.py` sits below end service and may not import it.
      It reads the journal alone; the route mounts with the lifecycle router both
      storefronts already compose, and `LifecycleRouteBinding` gained
      `agreement_digest`, the SHA-256 of each storefront's retained Agreement bytes.
      `LifecycleClient.delivery_record`, `BuyerLifecycle.delivery_record` (no command
      renders it) and the buyer store's captured operations. Library integration
      through the typed client (`test_routes.py`): the three cases, a paid term stated
      from availability, and the read asking no payment authority; the pass item is
      one the test journals, so it shows the route passes a body through, and that the
      body holds digests only is `compute_delivery`'s verification tests'. Both
      storefronts' route-declaration and administrator-reach tables list the route,
      and one lifecycle-ends test in each storefront reads it through the typed client,
      holding `agreement_digest` to the stored Agreement bytes. That digest is the one
      the verification item's body states; the mediation adapter digests the Agreement's
      canonical JSON, which differs where the stored bytes are not canonical, so a
      consumer must not compare the read's digest with a case's Agreement reference
      (left as it is, for the round's review).
- [x] 7.3 Prove today's read unchanged (#345's replay). Extend
      `kit/deal-lifecycle-contracts/tests/unit/test_shipped_reads.py` with a deal whose
      first availability and end were recorded: `lifecycle_buyer_read`'s response
      parses under the `marketplace-v0.5.0` model exactly as before. Add an
      application-integration case: a client that never calls the new route sees
      nothing change.
      Done: `test_shipped_reads.py` holds an ended deal's dumped read to the
      `marketplace-v0.5.0` field sets: strict copies of the top-level model and the
      delivery view, and the key sets of the recorded end and authority view; nested
      types are not restated (that tag's contracts and client are this branch's before
      this section). Availability is no field of that read, so the recorded-availability
      case is in `test_routes.py` (library integration, the route under the admission
      core): the typed buyer read of a surrendered deal whose availability was recorded
      is equal before and after a delivery record read. #345's replay proper, a
      deployed client against an upgraded storefront, is section 22's.
- [x] 7.4 Verification point: the contracts' unit tests, the servicing route tests and
      both storefronts' route tests pass. The functional checks pass.
      End-to-end: none reads it until section 21's scenarios; none owed here.
      Suites: contracts 78, client 6, buyer kit 65, deal-servicing 270, VM storefront
      unit 1171 (1 skipped) and integration, bare-metal storefront 810.
      `change-workflow run pre-commit --base dev`: the first attempt failed `make test`
      on the VM storefront's new delivery-read assertion, which the test then stated
      from the delivery record; the second passed `after-functional-change` and
      `validate-local` (`check-packaging` and `make test`). Its `check-repository`
      failed `citations` alone on the `Makefile`'s interpreter defect (section 1), and
      passed 8 of 8 rerun with `CHANGE_WORKFLOW_PYTHON` naming the engine's
      interpreter. The relock moved every lock naming a bumped wheel.
      Fresh-context check: one run. Taken: the storefronts' lower bounds on the client
      and buyer kits, the three kit READMEs, tests of the client's and buyer kit's
      refusals, a typed-client read in place of a raw call, and 7.3's claim. Its stale
      locks are the relock's. It did not read every document the load names.

Triage of round 1 (67 F3): the delivery read, the route binding and the verification
record state `compute_delivery.agreement_digest`, the SHA-256 of the Agreement's
canonical JSON, replacing the stored-bytes digest the note above describes. Application
integration in both storefronts (`test_lifecycle_ends.py`, the delivery-path tests)
failed before the fix on the differing digest.

## 8. Surrender receipts state delivery, and no second return on a paid-term deal

Delivers two fixes:
- a surrender receipt's `delivered` taken from the retained `available_at` (D10;
  `deal-lifecycle`, "Receipts embed reusable signed claims");
- the refusal of a seller refund and of the `refund` failure action on a paid-term
  deal (D11; `settlement-servicing`, "Only the seller refunds a held payment";
  `deal-lifecycle`, "A paid-term deal is returned in full on non-delivery and on a
  seller's early end").

A deal is paid-term where its delivery record carries a paid term (section 6), so the
refusal holds before any Agreement carries `paid_term_start`; section 16 proves the two
agree. Touches:
- `domains/vms/storefront/src/market_storefront/deal_lifecycle.py` and
  `failure_actions.py`;
- `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/lifecycle.py` and
  `deal_controls.py`.

- [x] 8.1 Sign each storefront's surrender claim (`receipt_claim`) with `delivered` from
      the deal's retained `available_at`: `false` where none was recorded. Verify by
      application integration in each storefront's lifecycle-ends tests: a surrender
      before availability embeds `delivered: false, cause: payer`, and one after it
      embeds `delivered: true, cause: payer`. A same-key retry keeps the claim and
      proof.

      Note: both storefronts' `receipt_claim` read `available_at` from the delivery record.
      Application integration, `before` and `after` availability with a same-key retry:
      VM `test_lifecycle_ends.py`, bare metal `test_lifecycle_dispatch.py` (that module
      holds the mediation double's helper). The test records availability on the delivery
      record itself, not through the delivery path (the VM harness doubles it), so no
      test here runs from a real delivery to a `true` surrender. In the `false` case the test
      writes availability straight onto the ended record between the two calls, so a
      claim signed again would differ and the equal retry shows it is retained. Both storefronts' `test_receipt_adapter.py` now build the
      delivery record the claim reads. Both new surrender tests fail at section 7's commit on the
      `false` case.
      VM `test_lifecycle_admission.py`'s surrender before dispatch now expects `false`.
      Both domain buyers' lower bound on the buyer kit is 0.5.0, the first that verifies
      a `false` claim, and each takes a patch version.
      For closeout (23.9): the `deal-lifecycle` architecture companion's surrender
      description still says the receipt embeds `delivered=true`, and needs D10.
      Outside the plan: the buyer kit built its surrender intent with `delivered: true`
      and could not verify a `false` claim. `ending.py` now takes `delivered` from
      whichever value the seller's signed claim verifies as; library integration
      `test_end_recovery.py`, with and without a lost first response. With no seller claim
      the buyer still states `true`.
      For the owner and independent review, a compatibility gap: a released `marketplace-v0.5.0` buyer states `true`
      unconditionally. Its surrender of an existing-rule deal before availability takes
      effect at an upgraded seller, but it cannot verify the claim, reports delivery
      unknown and files no payer case. The design says a deployed client refuses only the
      new option; D10 as written does not cover this. The repository's package-versions
      rule, "Before 1.0.0", owes a released client no compatibility.

- [x] 8.2 Refuse, on a deal whose delivery record carries a paid term, both a
      seller-authenticated refund request and the `refund` failure action: no
      `reverse` is sent, and the deal's return follows its `delivery_end` filing. Keep
      both paths for every other deal. Verify by application integration in each
      storefront: a paid-term record's refund is refused with no `reverse`; an
      existing-rule deal's refund and failure action behave as today.

      Note: `EndSession.is_paid_term` is the one reading. VM: the refund route answers 409
      and the `refund` failure action reports `skipped`, `paid_term`; bare metal:
      `refund_payment` refuses 409. No `reverse` is sent. Application integration:
      VM `test_payment_settlement.py` (refund refused; failed delivery with
      `release_capacity` and `refund` sends no reversal and records one filing intent),
      bare metal `test_payment_settlement_client.py` (refund refused). The filing intent
      comes from the failure's end, which `release_capacity` records, not from the
      `refund` action. The paid term is written onto the stored record, since no
      production path sets one before section 16. Existing-rule refunds and failure
      actions are covered by the suites' unchanged tests.
      Outside the plan: the lifecycle submit path also refuses `reverse` and `stop` on a
      paid-term deal (`SellerServicing.submit`), which an administrator command would
      otherwise reach; library integration `test_watch_and_seller.py`.

- [x] 8.3 Verification point: both storefronts' lifecycle and refund tests pass. The
      functional checks pass.
      End-to-end: `e2e_vm_rate_servicing` and `e2e_bare_metal_rate_servicing` run the
      buyer's surrender on delivered deals. No scenario refunds a paid-term deal until
      section 21.
      Note: pre-commit on this tree: `after-functional-change` passed and `validate-local`
      passed (`dist-clean`, `check-packaging`, every suite). Its `check-repository` failed
      one of 8 checks, citations, on the launcher defect (`scripts/check_citations.py: 1:
      Syntax error`); `make check-repository` run separately with
      `CHANGE_WORKFLOW_PYTHON` set passed all 8. An earlier run stopped on a timing flake
      in the API-credit storefront's close retry, recorded as unowned in the change
      index. `failure_actions.py` and `deal_controls.py` needed no
      change. End-to-end: as above; neither lane scenario surrenders before availability,
      and no scenario refunds a paid-term deal until section 21. No validation owed.

## 9. Bare-metal settlement reads the signed duration (#378)

Delivers #378's correction with its reproduction (D7; `settlement-servicing`,
"Bare-metal settlement reads the signed duration from the Agreement"). Touches
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/settlement_service.py`.

- [x] 9.1 First add the exact signed-duration reproduction as a failing test (application
      integration through the bare-metal storefront's typed client). It takes an
      on-demand option whose authored `duration_seconds` was omitted, signed with the
      resolved 86400 seconds and approved. Settlement requested without
      `duration_seconds` is refused today with a 409 duration mismatch, leaving no
      delivery commitment. Record the failure in the section's notes.

      Note: application integration, `test_rate_delivery.py`,
      `test_a_deal_signed_without_a_duration_settles_for_the_agreed_one`; its world
      states the pools' relative lease bound as 86400 s. Before the source change the
      bare-metal storefront suite had that one failure (815 passed): the settle call
      answered 409, "accepted physical terms differ from the Agreement". The refusal is
      in `physical_terms`, ahead of the receipt check, so nothing is committed.
- [x] 9.2 Make settlement take the paid duration from the Agreement's agreed top-level
      projection rather than comparing the message's absent `duration_seconds` with the
      resolved horizon. Keep the signed terms unchanged. Verify: 9.1's test passes,
      settlement proceeds with 86400 seconds, an exact retry adopts the same
      commitment, and a message whose stated duration differs from the Agreement's is
      still refused.

      Note: `physical_terms` holds the recorded terms to the Agreement's
      `duration_seconds` and compares the signed message's duration only when it states
      one. 9.1's test settles twice: the Agreement bytes are unchanged, the commit runs
      86400 s, the retry reserves nothing more and provisioning begins once. A differing
      stated duration cannot be negotiated through the application, so it is a unit
      test, `tests/unit/test_settlement_terms.py` (doubles through the service's
      constructor): omitted and equal durations pass, another is refused. Bare-metal
      storefront suite: 819 passed. `run test-before --at ef6b8e4c` (the section's
      starting commit; the integration test with its helper `recurring_world.py`):
      9.1's test fails with the 409, and the unit test's omitted case fails; its other
      two cases hold before and after. Against the round's base the file fails for
      reasons of earlier sections, which shows nothing about this one.
- [x] 9.3 Verification point: the reproduction and the bare-metal settlement tests pass.
      The functional checks pass. The section's notes record that the full source and
      both repeat attempts are for independent verification before product acceptance,
      and that the historical live operation is reconciled outside this change (D7).
      End-to-end: `e2e_bare_metal_recurring_purchase` settles a bare-metal on-demand
      deal but does not omit the duration; the focused test owns the reproduction, and
      no scenario is owed.

      Note: pre-commit on this tree: `after-functional-change` and `validate-local`
      passed (`dist-clean`, `check-packaging`, every suite). Its `check-repository` failed
      one of 8 checks, citations, on the launcher defect recorded in the change index
      (`scripts/check_citations.py: 1: Syntax error`); `make check-repository` run
      separately with `CHANGE_WORKFLOW_PYTHON` set passed all 8.
      #378's full source and both repeated attempts remain for independent verification
      before product acceptance. The historical live operation is reconciled outside
      this change (D7). End-to-end: as above, confirmed; no scenario is owed. No
      validation owed.

Triage of round 1, the fix commit's checks, run once for the fixes noted under sections
4, 5 and 7:
- Suites, all passing: SSH access probe unit 32, integration and real `sshd` 12
  (external-process integration); `compute_delivery` 169 (unit and library integration);
  bare-metal storefront 822 and VM storefront 1173 unit (1 skipped) and 782 integration,
  run before the fresh-context check's edits; `validate-local` ran every suite after them.
- `test-before` at `a944d227` (with `TEST_BEFORE_DIST=dist` for the storefronts): the
  `sshd` cases 2 failed, 7 passed; the library's verification file 22 failed, most because
  `diagnose` did not exist, so it shows less than the reproductions run before the fix;
  bare metal 2 of 18 and 1 of 10 failed, VM 2 of 18 and 1 of 7 failed, each on the digest
  or the blocked probe.
- `change-workflow run pre-commit`: `after-functional-change` and
  `pre-commit-functional` (`validate-local`) passed; `check-repository` failed citations
  alone on the launcher defect recorded in the change index, and passed all 8 checks run
  separately with `CHANGE_WORKFLOW_PYTHON` set.
- Fresh-context check, one run, reading and search only. Fixed: the adapters take their
  probe instead of having it patched, their mapping tests moved to unit; a pin of a type
  the client never offers no longer raises; the README states the ordering; a
  continuation needing repair is diagnosed too. Declined: an Alkahest deal is not
  diagnosed by its settlement job, since it has no verification target; bare metal's
  caller of a drive waits for the check, as decided. It did not read every document
  `config load` names, nor `path.py` whole.

Merge review (82 F1, F2), the fix commit's checks, run once for the fixes noted under
sections 1 to 5. F2 was checked over the docstrings and comments the change added to
non-test source, from a listing of them.
- Suites, all passing: SSH access probe unit 44, integration and real `sshd` 12
  (external-process integration); provisioning contracts 218; `compute_provisioning` 648;
  `compute_delivery` 169; bare-metal adapter 150 (run again after the last edit); VM adapter
  312; bare-metal storefront 822; VM storefront 783 in its last summary;
  `test_check_doc_citations.py` 19 (unit).
- Fresh-context check, one run, reading only. Fixed: the test cites `connect`'s `config`
  contract; the bare-metal identity docstring keeps why the pin read is sound; D4 names the
  failures the unit test alone proves. It found no other problem.
- `change-workflow run pre-commit --base origin/dev`: `after-functional-change`,
  `pre-commit-functional` and `pre-commit` each passed, exit 0.

## 10. The paid-term rule is explicit in the signed terms

Delivers:
- the versioned `lifecycle.delivery` group;
- core `Agreement`'s `paid_term_start`, required exactly with the group;
- the option's refusal of a flat `delivery_deadline_seconds` beside it;
- `readiness_seconds` in the lifecycle query projections.

(D3, D8; `deal-lifecycle`, "A settlement option states price, settlement and lifecycle",
"The paid-term rule is explicit in the signed terms" and "Dispute timing terms are
bounded".) Touches:
- `kit/deal-lifecycle/src/market_deal_lifecycle/terms.py` and `projections.py`;
- `core/src/market_core/schemas.py`;
- the default buyer's terms policy in `kit/settlement-runtime`.

- [ ] 10.1 Add `lifecycle.delivery` (`version` 1, positive `readiness_seconds`) to the
      lifecycle codec. Refuse an option carrying both it and `delivery_deadline_seconds`.
      Bound a paid-term option's `dispute_window_seconds` below by the larger of
      `readiness_seconds` and the reconciliation bound of 300 seconds, plus the
      authority's minimum. Verify with unit tests in
      `kit/deal-lifecycle/tests/unit/test_terms.py`:
      - "A paid-term option is encoded";
      - both terms together refused;
      - "A paid-term option's window covers both deadlines" (360 seconds);
      - every existing option still decodes to the same bytes.
- [ ] 10.2 Add `paid_term_start` (`verified_delivery` or `start_utc`) to core's
      `Agreement`, required exactly when the option carries `lifecycle.delivery` and
      refused otherwise. Verify with unit tests: an Agreement of each mode round-trips;
      one carrying it without the group, or the group without it, is refused; an
      existing Agreement's canonical bytes and digest are unchanged.
- [ ] 10.3 Expose `readiness_seconds` in the lifecycle query projections that expose
      `delivery_deadline_seconds`, through which the registry projects it (D19, the
      registry's row). Verify with the projections' unit tests and the registry's
      query tests.
- [ ] 10.4 Make the default buyer's terms policy
      (`kit/settlement-runtime/src/market_settlement_runtime/buyer_terms.py`) accept a
      compute option carrying the paid-term delivery term in place of
      `delivery_deadline_seconds`. It refuses an option with neither, unless opted out,
      and refuses a paid-term option whose dispute window fails 10.1's bound
      (`deal-lifecycle`, "The delivery deadline is the availability term the clause
      sets within the site's ceiling" and "Dispute timing terms are bounded"). Verify
      with the buyer-terms unit tests: "A default buyer meets an option without a
      deadline", the 360-second bound refused below and accepted at it, and existing
      options decided as before.
- [ ] 10.5 Verification point: the codec, core schema, projection and buyer-terms tests
      pass. The functional checks pass.
      End-to-end: `e2e_vm_payment_purchase` and `e2e_bare_metal_payment_deal` carry
      existing options whose bytes must be unchanged; the paid-term scenarios are
      section 21's.

## 11. Acceptance states the mode, and storefronts publish paid-term options

Delivers:
- acceptance recording `paid_term_start` from the buyer's requested start;
- both storefronts publishing a paid-term option only on Arkhai payments compute
  options priced as a prepaid `once` part, with `readiness_seconds` within the pool's
  deadline;
- settlement configuration's switch, the selected payments revision and the pinned
  statement signers, all off by default.

(D3, D8, D17, D23; `negotiation-protocol`, "Acceptance states the paid-term mode and
refuses an unpreparable start", its mode clause; `deal-lifecycle`, "The delivery
deadline is the availability term the clause sets within the site's ceiling" and "The
paid-term rule is offered only on signed support valid through approval", its
configuration clause.) Touches:
- `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`;
- the settlement configuration in `kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`;
- `kit/settlement-runtime`'s publication;
- both storefronts' `negotiation_runtime.py`, settings and values schemas.

- [ ] 11.1 Record the Agreement's `paid_term_start` at acceptance when the accepted option
      carries `lifecycle.delivery`: `verified_delivery` for no start or "now", and
      `start_utc` for a requested start. Leave every other acceptance without it.
      Verify with the negotiation runtime's tests: "A buyer asks for now", and a
      requested start records `start_utc`.
- [ ] 11.2 Add the settlement-configuration keys: the switch, off by default; the selected
      payments contract revision; and the pinned identities of the payments and
      dispute-authority statement signers. The storefront refuses to start with the
      switch on and either identity or the revision missing. Add the keys to both
      storefronts' values schemas. Verify with the settlement-configuration tests
      (`kit/arkhai-payments/tests/test_settlement_config.py`) and both storefronts'
      configuration and values-schema tests.
- [ ] 11.3 Publish, only while the switch is on and the revision selected, a paid-term
      variant of an Arkhai payments compute option priced as a prepaid `once` part,
      carrying `lifecycle.delivery` and no `delivery_deadline_seconds`, beside its
      legacy option under its own option identity. Never offer the variant on a rate
      option, Alkahest or API credits (D8). Refuse a readiness allowance above the
      deadline the site's pool resolves. Verify by application integration through
      each storefront's publication tests:
      - "A readiness allowance exceeds the site's ceiling" publishes no paid-term
        option;
      - the switch off publishes exactly today's options;
      - the switch on adds the variant beside the unchanged legacy option.
- [ ] 11.4 Verification point: the negotiation runtime's, settlement configuration's and
      both storefronts' publication tests pass. The functional checks pass.
      End-to-end: the lanes' storefronts keep the switch off until section 21, so
      `e2e_vm_payment_purchase` and `e2e_bare_metal_payment_deal` see today's options
      unchanged.

## 12. A paid-term mandate's once part ends at the latest end its term can reach

Delivers the payments kit's mandate rule and the buyers' exact re-derivation (D19, the
payments kit's row; `settlement-servicing`, "A paid-term mandate's once part ends at the
latest end its term can reach", "Mandate holds and approval follow the option's timing"
and "The payments mandate is derived exactly from the Agreement"). Touches
`kit/arkhai-payments/src/market_arkhai_payments/mandates.py` and `buyer.py`, and both
compute buyers. The once-accounting draft (#387) touches the same derivation; keep its
accounting contract.

- [ ] 12.1 Derive a paid-term Agreement's prepaid `once` part end:
      - immediate: `ceil(approval expiry + readiness_seconds + duration_seconds)`;
      - scheduled: `ceil(start_utc + duration_seconds)`.

      Its hold runs after that end by the dispute window. Leave the existing rule's
      derivation unchanged, a fractional `start_utc` included. Verify with unit tests
      in `kit/arkhai-payments/tests/test_mandates.py`:
      - "An immediate paid-term mandate" (17100 seconds);
      - "A paid-term Agreement's part end follows its rule", where delayed approval
        does not shift the end;
      - "An existing Agreement with a fractional start" (#346's retained counterexample,
        mapped unchanged);
      - every existing mandate vector unchanged.
- [ ] 12.2 Make both buyers re-derive the paid-term mandate exactly before approval and
      refuse a mismatch. Verify with `kit/arkhai-payments/tests/test_buyer.py` and each
      buyer's purchase tests: an equal derivation approves; a once part end differing
      by one second is refused before approval.
- [ ] 12.3 Verification point: the payments kit's and both buyers' tests pass. The
      functional checks pass.
      End-to-end: `e2e_vm_payment_purchase` and `e2e_bare_metal_payment_deal` derive
      existing-rule mandates, which must be unchanged.

## 13. Signed support statements, the buyer's recheck, and the doubles

Delivers:
- the payments and dispute-authority support statements, their verification and the
  buyer's recheck;
- the clients' reads of the statements;
- the lane doubles: each serves a statement, the payments double refuses an
  unsupported approval and holds the derived once part, and the mediation double rules
  a paid-term filing as the full return.

(D6, D17, D19's in-repository rows, D26; `deal-lifecycle`, "The paid-term rule is
offered only on signed support valid through approval" and "A paid-term deal is
returned in full on non-delivery and on a seller's early end".) Touches:
- `kit/arkhai-payments/src/market_arkhai_payments/client.py`;
- `kit/arkhai-mediation/src/market_arkhai_mediation/client.py` and its contract data;
- `kit/deal-lifecycle/src/market_deal_lifecycle/configuration.py`;
- both buyers and `kit/settlement-runtime/src/market_settlement_runtime/buyer_terms.py`;
- `tools/payments-lane-double` and `tools/mediation-lane-double`.

- [ ] 13.1 Add models and signature verification for the payments support statement
      (`arkhai.payments.support` version 1) and the dispute authority's signed
      description with its `paid_term` entry. Add one verifier that, given a pinned
      identity, the selected revision and the instant a statement must hold through,
      accepts only a statement that:
      - is signed by that identity;
      - names `paid_term.v1` and the revision;
      - has `issued_at` not after the reader's clock and `valid_until` at or after the
        instant.

      It names the failed rule otherwise. Verify with unit tests covering each refusal:
      unsigned, another identity, another revision, expired, not yet issued, and the
      rule absent.
- [ ] 13.2 Add the payments client's read of its support statement and the mediation
      client's read of the signed description, each keeping the exact bytes read. Verify
      with the clients' unit tests against recorded bodies, and refuse an unsigned
      description.
- [ ] 13.3 Make each buyer fetch both external statements again immediately before
      approving a paid-term mandate, and approve only while both pass 13.1's verifier on
      its own clock through the approval expiry. Keep the bytes as evidence items, and
      trigger no read for a legacy option. Verify with each buyer's purchase tests:
      - "The dispute authority's statement lapses before approval": no approval and no
        charge;
      - a legacy option reads no statement.
- [ ] 13.4 Make the payments lane double:
      - serve a statement signed by its fixture key;
      - refuse to approve a mandate whose Agreement carries `paid_term_start` outside
        the revision it serves;
      - hold the derived once part.

      Make the mediation lane double sign its description with a validity and the
      `paid_term` entry. It rules a payee-cause `delivery_end` on a paid-term Agreement,
      filed or signed by the seller, mechanically as the full return (zero net charge,
      no fee, no earnings, no open extension), and leaves a buyer's own payee-cause
      filing to its operator control. Keep each double mirroring its producer as
      `docs/guidance/repository/lane-doubles.md` requires; a fixture's proof never
      enables the rule in a hosted environment. Verify with each double's own tests.
- [ ] 13.5 Verification point: the statement, client, buyer and double tests pass. The
      functional checks pass.
      End-to-end: the doubles' statements and rulings are exercised by section 21's
      paid-term scenarios; until then `e2e_vm_payment_purchase` and the dispute rows
      (`e2e_vm_rate_dispute`, `e2e_bare_metal_rate_dispute`) must be unchanged.

## 14. The site admits a preparation window at reserve

Delivers:
- `preparation_start_utc` at reserve, in the replay identity only when given, in
  overlap and projection;
- the first commit checked against the reserved interval;
- a prepared lease's activation from its preparation start, with its deadline at the
  lease start;
- the field on the reservation view and the compute contract's `LeaseView`.

(D18, D23's site part; `site-capacity`, "Reserve replay is keyed by the deal's
placement", "Commit begins a lease once and never resurrects one", "Activation records
its instant once and changes nothing else", "Commit records an activation deadline on
the site's own clock" and "A reserve may admit a preparation window before the lease
start"; `compute-provisioning-contract`, "A lease view shows a preparation start".)
Touches:
- `kit/site/src/market_site/ledger.py`, `http_models.py` and `projections.py`;
- the provisioning service's `openapi.json` and `provisioning/compute/client/` (the
  separate site client was removed by the base);
- `provisioning/compute/contracts/src/compute_provisioning_contracts/contracts.py`.

The capacity-probe pull request (#335) touches the same site code; keep its contract.

- [ ] 14.1 Accept `preparation_start_utc` on reserve. Record it in `placement_request`
      only when given, so every recorded legacy request still replays equal to
      itself. Admit and count the reservation from it in every overlap computation and
      in projected capacity, and store it on the reservation, with the ledger's
      migration. Echo it in the reserve answer. Verify with library integration in
      `kit/site/tests/integration/test_ledger.py`:
      - "A scheduled deal reserves a preparation window";
      - "A reserve without a preparation window";
      - "A replay drops the preparation start" refused;
      - "A legacy placement is replayed after the upgrade";
      - overlap refusing a reservation inside another's preparation window.
- [ ] 14.2 Refuse, with a 409 and nothing written, a first commit naming a window
      outside the interval its reserve recorded, on every windowed reservation. A
      prepared reservation's first commit must name exactly the reserved lease start
      and end; a commit inside the interval is admitted. Verify with the site's
      integration tests: "A first commit names more than was reserved", and every
      existing commit test unchanged.
- [ ] 14.3 Admit activation of a prepared lease from its preparation start, and record
      its activation deadline at the lease start. An immediate commit's
      `delivery_deadline_seconds` is bounded by the pool's ceiling as today. Verify
      with the site's integration tests: "A prepared lease is activated during
      preparation", "A prepared lease is committed", and the existing deadline
      scenarios unchanged.
- [ ] 14.4 Show the field on the site's reservation view and as an optional, nullable
      `preparation_start_utc` on `LeaseView`. Pass it through the site client's
      reserve call. Verify with unit tests of `LeaseView` ("A prepared lease is read";
      an older body without it parses) and the site client's tests.
- [ ] 14.5 Verification point: the site's integration tests, its migration test, the
      contracts' and the site client's tests pass. The functional checks pass.
      End-to-end: `e2e_deal`, `e2e_bare_metal_deal` and `e2e_vm_activation_lapse`
      reserve, commit and activate unprepared leases and must be unchanged; a prepared
      lease is section 21's.

## 15. Provisioning states its support, and the storefront's preflight at acceptance

Delivers:
- provisioning's support field on its signed status read;
- each storefront's preflight before the mandate is returned: both statements, the
  site's preparation-window support for a scheduled acceptance, and provisioning's
  support;
- the earliest scheduled start counted from the approval expiry;
- the refusal of a requested start while the domain's scheduled activation is held;
- `compute-delivery`'s keys `b` and `scheduled_activation_enabled`, both defaulted off
  or safe.

(D2's hold, D17, D21; `compute-provisioning-contract`, "Provisioning's status read
states the contracts it serves"; `deal-lifecycle`, "The paid-term rule is offered only
on signed support valid through approval"; `negotiation-protocol`, "Acceptance states
the paid-term mode and refuses an unpreparable start"; `compute-delivery`, "A scheduled
paid-term deal is armed before its start and opened at it", its hold clause.) Touches:
- `provisioning/compute/contracts/src/compute_provisioning_contracts/system.py` and
  the service's status controller;
- both storefronts' `negotiation_runtime.py`, settings and values schemas;
- the site's signed projection.

- [ ] 15.1 Add the additive support field to `SystemStatusResponse`, beside
      `provisioning_contract_version` and `provisioning_contract_supported_majors`.
      The service names `compute.endpoint-identity` schema version 1 there, and
      section 17 adds the gated fulfillment. A degraded 503 body carries it, and the
      unauthenticated liveness probe's `HealthResponse` never does. Verify by
      application integration through the typed client's `get_system_status`:
      - "A degraded service still states its support";
      - the liveness body names no support;
      - a body without the field parses with no support ("An older service is read").
- [ ] 15.2 Add the site's signed statement of support for preparation windows to its
      projection, read by the storefront's site client. Verify with the site's
      projection tests, and an older projection without it reading as no support.
- [ ] 15.3 Add `compute-delivery`'s storefront keys: the clock bound `b`, and
      `scheduled_activation_enabled`, off by default and read at each acceptance. Add
      them to both storefronts' settings and values schemas. Verify with both
      storefronts' configuration and values-schema tests.
- [ ] 15.4 At each paid-term acceptance, before the mandate is returned, require:
      - both statements passing 13.1's verifier through the approval expiry plus `b`;
      - for a requested start, the site's preparation-window support and
        provisioning's gated-fulfillment support;
      - for every paid-term acceptance, provisioning's endpoint-identity support.

      Refuse otherwise with a named reason, keeping the bytes relied on as evidence
      items. Also refuse:
      - a requested start earlier than the approval expiry plus `readiness_seconds`,
        naming the earliest start;
      - any requested start while `scheduled_activation_enabled` is off, naming the
        held activation.

      A legacy option triggers none of these reads. Verify by application integration
      through each storefront's negotiation tests:
      - "An unsigned statement";
      - "Provisioning predates the gate";
      - "An immediate acceptance on a site without preparation windows";
      - "A buyer asks for a start too soon" (12:45);
      - "Scheduled activation is held in the domain";
      - "Scheduled activation is enabled in the domain" (the key set in the test's
        configuration only);
      - a legacy acceptance reading nothing.
- [ ] 15.5 Verification point: the provisioning status tests, the site projection tests,
      and both storefronts' configuration and negotiation tests pass. The functional
      checks pass.
      End-to-end: the lanes keep the rule off until section 21, whose scenarios
      exercise the preflight; `e2e_vm_payment_purchase` and
      `e2e_bare_metal_payment_deal` must be unchanged.

## 16. An immediate paid-term deal's term runs from durable usable access

Delivers the immediate deal end to end in both storefronts:
- the envelope reserved, held and committed with `readiness_seconds` as its deadline;
- the pass journaled before activation;
- billing start, and `available` with the paid term's end in its transaction;
- truncation to `available_at + duration + b`;
- non-delivery at the commitment plus `readiness_seconds`;
- recovery and cleanup;
- the delivery read's immediate fields.

(D1, D5, D11, D12, D15, D23; `compute-delivery`, "Delivery commits the Agreement
window", "Activation precedes billing start and availability", "Availability and
convergence have explicit meanings", "Credentials are disclosed only through a live,
admitted read", "An immediate paid-term deal's term runs from durable usable access"
and "A paid-term deal recovers without changing its evidence or term"; `deal-lifecycle`,
"Non-delivery is established at the delivery deadline" and "Payee-caused ends return
held unserved value".) Touches:
- `domains/compute/delivery/src/compute_delivery/path.py`, `window.py` and
  `recovery.py`;
- end service in `kit/deal-servicing`;
- both storefronts' delivery wiring, including the VM acceptance hold in
  `domains/vms/storefront/src/market_storefront/negotiation_runtime.py`.

- [ ] 16.1 Make the delivery path reserve, hold and commit an immediate paid-term deal's
      envelope, from its start to `ceil(approval expiry + readiness + duration) + b`.
      The commit carries `readiness_seconds` as `delivery_deadline_seconds`. Write the
      paid term's mode, allowance and duration on the delivery record at commitment.
      Verify with unit tests in `domains/compute/delivery/tests/unit/test_window.py`
      and library integration in `test_drive_commit.py`: "An immediate paid-term deal
      commits its envelope" (12:00:00 through 16:45:05, 1800 seconds), and the
      existing-rule commits unchanged.
- [ ] 16.2 Gate an immediate paid-term deal's activation on its journaled pass (section
      5). Then run activation, billing start, and `available` with the paid term's end
      written once in that transaction. Then truncate the lease to `available_at +
      duration + b` through the existing idempotent truncation, never recorded as an
      end. Establish non-delivery when `available` is not durable by the commitment
      plus `readiness_seconds`. Verify with library integration in
      `domains/compute/delivery/tests/integration/test_drive_delivery.py` and
      `kit/deal-servicing/tests/integration/test_deadline_barrier.py`:
      - "Delivery usable early in the allowance";
      - "An immediate paid-term deal passes its readiness allowance";
      - a failed check leaving the deal in progress until its deadline;
      - the credential read refused before `available`.
- [ ] 16.3 Recover each step from the journaled records: activation repeated by
      reservation, truncation to the same end, and the first recorded instant
      returned. Verify with library integration in `test_recover_deliveries.py`:
      - "Recovery delays availability" (12:20:02 through 16:20:02);
      - "A crash after availability and before truncation";
      - the evidence and the paid term unchanged across each.
- [ ] 16.4 Release an envelope ended before availability through end service's
      no-dispatch path, and return its remainder after truncation (D12). Verify with
      library integration: an end before availability releases the whole envelope,
      and "The paid term ends naturally" ends at 16:07:14 classified `terms`, with
      nothing filed.
- [ ] 16.5 Fill the delivery read (section 7) for an immediate paid-term deal: `rule`
      `paid_term.v1`, `paid_term_start` `verified_delivery`, its availability, paid
      term and verification item. Prove that a deal whose Agreement carries
      `paid_term_start` carries a paid term on its record, so section 8's refusal
      applies to it. Verify by application integration through each storefront's typed
      client:
      - "A buyer reads before availability": digests only;
      - a delivered immediate deal's read;
      - an immediate deal never usable files its never-delivered claim with no
        reversal sent, and a seller refund for it is refused;
      - a seller's early end after use files `delivery_end(cause=payee,
        delivered=true)`.
- [ ] 16.6 Verification point: the delivery library's unit and integration tests,
      deal-servicing's, and both storefronts' delivery-path, recovery and lifecycle
      tests pass. The functional checks pass.
      End-to-end: section 21 adds `e2e_vm_paid_term` and `e2e_bare_metal_paid_term`
      for this behaviour. Until then `e2e_deal`, `e2e_bare_metal_deal` and both
      payment scenarios must be unchanged.

## 17. Provisioning installs a scheduled deal's access gate

Delivers the gated fulfillment:
- the request form an older service refuses: a VM requirements field its strict model
  refuses, and a new bare-metal materialization kind;
- the per-deal gate key generated on the host, its public half in the create or grant
  fact and in the endpoint-identity record;
- the tenant user's `AuthorizedKeysCommand`, which asks the named storefront over TLS
  with each question signed by the gate key, caches an open answer, and stays closed
  when unreachable;
- on bare metal, an empty `AuthorizedKeysFile`;
- the status field naming the gated fulfillment.

(D24 (a), (d), (d′), (d″) and (g), D25's gate key; `physical-provisioning`, "A scheduled
deal's access gate is installed while arming"; `compute-provisioning-contract`,
"Provisioning serves each fulfillment's endpoint identity" (its gate key) and
"Provisioning's status read states the contracts it serves".) Touches the provisioning
contracts and service, both adapters and codecs, both roles, and the mock profile. The
callback-retry pull request (#426) touches the same service; keep its retry contract.

- [ ] 17.1 Add the gate to the request: the storefront's origin and the deal's identity,
      with no secret. In VM it goes in a requirements field the strict model of a
      service that predates it refuses; in bare metal, in a new materialization kind
      that an older adapter does not accept. Verify with the adapters' tests:
      - a gated request is accepted;
      - "An older bare-metal service receives a gated grant" refuses the kind and
        installs nothing;
      - an older VM model refuses the field;
      - "A grant without a gate" installs the buyer's key as today.
- [ ] 17.2 In both roles, for a gated request:
      - generate the gate key pair on the host, its private half readable only by the
        gate's command;
      - report the public half in the create or grant fact;
      - install, for the tenant user alone, the `AuthorizedKeysCommand` (D24 (a),
        (d′), (g));
      - write no buyer key to `authorized_keys`, and on bare metal leave the tenant's
        `AuthorizedKeysFile` empty.

      The private half enters no job result, log or export. Verify with the VM IaC
      native tests and the bare-metal role's tests (library integration through real
      `ansible-playbook`), and with the gate command's own tests against a loopback
      TLS double of the storefront:
      - "A scheduled VM deal is armed";
      - the command returns the buyer's key only on an open answer from the named
        origin;
      - it caches the answer;
      - it stays closed on a refused, unsigned, other-origin or unreachable answer.
- [ ] 17.3 Carry the gate key's public half through both codecs into the
      endpoint-identity record. Name the gated fulfillment in the status field. Make
      the mock profile's default facts carry it. Verify with the service's
      application-integration tests:
      - "A gated fulfillment's identity" (the guest's host key and the gate key's
        public half, no private key);
      - the status field naming both supports.
- [ ] 17.4 Verification point: the adapters', codecs', roles' native and gate-command
      tests and the service's identity and status tests pass, with `make -C
      domains/vms/provisioning/iac validate-playbooks` and `make
      test-provisioning-iac-native`. The functional checks
      pass.
      End-to-end: section 21's scheduled scenarios exercise the gate through the lane's
      SSH endpoint double. The pipeline's `native-ansible-gate` job runs the roles'
      native tests. No scenario runs the roles on a real host; that is the real-host
      qualification D2 holds scheduled activation behind, owed by no scenario here.

## 18. The storefront answers the gate on its own clock

Delivers each storefront's gate route, answering a host's signed question by the
credential read's admission (the deal armed, the storefront's clock at or past
`start_utc`, end service admitting `DISCLOSE`):
- it verifies the question against the record's gate key, answering nothing else;
- it journals its `closed` answer to the arming probe's question;
- it journals the first open answer as `opened_at`, once;
- `compute-delivery`'s key for the gate's storefront origin.

(D24 (b), (c), (e) and (f), D2; `compute-delivery`, "A scheduled deal's access opens by
the storefront's decision" and "Credentials are disclosed only through a live, admitted
read".) Touches both storefronts' routes and delivery wiring, settings and values
schemas, and end service's admission in `kit/deal-servicing`.

- [ ] 18.1 Add the gate route to both storefronts, through one admission shared with the
      scheduled credential read. Verify each question's signature against the deal's
      endpoint-identity record. Answer `closed` with a reason before the start or
      while unarmed, and `open` from the start. Journal the `closed` answer to an
      arming question, and the first `open` as `opened_at`, once. Verify by
      application integration through each storefront's typed client:
      - "A repeat renter tries before the start" (closed, `not_started`);
      - "The gate opens at the start" (`opened_at` 09:00:00, journaled once across
        retries);
      - "A question signed with another key" answered nothing open with nothing
        journaled;
      - "A scheduled buyer reads at its start" (08:59:59 refused, 09:00:00 admitted by
        the same admission).
- [ ] 18.2 Add the storefront-origin key the gated request names to `compute-delivery`'s
      storefront keys, in both storefronts' settings and values schemas. A scheduled
      acceptance is refused while it is unset. Verify with both storefronts'
      configuration tests and a negotiation test of the refusal.
- [ ] 18.3 Verification point: both storefronts' gate, credential and configuration tests
      and deal-servicing's admission tests pass. The functional checks pass.
      End-to-end: section 21's scheduled scenarios; none owed here.

## 19. A scheduled deal is armed before its start and opened at it

Delivers the scheduled path in the delivery library:
- waiting until the preparation window's start;
- dispatch, prepared activation, billing start and the disclose authorization inside it;
- the arming probe, journaled as `delivery_arming`, and armed only with the gate's
  journaled `closed` answer;
- non-delivery at the start when unarmed;
- one opening probe at the start, accepted within `δ` (10 seconds), as the
  `delivery_verification` pass;
- `available` recorded as established, never backdated;
- non-delivery when refused or unanswered within `δ`, or when `available` is not
  durable by the start plus `r` (300 seconds);
- recovery.

(D2, D15, D22; `compute-delivery`, "A deal that starts later waits for its start", "A
scheduled paid-term deal is armed before its start and opened at it", "Availability
and convergence have explicit meanings" and "A paid-term deal recovers without changing
its evidence or term"; `deal-lifecycle`, "Non-delivery is established at the delivery
deadline".) Touches `domains/compute/delivery/src/compute_delivery/path.py`, `window.py`,
`progress.py` and `recovery.py`, and end service's deadline rule in `kit/deal-servicing`.

- [ ] 19.1 Reserve and hold a scheduled paid-term deal's signed window with its
      `preparation_start_utc` at `start − readiness_seconds`. Send it only to a site
      whose signed projection states support (section 15). Require the reserve answer
      to echo it exactly, or else release the reservation: refuse the acceptance whose
      hold it was, or end the deal as a start failure with the full return (D18).
      Commit with no deadline field. Verify with library integration in
      `test_drive_commit.py`: the prepared reserve; an answer without the echo released
      and ended; "A site withdraws support after acceptance" established as the
      seller's non-delivery.
- [ ] 19.2 Have `drive` wait until the preparation start, returning `waiting` with that
      wake time. Inside the window, dispatch, activate the prepared lease, start
      billing and make the disclose authorization durable. Run the arming probe (the
      pinned host key and tenant seen, the buyer's key refused) and journal it as
      `delivery_arming`. Record `armed_at` only once the storefront's `closed` answer to
      that probe's gate question is journaled. Verify with library integration in
      `test_drive_dispatch.py` and `test_drive_delivery.py`:
      - "A scheduled paid-term deal is prepared before its start";
      - "A prepared lease is activated during preparation";
      - "An armed scheduled deal is not available";
      - "The host cannot reach the storefront while arming".
- [ ] 19.3 At the start on the storefront's clock, send one opening probe. Journal an
      acceptance by the pinned host within `δ` as the pass, and record `available` as
      established, keeping the signed window as the paid term with no truncation.
      Establish non-delivery:
      - at the start when unarmed;
      - when the probe is refused, presents another host key, or goes unanswered by
        the start plus `δ`;
      - when `available` is not durable by the start plus `r`.

      On non-delivery, revoke the read and the gate, tear down and file the full
      return. Verify with library integration and end service's deadline tests:
      - "A scheduled deal opens at its start";
      - "A scheduled deal is not armed by its start";
      - "A scheduled deal's opening fails";
      - "A scheduled paid-term deal cannot be reconciled";
      - "The storefront is down across the start".
- [ ] 19.4 Recover from the journaled records. Verify with library integration in
      `test_recover_deliveries.py`:
      - "The storefront recovers within the reconciliation bound" (`available` at 09:03,
        term still 09:00:00 through 13:00:00);
      - "A scheduled deal's opening was journaled but its availability was not"
        (non-delivery at 09:05, recorded at recovery);
      - the evidence unchanged.
- [ ] 19.5 Verification point: the delivery library's and deal-servicing's tests above
      pass. The functional checks pass.
      End-to-end: section 21's scheduled scenarios; none owed here.

## 20. Both storefronts serve scheduled paid-term deals

Delivers the scheduled path's composition in both storefronts:
- the gated create or grant dispatched in preparation;
- the arming and opening probes through the port;
- the scheduled credential read admitted at the start by the gate's admission;
- the delivery read's scheduled fields (the arming item, `opened_at`);
- the VM acceptance hold placed with the preparation start.

(D2, D5, D18's storefront fence, D22, D24; `compute-delivery`, "Credentials are
disclosed only through a live, admitted read" and "A scheduled deal's access opens by
the storefront's decision"; `deal-lifecycle`, "The buyer reads its deal's delivery
record through a signed delivery read".) Touches both storefronts' delivery wiring,
`domains/vms/storefront/src/market_storefront/negotiation_runtime.py` and
`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/fulfillment_service.py`.

- [ ] 20.1 Dispatch a scheduled deal's create or grant in the gated form (section 17).
      Run its arming and opening probes through each storefront's port (section 5).
      Place the VM acceptance hold with its preparation start, so a lapsed hold's
      replay asks for exactly what was admitted. Verify by application integration
      through each storefront's typed client: a scheduled deal armed before its start
      with nothing disclosed; "A provisioning service predates the gate" ending in
      non-delivery with the full return.
- [ ] 20.2 Admit a scheduled deal's credential read by the gate's admission, armed and at
      or past the start. Fill its delivery read: `paid_term_start` `start_utc`, the
      arming item, `opened_at`, `available_at` and the signed window as the paid term.
      Verify by application integration:
      - the credential read refused before the start and admitted from it;
      - the delivery read of an opened deal;
      - "The storefront is unreachable after opening", with the host's cached answer
        shown through the gate command's test double.
- [ ] 20.3 Verification point: both storefronts' delivery-path, negotiation, credential
      and delivery-read tests pass. The functional checks pass.
      End-to-end: section 21's scheduled scenarios; none owed here.

## 21. Both compute lanes run the paid-term rule against the doubles

Delivers the integrated DEV acceptance against the doubles for both storefronts and
both modes (D6, D19, D20, D26; every scenario of `deal-lifecycle`, "A paid-term deal is
returned in full on non-delivery and on a seller's early end"). Covers:
- immediate delivery;
- scheduled delivery opened at its start;
- each non-delivery branch: an immediate deal never usable, a scheduled deal not armed
  by its start, and an armed deal whose opening fails;
- a seller's early end after use;
- a duplicate claim adopting its case;
- #346's regression boundary;
- the switch's default leaving the lanes' published options unchanged.

Touches `e2e-tests/`, the lanes' compose stacks and storefront lane configuration, and
an SSH endpoint double for the lanes. Nothing here switches the rule on outside the
lanes, and no scenario runs a real host (D2, D17, D19).

- [ ] 21.1 Add an SSH endpoint double beside the other lane doubles under `tools/`. It
      runs a real OpenSSH `sshd` with a host key the lane's mock provisioning reports
      as the endpoint identity. It accepts the deal's buyer key for its tenant user and,
      for a gated deal, runs the gate command from section 17 against the lane's
      storefront. Point the mock profile's delivered endpoint at it in both lanes. Make
      it mirror its producer, as `docs/guidance/repository/lane-doubles.md` requires,
      and document it in `docs/development/TESTING.md`, "Private Service
      Dependencies", beside the other doubles. Verify with the double's own
      external-process tests.
      Section 3's handoff (3.4): neither mock yet gives this double a key to
      present.
- [ ] 21.2 Add the VM lane scenario module, marked `e2e_vm_paid_term`, and the
      bare-metal lane's, marked `e2e_bare_metal_paid_term`. Each runs on lane time
      with the rule switched on only in its lane configuration and the doubles'
      signed statements, and covers:
      - an immediate deal from acceptance through the pass, `available`, the paid
        term, truncation and its natural end;
      - a scheduled deal armed in preparation, refused before the start, opened at it,
        and delivered for its signed window;
      - an immediate deal never usable;
      - a scheduled deal not armed by its start;
      - an armed deal whose opening probe fails;
      - a seller's early end after use, immediate and scheduled;
      - each of those filed once and returned in full by the mediation double, with no
        fee retained;
      - a filing dispatched again adopting its case;
      - the buyer's delivery read at each point.

      Register both markers in the lanes' marker lists. Verify each scenario passes in
      its lane locally (`make -C e2e-tests test-module MODULE=<marker>`, as
      `docs/development/VALIDATION_RUNBOOK.md` gives it).
- [ ] 21.3 Add #346's regression boundary to the VM lane's existing payment scenario
      (`e2e_vm_payment_purchase`): an existing-rule Agreement with a fractional
      `start_utc` maps under the payments double with its signed Agreement unchanged,
      and the buyer's voluntary end refunds nothing. Verify it passes in the lane.
- [ ] 21.4 Describe the new scenarios and the double in `docs/development/TESTING.md`
      (the compute lanes' rows) and `e2e-tests/README.md`, as lane-double evidence and
      never live evidence. Verify with `make check-doc-citations
      CHANGE=verify-reserved-delivery-before-service`.
- [ ] 21.5 Verification point: both new lane modules and the extended payment scenario
      pass locally against the doubles. The double's tests pass. The functional checks
      pass.
      End-to-end: `e2e_vm_paid_term`, `e2e_bare_metal_paid_term` and
      `e2e_vm_payment_purchase` (#346's boundary), run by the pipeline's VM and
      bare-metal lanes. The helm kind reports them as not run against Helm unless
      `HELM_SCENARIOS` serves them.

## 22. Compatibility under both upgrade orders, and the delivery read's contract

Delivers the compatibility evidence the design requires and D5's consumer contract
(D3, D5, D16, D18, D19, D20, D24 (d″), D25):
- under either upgrade order, a deployed `marketplace-v0.4.0` or `marketplace-v0.5.0`
  buyer refuses only a paid-term option, before acceptance, and still accepts legacy
  options;
- an upgraded storefront services existing Agreements under the existing rule;
- a deployed storefront never calls the new reads;
- an older provisioning service answers 404, refuses a gated request, or states no
  support;
- an older site states no preparation-window support and is never sent a prepared
  reserve;
- the delivery read's published JSON schema and vectors, which a consumer-contract
  test holds the model to.

Touches the compatibility tests of `kit/deal-lifecycle`,
`kit/deal-lifecycle-contracts`, both buyers and both storefronts, and the lifecycle
contracts' published contract data.

- [ ] 22.1 Add the buyer matrix against the deployed releases' models: "A deployed buyer
      meets a paid-term option" for both `marketplace-v0.4.0` and `marketplace-v0.5.0`,
      under either upgrade order. Verify with the lifecycle codec's and both buyers'
      compatibility tests.
- [ ] 22.2 Add the seller matrix: "An earlier Agreement is serviced after the upgrade"
      (window, deadline, availability, billing, filing and refund paths unchanged, the
      diagnostic only adding its item). An older provisioning service answers 404 to
      the identity read, refuses the gated request and states no support. An older
      site is never sent a prepared reserve. Verify by application integration in both
      storefronts, with doubles of the older services at their boundaries.
      Added by the triage of round 1 (67 F2 / 65 O1), required before release: under both
      upgrade orders, a `marketplace-v0.4.0` and a `marketplace-v0.5.0` buyer's surrender
      before availability, left pending by an upgraded seller, is resumed by the upgraded
      buyer as the same request and filed once, truthfully not delivered, with no second
      charge. The release's notes say buyers upgrade before sellers, and that nothing
      recovers after payout or once the dispute window has closed.
- [ ] 22.3 Publish the delivery read's JSON schema and vectors (one of each answer shape:
      existing `none_recorded`, immediate before and after availability, scheduled
      armed and opened, and ended) with the lifecycle contracts. Add a
      consumer-contract test holding the response model to them. A reader of the
      vectors takes `none_recorded` as no verdict. Verify with the contracts' unit
      tests.
- [ ] 22.4 Verification point: every compatibility and consumer-contract test above
      passes. The functional checks pass.
      End-to-end: none adds a scenario; the lanes' existing purchases
      (`e2e_vm_payment_purchase`, `e2e_bare_metal_payment_deal`) run legacy options
      beside the paid-term scenarios of section 21. The external buyer-side consumer's
      integrated acceptance is owned outside this repository (D20), and nothing here is
      owed to it.

## 23. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", worked in its order, archival
last. This repository's own parts ("Packaging", "End-to-end pipeline") run after
campaign index currency and before promotion
(`openspec/README.md#this-repositorys-closeout-parts`). Closeout changes only inert
paths; any part that would change code returns the change to implementation.

- [ ] 23.1 **Comment hygiene — confirm.** Run `change-workflow check change-names
      verify-reserved-delivery-before-service --base dev`, `change-workflow check
      task-references verify-reserved-delivery-before-service --base dev` and `make
      check-comment-hygiene`. Any report, or a comment that still describes history or
      names #345, #346, #378 or this change, returns the change to implementation.
- [ ] 23.2 **Import placement — confirm.** Check the imports this change added, in the
      probe tool, the delivery library, end service, both storefronts, the provisioning
      packages and the kits, for any left local without a recorded reason. One that
      should move returns the change to implementation.
- [ ] 23.3 **Documentation compliance.** Re-check D1–D26 against `openspec/README.md`'s
      placement table and the workflow's OpenSpec documentation rules. Confirm that
      each permanent document this change wrote (sections 21, 23.9) describes the
      current state with no wording relative to the change: `docs/development/TESTING.md`,
      `e2e-tests/README.md`, the new double's and probe tool's READMEs.
- [ ] 23.4 **Narrative compression.** Compress the completed tasks' notes to final
      behaviour, material validation evidence, deferred work and permanent
      destinations, moving durable rationale into `design.md` first.
- [ ] 23.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 8:
      - its "Current state" states that both compute storefronts verify a deal at its
        endpoint against a pinned host identity and record that evidence, that the
        signed delivery read exists, and that the prepaid paid-term rule ships off;
      - its "Work this goal found and leaves unowned" table gains a row for switching
        the rule on once its external consumers qualify, with each domain's scheduled
        activation held until its real-host qualification (D17, D19, D20).

      Real GPU workload verification stays an unowned row of the change index (D14).

      Name the update in the design-promotion record.
- [ ] 23.6 **Campaign index currency.** Update this change's row in
      `openspec/changes/README.md`: its status, its notes stating what shipped, off, and
      that it claims none of #345, #346 and #378 closed (D7). Keep both rows under
      "Unowned work found by `verify-reserved-delivery-before-service`'s design": the
      GPU workload row (D14) and the switch-on row, which the design's open question
      places there beside the roadmap's (23.5). Leave other rows' `Depends on` alone. Run `change-workflow check index`, and name
      the update in the design-promotion record.
- [ ] 23.7 **Packaging.** Run `make check-packaging` and resolve every failure; then
      `make check-architecture-change CHANGE=verify-reserved-delivery-before-service`,
      which must find no exception or override row this change owns. A failure needing
      a code or lock change returns the change to implementation.
- [ ] 23.8 **End-to-end pipeline.** Record the run the latest passing validation
      gathered, its result, and the scenarios that exercise this change, from that
      validation's record. Those scenarios are `e2e_vm_paid_term`,
      `e2e_bare_metal_paid_term`, `e2e_vm_payment_purchase`,
      `e2e_bare_metal_payment_deal`, `e2e_deal` and `e2e_bare_metal_deal`. Where a run
      could not be made, record it as unrun, naming its cause and owner. Closeout
      dispatches no run.
      Added by the triage of round 1 (67 F5), owed and mandatory before release: on a real
      host, a fresh scratch CPU VM and a fresh scratch VM that reboots for its GPU drivers,
      each presenting the reported host identity at every stage, before and after the
      reboot, with the cloud-init seed shown ejected and removed, no secret material in the
      evidence, and any mismatch a failure. An earlier baseline rental is no proof. Record
      it as unrun unless it was run, and keep its row in the change index.
- [ ] 23.9 **Promotion.** Write the permanent documents and complete the
      design-promotion record below. The `spec.md` files the deltas cover are written
      by the archive (23.12), never by hand:
      - `compute-delivery`, `deal-lifecycle`, `negotiation-protocol`, `site-capacity`,
        `settlement-servicing`, `compute-provisioning-contract` and
        `physical-provisioning`.

      By hand:
      - `openspec/specs/compute-delivery/architecture.md`: D1 and D2 in "The delivery
        order" and "Activation, then billing, then availability"; D4 and D9 in a new
        "Verifying delivery" after "The delivery order"; D12 in "The end hand-off";
        D24 and D22 in "The access check and credential-capable routes"; and the
        owner's principle that a scheduled deal opens on the deciding authority's
        clock, with no access before its start, no grace, and a full return on a
        missed opening.
      - The new `openspec/specs/compute-delivery/configuration.md`: `b`,
        `scheduled_activation_enabled` (off by default, set only by the operator
        handbook's switch-on procedure) and the gate's storefront origin (D2, D24).
      - `openspec/specs/deal-lifecycle/architecture.md`: D3 in "Parts and terms"; D5
        in "Buyer surrender and cases"; D6, D19's external consumers and their order,
        and D26 in "External authorities"; D17's gate; D20 in "Current limits". D13
        needs nothing new: it is the existing "A courtesy message carries no weight".
      - `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle": D18.
      - `openspec/specs/settlement-servicing/architecture.md`, "Charge-first payment
        settlement": D11.
      - `openspec/specs/physical-provisioning/architecture.md`, "Buyer access to
        provisioned hosts": D25's sources and D24's installed gate; and, beside the
        job's structured failure, D25's record kept on the create's job row,
        `ansible_jobs.endpoint_identity`, and its read and 404 codes. Section 3
        also makes the guest-isolation passage's "cloud-init reads a seed ISO" stale
        (the seed now holds the guest's host key pair, is readable only by QEMU's
        account, and is ejected and deleted once the guest answers SSH). A
        golden-image create has no seed and records no identity, and a grant under
        the mock, which reads no pin, records none.
      - `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup": the
        migration `20261219_001_ansible_jobs_endpoint_identity`, nullable and not
        backfilled, beside `20261126_001_ansible_jobs_failure`.
      - `openspec/specs/settlement-configuration/configuration.md`, beside "Dispute
        authority preferences": D17's switch, selected revision and pinned signer
        identities.
      - `docs/operator-handbook.md`, a new section "Turning the paid-term rule on and
        off" after "Serving rate deals": switching on after qualification, setting a
        domain's `scheduled_activation_enabled` only after that domain's real-host
        qualification, and the drain before a downgrade (D17, D2).
      - `openspec/specs/README.md`: `compute-delivery`'s row names its new
        `configuration.md`.
      - D24's general rule, "An access fence opens on the deciding authority's clock",
        is proposed to the engineering guidance's `adversarial-design.md` through its
        intake, never written here. Record the proposal in the design-promotion record.

      Run `make check-spec-index CHANGE=verify-reserved-delivery-before-service`.
- [ ] 23.10 **Guidance placement.** Read each guidance section the change added or
      rewrote (the configuration files, the handbook section, the companions'
      sections) against the layer test, adjacency and exception placement. Then run
      `make check-guidance`.
- [ ] 23.11 **Documentation citations.** After promotion, run `make check-doc-citations
      CHANGE=verify-reserved-delivery-before-service` and `make check-citations
      CHANGE=verify-reserved-delivery-before-service CHANGE_BASE=dev`, and resolve every
      match. Then run `change-workflow openspec validate
      verify-reserved-delivery-before-service --strict`.
- [ ] 23.12 **Archival.** Last, once every other part is checked, run `change-workflow
      openspec archive verify-reserved-delivery-before-service -y`. It merges the seven
      capabilities' deltas into `openspec/specs/` and moves the change under
      `openspec/changes/archive/`. Correct any link the archive reports. Read each
      merged `spec.md` against the code shipped, fixing text behind it there. The
      `deal-lifecycle` delta's relative links are written for its depth in the change:
      check each in the merged file. Run
      `change-workflow openspec validate --specs --strict`.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 immediate paid term from durable usable access | `compute-delivery` spec (archive) and companion, "The delivery order"; `deal-lifecycle` spec, "Non-delivery is established at the delivery deadline" (archive) |
| D2 scheduled arming, opening and reconciliation; the hold | `compute-delivery` spec (archive) and companion; `compute-delivery`'s `configuration.md` |
| D3 the delivery term and `paid_term_start` | `deal-lifecycle` spec (archive) and companion, "Parts and terms"; `negotiation-protocol` spec (archive) |
| D4, D9 verification and its evidence | `compute-delivery` spec (archive) and companion, "Verifying delivery" |
| D5 the delivery read | `deal-lifecycle` spec (archive) and companion |
| D6, D26 the full return through the unchanged claim | `deal-lifecycle` spec (archive) and companion, "External authorities" |
| D7 #378's correction | `settlement-servicing` spec (archive); its state in the change index |
| D8 scope | `deal-lifecycle` spec (archive) |
| D10 surrender `delivered` | `deal-lifecycle` spec (archive) |
| D11 no second return | `deal-lifecycle` and `settlement-servicing` specs (archive); `settlement-servicing` companion |
| D12 cleanup | `compute-delivery` companion, "The end hand-off" |
| D13 no buyer confirmation | none new: `deal-lifecycle` companion's "A courtesy message carries no weight" |
| D14 GPU workload verification deferred | the change index's unowned rows |
| D15 recovery | `compute-delivery` spec (archive) |
| D16 existing-rule diagnostic | `compute-delivery` and `deal-lifecycle` specs (archive) |
| D17 the gate and statements | `deal-lifecycle` spec (archive) and companion; `settlement-configuration`'s `configuration.md`; the operator handbook, "Turning the paid-term rule on and off"; `compute-provisioning-contract` spec (archive) |
| D18 the preparation window at reserve | `site-capacity` spec (archive) and companion, "Reservation lifecycle" |
| D19 consumers and order | `settlement-servicing` spec (archive); `deal-lifecycle` companion, "External authorities"; the roadmap's Goal 8 unowned work |
| D20 cross-repository acceptance | `deal-lifecycle` companion, "Current limits" |
| D21 earliest scheduled start | `negotiation-protocol` spec (archive) |
| D22 retrieval check | `compute-delivery` spec (archive) |
| D23 immediate commit deadline | `compute-delivery` and `site-capacity` specs (archive) |
| D24 the storefront-decided gate | `compute-delivery` spec (archive), companion and `configuration.md`; `physical-provisioning` spec (archive); its general rule proposed to the engineering guidance's intake |
| D25 the endpoint-identity record | `compute-provisioning-contract` spec (archive); `physical-provisioning` spec (archive) and companion, including the record kept on the create's job row and its read; `DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", for its migration |
| Roadmap and index currency | filled at closeout (23.5, 23.6) |
