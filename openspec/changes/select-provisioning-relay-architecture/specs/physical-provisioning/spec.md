## MODIFIED Requirements

### Requirement: The buyer-facing tunnel client is hardened on every host

Host preparation for a VM host and for a bare-metal host MUST install the buyer-facing tunnel client from one shared family role, with its configuration readable only by root, and its admin API bound to a loopback port below 1024 and protected by a password generated for that host at preparation. Every task that reloads the client or reads its status MUST authenticate with that password. The client's configuration belongs to the host, which is sold either as VM slices or as a whole host, never both at once. Adding or removing a proxy MUST reload the client and MUST NOT restart it. Only explicit host preparation MAY install, replace, reconfigure, enable, start or restart the client, and it MUST restart it only when its binary, its relay baseline or its service unit changes, inside a verified maintenance window.

#### Scenario: An unauthenticated call reaches the admin API

- **WHEN** a process on the host calls the client's admin API without the host's admin password
- **THEN** the call is refused, and neither the configuration nor the relay token is disclosed

#### Scenario: A bare-metal host is prepared for relay access

- **WHEN** bare-metal host preparation runs with a relay address and admission token
- **THEN** the host runs the buyer-facing client from the same role a VM host uses, with the same protections

#### Scenario: Host preparation runs again on a healthy host

- **WHEN** host preparation runs on a host whose client binary matches its pin, whose baseline and unit are unchanged, and whose client is running
- **THEN** nothing is downloaded, and no client binary, baseline or unit is written or restarted, so the client keeps its run

### Requirement: Hosts and relays run frp from one verified pin

The buyer-facing tunnel client and a relay's frps MUST be installed from one pinned frp version, the version the admission plugin is tested against, from the official release archive for the target's own platform, whose SHA-256 is pinned beside the version and checked before anything is extracted. The platform MUST be read on the host the installation targets, never on the controller and never from facts gathered for another host, and only Linux on AMD64 (`linux_amd64`) and ARM64 (`linux_arm64`) MUST be selected; any other target MUST be refused, naming what it reported, before anything is downloaded, installed, started or restarted. Each binary inside each pinned archive MUST have its own SHA-256 pinned beside the archive's. Each binary MUST be installed at a path naming its version, and an installed binary MUST be reused only when its SHA-256 equals its pin for the selected platform, which fetches and restarts nothing; any other file at that path MUST be replaced, by explicit host preparation only, with the binary extracted from the verified archive after that binary is checked against its own pin. A binary placed elsewhere, such as a management client's, MUST never be run in its place or replaced. The pins MUST be read from data packaged with the role, never from an Ansible variable an operator can supply. An operator-supplied `frp_version`, `frp_platform` or `frp_archives` that exactly repeats the pinned version, the selected platform or an official pin MUST be accepted and change nothing; one naming another version or platform, differing from an official pin in any field, or naming a platform with no official pin MUST be refused in preflight with an upgrade instruction, before anything is downloaded, installed, started or restarted, and so MUST any name the role sets for itself — its pins, selected platform, digests or verdicts — already defined from outside it, from the command line included. The role's entry marker is the one name an inventory value equal to its own sentinel is not refused for, and that skips no pin, version or digest check. The pin's version and each archive's URL and digest MUST equal those the admission plugin's pins file records, for every platform.

#### Scenario: A host already holds an frp client binary

- **WHEN** buyer-facing client preparation runs on a host whose management client installed an frp binary at the common path
- **THEN** the pinned archive is downloaded, verified, and installed at its versioned path, the buyer-facing client runs that binary, and the management client's binary is untouched

#### Scenario: A downloaded archive does not match its pin

- **WHEN** the archive's SHA-256 differs from the pinned digest
- **THEN** the install fails and no binary is installed

#### Scenario: An ARM64 host is prepared

- **WHEN** host preparation runs on a host whose kernel reports `Linux aarch64`
- **THEN** the `linux_arm64` archive is verified and its `frpc`, matching its own pin, is installed at the versioned path

#### Scenario: A delegated run reads the target's architecture

- **WHEN** the role runs delegated to an ARM64 target from a play on an AMD64 controller that gathered no facts
- **THEN** the platform selected is `linux_arm64`, read on the target

#### Scenario: An unsupported target

- **WHEN** the role runs on a host reporting a machine other than AMD64 or ARM64, or a kernel other than Linux
- **THEN** it fails naming what the host reported, and nothing is downloaded, installed, started or restarted

#### Scenario: A healthy matching binary is already installed

- **WHEN** the binary at the versioned path matches its pin for the selected platform
- **THEN** it is reused without any download, and no unit is restarted

#### Scenario: A wrong-architecture binary is installed

- **WHEN** host preparation, inside a verified maintenance window, finds an AMD64 `frpc` at the versioned path on an ARM64 host
- **THEN** the binary is replaced by the verified ARM64 `frpc`, and the client is restarted and checked for stability

#### Scenario: A released override repeats the official pin

- **WHEN** an operator's inventory sets `frp_platform` to the host's own platform and `frp_archives` entries equal to the official pins
- **THEN** the run proceeds as without them

#### Scenario: A conflicting override

- **WHEN** an operator's inventory sets `frp_platform` to `linux_amd64` on an ARM64 host, or an `frp_archives` entry with another URL or digest
- **THEN** the run fails in preflight with an instruction to remove the override, and nothing is downloaded, installed, started or restarted

#### Scenario: The command line supplies its own pins

- **WHEN** an operator runs preparation with `-e` values for the role's pins and for `frp_version` that agree with each other but not with the packaged pins
- **THEN** the run fails in preflight naming the values supplied from outside, and nothing is downloaded, installed, started or restarted

#### Scenario: The two pins files agree

- **WHEN** the role's pins and the admission plugin's pins file are compared
- **THEN** they name the same version and platforms, with equal archive URLs and digests

### Requirement: A relayed delivery's relay is its declaration's pool's

A relayed delivery's port MUST be leased on the relay its capacity declaration's pool references, whatever pool, if any, its host is placed in. The job that adds the delivery's proxy MUST require the host's buyer-facing client to point at that relay — its address, port and admission token — before adding the proxy, and MUST fail, naming the difference and the host preparation that resolves it, without rewriting the baseline or restarting the client, when it does not. A host has at most one capacity declaration, a pool's relay reference cannot change while the pool holds a lease, and a declaration MUST NOT move to another pool while a reservation holds capacity against it, so every delivery on a host is leased on one relay at a time, and that relay is the one the host's client dials.

#### Scenario: A host placed under another relay delivers through its declaration's

- **GIVEN** a host placed in a pool referencing relay R2, whose capacity declaration sits in a pool referencing relay R1
- **WHEN** a relayed create is accepted and dispatched for that declaration
- **THEN** its port is leased on R1, and its job carries R1 as its relay

#### Scenario: An unplaced host delivers through its declaration's relay

- **GIVEN** a host placed in no pool, whose capacity declaration sits in a pool referencing a relay
- **WHEN** a relayed create is accepted and dispatched for that declaration
- **THEN** its port is leased on that relay, and its job carries it as its relay

#### Scenario: A proxy is added on a host whose client names another relay

- **WHEN** a job adds a buyer proxy on a host whose client baseline names another relay than the job's
- **THEN** the job fails naming the difference and host preparation, the baseline is not rewritten, the client is not restarted, and no proxy block is written

#### Scenario: A declaration holding a lease is moved to a pool on another relay

- **GIVEN** a capacity declaration in a pool referencing relay R1, whose reservation holds a relay port lease on R1
- **WHEN** the declaration is moved to a pool referencing relay R2
- **THEN** the move is refused, and the declaration stays in its pool

## ADDED Requirements

### Requirement: A per-lease run only checks the buyer-facing client

A grant or VM create MUST check the host's buyer-facing client before writing its proxy block, and MUST NOT install, replace, rewrite the baseline of, enable, start or restart the client. The check MUST require the selected platform and any operator override to pass preflight, the installed binary to match its pin, the baseline to equal the run's relay inputs, the relay address taken trimmed and lowercased as the service records it, the service unit to equal its rendered template, and the client to be stable. Any difference MUST fail the run before the proxy block is written, naming what differs and the host preparation that resolves it. A host with no client prepared MUST be refused in the same way: a grant never prepares a host. A read-only check playbook MUST run the same check against every relay-backed host in an inventory and change nothing, and MUST fail, checking none, a run that leaves out any host of the group it is given or a group that is empty.

#### Scenario: A grant reaches a host never prepared

- **WHEN** a relayed grant or VM create targets a host with no buyer-facing client installed
- **THEN** it fails naming host preparation, and nothing is installed, written, started or restarted on the host

#### Scenario: A grant reaches a host whose binary does not match its pin

- **WHEN** a relayed grant targets a host whose installed `frpc` does not match its pin
- **THEN** it fails naming host preparation, the binary is not replaced, the client is not restarted, and no proxy block is written

#### Scenario: A grant reaches a host prepared by the earlier release

- **WHEN** a relayed grant targets a host prepared by marketplace 0.5.0 whose binary, baseline and unit match
- **THEN** the check passes without changing the host, and the proxy is added by reload

#### Scenario: The upgrade check runs before a seller upgrades

- **WHEN** the check playbook runs against an inventory holding one prepared host and one never prepared
- **THEN** it reports the never-prepared host and changes neither

### Requirement: Host preparation restarts a relay service only inside a checked maintenance window

Before any restart-causing action — a binary replaced, a client baseline or a unit changed — host preparation MUST refuse, reporting what it would restart and why, unless its operator names the maintenance window for that host or relay. The window is held by that operator for the whole of preparation, with the host's state reconciled before it opens; the service's reads check it and do not hold it. A host's window MUST name the id the inventory gives that host, `relay_host_id` or the inventory name, and relay preparation MUST act only when the named relay records the address the relay host's inventory states, `frp_server_addr`; a missing or different value MUST refuse. The window governs the restarts the relay roles make, not a VM host's reboot at the end of its preparation, which the operator documentation MUST warn of as something the reads cannot prove safe. Given the window, preparation MUST make a fresh authenticated read of the provisioning service from the controller, never from the target. For the buyer-facing client the read is host-scoped and bound to the relay the host's client dials now: preparation MUST read the installed baseline's relay address and port on the target, without its token, and the read MUST resolve them to exactly one relay, refusing when none or several match; preparation MUST act only when the read proves that the host is disabled, that no active relay lease on any relay names the host, and that every active lease on the installed relay records its host, or otherwise that the installed relay reports drained. For frps the read is relay-scoped and needs no host or client baseline: it reads the relay the operator names, and relay preparation MUST act only when the returned relay is the one it asked about, its recorded relay port equals the bind port of the frps being prepared, and that relay and every other recorded relay with the same address and port report drained. An absent host or relay, a malformed response, an unavailable service, an unmappable baseline, or a service lacking a read the check needs MUST refuse. A local unit that appears unhealthy MUST NOT exempt preparation from the read. The read MUST be repeated immediately before the binary is placed or the unit restarted, and preparation MUST refuse when it then fails to prove the window; it MUST be made again after the effect, and a window that closed during the effect MUST be reported, naming what changed. The administrator credential the read uses MUST NOT reach the target host or the run's output, and the read's result MUST carry only its verdict, the host and relay identities it read, and counts or drain state per relay; preparation MUST refuse a result whose identities differ from those it asked about. Initializing a host on which nothing of the client exists, or a relay host on which nothing of frps exists, restarts nothing and needs no window.

#### Scenario: The window names another host

- **WHEN** host preparation names a window other than the id the inventory gives the host
- **THEN** it refuses, no read is made, and nothing of the buyer-facing client changes

#### Scenario: A drained relay at another address

- **WHEN** relay preparation names a drained relay whose record has the frps bind port and another address than the relay host's inventory states
- **THEN** it refuses, and frps is neither replaced nor restarted

#### Scenario: A recovery is attempted without a window

- **WHEN** host preparation finds a client binary not matching its pin and no maintenance window is named
- **THEN** it reports the replacement and restart it would make, and changes nothing

#### Scenario: The host is still enabled

- **WHEN** host preparation names a window for a host the provisioning service reads as enabled
- **THEN** it refuses naming the host, and nothing of the buyer-facing client changes

#### Scenario: A lease on the relay records no host

- **WHEN** the host is disabled and no lease names it, but an active lease on its relay records no host, and the relay is not drained
- **THEN** preparation refuses, naming the unattributed lease and the relay drain that would prove the window

#### Scenario: The run names a relay the client does not dial

- **WHEN** host preparation changes a client's baseline from relay R1 to relay R2, the host is disabled, R2 holds no lease, and an active lease on R1 names the host
- **THEN** preparation refuses naming the lease on R1, and nothing of the buyer-facing client changes

#### Scenario: The installed baseline maps to no relay

- **WHEN** the installed baseline's relay address and port match no relay the provisioning service records
- **THEN** preparation refuses naming the address, and nothing of the buyer-facing client changes

#### Scenario: The window closes during the effect

- **WHEN** the host is enabled after the read made immediately before the effect and before preparation finishes
- **THEN** preparation's read after the effect reports the host enabled, naming the window as closed during the effect

#### Scenario: A crash-looping client is recovered

- **WHEN** the client is crash-looping on a wrong-architecture binary, and the read proves the host disabled with no lease naming it and none unattributed
- **THEN** preparation replaces the binary, restarts the client, and reports it stable

#### Scenario: The window closes before the effect

- **WHEN** the host is enabled again after the first read and before the binary is placed
- **THEN** the repeated read refuses, and the binary is neither placed nor the client restarted

#### Scenario: Relay preparation names a drained relay that is not the one it prepares

- **WHEN** relay preparation would restart frps bound to port 7000, and the operator names a drained relay whose recorded relay port is 7001
- **THEN** it refuses naming the relay and both ports, and frps is neither replaced nor restarted

#### Scenario: Another relay record shares the endpoint

- **WHEN** relay preparation would restart frps, the named relay reads drained, and another recorded relay with the same address and port is not drained
- **THEN** it refuses naming the other relay, and frps is neither replaced nor restarted

#### Scenario: The relay drain is lifted during the effect

- **WHEN** the relay is enabled again after the read made immediately before frps is restarted and before relay preparation finishes
- **THEN** relay preparation's read after the effect reports the relay no longer drained, naming the window as closed during the effect

#### Scenario: A relay host with no frps is prepared

- **WHEN** relay preparation runs on a relay host where nothing of frps is installed, before or after the relay is registered
- **THEN** it installs and starts frps without a maintenance window or a read

#### Scenario: The run's output is inspected

- **WHEN** a preparation that made the read has finished
- **THEN** its output and the target host carry no administrator credential, and its verdict names the host and relays it read

### Requirement: An owed restart outlives an interrupted preparation

Before the first write that owes a restart of the buyer-facing client or frps, host or relay preparation MUST record on the target that the restart is pending, and MUST clear the record only after the restarted unit has passed every check preparation makes of it. The record MUST NOT hold a credential, and MUST keep every relay endpoint already recorded. While it exists, preparation MUST restart the unit inside a verified maintenance window, a client's window MUST be proven for every relay the record and the installed baseline name, and the per-lease check MUST refuse the host. A record preparation cannot read MUST refuse. A first preparation MUST record it too.

#### Scenario: A run stops between a write and the restart

- **WHEN** host preparation writes a new client baseline and stops before restarting the client
- **THEN** a grant's check refuses the host, and the next preparation restarts the client only inside a window proven for the old and the new relay

#### Scenario: A first preparation is interrupted

- **WHEN** a first preparation stops after writing part of the client
- **THEN** a rerun treats a restart as pending rather than the host as empty or healthy

### Requirement: An installed frps keeps its bind port

Relay preparation MUST refuse, before changing anything of the relay, the admission program included, a bind port other than the one the installed frps configuration names, and, where an frps configuration or unit is installed, a bind port it cannot read. A binary or a pending restart with neither names no bind port and MUST NOT be refused on it.

#### Scenario: A run names another bind port

- **WHEN** relay preparation names a bind port other than the installed frps's
- **THEN** it refuses naming both ports, and nothing on the relay host changes

### Requirement: A relay service is reported running only after a bounded systemd read

Host preparation, relay preparation and the per-lease check MUST report the buyer-facing client or frps running only when systemd reports the unit active and running, up for at least the configured threshold, with its invocation and restart count unchanged across a bounded interval, the whole read ending within its bound, and, for the client, its authenticated admin status answering, and, for frps, its bind port accepting a connection on loopback. The read MUST NOT change a healthy running unit. A failure MUST name systemd's state, restart count, result and exit status, where systemd reported them, and where the unit's logs are, MUST NOT include log contents or any credential, MUST leave the unit's state and logs as they were, and MUST NOT touch another tenant's proxy.

#### Scenario: The binary cannot be executed

- **WHEN** the client unit's binary cannot be executed on the host
- **THEN** the read fails naming exit status 203, and no proxy is added

#### Scenario: The client crashes between the reads

- **WHEN** the client is active at the first read and has restarted by the second
- **THEN** the read fails naming the changed invocation and restart count

#### Scenario: The client cannot register

- **WHEN** the client keeps exiting because it cannot log in to its relay
- **THEN** the read fails, and nothing reports the client running

#### Scenario: A healthy client is checked

- **WHEN** a grant checks a client that has been running past the threshold
- **THEN** the check passes without waiting the interval out, and the unit is not changed

### Requirement: Host preparation never enables a host

Host preparation MUST NOT enable a host for delivery. Its readiness evidence MUST be stated as the binary matching its pin, the client's or frps's stability, the client's authenticated status answering and, for frps, its loopback port; it MUST NOT be presented as proof of a proxy's registration, admission or data path, which only a buyer's SSH through an admitted proxy proves. Routine preparation MUST NOT register a probe proxy.

#### Scenario: Preparation completes on a disabled host

- **WHEN** host preparation completes on a host disabled for maintenance
- **THEN** the host stays disabled until its operator enables it

### Requirement: Teardown does not depend on the client's readiness

Removing a buyer proxy MUST NOT depend on the buyer-facing client's binary matching its pin, on its platform being supported, or on its unit being stable, and MUST NOT install, replace or restart the client.

#### Scenario: A proxy is removed from a host whose client is broken

- **WHEN** a reclaim or VM teardown removes a proxy on a host whose client binary does not match its pin and whose unit is not running
- **THEN** the proxy block is removed without any install, replacement or restart

### Requirement: Relay preparation admits only a proven relay architecture

Relay preparation MUST refuse, before any host effect, a relay host whose platform has not been proven as a relay by its own reviewed DEV evidence, naming the platform. AMD64 relays are proven. An ARM64 relay MUST be admitted only once that evidence records its architecture, the current provenance of its frp binaries, and the admission plugin installed from its locked dependencies and passing the real-frp gate on ARM64.

#### Scenario: An ARM64 relay host before its proof

- **WHEN** relay preparation runs on an ARM64 relay host and no reviewed ARM64 relay evidence is recorded
- **THEN** it fails naming `linux_arm64`, and nothing on the host changes

#### Scenario: An unchanged AMD64 relay is prepared again

- **WHEN** relay preparation runs on an AMD64 relay whose frps matches its pin and whose configuration is unchanged
- **THEN** nothing is downloaded or restarted, and frps is reported running after the bounded read
