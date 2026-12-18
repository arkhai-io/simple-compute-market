# Select provisioning relay architecture

## Why

The bare-metal quickstart installs the AMD64 FRP binary by default even on an
ARM64 GX10. On the reported host, setup completed but the client repeatedly
exited with an executable-format error. The same FRP release worked after the
seller installed the independently verified ARM64 archive. [SCM #458](https://github.com/arkhai-io/simple-compute-market/issues/458)
records the report.

The shared role reuses whatever sits at the versioned path, so a wrong binary is
kept forever, and its units report a start that exec never completed. The same role
runs on every grant and VM create, where it can restart a client carrying other
buyers' sessions.

## What changes

- Select a checksum-pinned FRP archive matching the target's Linux architecture,
  read on the target itself. Cover AMD64 and ARM64. Reject an unsupported target and
  a conflicting override before downloading or restarting anything; accept a
  released override that exactly repeats the official pin as a documented no-op.
- Reuse an installed binary only when its SHA-256 matches its per-binary pin.
  Recover a wrong or unusable binary through explicit host preparation, inside a
  maintenance window its operator holds and the provisioning service's authenticated
  reads check before and after the effect, bound to the relay the client dials now,
  never disturbing a healthy client or relay.
- Make the per-lease path (grant and VM create) a read-only readiness check that
  never installs, rewrites, starts or restarts the client. A first grant waits for
  explicit host preparation, staged and verified before any seller upgrades.
- Report a service running only after a bounded systemd read, and state exactly
  what preparation proves against what only a buyer's SSH proves. Preparation never
  enables a host.
- Admit an ARM64 relay only on its own reviewed DEV proof.
- Verify the FRP archive digests, per-binary digests and executable architecture on
  both targets, with component evidence kept apart from three separately
  attributable live DEV evidence sections.

## Capabilities

### Modified Capabilities

- `physical-provisioning`: frp selection and reuse, the per-lease readiness check,
  the maintenance window, the stability read, ARM64 relay admission, teardown's
  independence.
- `frp-grant-admission`: the real-frp gate runs on every pinned platform with a
  runner.

### New Capabilities

None.

## Scope

Reuse the existing Ansible roles and pinned [FRP release](https://github.com/fatedier/frp/releases/tag/v0.61.1).
The shared binary role also serves the VM and server paths, which keep their
current behaviour on supported targets. A live host change requires an approved DEV
fixture and a cleanup procedure.

## Non-Goals

- Relay protocols, access policy, listing publication, or any production host or
  route.
- An exclusive host claim, a host-scoped obligations query, a new allocator or a
  probe grant in the provisioning service; the host-custody query and a service-held
  maintenance fence are tracked as unowned work in the change index.
- A probe proxy in routine host preparation.
- Changing the client's or relay's unit template or the client's baseline fields.
- A retirement schedule for the override no-op.

## New paths

The paths this change creates:

- `provisioning/compute/iac/ansible/roles/frp-binary/files/frp-pins.yml`
- `provisioning/compute/iac/ansible/roles/frp-binary/tasks/check.yml`
- `provisioning/compute/iac/ansible/roles/relay-client/tasks/check.yml`
- `provisioning/compute/iac/ansible/roles/relay-client/tasks/stability.yml`
- `provisioning/compute/iac/ansible/roles/relay-client/tasks/maintenance_read.yml`
- `provisioning/compute/iac/ansible/playbooks/relay-client-check.yaml`
- `provisioning/compute/iac/tests/test_relay_client_check.py`
- `provisioning/compute/iac/tests/test_relay_server_preflight.py`
- `provisioning/compute/iac/tests/test_maintenance_window.py`
- `provisioning/compute/iac/tests/real/`
- `provisioning/compute/client/src/compute_provisioning_client/maintenance_read.py`
- `provisioning/compute/service/tests/integration/test_maintenance_read_api.py`

## Impact

- `provisioning/compute/iac/ansible/roles/`: `frp-binary` (pins in a packaged data file, detection,
  digest reuse, a check entry), `relay-client` (preparation and a read-only
  `check.yml`, `client_config.py check`), `relay-proxy` add, `relay-server` (ARM64
  refusal until proven, loopback check, drained-relay gate), a new
  `relay-client-check.yaml` playbook, the parse-only playbook and syntax gates.
- `tools/frp-grant-admission/frp-pins.toml` and its README; `.github/workflows/tests.yml`
  gains an ARM64 real-frp gate job.
- `provisioning/compute/src/compute_provisioning/relays/variables.py` reserves the new
  names; both domains' codec tests.
- `arkhai-compute-provisioning-client` gains a read-only maintenance read command,
  with a host-scoped subcommand for host preparation and a relay-scoped one for relay
  preparation.
- Released behaviour that changes: a grant no longer prepares a never-prepared host,
  and no longer rewrites a changed relay baseline or restarts the client; a
  mismatching override is refused.
- Documentation: both seller quickstarts, `docs/seller-frp-setup.md`,
  `VALIDATION_RUNBOOK.md` §28, the operator handbook's "Upgrading from marketplace
  0.5.0", the family IaC README and `tools/README.md`.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: reuse by per-binary digest, to `physical-provisioning`'s specification (the
  modified pin requirement) and `physical-provisioning/architecture.md`, and the
  family IaC README.
- D2: the exact-repeat no-op and the refusal with its upgrade instruction, to the
  specification, the family IaC README and `VALIDATION_RUNBOOK.md` §28.
- D3: the read-only per-lease check, first grant waiting for preparation, the staged
  upgrade prerequisite, the verified maintenance window and teardown's independence,
  to the specification (modified and added requirements),
  `physical-provisioning/architecture.md`, `docs/development/ARCHITECTURE.md`
  (principle 1), both quickstarts, `docs/seller-frp-setup.md`, runbook §28, and the
  operator handbook's "Upgrading from marketplace 0.5.0"; the host-custody query and the
  service-held maintenance fence to the change index's unowned work.
- D4: the stability read, what preparation proves and never enabling a host, to the
  specification, `physical-provisioning/architecture.md`, both quickstarts,
  `docs/seller-frp-setup.md` and runbook §28, and the operator handbook (principle 6).
- D5: ARM64 relay admission on its own proof, to the specification and runbook §28.
- D6: the three live evidence sections, to `docs/guidance/repository/qualification-evidence.md`
  (principle 5) and `docs/development/TESTING.md`.
- D7: detection on the target, to the specification and `physical-provisioning/architecture.md`.
- D8: the two pin files and their equality, to the specification and
  `tools/frp-grant-admission/README.md`.
- D9: no permanent destination — the deltas themselves merge into the specifications
  at archive.
- D10: the reserved names, to the specification's "Provider variables preserve relay
  role authority" through the family IaC README's reserved list.
- D11: the native, real-archive and ARM64 real-frp gates, to `docs/development/TESTING.md`
  and `docs/guidance/repository/ansible-gates.md`.
- D12: no permanent destination — the implementation cadence is planning input.
- D13: the explicit maintenance input, to runbook §28 and the family IaC README.
- D14: the maintenance read command, to the operator handbook and runbook §28.
- D15: no permanent destination — the stability read's fields are recorded with D4.
- Principles 3 and 4 (the control-plane credential, the fence re-verified before its
  effect), to the engineering guidance's `deployment.md` and `operational-commands.md`.
