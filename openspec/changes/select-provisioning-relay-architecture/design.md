# Design: select-provisioning-relay-architecture

## Context

[SCM #458](https://github.com/arkhai-io/simple-compute-market/issues/458) reports a
bare-metal host on ARM64 whose relay preparation completed while its buyer-facing
tunnel client, `frpc-buyers`, kept exiting with an executable-format error. The cause
is in the compute family's shared role `frp-binary`
(`provisioning/compute/iac/ansible/roles/frp-binary/`):

- It pins one archive, `linux_amd64`, and `frp_platform` defaults to it, so every host
  receives the AMD64 binary.
- It reuses an install when the versioned path exists. The specification requires
  exactly that ("an install MUST be skipped only when that path exists"), so a wrong
  binary at `/usr/local/lib/frp/0.61.1/frpc` is kept forever.
- The units are `Type=simple` with `Restart=always` and `RestartSec=5s`. With that
  type `systemctl start` succeeds when exec fails, and 5 s spacing never trips
  systemd's start limit, so the unit restarts forever and preparation reports
  success. The first visible failure is a grant's proxy wait in `relay-proxy` add,
  after it has already written the proxy block.

The role is reached on five paths:

| Path | Play | Facts | How `frp-binary` is reached |
|---|---|---|---|
| Bare-metal host preparation | `host-kit/host-setup.yaml` | gathered | `relay-client` |
| VM host preparation | `host-kit/vm-setup.yaml` | gathered | `vm-setup` → `relay-client` when a relay is set |
| Bare-metal grant | `node-access.yaml` | none | `relay-proxy` add → `relay-client`, delegated to the target |
| VM create | `vm-operations.yaml` | none | the same, delegated |
| Relay | `relay-server.yaml` | gathered | `relay-server` |

The grant and create paths run on a host whose client may be carrying other buyers'
sessions, with no gathered facts, and under delegation, where `ansible_facts` would
describe the inventory host. Teardown (`relay-proxy` remove and its helper) reaches
neither `relay-client` nor `frp-binary`.

What marketplace 0.5.0, the latest release tag, carried: the `linux_amd64` default,
and an operator override of `frp_platform` and `frp_archives` that the family IaC
README and `VALIDATION_RUNBOOK.md` §28 document. A wrong-architecture binary at the
versioned path on an ARM64 host is a host state that release produced.

Provenance of the pins. Both official v0.61.1 archives were downloaded and checked
against the release's published `frp_sha256_checksums.txt`: `linux_amd64`
`bff260b6…2c40`, the value already pinned, and `linux_arm64`
`af6366f2b43920ebfe6235dba6060770399ed1fb18601e5818552bd46a7621f8`. Their binaries'
ELF machine fields read x86-64 and AArch64. The four per-binary SHA-256 values were
derived twice, once streamed from the checksum-verified archives and once from the
extracted files, and compared:

| Platform | `frpc` | `frps` |
|---|---|---|
| `linux_amd64` | `0bb98b7a69ce8ee23bc60fec1664f22040a2d44032296e03c8b6573a5d28dd0b` | `62c2177b6add2f48d01f73578fe130ecbfafd0ed6571ddeba8ef917434ecb607` |
| `linux_arm64` | `252587be8d586ee6c9ad6349d5046898fa89b6642497deec6d6e138494bdc902` | `030bb74aeacf83abd061e99dc100fd670cf03ae6b27a5130dd4b212f124d5328` |

The provisioning service has no exclusive per-host claim (its job queue is one
in-process queue under a global semaphore, and `JobEngine.process_job` claims only
the job's own row), no query that proves a host carries no live or uncertain
obligation (the only public host-keyed read is
`RelayPortAllocator.active_leases_for_host`, whose `host_id` is nullable), and no
record that a host was prepared. Those facts shape D3.

A read-only availability check found T2A ARM64 capacity listed, and unused regional
T2A quota, in an authorized dedicated DEV project; no instance was allocated. That is
availability for D5's fixture, not evidence of capacity or of a relay running.

## Decisions

### D1 — An installed binary is reused only when its digest matches its per-binary pin

Each pinned archive records, beside its URL and SHA-256, the SHA-256 of the `frpc`
and `frps` it contains (the table above). An installed binary is reused only when its
SHA-256 equals the pin for the selected platform and binary; reuse fetches nothing
and restarts nothing. Otherwise the archive is downloaded and verified against its
pin before extraction, and the extracted binary is checked against its own pin
before it is placed.

```yaml
# roles/frp-binary/files/frp-pins.yml — data the role reads, never an Ansible variable
version: "0.61.1"
archives:
  linux_amd64:
    url: https://github.com/fatedier/frp/releases/download/v0.61.1/frp_0.61.1_linux_amd64.tar.gz
    sha256: bff260b68ca7b1461182a46c4f34e9709ba32764eed30a15dd94ac97f50a2c40
    binaries:
      frpc: 0bb98b7a69ce8ee23bc60fec1664f22040a2d44032296e03c8b6573a5d28dd0b
      frps: 62c2177b6add2f48d01f73578fe130ecbfafd0ed6571ddeba8ef917434ecb607
  linux_arm64:
    url: https://github.com/fatedier/frp/releases/download/v0.61.1/frp_0.61.1_linux_arm64.tar.gz
    sha256: af6366f2b43920ebfe6235dba6060770399ed1fb18601e5818552bd46a7621f8
    binaries:
      frpc: 252587be8d586ee6c9ad6349d5046898fa89b6642497deec6d6e138494bdc902
      frps: 030bb74aeacf83abd061e99dc100fd670cf03ae6b27a5130dd4b212f124d5328
```

The digest proves that the installed bytes are exactly what the verified archive held
for this platform: it catches a wrong architecture, a wrong version, truncation and
alteration, runs nothing, and holds where a binfmt emulator would let an AMD64 binary
execute on ARM64. A 0.5.0 AMD64 install matches its pin and is reused untouched, as is
an official ARM64 binary a seller placed at the versioned path by hand.

Rejected: an ELF machine check with a version probe (no new pins, but it accepts a
corrupted or altered binary of the right architecture and version string); an
execution probe alone (passes an emulated binary and detects no alteration); an
install stamp (every 0.5.0 install lacks one, so the first run after upgrade fetches
on every host, and the stamp is no better protected than the binary); keeping "path
exists" (the reported host stays broken).

### D2 — The released override is accepted only as an exact repeat of the official pin

Detection (D7) is authoritative, and host preparation and every per-lease run resolve
the same pins, so the two paths cannot disagree. The pins, version included, live in
a data file packaged in the role, `files/frp-pins.yml`, which the role reads itself:
no Ansible variable carries them in, so neither inventory nor `-e` can replace the
reference an override is compared with. `frp_version`, `frp_platform` and
`frp_archives` have no default, so a value under any of them was supplied by an
operator, and every name the role sets for itself — the pins it read
(`frp_pinned_archives`), the selected platform, the digests and the verdicts (D10) —
is refused in preflight when it is already defined, since only an outside source can
have defined it.

- `frp_version` equal to the pinned version, the 0.5.0 default written out, is
  accepted as a documented no-op; any other value is refused.
- `frp_platform` equal to the detected platform is accepted as a documented no-op.
- Each entry of an operator's `frp_archives` equal to the official pin of the same
  name, in `url` and `sha256` and in `binaries` where the entry gives them, is
  accepted as a documented no-op. That includes an entry for another platform, such
  as the 0.5.0 default written out in group vars that also reach an ARM64 host.
- The role's entry marker, set when a preflight completes so the role can be entered
  twice in one play, carries a fixed sentinel. An inventory that defines it with any
  other value is refused with the other names; an inventory that writes the sentinel
  itself is the one definition the first refusal does not name, and it skips no
  pin, version or digest check, since the role replaces the inventory's values under
  its own names before it reads them and refuses the command line and role
  parameters on every entry.
- A `frp_platform` naming another platform, an entry differing in any field, an
  entry under a name with no official pin, and any role-set name defined from outside
  fail in preflight, before any download,
  install, start or restart, with an upgrade instruction:

```text
frp_platform is linux_amd64 but this host is linux_arm64 (uname: Linux aarch64).
frp-binary now selects the official pin for the host's own platform: remove
frp_platform and frp_archives from the inventory or command line, then rerun.
Nothing was downloaded, installed, started or restarted.
```

The role selects into a name of its own, `frp_selected_platform`, because an
operator's `-e` outranks `set_fact` and role `vars/` alike. A native test supplies
conflicting `-e frp_pinned_archives` and `-e frp_version` and shows the refusal before
any fetch or host effect. The exact-repeat no-op carries no retirement:
whether any seller still uses the override has not been verified, and no removal is
scheduled until it is (Open Questions, Q1). It is current behaviour, documented in the
family IaC README and runbook §28. No deployment configuration the repository holds
names either key, and no operator configuration in the owner's workspace does; that
is not evidence of what seller inventories hold. The no-op and refusal paths are
proven by component tests against local fixtures; nothing contacts production.

Rejected: refusing every operator `frp_archives` (breaks a released form that is
harmless when it repeats the pin); a constrained override admitting unpinned
platforms (valid only from inventory, so an `-e` at preparation would leave per-lease
runs resolving another pin, and it loosens "one verified pin"); keeping the override
as authoritative (reproduces SCM #458 by configuration).

Decided by the owner against the recommendation to refuse every operator
`frp_archives`, and to schedule the no-op's retirement.

Settled in the design review's triage (13 F1, alternative A): the pins moved from
role `vars/` — which `-e` outranks — to the role's data file, `frp_version` joined the
exact-repeat rule, and role-set names defined from outside are refused, all before any
installation or host effect. Rejected there: independent packaged constants compared
with the variables (a second copy inside the role to keep equal, for the same
guarantee); keeping `-e` as Ansible's own authority and narrowing the guarantee (the
specification would promise one verified pin with a documented hole).

### D3 — Only explicit host preparation changes the buyer-facing client, inside a verified maintenance window

**The per-lease path is a read-only check.** `relay-proxy` add includes a new
`relay-client/tasks/check.yml` in place of the client's preparation. It requires the
relay inputs and privileged admin port, D7's detection and D2's override preflight,
the installed binary equal to its pin (through a new `frp-binary` `tasks_from: check`
entry that verifies and returns the platform, path and verdict, and never fetches),
the baseline equal to the run's inputs (a new read-only `client_config.py check`
action), the unit file equal to its rendered template (`template` in check mode),
and D4's stability read. Any difference fails the grant before the proxy block is
written, naming what differs and the fix. A per-lease run never installs, replaces,
rewrites the baseline of, enables, starts or restarts the client. Reload, which
preserves other buyers' sessions, stays the only effect a grant has on the client.

**A first grant waits for explicit host preparation.** The released behaviour in
which a grant prepared a host never prepared is withdrawn: a host that looks empty is
no proof that it carries no lease obligation, and the provisioning authority has no
host-scoped proof or exclusive host claim to establish one. Preparation is a staged
upgrade prerequisite, verified before any seller upgrades, so the released use case
stays reachable: a new read-only playbook, `relay-client-check.yaml`, runs exactly the
per-lease check against every relay-backed host in an inventory and changes nothing,
and the upgrade notes make it a step before the provisioning service is upgraded —
run it, prepare every host it names, upgrade only when it passes everywhere. A host
never prepared needs only initialization, which restarts nothing. A host prepared
under 0.5.0 whose binary, baseline and unit match passes untouched, because this
change alters neither the unit template nor the baseline's fields.

**A first preparation that failed partway is recovered by a documented reset, never
by an exemption.** A host counts as installed when its binary, baseline or unit file
exists, so a first preparation that wrote some of them and then failed leaves a host
that refuses a rerun, and the window needs the service to record the host. The rule
for an installed client does not change. The recovery is a reset written in the
runbook, limited to a host whose failed first preparation is verified, which carries
no active workload, no proxy block and no customer or service obligation, and which
stops and asks the operator when any of that is uncertain; the reset returns the host
to initialization, and a rerun then needs no window. Round 2's section 8 writes it,
and a native test on a disposable fixture shows that a rerun after a failed first
preparation refuses and, after the reset, succeeds.

The query that would let a grant initialize a never-prepared host is tracked as
unowned work in the change index: the provisioning authority's proof, under an
exclusive claim on the host held for the whole Ansible run and respected by every
job targeting it, that the host has no site reservation in a holding state
(`reserved`, `leased`, `releasing`, `release_failed`, `unmanaged`) by its executor
target or physical host, no non-terminal settlement record by its resource host, no
active relay port lease naming it or unattributed on its relay, and no queued,
running or failed job targeting it. This change builds no allocator, claim or query.

**Preparation restarts only inside an operator-held maintenance window it checks.**
The window is held by its operator, an explicit custodian for the whole of
preparation, not by the service: a read checks the window, it does not hold it. The
host can be re-enabled through the API, by a host-definitions import, or by the
startup reconciliation of a changed host definitions document (whose `enabled`
defaults to true), so the operator procedure opens the window only with the host
state reconciled — the host disabled and, where a host definitions document is
configured, the document stating it `enabled: false` — and, for the whole of
preparation, the custodian enables no host, lifts no drain and makes no provisioning
release that applies host definitions. A live operation does not proceed without
the exclusive authorized window and reconciled host state. The service-held fence
that would make enablement, reconciliation and allocation respect a hold is deferred
control-plane work, an unowned row in the change index beside the host-custody query
(Q2).

Before any restart-causing action — a binary replaced, a baseline or unit changed —
preparation makes a fresh authenticated read from the trusted control plane or
operator runner (D14), never on the target, and checks the window against the relay
the client dials now, not only the run's relay. Preparation reads the installed
baseline's relay address and port on the target — non-secret fields; the token is
never read out — and passes them with the host id and the run's relay id. The read
resolves the installed relay from the relay list by address and port, and refuses
when none matches or several do. Then:

- For `frpc-buyers`, a host-scoped window where the provisioning authority proves the
  exact host disabled, its host-scoped obligations complete, and no unknown host
  mapping: the host record reads `enabled: false`, no active lease on any relay names
  the host, and the installed relay's active leases include none with no `host_id`
  recorded.
- Otherwise, and for every `frps` restart, a verified relay drain: the installed
  relay (for frps, the relay itself) reads `drained: true`.

The verdict names the host id, the installed and the run's relay ids, and counts per
relay; preparation refuses a verdict whose identities differ from what it asked. An
absent host or relay, a malformed response, an unmappable baseline, unknown lease
evidence, or an older service lacking a read refuses. A host on which nothing of the
client is installed is initialization, which restarts nothing and needs no window.

**The window names the machine it restarts.** The reads are asked about ids an
operator types, so each id is held to what the inventory states of the machine:
a host's `relay_maintenance_window` equals its `relay_host_id`, or its inventory
name, and a relay's record carries the `frp_server_addr` its relay host's
inventory states, with the bind port. A missing or different value refuses. The
inventory is trusted: nothing on a machine proves which record is its own.
Settled in the implementation triage (50 F1); rejected there, comparing the
host's registered SSH endpoint (fails behind jump hosts and aliases, and says
nothing for a relay) and leaving the id the operator's bare assertion.

**A restart owed outlives the run that owed it.** A handler is lost when a run
stops between a write and the restart, and the files then read as current while
the process is not. So before the first write that owes a restart, preparation
records a root-only pending-restart file, holding relay addresses and ports and
no credential, keeping every endpoint already recorded, and clears it only after
the restarted unit passes every check. While it exists a rerun restarts the unit
inside a window, a client's window is proven for every relay the record and the
baseline name, a damaged record refuses, and the per-lease check refuses the
host. A first preparation records it too, with no endpoint, so an interrupted one
is not taken for a healthy or an empty host. Settled in the implementation triage
(48 O2); rejected there, restarting on failure (nothing runs once the connection
or controller is gone) and a manual restart on rerun (grants pass meanwhile and
the old relay is forgotten).

**An installed frps keeps its bind port.** The window is proven for the record at
the port the run names, so preparation refuses a `frp_server_port` other than the
installed `bindPort`, or, where an frps configuration or unit is installed, a
port that cannot be read, before
anything of the relay changes (48 O1; rejected there, proving both ports drained).

**The window does not cover a VM host's reboot.** It governs the restarts
`relay-client` and `relay-server` make. `vm-setup.yaml` reboots a VM host at its
end, released behaviour this change leaves; the documents warn that the operator
verifies independently that nothing would be interrupted, and gating the reboot
is unowned work in the change index (48 O3).

**Relay preparation reads its own relay.** `relay-server` has no host and no client
baseline: it makes D14's relay read for the relay id its operator names, bound to the
frps it prepares. It acts only when the returned id is the one it asked, the relay's
`relay_port` equals its `frp_server_port`, and that relay and every other recorded
relay sharing its `relay_addr` and `relay_port` read `drained: true` — a drained
record cannot vouch for a server another record still allocates on. It reads again as
the last task before frps is placed or restarted, refusing when the drain no longer
holds, and once after the effect, reporting a drain lifted or a lease taken during
it. An absent relay, a malformed response, an unavailable service, or an older
service lacking `drained` refuses. A relay host on which nothing of frps is installed
— prepared before or after its registration — is initialization, which restarts
nothing and needs no window or read. The window is held as the host's is: for the
whole of preparation its custodian enables no relay record sharing the endpoint. A
relay registered with several operators' services needs every operator's drain, as
`docs/seller-frp-setup.md` already says; one service cannot read another's.

There is no exception for a unit that appears unhealthy: a crash-looping client's own
admin API cannot answer, so the read is the service's. The read is made again as the
last task before the binary is placed or the unit restarted; if it cannot prove the
window then, preparation requires a verified relay drain or refuses. It is made once
more right after the effect: a window that closed during the effect — the host
enabled, a new lease naming it, a drain lifted — is reported naming what changed, so
the custodian can check what was admitted then; that read reports, it cannot undo. A
cut session needs a lease allocated after the last read and a buyer connected before
the restart that follows it within seconds, which a delivery's path (placement,
lease, dispatch, SSH, the per-lease check with its stability read, the proxy write)
does not fit; a delivery admitted during or after the restart fails its check and
writes no proxy. The administrator credential is read by the command on the
controller; it is never an Ansible variable's value, a task argument shown in output,
or a file on the target, the task is `no_log`, and the result carries only the
verdict, the identities and the counts.

```text
Maintenance window not verified for host gx10-01: its client dials relay
example-buyer-relay (installed baseline), the run names relay example-relay-2.
host is enabled; 1 active lease names this host (example-buyer-relay, port 6107);
2 leases on example-buyer-relay record no host. Disable the host, wait for its
leases to end or drain example-buyer-relay, then rerun host preparation. This run
did not change the buyer client.
```

**Teardown and exact return stay independent.** `relay-proxy` remove and its helper
include neither `relay-client` nor `frp-binary`, and are never gated on the client's
readiness, its binary's pin, or its platform.

The probe of D14 and the protected return path are independent review focuses of
the design, implementation and pre-closeout reviews.

Rejected: keeping today's per-lease preparation (a changed relay token or address
restarts the client on the next grant, cutting every other buyer's session on the
host); permitting first-grant initialization where nothing of the client exists on
the host (no worse than released, but it leaves the concurrent-initialization race on
a fresh VM host and treats an empty-looking host as an obligation check); building the
host claim and custody query in this change, or as its prerequisite (a second
subsystem and a migration, holding the ARM64 fix); a host-local drain read through
the client's admin API (unavailable on the very host that needs recovery); an
operator-supplied attestation file (preparation would not make the read, and a stale
file could carry a closed window).

Decided by the owner against the recommendations to keep first-grant initialization
of an empty host as released, to exempt a unit not running stably from the
maintenance read, and to refuse rather than fall back to a relay drain on an
unattributed lease.

Settled in the design review's triage. 13 F3, alternative A, with the owner's
conditions: the window is operator-held with an explicit custodian across
preparation, checked before and after the effect, opened only with reconciled host
state, and the service-held fence is deferred control-plane work. Rejected there: a
service-held maintenance hold built here (new service state, a migration and every
enabling and allocating write path, the control-plane work D3 defers); quiescing
provisioning for the whole operation (broad downtime for one host's repair, and
in-flight jobs still to account for). 13 F2, alternative A: the read is bound to the
installed baseline's relay through existing reads, host-scoped across every relay,
and fails closed on an unknown mapping or lease evidence; no live repair or wider
outage is authorized by it. Rejected there: a typed host-scoped read in the service
(new API, best built beside the deferred fence); draining both the installed and the
run's relay (takes down every host on both to repair one).

### D4 — A service is reported running only after a bounded systemd read, and preparation claims no more than it proves

**The stability read.** One read that changes nothing:
`systemctl show <unit> -p ActiveState,SubState,InvocationID,NRestarts,ActiveEnterTimestampMonotonic,Result,ExecMainStatus`.
A unit is stable when it is `active`/`running`, has been up at least
`relay_client_stable_seconds` (default 15, three times `RestartSec`) by the
monotonic clock, and its `InvocationID` and `NRestarts` are unchanged across the
bounded interval; for the client, the authenticated `/api/status` also answers 200;
for frps, a TCP connect to its bind port on loopback succeeds. On the per-lease path
the read usually costs no wait; it waits out the remainder only for a unit up less
than the threshold. After preparation's own start or restart it waits up to the
threshold. The whole read is bounded (default 60 s): each `systemctl show` is
given only the time left, none starts after the bound, and a healthy running unit
is never changed.

Failure names systemd's fields and the log paths, never log contents:

```text
frpc-buyers did not stay running: ActiveState=activating SubState=auto-restart
NRestarts=14 Result=exit-code ExecMainStatus=203 (systemd could not execute
/usr/local/lib/frp/0.61.1/frpc). See journalctl -u frpc-buyers and
/var/log/frp/frpc-buyers.log on the host. No proxy was added.
```

A failure keeps its evidence — the role never clears or rotates the unit's state, the
journal or the frp log — and touches no other tenant's proxy block and triggers no
reload.

**What preparation proves.** Routine preparation's readiness evidence is the binary
matching its pin, the stability read, the authenticated status answering, and for
frps the loopback check. With frpc's `loginFailExit` at its default, true, a client
that stays up has logged in to the relay. The real-frp gate confirms the default:
`frpc` 0.61.1 with no `loginFailExit` setting, whose login real `frps` refuses,
exits non-zero reporting that the login failed
(`test_frpc_exits_by_default_when_its_server_refuses_the_login`). The
default is tested rather than cited from frp's documentation because preparation's
readiness rests on what the pinned release does, so a move of the pin runs it
again. Preparation proves no proxy registration, admission or
data path. It never enables a host: where its evidence cannot establish readiness the
host stays disabled, and the operator enables it explicitly only after the approved
controlled provisioning journey. Routine preparation adds no probe proxy; a
deliberately refused synthetic proxy is evidence only, in an isolated, authorized
DEV relay fixture (D6). The bare-metal quickstart, `seller-frp-setup.md` and runbook
§28 state exactly what preparation proves and what only a buyer's SSH through an
admitted proxy proves.

Rejected: a fixed sleep then `is-active` (can pass a crash-looping unit between
restarts, and costs the sleep on every grant); `Type=exec` units (miss a crash after
start and a login exit, and change the unit on every deployed host); the admin API
alone (proves one answer, and frps has none); a grantless probe proxy in routine
preparation (a live unsolicited proxy on a seller's relay); a service-issued probe
grant (needs allocator work this change excludes); relay-side log evidence (not an
authenticated read, and fragile).

Decided by the owner against the recommendations to accept a proxy-less client's
login as first proven by its first grant, and to end routine preparation with a
grantless probe.

### D5 — An ARM64 relay is admitted only on its own reviewed DEV proof

`frp-binary` keeps one platform rule for both binaries, so the ARM64 frps is pinned
and covered by component evidence. `relay-server` admits an ARM64 relay host only
once its architecture, current provenance and plugin compatibility are verified on a
separate, small, disposable DEV ARM64 relay fixture (GCP T2A) and recorded in its own
reviewed evidence section (D6, L3). Until that record exists, `relay-server` refuses
an ARM64 relay host in preflight, before any host effect, naming the architecture,
as VM create refuses an architecture it has no pinned image for:

```text
This relay host is linux_arm64. Only linux_amd64 relays are proven; ARM64 relay
preparation is not supported yet (see openspec/changes/README.md). Nothing was changed.
```

The admission plugin's dependencies come from the documented
`uv export --frozen --no-dev --no-emit-project` of `tools/frp-grant-admission/uv.lock`,
a universal lock already recording AArch64 wheels of `cryptography`; the fixture
proves they install. A real-frp gate job runs on GitHub's `ubuntu-24.04-arm` runner.
No claim about ARM64 relays is made before L3 is recorded. If the fixture or the gate
is externally blocked, the AMD64 relay and ARM64 client work advance without it, and
the ARM64 relay stays explicitly open in the change index with its acceptance
requirement unchanged.

The proof route (settled in the design review's triage, 13 F4, alternative A). The
refusal and its tests stand from round 1 through L1 and L2. L3's section opens with
one commit that lifts the refusal, turns its tests into admission tests on the pinned
`frps`, and carries the plugin's locked install; L3 runs against exactly that commit
on the isolated fixture, and its record names it. If L3 fails or the fixture is
externally blocked, a following commit restores the refusal and its tests before
closeout. Nothing deploys from the change's branch before its pre-closeout review and
merge, so the lift admits no relay anywhere before L3's evidence is reviewed, and an
unqualified configuration stays refused until the exact reviewed qualification
succeeds, and then only within its reviewed scope. Rejected there: a temporary proof
mode (an escape hatch in shipped code, which a forgotten removal would leave admitting
unproven relays); obtaining L3 before adding the refusal (runs the ARM64 relay path
unrefused while L1 and L2 are owed, inverting D12 for no gain).

Rejected: claiming ARM64 relays on component evidence alone (admits an unproven
configuration); refusing ARM64 relays and deferring their proof to a later change
(leaves the canonical verification intent half met); selecting frpc only and keeping
frps on AMD64 (the bug class this change removes).

Decided by the owner against the recommendation to refuse ARM64 relays until a later
change proves them.

### D6 — Live DEV evidence is three separately attributable sections

Component evidence runs on every validation: the native Ansible tests (D11), the
real-archive check, the real-frp gate on `ubuntu-latest`, and the new
`ubuntu-24.04-arm` job. Live evidence is operator-run against approved DEV fixtures,
with a cleanup procedure, never production, in three sections:

- **L1 — client startup on ARM64 and AMD64.** One approved DEV ARM64 host and one
  DEV AMD64 host against an approved DEV AMD64 relay: clean preparation; a repeat run
  that fetches nothing and keeps the same invocation; recovery from a planted
  wrong-architecture binary inside a verified window; an unstartable client reported
  with `203/EXEC`; the per-lease check refusing an unprepared host with no host
  effect; teardown called independently; and one controlled provisioning journey
  ending in a buyer's SSH through an admitted proxy.
- **L2 — the AMD64 relay unaffected, and legacy hosts.** Relay preparation on the
  existing AMD64 DEV relay fetches nothing and restarts nothing, and its loopback
  check passes; a host prepared under 0.5.0 passes the per-lease check untouched;
  the staged-prerequisite playbook passes before the service is upgraded; and the
  refused synthetic proxy control runs on an isolated, authorized DEV relay fixture
  with a non-serving destination, no grant and no exposure, expecting
  `grant_missing`, its cleanup verified.
- **L3 — ARM64 relay admission.** On the disposable T2A fixture: architecture and
  current provenance verified, the plugin installed from the locked export, the
  ARM64 real-frp gate passing, relay preparation, the refused-proxy control, and a
  client on it; then the fixture torn down and the teardown verified. L3 runs
  against the commit that lifts the `relay-server` refusal, and its record names that
  commit; if L3 does not pass, the refusal is restored before closeout (D5).

Each section's record is a sanitized summary in the change's `reviews/` — commit,
fixture class, architecture, verdicts, cleanup — naming no host, address or
credential; raw evidence stays operator-held. Closeout requires L1 and L2, and the
change is `blocked in closeout` until they are recorded, naming the fixture it waits
for. L3 is separable as D5 states.

Rejected: requiring L3 before closeout (holds the ARM64 client fix on the relay
fixture); component evidence only, with live evidence after the archive (closes on
the gap that let SCM #458 ship); live evidence in the pipeline (no lane has an ARM64
host).

### D7 — The target's architecture is read with `uname` on the host the task runs on

The role's first task is `command: uname -s -m`, `changed_when: false`, which runs on
the host the task executes on — the target under `include_role … apply: delegate_to`.
`Linux x86_64` and `Linux amd64` map to `linux_amd64`; `Linux aarch64` and
`Linux arm64` to `linux_arm64`; anything else is refused, naming the raw values,
before any fetch or service action. The controller is never read. This follows VM
create's `uname -m` under `delegate_to` (`vm-management/tasks/prerequisites.yml`) and
the mapping tables of `tools/frp-grant-admission/tests/frp_fetch.py` and
`scripts/install_gitleaks.py`.

Rejected: `ansible_facts` (absent on the per-lease plays and the inventory host's
under delegation); `setup` with `delegate_facts` (lands facts under a host name the
role is not given).

### D8 — The pins live in the role and in the admission plugin's pins file

The role's pins live in its data file, `files/frp-pins.yml` (D1, D2). The plugin's
`frp-pins.toml` gains one table and changes shape in no other way:

```toml
[archives.linux_arm64]
url = "https://github.com/fatedier/frp/releases/download/v0.61.1/frp_0.61.1_linux_arm64.tar.gz"
sha256 = "af6366f2b43920ebfe6235dba6060770399ed1fb18601e5818552bd46a7621f8"
```

The per-binary digests live only in the role's data file, since the published format
has no place for them. A static test reading the role's data file holds that both files pin the same platforms with equal
`url` and `sha256`, and that the tool README's example matches. `frp_fetch.py` picks
up the new table by itself.

### D9 — The change carries specification deltas

`skip_specs` is dropped. The `physical-provisioning` delta modifies "Hosts and relays
run frp from one verified pin", "The buyer-facing tunnel client is hardened on every
host" and "A relayed delivery's relay is its declaration's pool's", and adds
requirements for the per-lease readiness check, the verified maintenance window, the
bounded stability read, what preparation proves and never enabling a host, teardown's
independence, and ARM64 relay admission. The `frp-grant-admission` delta modifies
"The plugin is proven against pinned frp" so the gate runs on every pinned platform
with a runner.

### D10 — Every new role input and result is reserved

The new names — `frp_pinned_archives`, `frp_selected_platform`, `frp_target_uname`,
`frp_binary_digest`, `frp_binary_verdict`, `relay_client_stable_seconds`,
`relay_client_stable_bound`, `relay_client_unit_state`, `relay_maintenance_window`
and `relay_maintenance_verdict`, under the names planning settles — join
`RELAY_JOB_RESERVED_VARIABLES`, and the codecs' reserved-name tests extend to them, as
"Provider variables preserve relay role authority" requires. The administrator
credential is never a variable.

### D11 — Test levels

Provisional, for planning and review to confirm:

- **Unit:** `client_config.py check`; the maintenance read's verdict logic (host
  disabled, complete host-scoped set, unknown mappings, drained fallback).
- **Library and external-process integration**, in the family's native Ansible gate
  that fails on a skip, extending `test_frp_binary.py` and `test_frp_proxy_wait.py`
  with a local HTTP archive server and faked `uname`, `systemctl show` and admin API:
  selection; the exact-repeat no-op and every refusal; digest reuse with no fetch; a
  wrong binary replaced only inside the window; `203/EXEC`, a crash between reads,
  failed registration and a healthy unit left untouched; a 0.5.0-prepared fixture
  passing; teardown succeeding with the client broken, its binary mismatched or its
  platform unsupported.
- **Application integration:** the maintenance read command against the provisioning
  service's integration harness, beside `test_relay_drain_api.py`.
- **Real archives:** both archives fetched and checked against their digests, their
  binaries' pins and ELF machines, in the real-frp gate job.
- **Real frp:** `ubuntu-latest` and `ubuntu-24.04-arm`.
- **Live:** D6.

### D12 — Implementation cadence

Three rounds, each reviewed before the next:

- **Round 1 — the roles**, component evidence only, in two sessions. Session 1: the
  pins in the role's data file and `frp-pins.toml`, detection, the override no-op and refusals,
  `frp-binary`'s install and check entries, and their native tests. Session 2: the
  `relay-client` split into preparation and `check.yml`, `client_config.py check`,
  the stability read, `relay-proxy` add using the check, `relay-server`'s ARM64
  refusal and loopback check, the reserved names, `relay-client-check.yaml`, the
  syntax gates and parse-only playbook, and their native tests.
- **Round 2 — the maintenance window and evidence plumbing**, one session: the
  maintenance read command and its application-integration tests, the maintenance
  input and window in preparation, the ARM64 real-frp CI job, the real-archive check,
  and every document (both quickstarts, `seller-frp-setup.md`, runbook §28, the
  operator and release handbooks' upgrade steps, the family IaC and tools READMEs).
- **Round 3 — live evidence**, operator-run against round 2's procedures: L1, then
  L2, each its own section and record; L3 last and separable, opening with the
  commit that lifts the ARM64 relay refusal (D5).

Real qualification stays separate from this change's evidence.

### D13 — Restart-causing preparation needs an explicit maintenance input

Preparation follows "An operational command changes nothing when run bare": when it
finds a restart-causing change, run without `relay_maintenance_window=<host or relay
id>` it reports what it would restart and why, and refuses. Given the input, it makes
D3's read for that exact host or relay — host preparation the `host` read, relay
preparation the `relay` read (D14) — and acts only when the read proves the window.
Initialization of a host with nothing of the client on it, or of a relay host with
nothing of frps on it, restarts nothing and needs no input.

### D14 — The maintenance read is a console command of the provisioning client distribution

`arkhai-compute-provisioning-client` gains a read-only console command with two
subcommands, one per authority, each with its own required arguments and its own
verdict, so no invalid combination can be expressed — for example:

```text
compute-provisioning-maintenance-read host --host <id> --relay <id> --installed-relay-addr <addr> --installed-relay-port <port> --credential-file <path>
compute-provisioning-maintenance-read relay --relay <id> --credential-file <path>
```

its name and flags for planning. Both are built on the typed client's host read,
relay list and relay lease reads, and signed with the operator's own administrator
key through a credential reference, as administrator commands run from an operator's
machine since #454. Each prints only a JSON verdict. `host`'s carries the host id,
the installed and the run's relay ids, and counts per relay; host preparation runs it.
`relay`'s carries the relay id, its `relay_addr`, `relay_port`, `enabled`,
`active_lease_count` and `drained`, and the ids and `drained` of every other recorded
relay with the same address and port; `relay-server` runs it and checks it as D3
says. Both run with `delegate_to: localhost` and `no_log`, and refuse on an absent
host or relay, a malformed response, an unavailable service, or an older service
lacking a field the verdict needs.

Rejected: the `market` CLI (`core/buyer` would depend on the family's client, against
the package layers); an unpackaged script under `iac/scripts` (no locked environment
and no typed contract).

Settled in the second design review's triage (21 F1, alternative A): the relay
subcommand, its binding to the frps being prepared by id, bind port and shared
endpoint, its reads before and after the effect, and initialization of a relay host
with no frps. Rejected there: one command with optional host and baseline inputs
under an explicit mode (every flag optional, mode-specific validation refusing the
nonsensical combinations, and a union verdict preparation must check by mode, for
the same guarantees).

### D15 — The stability read uses the host diagnostics' vocabulary

`vm_provisioning_operator.UnitDiagnostics` already reads `frpc-buyers.service`
through `systemctl show` with `invocation_id`, `restart_count` and
`active_enter_timestamp`. D4's fresh-run test is therefore an unchanged
`InvocationID` with `NRestarts`, sturdier than `MainPID`, and the diagnostics task
file's faked-`systemctl` tests are the model for D11's.

## Principles stated by the owner

To promote at closeout (proposal, "Knowledge to promote"):

1. A delivery or per-lease path never activates, restarts, replaces or rewrites a host
   service; explicit preparation owns those, inside a verified maintenance window.
2. An empty-looking host is not proof of no obligations; the authority's host-scoped
   reads prove it, with a verified relay drain where they cannot.
3. An administrator credential stays on the control plane, never on a target host or
   in automation output.
4. A fence is re-verified immediately before the effect it guards; a read checks a
   window an operator holds, and does not hold it.
5. Each claim is contingent on its own reviewed evidence; component and host evidence
   stay separate, and an externally blocked claim stays open with its acceptance kept.
6. Preparation proves less than a buyer journey and says exactly what; a host is
   enabled only after qualification.

## Open Questions

### Q1 — When the exact-repeat override no-op retires

D2 accepts an override repeating the official pin as a no-op with no retirement.
Revisit when actual seller use of `frp_platform`/`frp_archives` has been verified: if
none remains, the no-op becomes a compatibility path with a row in the release
handbook's "Compatibility to retire"; if some does, it stays current behaviour.

### Q2 — First-grant initialization under a host claim

D3 withdraws first-grant initialization. Revisit when the unowned host-custody work
the change index records is taken up: the exclusive host claim and the host-scoped
obligations query would let a grant initialize a proven-empty host again, and the
service-held maintenance fence (13 F3) would let the service, not only its operator,
hold a preparation's window.
