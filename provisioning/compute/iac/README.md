# Compute provisioning IaC

The shared roles own buyer relay installation and proxy edits for compute hosts.
Run `make test` for structural checks and local-file, shell, HTTP, and native
Ansible behavior tests. Native tests skip when supported Ansible or its JSON
callback is missing; `make native-ansible-gate` runs each native test in its own
process, as many at once as the host has CPUs, prints each test's output whole,
and fails on a skip. Set `PYTHON` to the Python environment containing PyYAML when
invoking the native gate directly. The root `make test-provisioning-iac-native`
runs it in the provisioning image.
`make test-real-archives`, which `make test` leaves out because it needs the
network, fetches both archives `frp-binary` pins and checks each archive, its
binaries and their ELF machines against the pins; an archive it cannot fetch fails
it. The root `make test-provisioning-iac-real-archives` runs it.

## `frp-binary`

`frp-binary` takes `frp_binary_name` (`frpc` or `frps`) and returns
`frp_binary_path` (`/usr/local/lib/frp/0.61.1/<name>` under the default
`frp_install_root`), `frp_selected_platform` and `frp_binary_verdict`
(`installed`, `reused` or `replaced`). It runs `uname -s -m` on the host the task
runs on, never the controller, and selects `linux_amd64` (`x86_64`, `amd64`) or
`linux_arm64` (`aarch64`, `arm64`); any other host is refused. The pins are data
the role packages in `ansible/roles/frp-binary/files/frp-pins.yml`: each
platform's release URL and archive SHA-256, and the SHA-256 of the `frpc` and
`frps` inside it.

An installed binary is reused only when its SHA-256 equals the pin for the host's
platform, and reuse fetches nothing. Otherwise the role downloads the archive,
verifies it, and verifies the extracted binary against its own pin before placing
it. Its `check` task file, for a run that must change nothing, verifies the
installed binary and never fetches.

`frp_version`, `frp_platform` and `frp_archives` have no default. A value equal to
the pin is accepted and changes nothing: the pinned version, the host's own
platform, or an `frp_archives` entry whose `url` and `sha256` (and `binaries`,
where given) equal the official pin of that name, another platform's included. Any
other value, an entry under an unknown name, and a name the role sets for itself
(its pins, selected platform, digests and verdicts) defined by inventory or `-e`
are refused before any download, install, start or restart. No setting points the
role at another archive.

## `relay-client`

`relay-client` requires `frp_server_addr` and `frp_auth_token`. It maintains
`/etc/frp/frpc-buyers.toml` without discarding proxy blocks, retains a generated
per-host admin password, and runs `frpc-buyers`. The admin port defaults to 740;
it must also fall below the host's effective unprivileged-port boundary.

The role's main tasks are host preparation, the only path that installs, replaces,
reconfigures, enables or restarts the client. Its `check` task file changes
nothing: it requires the installed binary to match its pin, the connection
baseline to equal the run's inputs, the unit to equal its template, a stable
running unit and an authenticated `/api/status` answering 200, and fails naming
what differs. A grant and a VM create run the check through `relay-proxy` add, so
a host is prepared before its first grant.

A unit is stable when `systemctl show` reads it `active`/`running`, up for at
least `relay_client_stable_seconds` (15), with `InvocationID` and `NRestarts`
unchanged across the read. A unit not yet up that long is read again until it is,
for at most `relay_client_stable_bound` (60) seconds. That is the whole wait:
each `systemctl show` is given only the time left, and none starts after it. A
failure names systemd's
fields and the log paths, and leaves the unit's state, journal and log as they are.

### The maintenance window

A restart of `frpc-buyers` cuts every buyer session the host's client carries. On
a host where the binary, the baseline or the unit already exists, preparation that
would replace the binary, change the baseline or the unit, or restart the client
refuses, naming the causes, unless it is given
`relay_maintenance_window=<host id>`. A host with none of the three is
initialized, which restarts nothing and needs no window. One window covers one
host of a run.

**Before preparing a VM host**, verify independently that no guest, live session
or delivery obligation on it would be interrupted. `vm-setup.yaml` reboots the
host at its end whatever the client needed, and runs its other preparation before
this role. A window, and the read that checks it, cover only the restarts the
relay roles make: they see relay leases, and cannot prove the reboot harmless.

The window has to name the machine being restarted, which the inventory states
and nothing on the machine proves. A host's window must equal `relay_host_id`,
or the host's inventory name where that is unset. A relay host's inventory states
`frp_server_addr`, the address its frps serves, which the named relay must
record. A missing or different value refuses.

Before the first write that owes a restart, preparation records a root-only
`.restart-pending` file beside the client's baseline or `frps.toml`, holding
relay addresses and ports and no credential, and removes it once the restarted
unit has passed every check. While it exists, the next preparation restarts the
unit inside a window, a client's window is proven for every relay the record and
the baseline name, and the per-lease check refuses the host.

An installed frps keeps its bind port: relay preparation refuses a
`frp_server_port` that differs from the installed `bindPort`, or, where an frps
configuration or unit is installed, a port it cannot read, before changing
anything. With the window,
preparation also takes:

| Input | What it names |
|---|---|
| `relay_id` | the relay whose address and token this run prepares the client with |
| `relay_host_id` | the host's id in the provisioning service, where it differs from the inventory name |
| `frp_server_addr` | for relay preparation, the address the relay server serves |
| `relay_maintenance_service_url` | the provisioning service |
| `relay_maintenance_service_principals` | a list of the service's `SCHEME:IDENTIFIER` principals |
| `relay_maintenance_credential_file` | the controller file holding the administrator key |
| `relay_maintenance_credential_scheme` | the key's scheme, `ed25519` by default |
| `relay_maintenance_read_command` | the read command, `compute-provisioning-maintenance-read` by default |

The read is the `compute-provisioning-maintenance-read` command of the
`arkhai-compute-provisioning-client` distribution, installed on the controller. It
runs on the controller only, its task is `no_log`, and it prints one JSON verdict,
exiting 0 only when the window is proven. Its `host` subcommand, given the host id,
the run's relay id and the relay address and port the installed client dials,
proves that the host is disabled and that either the installed relay is drained,
or no active lease on any relay names the host and every active lease on the
installed relay records a host. Its `relay` subcommand, for `relay-server`, reads the
relay and every other recorded relay sharing its address and port. Preparation
reads before it changes anything, again as the last step before it places a
binary or writes the baseline, and once after the effect, reporting a window that
closed meanwhile. A read checks a window the operator holds; it holds nothing.

### Checking hosts without changing them

`ansible/playbooks/relay-client-check.yaml` runs the `check` task file against
every host of the inventory group `relay_client_check_group` names, changes
nothing, prints `ready` or the reason for each host, and fails for any host not
ready. It checks the whole group or nothing: an unset, empty or unmatched group
fails, and so does a `--limit` that leaves out any host of the group. Each
host needs `frp_server_addr`, `frp_server_port` and `frp_auth_token`. Give the
address, port and admission token the relay was registered with: a grant passes
those, and this check compares each host only with what you give it.

Preparation proves that the binary matches its pin, that the client stays running
and that its admin API answers; with frpc's default `loginFailExit`, a client that
stays up has logged in to its relay. It proves no proxy registration, admission or
data path, and it never enables a host.

## `relay-proxy` and `relay-server`

`relay-proxy` takes `relay_proxy_action` (`add` or `remove`) and a full
`relay_proxy_name`. An add also takes `relay_proxy_local_ip`,
`relay_proxy_local_port` (default 22), `relay_proxy_remote_port`, `relay_grant`,
and the relay-client inputs. Names contain only letters, numbers, dots, dashes,
and underscores, starting with a letter or number. Provider extra variables cannot set the proxy action, identity, local or remote
targets, or runtime client and helper controls. The family reserves these names
at preparation and execution, including jobs with no relay. `relay_client_config`
is host configuration: configure it through operator inventory or host
preparation, rather than a pool's provider extras. Unrelated provider options
remain allowed. Raw operator Ansible `-e` remains Ansible's own authority.
The reserved names also cover the role's selections, digests, pins and verdicts,
the stability settings, and every `relay_maintenance_*` input, so no job's extra
variables can open a maintenance window or choose a binary. An add first runs
`relay-client`'s check, and writes no proxy block when it fails.

Every proxy uses exact
`# BEGIN/END ANSIBLE MANAGED RELAY PROXY <name>` markers.

Every add and remove attempt installs the root-owned, owner-only helper
`/usr/local/lib/arkhai-relay/remove_proxy.sh` in a root-owned directory and
returns its path as `relay_proxy_teardown_library`. A generated cleanup script
sources this file under `set -e` and calls
`remove_guest_proxy <config> <full-proxy-name> <loopback-reload-url>`.
A missing or unreadable configuration fails removal: a running client may still
hold its proxies. Valid configuration with neither marker nor pending record is
idempotent absence. The helper reads the admin password from the root-only config, supplies it to
curl through stdin, and never restarts the client. It sets `GUEST_PROXY` to
`absent` or `removed` on success. A failed reload returns failure and retains
`<config>.reload-pending.<name>`; the next call retries the reload even though
the block is gone. Missing helpers and failed removals must fail cleanup.

`relay-server` requires the operator's `frp_auth_token`; `frp_proxy_ports` is
the common list of ranges for frps, ufw, and fail2ban. The role prepares native
systemd frps, waits for it to run stably and to accept connections on its bind
port on loopback. It admits `linux_amd64` relay hosts; an ARM64 relay host is
refused before any host effect. Admission must be installed and verified before
serving buyers.

A restart of frps ends every session through the relay, so where frps's binary,
configuration or unit already exists, a run that would replace, reconfigure or
restart it refuses unless `relay_maintenance_window=<relay id>` is given, with the
read inputs above (not `relay_id`). The read requires the relay's `relay_port` to
equal `frp_server_port` and that relay, and every other recorded relay sharing its
endpoint, to read `drained: true`. The role installs and may restart the admission
program before it reaches the frps gate, so a run the gate refuses may already
have updated and restarted it; while it restarts, frps admits no new proxy and cuts
no established session.

Host and relay deployment, real frp traffic, and tenant isolation are separate
validation from these local tests.
