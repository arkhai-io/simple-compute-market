# Tasks

Sections 1–4 are the roles (D12, round 1), 5–8 the maintenance window and the
evidence plumbing (round 2), 9–11 the live evidence (round 3). Every path below is
relative to the repository root; `iac/` abbreviates `provisioning/compute/iac/`, and
`roles/` abbreviates `provisioning/compute/iac/ansible/roles/`.

Local verification commands used throughout: `make test-provisioning-iac` (the family
IaC suite, native tests skipping without Ansible), and `make build-provisioning`
then `make test-provisioning-iac-native` (every native test and syntax check in the
provisioning image, failing on a skip). The end-to-end pipeline's
`native-ansible-gate` job runs the latter for every validated commit. No pipeline
scenario exercises relay access; the opt-in real-provisioning scenarios
`e2e_bare_metal_real_provisioning` and `e2e_vm_real_provisioning` run only against a
real target, in section 9.

## 1. Select, pin and verify the frp binary for the target

Delivers per-target selection, the packaged pins, reuse by per-binary digest, the
override no-op and refusals, and `frp-binary`'s check entry (D1, D2, D7, D8;
`physical-provisioning` "Hosts and relays run frp from one verified pin"). Touches
`roles/frp-binary/`, `tools/frp-grant-admission/frp-pins.toml` and its README, and
`iac/tests/`.

- [x] 1.1 Add `roles/frp-binary/files/frp-pins.yml` holding `version`, and for
  `linux_amd64` and `linux_arm64` each archive's `url`, `sha256` and `binaries`
  (`frpc`, `frps`), with exactly the values of `design.md`'s pin table and D1's
  example; remove `frp_version`, `frp_platform` and `frp_archives` from
  `roles/frp-binary/defaults/main.yml`, keeping `frp_install_root`; the role reads
  the file itself (a `lookup('file', …) | from_yaml` into `frp_pinned_archives` and
  the version), never through an inventory or extra variable. Verify by the static
  test of 1.6. (D1, D2, D8.)
  Done: the pins file holds the design's table, its values compared by reading; the
  role reads it with
  `lookup('ansible.builtin.file', 'frp-pins.yml') | from_yaml` into
  `frp_pinned_archives` and a further name, `frp_pinned_version`; `defaults/main.yml`
  holds only `frp_install_root`. Evidence: 1.6's static tests, which hold the file's
  `url` and `sha256` to `frp-pins.toml` and every digest's form, not the per-binary
  values themselves.
- [x] 1.2 Make the role's first tasks detection and preflight, before any download,
  write, start or restart: `ansible.builtin.command: uname -s -m`, `changed_when:
  false`, registered as `frp_target_uname`, mapping `Linux x86_64`/`Linux amd64` to
  `linux_amd64` and `Linux aarch64`/`Linux arm64` to `linux_arm64` into
  `frp_selected_platform`, refusing any other value naming the raw output; then
  refuse, with D2's upgrade instruction, an operator `frp_version` other than the
  pinned version, a `frp_platform` other than the selected platform, any
  `frp_archives` entry differing from the official pin of its name in `url`,
  `sha256` or `binaries` where given, or naming a platform with no official pin, and
  any role-set name (`frp_pinned_archives`, `frp_selected_platform`,
  `frp_target_uname`, `frp_binary_digest`, `frp_binary_verdict`) already defined
  when the role starts; accept an exact repeat as a no-op. Verify by 1.5's native
  cases. (D2, D7; the requirement's override, `-e` and unsupported-target scenarios.)
  Done in `roles/frp-binary/tasks/preflight.yml`. The role-set names it refuses are
  those listed plus `frp_pinned_version`, `frp_binary_path`, `frp_workspace`,
  `frp_extracted_binary` and a marker, `frp_binary_entered`. Differs from the plan,
  so the role can be entered more than once in one play (section 2's preparation
  may run the check entry and then the install entry): a first entry refuses any
  definition of those names (`query('ansible.builtin.varnames', …)`); every entry
  then sets each to a placeholder and refuses any that kept another value, which
  only a source outranking `set_fact` — `-e`, a role or include parameter — can
  cause; the marker is set at preflight's end. An inventory defining the marker
  passes the first refusal, but its values under these names rank below `set_fact`
  and are replaced unread (stated beside the tasks; read from the code, no test
  defines the marker). This leaves the requirement's refusal of an inventory value
  unmet in that one case, for the review and the owner to weigh. `uname` runs with
  `check_mode: false`. An `frp_archives` entry is accepted when it gives the pin's
  `url` and `sha256` and, optionally, any of its `binaries` with their pinned
  digests; anything else, a non-mapping `frp_archives` included, is refused. Every
  refusal of a role-set name, the target or an override ends "Nothing was
  downloaded, installed, started or restarted."; a caller's missing
  `frp_binary_name` is refused with its own message. Evidence: 1.5.
- [x] 1.3 Replace "path exists" reuse in `roles/frp-binary/tasks/main.yml` with the
  digest rule: `stat` with `checksum_algorithm: sha256` of the versioned path into
  `frp_binary_digest`; reuse when it equals the selected platform's pin, fetching
  nothing; otherwise download into a private workspace with the archive's pinned
  `checksum`, extract, check the extracted binary's SHA-256 against its own pin
  before placing it, and place it at the versioned path, returning
  `frp_binary_path` and `frp_binary_verdict` (`reused`, `installed` or `replaced`)
  for the caller to decide any restart. A file at another path is never read,
  replaced or run. Verify by 1.5. (D1; the "healthy matching binary", "ARM64 host"
  and "downloaded archive" scenarios.)
  Done in `tasks/main.yml`: `stat` with `follow: false`, so a link at the versioned
  path is replaced by a file and its target neither read nor written; the extracted
  binary's digest is read into `frp_extracted_binary` and asserted before `copy`
  (`follow: false`). The role restarts nothing; until section 2, a per-lease run
  still reaches this entry through `relay-client`, so a grant can replace a
  mismatched binary, though it restarts nothing. Evidence: 1.5.
- [x] 1.4 Add `roles/frp-binary/tasks/check.yml`, reachable as `tasks_from: check`:
  the same detection and preflight (1.2) and the digest comparison (1.3), returning
  `frp_selected_platform`, `frp_binary_path` and `frp_binary_verdict` (`match`,
  `mismatch`, `absent`) and never fetching or writing. Factor the shared tasks into
  a task file both entries include, and add it and `check.yml` to
  `iac/ansible/playbooks/relay-task-files.yaml`. Verify by 1.5 and the syntax check.
  (D3, the per-lease check's binary part.)
  Done: both entries `import_tasks: preflight.yml`, so the syntax check parses it;
  `preflight` and `check` are imported in `relay-task-files.yaml`. Evidence: 1.5 and
  the family gate's syntax checks of `relay-server.yaml` and `relay-task-files.yaml`.
- [x] 1.5 Extend `iac/tests/test_frp_binary.py` (native, in the gate's list in
  `iac/scripts/native_ansible_gate.sh`): the local HTTP archive server serves
  synthetic archives for both platforms, the role reads a fixture pins file through
  a test-only role path, and a faked `uname` on `PATH` stands in for the target.
  Cases: each platform selected from its `uname` output; an unsupported machine and a
  non-Linux kernel refused before any request; a delegated run reading the faked
  target's `uname`; reuse of a matching binary with zero requests; a mismatched
  binary at the versioned path replaced by the verified one, the archive fetched
  once; a bad archive digest and a bad extracted-binary digest each installing
  nothing; the exact-repeat `frp_version`, `frp_platform` and `frp_archives`
  accepted; a conflicting platform, a differing entry, an unpinned platform entry,
  and `-e frp_pinned_archives` with `-e frp_version` agreeing with each other but not
  the packaged pins, each refused before any request with the instruction text;
  `check.yml` reporting `match`, `mismatch` and `absent` with no request and no
  write; a binary at the unversioned path left untouched. Verify: `make
  test-provisioning-iac-native` passes with these cases run, none skipped. (D1, D2,
  D7, D11.)
  Done: 15 native tests, library and external-process integration (the shipped role
  through real `ansible-playbook` against a loopback HTTP peer and a faked `uname`).
  The role is copied into a temporary role path whose `files/frp-pins.yml` names the
  synthetic archives. The target is an inventory host on the local connection whose
  `ansible_python_interpreter` is a wrapper putting its own faked `uname` first on
  `PATH`; the controller's faked `uname` reports `Linux riscv64`, so the delegated
  case (play on the controller, `include_role` `apply: delegate_to: target`) passes
  only by reading the target, and counts one call there and none on the controller.
  Beyond the plan's cases: a link at the versioned path (`check` says `mismatch`,
  install replaces the link, its target untouched); a partial `binaries` entry
  accepted; a non-mapping `frp_archives`, an entry missing its `sha256` and one
  naming an unpinned binary refused; a later entry in one play succeeding, and one
  given a role parameter under a role-set name refused. The unsupported-target and
  conflicting-override cases run both entries and assert no request and an empty
  install root; the command-line pins case runs the install entry with the same
  assertions; the later-entry refusal asserts only the refusal and that the refused
  entry returned nothing. Output is fixed by an
  empty `ANSIBLE_CONFIG` and the default callback. Result: the three steps of `make
  test-provisioning-iac-native` passed — the VM gate, the family gate (31 run, 0
  failed, 0 skipped; all 15 here) and the image syntax gate — run not in a freshly
  built image but in an existing provisioning image from another checkout's build
  with this tree's three IaC directories mounted read-only over the packaged ones,
  since `make build-provisioning` cannot run in this session: its Dockerfile needs
  BuildKit and the environment has no `buildx` plugin. That image's Ansible is
  ansible-core 2.19.15, within the Dockerfile's `>=2.17,<2.20`. This exercises the
  shipped roles under that Ansible, not this tree's image or its packaging of them;
  the run in this tree's built image is the end-to-end pipeline's
  `native-ansible-gate` job, which builds the image and runs this gate for the
  commit validation gathers.
- [x] 1.6 Add the `[archives.linux_arm64]` table of D8 to
  `tools/frp-grant-admission/frp-pins.toml`, and its example to
  `tools/frp-grant-admission/README.md`, "The frp it is tested against"; rewrite
  `iac/tests/test_relay_assets.py`'s pin test to read `roles/frp-binary/files/frp-pins.yml`
  and hold that both files name the same version and platforms with equal `url` and
  `sha256`, that every archive in the role's file carries 64-hex `binaries` for
  `frpc` and `frps`, that the README's example equals the pins file, and that
  `roles/frp-binary/defaults/main.yml` defines no `frp_version`, `frp_platform` or
  `frp_archives`. Verify: `make test-provisioning-iac` and `make -C
  tools/frp-grant-admission test` pass. (D8; "The two pins files agree".)
  Done: `test_the_role_pins_and_the_admission_plugin_pins_agree` (static
  configuration: both files, each URL's release form, 64-hex digests, the README's
  TOML example parsed and equal to `frp-pins.toml`) and
  `test_the_role_takes_no_pin_from_a_variable` (defaults hold only
  `frp_install_root`; no `vars/`). `make test-provisioning-iac`: 36 passed, 31
  skipped (the native modules, without Ansible). `make -C tools/frp-grant-admission
  test`: 203 passed, 15 skipped (the real-frp tests, without binaries).
  `change-workflow run test-before` could not show the static test failing at the
  round's base: the sandbox refuses the worktree it creates under the main
  checkout's `.git`. At the base the role has no `files/frp-pins.yml` and its
  defaults name `frp_version`, so both tests fail there.
- [x] 1.7 Verify the section: `make test-provisioning-iac`, `make build-provisioning`
  then `make test-provisioning-iac-native` (no skip), and `change-workflow run
  pre-commit select-provisioning-relay-architecture` pass. Library and
  external-process integration (the native role tests), with the static asset test.
  End-to-end: none in the pipeline's lanes; the pipeline's `native-ansible-gate` job
  runs these native tests. None is owed.
  Confirmed: no lane scenario exercises frp selection; the `native-ansible-gate` job
  runs `test_frp_binary.py` and the syntax checks. Nothing is owed by validation.
  `make test-provisioning-iac` passed (36 passed, 31 skipped); the native gate's
  three steps passed with the substitution 1.5 records, not after `make
  build-provisioning`, which cannot run here (no `buildx`). `change-workflow run
  pre-commit select-provisioning-relay-architecture --base dev`: `make lock` changed
  nothing; `make validate-local`'s `check-packaging` passed and its `make test`
  stopped at `test-domains`, whose API-credits target needs a Cargo and rustc
  toolchain this environment lacks; every workflow check passed, OpenSpec strict
  validation included; `make check-repository` passed 7 of 8, its citation check
  failing only because the `change-workflow` trampoline is `/bin/sh` and the target
  runs the script with it — the same target run with
  `CHANGE_WORKFLOW_PYTHON` set to the engine's interpreter passes. The suites `make
  test` did not reach that bear on this section, run with `make -k`, passed:
  `domains-test-provisioning-adapter`, `domains-test-provisioning-iac`,
  `test-compute-provisioning`, `test-compute-provisioning-ansible`,
  `test-provisioning-iac`, `test-e2e-unit` and `test-frp-grant-admission`;
  `test-deployment-packaging` could not start (no `helm`). The remaining `make test`
  targets did not run in this session.

Section 1 handoff:

- `frp-binary` now has three task files: `preflight.yml` (shared, read-only),
  `main.yml` (install, verdict `reused`/`installed`/`replaced`) and `check.yml`
  (verdict `match`/`mismatch`/`absent`). Both entries may run in one play, in any
  order, for either binary; each returns `frp_binary_path`,
  `frp_selected_platform` and `frp_binary_verdict` as facts on the inventory host.
- Section 4 must reserve, beyond 4.1's list, `frp_pinned_version`,
  `frp_binary_entered` and `frp_extracted_binary` (with `frp_binary_path` and
  `frp_workspace`, already reserved). `frp_installed` is no longer registered but
  stays reserved. The `frp_archives` check's loop variable, `frp_archives_entry`, is
  injected per item and outranks `-e`, so it needs no reservation.
- A caller passing a role-set name as an `include_role` parameter is refused, so
  section 2's callers pass only `frp_binary_name`.
- `ansible-playbook` runs take about 10 s each in the image; the frp-binary module
  runs 15 tests in parallel processes, about 3 minutes in the gate. YAML folded
  scalars (`>-`) keep a newline before a more-indented line, which split a refusal
  message once: keep a Jinja expression inside a message on one line or at the
  scalar's indentation.
- This session could not build the provisioning image (no `buildx`), and
  `change-workflow run test-before` could not create its worktree (the sandbox
  refuses writes under the main checkout's `.git`). The native runs used an
  existing provisioning image with the IaC trees mounted read-only over
  `/opt/provisioning/compute/iac` and both domains' `iac` directories.
- `provisioning/compute/iac/README.md` and runbook §28 still describe the
  `linux_amd64` default and the operator override; section 8 rewrites them.

## 2. Split the buyer-facing client into preparation and a read-only check

Delivers the per-lease check, `relay-proxy` add using it, the bounded stability read
for the client, preparation's refusal of a restart run bare, and the staged-upgrade
check playbook (D3, D4, D13, D15; `physical-provisioning` "A per-lease run only
checks the buyer-facing client", "A relay service is reported running only after a
bounded systemd read", "A relayed delivery's relay is its declaration's pool's", "The
buyer-facing tunnel client is hardened on every host", "Host preparation never
enables a host", "Teardown does not depend on the client's readiness"). Touches
`roles/relay-client/`, `roles/relay-proxy/tasks/add.yml`, `iac/ansible/playbooks/`,
`iac/scripts/` and `iac/tests/`.

- [x] 2.1 Add a read-only `check` action to `roles/relay-client/files/client_config.py`:
  given the run's values on stdin, compare the top-level baseline fields `prepare`
  owns and print `match` or the names of the differing fields, never a value, and
  never write; and a `relay` action printing the installed `serverAddr` and
  `serverPort` only (for section 6). Extend `iac/tests/test_client_baseline.py`
  (unit): matching, each differing field named without its value, the token never
  printed, a proxy block ignored, the file unchanged byte for byte. (D3.)
  Done: `check` prints `match`, `absent` when there is no baseline file, or the
  differing field names comma-separated; a field differs exactly when `prepare`
  would rewrite its line (a missing line, any other text on a line of that key, or
  no admin password to retain). `prepare`, `check` and `relay` share the
  baseline/proxy split and the field list. `relay` prints `{"serverAddr",
  "serverPort"}` as JSON and refuses a missing or malformed one. Evidence: five new
  tests in `test_client_baseline.py`, library integration as the module's existing
  tests are (in process and through the command, against real temporary files),
  not unit as the plan says: the four run inputs differing alone and two together,
  named with no value or token printed; a proxy block's own `serverAddr` ignored;
  the file unchanged byte for byte; every other baseline field (`log.level`,
  `log.to`, `log.maxDays`, `webServer.addr`, `webServer.user`,
  `transport.tls.enable`, a missing password, a duplicated `auth.method`) named in
  process and cleared by `prepare`; no file for `absent`; `relay`'s output, and its
  refusal of a missing or malformed address or port; and the released editor (the
  0.5.0 fixture) and this one each leaving the other's baseline unchanged, the
  files equal but for the generated password.
- [x] 2.2 Add a stability read, `roles/relay-client/tasks/stability.yml`, usable for
  any unit: `systemctl show <unit> -p
  ActiveState,SubState,InvocationID,NRestarts,ActiveEnterTimestampMonotonic,Result,ExecMainStatus`
  and the monotonic clock, waiting until the unit has been up
  `relay_client_stable_seconds` (default 15) or the bound
  `relay_client_stable_bound` (default 60) passes, and requiring the `InvocationID`
  and `NRestarts` unchanged across the interval; it registers `frp_unit_state` and
  fails with D4's message (systemd's fields and the log paths, no log contents),
  changing no unit, journal or log. The client's caller adds the authenticated
  `/api/status` answering 200. (D4, D15.)
  Done: `stability.yml` runs the role's `files/unit_stability.py` through the
  target's interpreter with `-c` and the file's text, so nothing is installed on
  the host; inputs `frp_unit_name`, `frp_unit_log` and an optional closing
  `frp_unit_outcome`. The script reads the monotonic clock before each `systemctl
  show <unit> --property=…`, reads at least twice, sleeps at most 1 s at a time,
  and ends early when the invocation or restart count changed (a restart during the
  read), when the unit has been `active`/`running` for the threshold, or at the
  bound. The assert names systemd's fields, `(systemd could not execute
  <frp_binary_path>)` for `ExecMainStatus=203`, the uptime against the threshold,
  and `journalctl -u <unit>` and the log path. Defaults in `relay-client`:
  `relay_client_stable_seconds: 15`, `relay_client_stable_bound: 60`. The
  decision takes its read and sleep as parameters (`verdict`), and
  `test_unit_stability.py` (unit, 6 tests, a scripted clock, no wait) proves it: two
  reads and no wait for a unit up past the threshold, the wait for a unit just
  started, a restart ending the read at once, a unit that cannot start read to the
  bound, one up too briefly when the bound passes, and a missing invocation or entry
  time. Evidence through Ansible: 2.7, where the script runs in real time against
  the faked `systemctl` (1 s threshold, 3 s bound), as it does deployed.
- [x] 2.3 Add `roles/relay-client/tasks/check.yml`: the relay inputs and privileged
  admin port as `main.yml` requires them; `frp-binary` `tasks_from: check`
  requiring `match`; `client_config.py check` requiring `match`; the unit rendered
  by `template` in check mode requiring no change; the stability read and the
  authenticated status. Any failure names what differs and host preparation, before
  anything is written. It never installs, writes, enables, starts or restarts.
  (D3; "A per-lease run only checks the buyer-facing client".)
  Done. `client_config.py` (`check`, then `credentials` for the status) runs from
  the role's copy through `-c`, so a 0.5.0 host's installed copy, which lacks
  `check`, is never relied on. One assert names every difference — the frpc missing
  or not matching its platform's pin, no baseline or the fields it differs in, the
  unit differing — or, with neither binary nor baseline, that a grant never
  prepares a host; each ends "Run host preparation for this host with this relay,
  then retry. Nothing on the host was changed." Then the stability read, whose
  failure ends "Run host preparation for this host to recover the client, then
  retry. Nothing on the host was changed.", and the authenticated `/api/status`:
  the read is `no_log` with `failed_when: false`, and an assert outside `no_log`
  names its status code, the logs and host preparation. The check-mode template
  reports a unit it would write as `changed`, so an Ansible recap counts a refused
  host as changed though nothing is written. Evidence: 2.7.
- [x] 2.4 Make `roles/relay-proxy/tasks/add.yml` include `relay-client`
  `tasks_from: check` in place of the role's main tasks, before the proxy block is
  written; leave `remove.yml` and `helper.yml` including neither `relay-client` nor
  `frp-binary`. (D3; "A relayed delivery's relay is its declaration's pool's",
  "Teardown does not depend on the client's readiness".)
  Done; `main.yml`, `remove.yml` and `helper.yml` are unchanged, and
  `test_relay_assets.py`'s `test_teardown_reaches_neither_the_client_nor_its_binary`
  holds them to naming neither role. `relay-proxy`'s `main.yml` still installs the
  teardown helper on every attempt before `add.yml` runs, so a grant refused by the
  check has written that one file (relay-proxy's own, not the client's); the
  requirement's "nothing is installed, written" for a never-prepared host is met
  for the client only. Left so a failed grant's cleanup finds the helper; for the
  review and the owner to weigh. The static test of the per-lease path is rewritten:
  `relay-client` is included once, `tasks_from: check`, before the block and the
  reload, and `check.yml` holds no file, copy, systemd, blockinfile or handler
  task, its template is in check mode, its only includes are `frp-binary`'s check
  and `stability.yml`.
- [x] 2.5 Rework `roles/relay-client/tasks/main.yml` as host preparation: install
  through `frp-binary`'s main entry; compute, before any write, whether the run
  would replace the binary, change the baseline (`client_config.py check`) or change
  the unit (template in check mode); when it would and a client is already
  installed, refuse without `relay_maintenance_window`, reporting what it would
  restart and why, and with it refuse too, stating that the maintenance read is
  not yet available, so nothing installed is restarted until section 6 adds it; initialize a host with nothing
  of the client on it as today; end with the stability read and the authenticated
  status; never enable a host. (D3, D13, D4; "Host preparation never enables a
  host".)
  Done. Before any write: `frp-binary` `tasks_from: check`, `client_config.py check`
  (role copy), a `stat` of the unit and the template in check mode. A client is
  installed when the binary or the baseline is present or the unit file exists;
  its restart causes are the binary not matching (or missing), the baseline
  absent or differing, and the unit differing. With causes, preparation fails
  without `relay_maintenance_window` ("Host preparation would replace, reconfigure
  or restart frpc-buyers on this host, because …; … rerun host preparation with
  relay_maintenance_window naming it. Nothing on the host was changed.") and with
  it ("relay_maintenance_window names …, but host preparation cannot yet read the
  provisioning service to check a maintenance window, so it restarts no installed
  client. …"). An unhealthy unit gets no exemption. Otherwise the released tasks
  run unchanged (install through `frp-binary`'s main entry, baseline sync and unit
  with the restart handler, which only initialization can now trigger), then the
  stability read and the authenticated status, through the installed
  `client_config.py`, the status failure named as in `check.yml` without its
  host-preparation sentence. Nothing calls the provisioning service, so no host is
  enabled. The no-window message already names `relay_maintenance_window`, which
  refuses too until preparation reads the service. Evidence: 2.7.
- [x] 2.6 Add `iac/ansible/playbooks/relay-client-check.yaml`, running `relay-client`
  `tasks_from: check` against every host of an inventory group given to it and
  reporting each host's verdict, changing nothing; add it to
  `iac/scripts/native_ansible_gate.sh`'s syntax checks, and `check.yml` and
  `stability.yml` to `relay-task-files.yaml`. (D3, the staged upgrade
  prerequisite.)
  Done: the hosts are `relay_client_check_group`, which has no default, so a bare
  run refuses; each host's check runs in a `block` whose `rescue` records the
  failure's message, every host's verdict is printed, and a host a grant would
  refuse then fails, so the run checks every host and exits non-zero. The gate's
  syntax check passes `-e relay_client_check_group=all`, since `--syntax-check`
  templates `hosts`. Parse-only playbook imports `check` and `stability`.
- [x] 2.7 Add native tests in `iac/tests/` (a new `test_relay_client_check.py`, and
  `test_frp_proxy_wait.py` extended; both in the gate's list), with faked `uname`,
  `systemctl` and admin API as the VM host diagnostics' faked-`systemctl` tests do:
  a healthy client passing with no wait and no unit change; `203/EXEC`; a crash
  between the two reads (changed `InvocationID` and `NRestarts`); failed
  registration (a client repeatedly exiting); each failure leaving the faked unit,
  journal and log untouched and no other tenant's proxy block changed or reload
  made; a grant on a never-prepared host, on a mismatched binary, and on a baseline
  naming another relay each failing before the block is written, with no install,
  rewrite or restart; a 0.5.0-prepared fixture (the 0.5.0 unit template and
  baseline, the AMD64 binary matching its pin) passing; teardown removing a block
  with the client broken, its binary mismatched and its platform unsupported;
  preparation refusing a restart-causing change with and without the window input
  and changing nothing, and initializing an empty host; the check playbook
  reporting one prepared and one never-prepared host, changing neither. (D3, D4,
  D11, D13.)
  Done: `test_relay_client_check.py`, 10 native tests in the gate's list, library and
  external-process integration (the shipped roles through real `ansible-playbook`
  against faked `uname`, a stateful faked `systemctl`, a faked `curl` for the
  teardown helper's reload — the image has no `curl` — a loopback admin API on a
  free port below 1000, and test_frp_binary's archive peer). The gate runs
  unprivileged, so the roles run from a copy whose task files drop `owner: root`
  and `group: root` and root three host paths (the unit, `/var/log/frp`, the
  `/proc` port boundary) in each host's tree through a test-only
  `relay_test_root`; templates and files are copied unchanged, the copy asserts how
  often each path occurs, and `test_relay_assets.py`'s
  `test_the_clients_files_are_root_owned` holds the shipped tasks to root
  ownership. The copy counts the rooted paths in `relay-client`'s task files, the
  only role naming them. The 0.5.0 fixture is that release's `client_config.py` and unit
  template, taken from the `marketplace-v0.5.0` tag into
  `tests/fixtures/relay-client-0.5.0/` (the roles are byte-identical to the tag
  today). Cases: a 0.5.0-prepared AMD64 host passing a grant with only the block
  added, a reload, no systemd change and exactly two `systemctl show --property`
  reads (no wait); a
  never-prepared host, an AMD64 frpc on an ARM64 host, and a baseline naming another
  relay and token, each refused before the block with the client untouched; 203,
  a crash between the reads, and a client exiting on a refused login, each refused
  naming systemd's fields and the logs, with the unit state, journal, log, the other
  tenant's block and the binary unchanged and no reload; an admin API answering 503,
  refused naming the status, the logs and host preparation; teardown of the other
  tenant's block on a `Linux riscv64` host with an AMD64 frpc and a 203 unit, with no
  `systemctl` call at all and no fetch; preparation refusing that host's change to another relay
  with and without the window, changing nothing; an empty ARM64 host initialized
  (fetch, baseline, unit, restart and enable, stability, status), then a second run
  changing nothing but a `daemon-reload`; the check playbook over a prepared and a
  never-prepared host, reporting the latter and changing neither, and run bare
  refusing on the undefined group. Every refusal
  case asserts no fetch, no `systemctl` start/restart/stop/enable/daemon-reload, no
  reload request, no file change outside relay-proxy's helper, and no token in the
  output. `test_frp_proxy_wait.py` is not extended, unlike the plan: the task it
  tests is unchanged, and the check's status is covered here. Result: see 2.8.

  Outside the plan, fixed here: VM create included `relay-proxy` with `apply:
  no_log: true`, which censors every included task's result, the check's refusal
  included (shown in the image: an applied `no_log` hides a nested include's
  assert message, while a task-level `no_log` on the include does not). The `apply`
  in `domains/vms/provisioning/iac/ansible/roles/vm-management/tasks/vm-create.yml`
  no longer sets it; every task of the family roles carrying a secret is `no_log`
  itself, as `test_relay_assets.py` holds, and
  `test_vm_management_contracts.py` now refuses an applied `no_log`. `make
  domains-test-provisioning-iac`: 233 passed, 15 skipped.
- [x] 2.8 Verify the section: `make test-provisioning-iac`, `make build-provisioning`
  then `make test-provisioning-iac-native` (no skip), and `change-workflow run
  pre-commit select-provisioning-relay-architecture` pass. Unit
  (`client_config.py`), library and external-process integration (the native role
  tests). End-to-end: none in the pipeline's lanes; the pipeline's
  `native-ansible-gate` job runs these native tests. None is owed.
  Confirmed: no lane scenario exercises the client check or preparation; the
  `native-ansible-gate` job runs `test_relay_client_check.py` and the syntax checks of
  `relay-client-check.yaml` and the parse-only playbook. Nothing is owed by
  validation. The level of `client_config.py`'s tests is library integration, not
  unit (2.1); `unit_stability.py`'s decision has unit tests (2.2). `make
  test-provisioning-iac`: 49 passed, 40 skipped (the native modules). `make
  domains-test-provisioning-iac`: 233 passed, 15 skipped. The native gate's three
  steps, with 1.5's substitution (no `buildx` here): the VM gate and the image syntax
  gate passed; the family gate ran 40 tests, 0 failed, 0 skipped, in 472 s. After the
  fixes the fresh-context check prompted, it ran 41 with one failure,
  `test_admission_installer`'s listener relocation, a test this section does not
  touch: its `ansible-playbook` hit its own 120 s timeout while the host's load
  average was 15–22 on 8 CPUs from other work. That module then passed alone (6
  run, 0 failed), and every test of this section passed in that run. `change-workflow run
  pre-commit select-provisioning-relay-architecture --base dev`: `make lock`
  changed nothing; `check-packaging` passed; `make test` passed every target up
  to `test-deployment-packaging`, which could not start (no `helm`), and the
  targets after it, run with `make -k`, passed; every workflow check passed,
  OpenSpec strict validation included; `make check-repository` passed 7 of 8, the
  citation check failing on the `/bin/sh` trampoline as in 1.7 and passing with
  `CHANGE_WORKFLOW_PYTHON` set to the engine's interpreter. `change-workflow run
  test-before` could not create its worktree (as 1.6). At the round's base
  `client_config.py` has no `check` or `relay` action, `unit_stability.py`,
  `check.yml` and the playbook do not exist, and `relay-proxy` add runs
  preparation, so the new tests fail there.

Section 2 handoff:

- Section 4 must reserve, beyond 4.1's list: the stability read's inputs
  `frp_unit_name`, `frp_unit_log` and `frp_unit_outcome`, passed as include
  variables rather than registered, so 4.2's static test must read include
  `vars:` too; and the names `relay-client` registers or sets:
  `relay_client_baseline_check`, `relay_client_unit_file`,
  `relay_client_unit_check`, `relay_client_restart_causes`,
  `relay_client_installed`, `relay_client_status` and, in the check playbook,
  `relay_client_check_verdict`. `relay_admin_credentials`, `relay_client_baseline`
  and `relay_privileged_port_start` are already reserved.
- The relay-client native tests take about 40–170 s each under the gate's
  parallel run, and the family gate now takes about 8 minutes. Under a heavily
  loaded host, an older module's fixed 120 s `ansible-playbook` timeout has failed
  once (2.8).
- `test_relay_client_check.py`'s `unprivileged_roles` and `Host` are the
  harness for section 3's frps tests: extend `ROOTED` with `relay-server`'s host
  paths rather than writing a second copy.
- `relay-proxy`'s helper is written by a grant the check refuses (2.4); left for
  the review and the owner.
- `provisioning/compute/iac/README.md` still says a changed baseline restarts the
  client on a grant, and `physical-provisioning/architecture.md`, "Relay sharing
  and containment", still describes the per-lease baseline synchronization;
  section 8 and closeout's promotion rewrite them.


## 3. Refuse an unproven relay architecture and check frps runs

Delivers `relay-server`'s ARM64 refusal, digest reuse for frps, and its stability
and loopback check (D4, D5; "Relay preparation admits only a proven relay
architecture", "A relay service is reported running only after a bounded systemd
read"). Touches `roles/relay-server/` and `iac/tests/`.

- [ ] 3.1 Make `roles/relay-server/tasks/main.yml` run `frp-binary`'s detection and
  preflight before `plugin.yml` or any package task, and refuse a selected platform
  other than `linux_amd64` with D5's message, before any host effect. Verify by 3.3.
  (D5.)
- [ ] 3.2 After frps is started, run the stability read (2.2) for `frps` and a TCP
  connect to `frp_server_port` on loopback, failing as D4 says; refuse a
  restart-causing change on an installed frps as 2.5 refuses one for the client, so
  round 1 restarts no installed frps; initialize a relay host with nothing of frps.
  Verify by 3.3. (D4, D13.)
- [ ] 3.3 Add native tests (`iac/tests/test_relay_server_preflight.py`, in the gate's
  list), with faked `uname` and `systemctl`: an ARM64 relay host refused before any
  package, plugin or binary task; an unchanged AMD64 relay whose frps matches its pin
  fetching and restarting nothing and passing the loopback check; frps failing to
  stay up reported with systemd's fields; a restart-causing change on an installed
  frps refused. Verify: `make test-provisioning-iac-native` (no skip). (D5, D11.)
- [ ] 3.4 Verify the section: `make test-provisioning-iac`, `make build-provisioning`
  then `make test-provisioning-iac-native` (no skip), and `change-workflow run
  pre-commit select-provisioning-relay-architecture` pass. Library and
  external-process integration. End-to-end: none in the pipeline's lanes; the
  pipeline's `native-ansible-gate` job runs these native tests. None is owed.

## 4. Reserve the new role names

Delivers the reservation of every new role input and result (D10; "Provider
variables preserve relay role authority"). Touches
`provisioning/compute/src/compute_provisioning/relays/variables.py` and the codec
tests.

- [ ] 4.1 Add to `RELAY_JOB_RESERVED_VARIABLES`: `frp_pinned_archives`,
  `frp_selected_platform`, `frp_target_uname`, `frp_binary_digest`,
  `frp_binary_verdict`, `frp_unit_state`, `relay_client_stable_seconds`,
  `relay_client_stable_bound`, `relay_client_baseline_check`,
  `relay_client_installed_relay`, `relay_maintenance_window`,
  `relay_maintenance_verdict` and `relay_maintenance_read_command`, and any other
  name sections 1–3 register; leave `frp_platform`, `frp_archives` and
  `frp_version` reserved. Verify by 4.2. (D10.)
- [ ] 4.2 Extend `provisioning/compute/ansible/tests/unit/test_codec.py` so each new
  name supplied as a provider extra is refused, and add a static test in
  `iac/tests/test_relay_assets.py` that every name the four relay roles register or
  `set_fact` is in the reserved set. Verify: `make test-compute-provisioning-ansible`
  and `make test-provisioning-iac` pass. (D10.)
- [ ] 4.3 Verify the section: `make test-compute-provisioning`, `make
  test-compute-provisioning-ansible`, `make test-provisioning-iac`, and
  `change-workflow run pre-commit select-provisioning-relay-architecture` pass. Unit.
  End-to-end: none exercises it, and none is owed.

## 5. Add the maintenance read command

Delivers the read-only command with its `host` and `relay` subcommands (D14; the read
of "Host preparation restarts a relay service only inside a checked maintenance
window"). Touches `provisioning/compute/client/` (`arkhai-compute-provisioning-client`)
and `provisioning/compute/service/tests/integration/`.

- [ ] 5.1 Add `compute_provisioning_client/maintenance_read.py` and the console script
  `compute-provisioning-maintenance-read` in `provisioning/compute/client/pyproject.toml`,
  with subcommands `host --host <id> --relay <id> --installed-relay-addr <addr>
  --installed-relay-port <port>` and `relay --relay <id>`, each taking
  `--credential-file <path>` and the service address and trusted service principals
  as the typed client is built with them, signing with the operator's own
  administrator key as #454's commands do. `host` reads the host, the relay list and
  every relay's active leases; resolves the installed relay by address and port,
  refusing none or several; and decides D3's verdict (host-scoped window, or the
  installed relay drained). `relay` reads the relay and every recorded relay sharing
  its `relay_addr` and `relay_port`. Each prints only D14's JSON verdict — identities
  asked and read, counts or drain state per relay, the decision and its reasons — and
  exits non-zero on refusal, on an absent host or relay, a malformed response, an
  unavailable service, or a response lacking a field the verdict needs. It never
  prints or writes the credential. (D14, D3.)
- [ ] 5.2 Add unit tests in `provisioning/compute/client/tests/unit/` for the verdict
  logic on typed responses: host disabled with no lease naming it and none
  unattributed (window); host enabled; a lease naming the host on another relay; an
  unattributed lease with the relay not drained, and drained (fallback); an
  installed address and port matching no relay, and two; `relay` with a matching
  bind port and all shared-endpoint records drained, one not drained, and a port
  mismatch reported for the caller; a response lacking `drained`; and the output
  holding no credential bytes. Verify: `make test-compute-provisioning-client`. (D14,
  D11.)
- [ ] 5.3 Add application-integration tests,
  `provisioning/compute/service/tests/integration/test_maintenance_read_api.py`
  beside `test_relay_drain_api.py`: the command's functions against the running
  service through the typed client, for a disabled host with its lease released, an
  enabled host, an unattributed lease, a drained relay and a shared-endpoint record.
  Verify: `make test-provisioning` passes with them. (D14, D11.)
- [ ] 5.4 Bump `arkhai-compute-provisioning-client`'s version as
  `docs/guidance/repository/package-versions.md` asks for an added command, run
  `make lock` and `make check-packaging`, and verify the console script is in the
  built wheel's entry points. (Repository obligation: package versions.)
- [ ] 5.5 Verify the section: `make test-compute-provisioning-client`, `make
  test-provisioning`, `make check-packaging` and `change-workflow run pre-commit
  select-provisioning-relay-architecture` pass. Unit and application integration.
  End-to-end: none exercises it, and none is owed.

## 6. Restart only inside a checked maintenance window

Delivers preparation's window for the client and for frps: the reads before, just
before and after the effect, bound to the installed relay and the bind port, with the
credential kept on the controller (D3, D13, D14; "Host preparation restarts a relay
service only inside a checked maintenance window"). Touches
`roles/relay-client/tasks/main.yml`, `roles/relay-server/tasks/main.yml`, a shared
task file for the read, and `iac/tests/`.

- [ ] 6.1 Add `roles/relay-client/tasks/maintenance_read.yml` running
  `relay_maintenance_read_command` (default `compute-provisioning-maintenance-read`)
  with `delegate_to: localhost`, `run_once: false`, `no_log: true` and
  `changed_when: false`, passing the credential file path the operator names and no
  credential value; parsing the verdict into `relay_maintenance_verdict`; refusing a
  verdict whose identities differ from those asked, and any non-zero exit, naming
  only the verdict's reasons. (D3, D14.)
- [ ] 6.2 In `relay-client`'s preparation, replace 2.5's refusal-with-window by the
  window: read the installed relay through `client_config.py relay` on the target
  (never the token); run the `host` read with the host id, the run's relay id and the
  installed address and port; act only on a window verdict; repeat the read as the
  last task before the binary is placed or the unit restarted, refusing if it no
  longer proves the window; restart; read once more after the effect and report a
  window that closed during it, naming what changed. (D3, D13.)
- [ ] 6.3 In `relay-server`, require `relay_maintenance_window` naming the relay id for
  a restart-causing change on an installed frps; run the `relay` read; act only when
  the returned id is the one asked, its `relay_port` equals `frp_server_port`, and it
  and every shared-endpoint record read drained; repeat before the effect and once
  after it, as 6.2. (D3, D13.)
- [ ] 6.4 Add native tests (`iac/tests/test_maintenance_window.py`, in the gate's list)
  with a faked read command printing fixture verdicts and recording its arguments:
  every scenario of the requirement — no window input; host enabled; unattributed
  lease; the run naming a relay the client does not dial; an unmappable baseline;
  the window closing before the effect (second read refuses) and during it (the read
  after reports it); a crash-looping client recovered; relay preparation on a drained
  relay with another bind port, with a shared-endpoint record not drained, the drain
  lifted during the effect, and a relay host with no frps — plus: the credential
  file's bytes absent from the run's output and from the target's filesystem, and the
  read never delegated to the target. Verify: `make test-provisioning-iac-native` (no
  skip). (D3, D11, D13.)
- [ ] 6.5 Verify the section: `make test-provisioning-iac`, `make build-provisioning`
  then `make test-provisioning-iac-native` (no skip), and `change-workflow run
  pre-commit select-provisioning-relay-architecture` pass. Library and
  external-process integration. End-to-end: none in the pipeline's lanes; the
  pipeline's `native-ansible-gate` job runs these native tests. None is owed.

## 7. Run the real-frp gate on ARM64 and check the real archives

Delivers the ARM64 real-frp gate job and the real-archive check (D5, D6, D11;
`frp-grant-admission` "The plugin is proven against pinned frp"). Touches
`.github/workflows/tests.yml`, `iac/` (a network-only test and its target) and the
root `Makefile`.

- [ ] 7.1 Add `iac/tests/real/test_frp_real_archives.py`, excluded from the default
  suite, and targets `test-real-archives` in `iac/Makefile` and
  `test-provisioning-iac-real-archives` in the root `Makefile`: fetch both pinned
  archives, verify each against its digest before extracting, check each extracted
  binary against its pin in `roles/frp-binary/files/frp-pins.yml`, and read each
  binary's ELF machine field (x86-64 for `linux_amd64`, AArch64 for `linux_arm64`);
  fail when it cannot fetch rather than skip. Verify by running the target where the
  network is available. (D1, D11.)
- [ ] 7.2 In `.github/workflows/tests.yml`, add the job `frp · real-frp gate (ARM64)`
  on `ubuntu-24.04-arm`, the same steps as `frp-grant-admission-gate`, and run
  `make test-provisioning-iac-real-archives` in the existing gate job. Verify the
  workflow parses (`make check-repository`).
  (D5, D11.)
- [ ] 7.3 Confirm frpc 0.61.1's `loginFailExit` default against the real-frp gate:
  add a real-frp test in `tools/frp-grant-admission/tests/frp/` showing an `frpc`
  with no `loginFailExit` setting exiting when its server refuses the login, and
  record the result in `design.md`'s D4. Verify: `make test-frp-grant-admission-frp`
  where the network is available. (D4.)
- [ ] 7.4 Verify the section: `make -C tools/frp-grant-admission test`, `make
  test-provisioning-iac`, `make test-frp-grant-admission-frp` and `make
  test-provisioning-iac-real-archives` (network), and `change-workflow run
  pre-commit select-provisioning-relay-architecture` pass. External-process
  integration (real frp) and the real-archive check.
  End-to-end: none exercises it.
  Owed by validation (ci tests.yml): the jobs `frp · real-frp gate` and `frp · real-frp gate (ARM64)` pass, the ARM64 job's log showing the `linux_arm64` archive fetched and verified and the real-frp tests run, not skipped, and the gate job's log showing the real-archive check passing for both platforms.

## 8. Document what preparation does and proves

Delivers the operator-facing documentation of sections 1–7 (D2, D3, D4, D5, D13, D14;
D12 places it in round 2). Touches only documents.

- [ ] 8.1 `provisioning/compute/iac/README.md`: `frp-binary`'s per-target selection,
  packaged pins, digest reuse, the exact-repeat no-op and refusals; `relay-client`'s
  preparation and `check.yml`, the stability read, preparation's maintenance input
  and window, the read command; `relay-proxy` add using the check; `relay-server`'s
  ARM64 refusal and drained-relay window; `relay-client-check.yaml`; the reserved
  names. (D1, D2, D3, D4, D10, D13.)
- [ ] 8.2 `docs/bare-metal-seller-quickstart.md`, "Define the selected site" (the
  relay-backed host paragraph), and `docs/seller-quickstart.md`, "4. Prepare your KVM
  hosts": a host is prepared before its first grant, a grant no longer prepares one;
  ARM64 hosts supported; a table of what preparation proves against what only a
  buyer's SSH proves; preparation never enables a host. (D3, D4.)
- [ ] 8.3 `docs/seller-frp-setup.md`, "Verifying" and "Changing a relay later": the
  stability read and its failure message, the maintenance window for a client or
  relay change, the proof table, ARM64 relays refused until proven. (D3, D4, D5.)
- [ ] 8.4 `docs/development/VALIDATION_RUNBOOK.md`, "28. Prepare And Operate Buyer
  Relays": replace the override paragraph with the per-target pins and the
  exact-repeat no-op; add the maintenance window procedure (custodian, reconciled
  host state including a host definitions document stating `enabled: false`, the
  `relay_maintenance_window` input, the read command and its credential file, the
  reads before and after) for the client and for frps; ARM64 relays. (D2, D3, D5,
  D13, D14.)
- [ ] 8.5 `docs/operator-handbook.md`, "Upgrading from marketplace 0.5.0": the staged
  prerequisite — run `relay-client-check.yaml` against every relay-backed host,
  prepare each host it names, upgrade the provisioning service only when it passes
  everywhere — and a mismatching `frp_platform`/`frp_archives`/`frp_version`
  refused. (D2, D3.)
- [ ] 8.6 `tools/README.md`, "`frp-grant-admission/`": the gate runs on AMD64 and
  ARM64. (D5, D8.)
- [ ] 8.7 Verify the section: `make check-doc-citations
  CHANGE=select-provisioning-relay-architecture` and `change-workflow run pre-commit
  select-provisioning-relay-architecture` pass, and each documented command matches
  the playbook, variable and console-script names sections 1–7 shipped. End-to-end:
  none exercises it.

## 9. L1 — client startup on ARM64 and AMD64 (live, DEV)

Records the live client evidence of D6's L1 (D3, D4, D6). Operator-run on approved
DEV fixtures with a cleanup procedure, never production; the implementing session
writes the procedure and the sanitized record, and runs nothing live itself.

- [ ] 9.1 Write the L1 procedure in the change's `reviews/live-L1-procedure.md`:
  the fixtures (one DEV ARM64 host, one DEV AMD64 host, the approved DEV AMD64 relay),
  each step of D6's L1 with its expected observation, the cleanup, and the record's
  fields. (D6.)
- [ ] 9.2 The operator runs L1 against the commit at the end of section 8, on the
  owner's word: clean preparation; a repeat run fetching nothing with the same
  invocation; recovery of a planted wrong-architecture binary inside a checked window;
  an unstartable client reported with `203/EXEC`; the per-lease check refusing an
  unprepared host with no host effect; teardown called independently; one controlled
  provisioning journey ending in a buyer's SSH through an admitted proxy; then
  cleanup. (D6.)
- [ ] 9.3 Write the sanitized record `reviews/live-L1.md` — commit, fixture class,
  architecture, each step's verdict, cleanup — naming no host, address or
  credential; raw evidence stays operator-held. Verify: the record names the commit
  and every step passing, and `change-workflow run pre-commit` passes. End-to-end:
  the controlled journey runs `e2e_bare_metal_real_provisioning` or
  `e2e_vm_real_provisioning` against the DEV target, recorded here; none is owed to
  validation. (D6.)

## 10. L2 — the AMD64 relay unaffected, and legacy hosts (live, DEV)

Records D6's L2 (D3, D4, D6). Operator-run as section 9.

- [ ] 10.1 Write the L2 procedure in `reviews/live-L2-procedure.md`: relay preparation on
  the existing AMD64 DEV relay; a host prepared under marketplace 0.5.0 checked by the
  per-lease check; the staged-prerequisite playbook before the service is upgraded;
  and the deliberately refused synthetic proxy control on an isolated, authorized DEV
  relay fixture — a non-serving destination, no grant, no exposure, `grant_missing`
  expected — with its cleanup verified. (D4, D6.)
- [ ] 10.2 The operator runs L2 on the owner's word, against the same commit as L1 or a
  later one, and cleans up. (D6.)
- [ ] 10.3 Write the sanitized record `reviews/live-L2.md` as 9.3. Verify: the relay
  fetched and restarted nothing and passed its loopback check, the legacy host passed
  untouched, the playbook passed, the control was refused with `grant_missing` and
  cleaned up. End-to-end: none exercises it. (D6.)

## 11. L3 — ARM64 relay admission (live, DEV, separable)

Lifts the ARM64 relay refusal on its own reviewed proof, or restores it (D5, D6;
"Relay preparation admits only a proven relay architecture"). Touches
`roles/relay-server/`, `iac/tests/` and the documents naming the refusal.

- [ ] 11.1 One commit: lift `relay-server`'s refusal for `linux_arm64`, turn 3.3's
  refusal test into an admission test on the pinned ARM64 `frps`, carry the
  plugin's install from the locked export (`uv export --frozen --no-dev
  --no-emit-project` of `tools/frp-grant-admission/uv.lock`) in the procedure, and
  write `reviews/live-L3-procedure.md`: the disposable T2A fixture's creation in the
  authorized DEV project, its architecture and current provenance checks, the plugin
  install, the ARM64 real-frp gate, relay preparation, the refused-proxy control, a
  client on it, and the fixture's teardown and its verification. Verify: `make
  test-provisioning-iac-native` (no skip). (D5.)
- [ ] 11.2 The operator runs L3 against exactly 11.1's commit on the owner's word, and
  tears the fixture down. (D5, D6.)
- [ ] 11.3 Write the sanitized record `reviews/live-L3.md` naming 11.1's commit. If L3
  passed, update the documents of 8.3, 8.4 and 8.6 to admit ARM64 relays. If it
  failed or the fixture was externally blocked, a following commit restores the
  refusal and its tests, and the change index records the ARM64 relay as open with
  its acceptance requirement unchanged. Verify: `make test-provisioning-iac-native`
  and `change-workflow run pre-commit` pass at the section's last commit. End-to-end:
  none exercises it. (D5, D6.)

## 12. Closeout

The closeout task works through the parts of the workflow guidance's section
"Closeout", in its order, with this repository's own parts where
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts)
places them, archival last. It changes only inert paths, the change's records and the
archive's own writes; a part that would change any other path returns the change to
implementation.

- [ ] 12.1 Comment hygiene: run `change-workflow check change-names`, `change-workflow
  check task-references` and `make check-comment-hygiene`, and confirm the comments
  the change added in `roles/frp-binary`, `roles/relay-client`, `roles/relay-proxy`,
  `roles/relay-server`, `compute_provisioning_client` and the tests describe the code
  as it is, naming no change, section or review.
- [ ] 12.2 Import placement: confirm every import the change added in
  `client_config.py`, `maintenance_read.py`, `variables.py` and the tests sits at its
  module's top.
- [ ] 12.3 Documentation compliance: confirm each decision's destination against the
  placement tables, the documents written describe the current state, and the
  records under `reviews/` hold nothing the public case refuses (`repository-content.md`):
  no host, address, project or credential.
- [ ] 12.4 Narrative compression: shorten completed-task notes to behaviour, evidence
  and destinations, moving any rationale into `design.md` first.
- [ ] 12.5 Roadmap currency: confirm `docs/development/ROADMAP.md` names no goal or gap
  this change serves — it serves the index's "Lesser goal — Reach hosts and VMs that
  have no inbound route" — and record that disposition in the design-promotion
  record.
- [ ] 12.6 Campaign index currency: update the change's row under "Lesser goal — Reach
  hosts and VMs that have no inbound route" with what it promoted and its evidence
  (L1, L2, and L3 or its open state); keep "Unowned work found by
  `select-provisioning-relay-architecture`" (the host-custody query and the
  service-held maintenance fence), adding the ARM64 relay row if section 11 left it
  open; add the campaign graph's line; run `make check-change-index`.
- [ ] 12.7 Packaging: run `make check-packaging` and resolve every failure; run `make
  check-architecture-change CHANGE=select-provisioning-relay-architecture`.
- [ ] 12.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, its `native-ansible-gate` job, and that no lane scenario
  exercises relay access, from that validation's record; record the owed `ci
  tests.yml` observation of section 7 from it; dispatch no run.
- [ ] 12.9 Promotion: write `proposal.md`'s "Knowledge to promote" into its
  destinations, and fill the design-promotion record in `design.md`:
  `openspec/specs/physical-provisioning/architecture.md` — "Relay installation and
  reload boundaries" (D1, D3's per-lease check and window, D4, D7, D13, principles
  1, 2 and 6) and "Disabling a relay drains it" (the relay-scoped window);
  `docs/development/ARCHITECTURE.md`, "Authority boundaries" (principle 1);
  `docs/guidance/repository/qualification-evidence.md` (principle 5, D6);
  `docs/development/TESTING.md`, "2. Integration Tests" (D11, and D6's live sections), and
  `docs/guidance/repository/ansible-gates.md`, "Syntax and native checks" (D11);
  `docs/guidance/engineering/deployment.md` (principle 3) and
  `docs/guidance/engineering/operational-commands.md` (principle 4), each as a new
  section; confirm sections 8's documents hold D2, D3, D4, D5, D13 and D14's
  operator parts; add to `openspec/specs/physical-provisioning/spec.md`'s
  `## Evidence` list the native, client and application-integration tests after the
  archive (12.13). D9, D12 and D15 have no permanent destination.
  `physical-provisioning` and `frp-grant-admission` have no `index.md`; run `make
  check-spec-index CHANGE=select-provisioning-relay-architecture`.
- [ ] 12.10 Guidance placement: read the sections added to `deployment.md`,
  `operational-commands.md` and `qualification-evidence.md` against the layer test,
  and run `make check-guidance`.
- [ ] 12.11 Documentation citations: run `make check-doc-citations
  CHANGE=select-provisioning-relay-architecture` and `make check-citations
  CHANGE=select-provisioning-relay-architecture`, resolving every match, then
  `change-workflow openspec validate select-provisioning-relay-architecture
  --strict`.
- [ ] 12.12 Archival: `change-workflow openspec archive
  select-provisioning-relay-architecture -y`, merging the `physical-provisioning` and
  `frp-grant-admission` deltas, and correct any link the archive reports.
- [ ] 12.13 After the archive, read the merged requirements of `physical-provisioning`
  and `frp-grant-admission` against the shipped code and fix any text behind it in
  the permanent `spec.md`; add the `## Evidence` lines of 12.9.
