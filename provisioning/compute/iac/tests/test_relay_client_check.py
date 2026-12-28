"""Native Ansible integration of the buyer-facing client's check and preparation.

The shipped relay-client, relay-proxy and frp-binary roles run through real
``ansible-playbook`` against a host faked at its process boundaries: ``uname``
and ``systemctl`` on the target's ``PATH``, ``curl`` for the teardown helper's
reload, the client's authenticated admin API as a loopback HTTP peer on a
privileged port, and the frp release archives as test_frp_binary's local peer.

The gate runs unprivileged, so the roles run from a test-only copy that differs
from the shipped roles in what an unprivileged run cannot do and in nothing
else: its task files drop their root ownership, and root the host's absolute
paths — the unit directory, the frp log and configuration directories, and the
privileged-port boundary under ``/proc`` — in each host's own tree. Templates
and files are copied unchanged, frp-binary's pins name the synthetic archives,
and ``test_relay_assets`` holds the shipped tasks to root ownership.

The faked systemd keeps each unit's state between calls and answers
``systemctl show`` as systemd does for a healthy unit, one whose binary cannot
be executed (203/EXEC), one that crashes between two reads, and one that keeps
exiting as a client refused by its relay does. A host prepared by marketplace
0.5.0 is built from that release's own ``client_config.py`` and unit template,
kept in ``fixtures/relay-client-0.5.0``.

Every address, token, password, grant and binary here is a public test
fixture, never for a public network.
"""

import base64
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import yaml

from test_frp_binary import Releases, VERSION, binary
from test_frp_proxy_wait import ANSIBLE_PLAYBOOK, UNAVAILABLE, _ansible_env

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "ansible/roles"
CHECK_PLAYBOOK = ROOT / "ansible/playbooks/relay-client-check.yaml"
RELEASED = Path(__file__).resolve().parent / "fixtures/relay-client-0.5.0"
REAL_UNAME = shutil.which("uname")

#: The host paths the unprivileged copy roots in each host's tree, as each
#: role's shipped task files name them, and how often each file does.
ROOTED = {
    "relay-client": {
        ": /etc/systemd/system/frpc-buyers.service": {"main.yml": 3, "check.yml": 1},
        ": /var/log/frp": {"main.yml": 1},
        "cat /proc/sys/net/ipv4/ip_unprivileged_port_start": {"main.yml": 1, "check.yml": 1},
    },
    "relay-server": {
        ": /etc/frp/frps.toml": {"bind_port.yml": 1, "frps-gate.yml": 2, "frps.yml": 1},
        ": /etc/frp/frps.toml.restart-pending": {"before_effect.yml": 1, "frps-gate.yml": 2, "frps.yml": 1},
        ": /etc/systemd/system/frps.service": {"bind_port.yml": 1, "frps-gate.yml": 2, "frps.yml": 1},
        ": /etc/frp": {"before_effect.yml": 1, "frps.yml": 1},
        ": /var/log/frp": {"frps.yml": 1},
    },
}

TOKEN = "public-fixture-relay-token"
RELAY = "relay.example.invalid"
OTHER_TENANT = (
    "# BEGIN ANSIBLE MANAGED RELAY PROXY bm-other-tenant\n[[proxies]]\n"
    'name = "bm-other-tenant"\ntype = "tcp"\nlocalIP = "127.0.0.1"\nlocalPort = 22\n'
    'remotePort = 7101\nmetadatas.grant = "synthetic-other-grant"\n'
    "# END ANSIBLE MANAGED RELAY PROXY bm-other-tenant\n"
)
NOT_PREPARED = "Run host preparation for this host with this relay, then retry. This run did not change the buyer client."
WOULD_RESTART = "Host preparation would replace, reconfigure or restart frpc-buyers on this host, because"
MUTATING = ("start", "restart", "stop", "enable", "disable", "daemon-reload", "reload", "reset-failed")


def unprivileged_roles(destination, pins, roles=("frp-binary", "relay-client", "relay-proxy")):
    """Copy the shipped roles for an unprivileged run, as the module docstring says."""
    for role in roles:
        shutil.copytree(ROLES / role, destination / role, ignore=shutil.ignore_patterns("__pycache__"))
        for path in (destination / role / "tasks").glob("*.yml"):
            text = re.sub(r"^ +(owner|group): root\n", "", path.read_text(), flags=re.M)
            for host_path, counts in ROOTED.get(role, {}).items():
                prefix, _, absolute = host_path.rpartition(" ")
                # A YAML value opening with a template is quoted.
                rooted = (f'{prefix} "{{{{ relay_test_root }}}}{absolute}"' if prefix == ":"
                          else f"{prefix} {{{{ relay_test_root }}}}{absolute}")
                text, found = re.subn(re.escape(host_path) + "$", rooted, text, flags=re.M)
                assert found == counts.get(path.name, 0), (role, path.name, host_path, found)
            path.write_text(text)
    (destination / "frp-binary/files/frp-pins.yml").write_text(yaml.safe_dump(pins))


SYSTEMCTL = r'''#!{python}
"""systemctl as systemd answers it for the units in units.json, keeping state."""
import json, sys, time, uuid
from pathlib import Path

STATE = Path({state!r})
FIELDS = ("ActiveState", "SubState", "InvocationID", "NRestarts",
          "ActiveEnterTimestampMonotonic", "Result", "ExecMainStatus")
args = sys.argv[1:]
with open(STATE / "calls", "a") as calls:
    calls.write(" ".join(args) + "\n")
path = STATE / "units.json"
units = json.loads(path.read_text()) if path.exists() else {{}}
now = time.monotonic_ns() // 1000
verb = args[0] if args else ""
name = args[1].strip("'").removesuffix(".service") if len(args) > 1 else ""


def reads():
    counter = STATE / f"reads.{{name}}"
    count = int(counter.read_text()) if counter.exists() else 0
    counter.write_text(str(count + 1))
    return count


def shown(unit, count):
    mode = unit.get("mode", "inactive") if unit.get("active") else "inactive"
    running = {{"ActiveState": "active", "SubState": "running", "InvocationID": unit.get("invocation", ""),
               "NRestarts": str(unit.get("nrestarts", 0)),
               "ActiveEnterTimestampMonotonic": str(unit.get("entered", 0)),
               "Result": "success", "ExecMainStatus": "0"}}
    if mode in ("healthy", "lost"):
        return running
    if mode == "exec-fails":
        return {{**running, "ActiveState": "activating", "SubState": "auto-restart",
                "Result": "exit-code", "ExecMainStatus": "203"}}
    if mode == "crash":
        if count == 0:
            return running
        return {{**running, "InvocationID": unit["invocation"][::-1],
                "NRestarts": str(unit.get("nrestarts", 0) + 1), "ActiveEnterTimestampMonotonic": str(now)}}
    if mode == "exits":
        if count % 2 == 0:
            return {{**running, "InvocationID": f"{{unit['invocation'][:-2]}}{{count:02d}}",
                    "NRestarts": str(count), "ActiveEnterTimestampMonotonic": str(now - 500000)}}
        return {{**running, "ActiveState": "activating", "SubState": "auto-restart",
                "NRestarts": str(count), "Result": "exit-code", "ExecMainStatus": "1"}}
    return {{**running, "ActiveState": "inactive", "SubState": "dead", "InvocationID": "",
            "ActiveEnterTimestampMonotonic": "0"}}


if verb == "show":
    unit = units.get(name, {{}})
    properties = [a.split("=", 1)[1].split(",") for a in args[2:] if a.startswith("--property=")]
    if properties:
        count = reads()
        # A unit in "lost" mode answers one read, and systemd then does not.
        if unit.get("mode") == "lost" and count:
            sys.exit("Failed to connect to bus")
        fields = shown(unit, count)
        for field in properties[0]:
            print(f"{{field}}={{fields.get(field, '')}}")
    else:
        fields = shown(unit, -1 if unit.get("mode") != "crash" else 0)
        print(f"Id={{name}}.service\nLoadState=loaded")
        print(f"UnitFileState={{'enabled' if unit.get('enabled') else 'disabled'}}")
        for field in FIELDS:
            print(f"{{field}}={{fields[field]}}")
elif verb == "is-enabled":
    enabled = units.get(name, {{}}).get("enabled", False)
    print("enabled" if enabled else "disabled")
    sys.exit(0 if enabled else 1)
elif verb in ("enable", "disable"):
    units.setdefault(name, {{}})["enabled"] = verb == "enable"
elif verb in ("start", "restart"):
    unit = units.setdefault(name, {{"mode": "healthy"}})
    if verb == "restart" or not unit.get("active"):
        unit.update(active=True, invocation=uuid.uuid4().hex, nrestarts=0, entered=now)
        # A unit given an after_restart mode behaves so from its next start on.
        unit["mode"] = unit.pop("after_restart", unit.get("mode", "healthy"))
elif verb == "stop":
    units.setdefault(name, {{}})["active"] = False
if verb in ("enable", "disable", "start", "restart", "stop"):
    path.write_text(json.dumps(units))
'''

CURL = r'''#!{python}
"""curl as the teardown helper runs it: --config - with the admin user, -f."""
import base64, sys, urllib.error, urllib.request

config = sys.stdin.read() if "--config" in sys.argv else ""
user = next((line.split("=", 1)[1].strip().strip('"') for line in config.splitlines()
             if line.startswith("user")), "")
request = urllib.request.Request(sys.argv[-1])
request.add_header("Authorization", "Basic " + base64.b64encode(user.encode()).decode())
try:
    urllib.request.urlopen(request, timeout=10)
except urllib.error.HTTPError:
    sys.exit(22)
except OSError:
    sys.exit(7)
'''


class AdminApi:
    """The client's authenticated admin API: a status listing every proxy block
    in the client's configuration as running, as a client that registered them
    all reports, and a reload; each request is recorded. Made unavailable, it
    answers 503 to every request."""

    def __init__(self, config):
        self.requests = []
        self.unavailable = False
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                text = config.read_text() if config.exists() else ""
                password = re.search(r'^webServer.password = "([a-f0-9]+)"$', text, re.M)
                expected = "Basic " + base64.b64encode(
                    f"admin:{password.group(1) if password else ''}".encode()).decode()
                api.requests.append(self.path)
                if api.unavailable:
                    self.send_response(503)
                    self.end_headers()
                    return
                if password is None or self.headers.get("Authorization") != expected:
                    self.send_response(401)
                    self.end_headers()
                    return
                names = re.findall(r'^name = "([^"]+)"$', text.split("[[proxies]]", 1)[-1]
                                   if "[[proxies]]" in text else "", re.M)
                body = json.dumps({"tcp": [{"name": name, "type": "tcp", "status": "running", "err": ""}
                                           for name in names]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        # The role refuses an admin port that does not need root to bind.
        for port in range(600, 1000):
            try:
                self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
                break
            except OSError:
                continue
        else:
            raise RuntimeError("no free loopback port below 1000 for the faked admin API")
        self.port = self.server.server_address[1]
        # shutdown() returns only at serve_forever's next poll, and the library
        # has no way to wake it, so the poll is short rather than the default 0.5s.
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class Host:
    """One relay-backed host: its own tree, fakes and admin API."""

    def __init__(self, work, name):
        self.name = name
        self.root = work / name
        for directory in ("install", "etc/frp", "etc/systemd/system", "var/log/frp",
                          "proc/sys/net/ipv4", "lib/arkhai-relay", "bin", "systemd"):
            (self.root / directory).mkdir(parents=True)
        (self.root / "proc/sys/net/ipv4/ip_unprivileged_port_start").write_text("1024\n")
        self.config = self.root / "etc/frp/frpc-buyers.toml"
        self.unit = self.root / "etc/systemd/system/frpc-buyers.service"
        self.log = self.root / "var/log/frp/frpc-buyers.log"
        self.journal = self.root / "systemd/journal"
        self.state = self.root / "systemd"
        self.api = AdminApi(self.config)
        bins = self.root / "bin"
        (bins / "answer").write_text("Linux x86_64")
        for fake, text in (
            ("uname", "#!/bin/sh\n"
                      f'if [ "$*" = "-s -m" ]; then cat "{bins}/answer"; exit 0; fi\n'
                      f'exec "{REAL_UNAME}" "$@"\n'),
            ("systemctl", SYSTEMCTL.format(python=sys.executable, state=str(self.state))),
            ("curl", CURL.format(python=sys.executable)),
        ):
            (bins / fake).write_text(text)
            (bins / fake).chmod(0o755)
        self.interpreter = self.root / "python"
        self.interpreter.write_text(
            f'#!/bin/sh\nPATH="{bins}:$PATH"\nexport PATH\nexec "{sys.executable}" "$@"\n')
        self.interpreter.chmod(0o755)

    def variables(self, **overrides):
        return {
            "ansible_connection": "local",
            "ansible_python_interpreter": str(self.interpreter),
            "ansible_become": False,
            "relay_test_root": str(self.root),
            "frp_install_root": str(self.root / "install"),
            "relay_client_config": str(self.config),
            "relay_proxy_library_path": str(self.root / "lib/arkhai-relay/remove_proxy.sh"),
            "frp_server_addr": RELAY,
            "frp_server_port": 7000,
            "frp_auth_token": TOKEN,
            "frp_admin_port": self.api.port,
            "relay_client_stable_seconds": 1,
            "relay_client_stable_bound": 3,
            **overrides,
        }

    def report(self, uname):
        (self.root / "bin/answer").write_text(uname)

    def versioned(self):
        return self.root / "install" / VERSION / "frpc"

    def prepared_as_released(self, *, platform="linux_amd64", mode="healthy"):
        """The host as marketplace 0.5.0's preparation left it, its client up
        for a while and its log and journal holding earlier lines."""
        self.versioned().parent.mkdir(parents=True)
        self.versioned().write_bytes(binary(platform, "frpc"))
        self.versioned().chmod(0o755)
        shutil.copy(RELEASED / "client_config.py", self.root / "install/client_config.py")
        values = {"serverAddr": RELAY, "serverPort": 7000, "auth.token": TOKEN, "webServer.port": self.api.port}
        subprocess.run([sys.executable, str(RELEASED / "client_config.py"), "prepare", str(self.config)],
                       input=json.dumps(values), text=True, check=True, capture_output=True)
        self.config.write_text(self.config.read_text() + OTHER_TENANT)
        template = (RELEASED / "frpc-buyers.service.j2").read_text()
        self.unit.write_text(template.replace("{{ frp_binary_path }}", str(self.versioned()))
                             .replace("{{ relay_client_config }}", str(self.config)))
        self.unit.chmod(0o644)
        self.log.write_text("2026/12/01 09:00:00 [I] login to server success\n")
        self.journal.write_text("Dec 01 09:00:00 host frpc[913]: started\n")
        self.set_unit(mode)

    def set_unit(self, mode):
        entered = max(1, time.monotonic_ns() // 1000 - 100_000_000)
        (self.state / "units.json").write_text(json.dumps({"frpc-buyers": {
            "mode": mode, "active": True, "enabled": True, "invocation": "5f1c0a3e9b7d4c21a8e6f0b2d4c6e8a0",
            "nrestarts": 2, "entered": entered}}))

    def calls(self):
        path = self.state / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def mutations(self):
        return [call for call in self.calls() if call.split(" ")[0] in MUTATING]

    def property_reads(self):
        return [call for call in self.calls() if call.startswith("show ") and "--property=" in call]

    def snapshot(self):
        """Every file of the host with its bytes, mode and modification time,
        the faked units' state included.

        relay-proxy installs its teardown helper on every attempt, before a
        grant's check, so a failed grant's cleanup finds it; it is relay-proxy's
        own file, not the client's, and is held to the shipped helper instead."""
        helper = self.root / "lib/arkhai-relay/remove_proxy.sh"
        if helper.exists():
            assert helper.read_bytes() == (ROLES / "relay-proxy/files/remove_proxy.sh").read_bytes()
        return {str(path.relative_to(self.root)): (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns)
                for path in sorted(self.root.rglob("*"))
                if path.is_file() and path.parent.name != "bin" and path != helper
                and path.name != "calls" and not path.name.startswith("reads.")}


class RelayRoleTest(unittest.TestCase):
    """Runs the unprivileged copy of ``ROLES_UNDER_TEST`` against faked hosts."""

    ROLES_UNDER_TEST = ("frp-binary", "relay-client", "relay-proxy")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)
        self.releases = Releases().__enter__()
        self.addCleanup(self.releases.__exit__, None, None, None)
        self.roles = self.work / "roles"
        unprivileged_roles(self.roles, self.releases.pins(), self.ROLES_UNDER_TEST)
        self.hosts = {}
        # What a test adds to ansible-playbook's environment.
        self.environment = {}

    def host(self, name="target"):
        host = Host(self.work, name)
        self.addCleanup(host.api.close)
        self.hosts[name] = host
        return host

    def run_play(self, tasks, *, playbook=None, overrides=None, extra=(), hosts="all"):
        """Run ``tasks`` on ``hosts``, or the given playbook, and return the run."""
        inventory = {"all": {"hosts": {
            name: host.variables(**(overrides or {}).get(name, {})) for name, host in self.hosts.items()}}}
        (self.work / "inventory.yml").write_text(yaml.safe_dump(inventory))
        if playbook is None:
            playbook = self.work / "play.yml"
            playbook.write_text(yaml.safe_dump(
                [{"hosts": hosts, "gather_facts": False, "tasks": tasks}], sort_keys=False))
        # An empty configuration and the default callback fix the output the tests read.
        (self.work / "ansible.cfg").write_text("")
        env = {**_ansible_env(), "ANSIBLE_CONFIG": str(self.work / "ansible.cfg"),
               "ANSIBLE_STDOUT_CALLBACK": "default", "ANSIBLE_ROLES_PATH": str(self.roles),
               "ANSIBLE_NOCOLOR": "true", "ANSIBLE_LOCALHOST_WARNING": "false", **self.environment}
        return subprocess.run([ANSIBLE_PLAYBOOK, "-i", str(self.work / "inventory.yml"), str(playbook), *extra],
                              cwd=self.work, env=env, text=True, capture_output=True, check=False, timeout=240)

    def assert_ok(self, run):
        self.assertEqual(run.returncode, 0, run.stdout[-6000:] + run.stderr[-2000:])


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestTheBuyerClient(RelayRoleTest):
    @staticmethod
    def grant(name="bm-buyer-one"):
        return [{"name": "Add the buyer proxy", "ansible.builtin.include_role": {"name": "relay-proxy"},
                 "vars": {"relay_proxy_action": "add", "relay_proxy_name": name,
                          "relay_proxy_local_ip": "127.0.0.1", "relay_proxy_remote_port": 7102,
                          "relay_grant": "synthetic-grant"}}]

    @staticmethod
    def entry(tasks_from=None):
        role = {"name": "relay-client", **({"tasks_from": tasks_from} if tasks_from else {})}
        return [{"name": "Run relay-client", "ansible.builtin.include_role": role}]

    def assert_failed_changing_nothing(self, run, host, before, *texts):
        self.assertNotEqual(run.returncode, 0, run.stdout[-4000:])
        for text in texts:
            self.assertIn(text, " ".join(run.stdout.split()))
        self.assertEqual(host.snapshot(), before)
        self.assertEqual(host.mutations(), [])
        self.assertNotIn("/api/reload", host.api.requests)
        self.assertEqual(self.releases.requests, [])
        self.assertNotIn(TOKEN, run.stdout + run.stderr)

    def test_a_host_prepared_by_the_released_role_passes_and_its_proxy_is_added_by_reload(self):
        host = self.host()
        host.prepared_as_released()
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_ok(run)
        after = host.snapshot()
        changed = sorted(path for path in after if after[path] != before.get(path))
        self.assertEqual(changed, ["etc/frp/frpc-buyers.toml"])
        config = host.config.read_text()
        self.assertTrue(config.startswith(before["etc/frp/frpc-buyers.toml"][0].decode()), config)
        self.assertIn("# BEGIN ANSIBLE MANAGED RELAY PROXY bm-buyer-one", config)
        self.assertEqual(host.mutations(), [])
        self.assertIn("/api/reload", host.api.requests)
        self.assertEqual(self.releases.requests, [])
        # A client up past the threshold is read twice, with no wait.
        self.assertEqual(len(host.property_reads()), 2)

    def test_a_grant_on_a_host_never_prepared_fails_preparing_nothing(self):
        host = self.host()
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_failed_changing_nothing(
            run, host, before,
            "The buyer-facing client is not prepared on this host: a grant never prepares a host.",
            NOT_PREPARED)
        self.assertEqual(list((host.root / "install").iterdir()), [])
        self.assertFalse(host.config.exists())

    def test_a_grant_on_a_mismatched_binary_fails_before_the_block_is_written(self):
        host = self.host()
        host.report("Linux aarch64")
        # The released role put the AMD64 frpc on this ARM64 host.
        host.prepared_as_released(mode="exec-fails")
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_failed_changing_nothing(
            run, host, before,
            f"the frpc at {host.versioned()} does not match its linux_arm64 pin;", NOT_PREPARED)

    def test_a_grant_on_a_client_naming_another_relay_fails_without_a_rewrite(self):
        host = self.host()
        host.prepared_as_released()
        before = host.snapshot()
        run = self.run_play(self.grant(), overrides={"target": {
            "frp_server_addr": "relay-2.example.invalid", "frp_auth_token": "public-fixture-other-token"}})
        self.assert_failed_changing_nothing(run, host, before, "its baseline differs in serverAddr, auth.token;",
                                            NOT_PREPARED)
        self.assertNotIn("relay-2.example.invalid", host.config.read_text())

    def test_a_client_that_does_not_stay_running_fails_the_grant_keeping_its_evidence(self):
        cases = {
            "exec-fails": ("frpc-buyers did not stay running: ActiveState=activating SubState=auto-restart "
                           "NRestarts=2 Result=exit-code ExecMainStatus=203 (systemd could not execute {path})."),
            "crash": ("frpc-buyers restarted while it was read: InvocationID 5f1c0a3e9b7d4c21a8e6f0b2d4c6e8a0 "
                      "became 0a8e6c4d2b0f6e8a12c4d7b9e3a0c1f5 and NRestarts 2 became 3."),
            "exits": "frpc-buyers restarted while it was read: InvocationID",
        }
        for mode, message in cases.items():
            with self.subTest(mode):
                self.hosts.clear()
                shutil.rmtree(self.work / "target", ignore_errors=True)
                host = self.host()
                host.prepared_as_released(mode=mode)
                before = host.snapshot()
                run = self.run_play(self.grant())
                self.assert_failed_changing_nothing(
                    run, host, before, message.format(path=host.versioned()),
                    "See journalctl -u frpc-buyers and /var/log/frp/frpc-buyers.log on the host. "
                    "Run host preparation for this host to recover the client, then retry. "
                    "This run did not change the buyer client.")
                self.assertNotIn("login to server success", run.stdout)
                self.assertNotIn("bm-buyer-one", host.config.read_text())

    def test_a_grant_fails_when_the_installed_script_cannot_read_the_credentials(self):
        host = self.host()
        host.prepared_as_released()
        (host.root / "install/client_config.py").unlink()
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_failed_changing_nothing(
            run, host, before,
            f"The installed {host.root / 'install/client_config.py'} could not read the buyer client's admin "
            "credentials", "Run host preparation for this host, then retry. This run did not change the buyer client.")
        self.assertNotIn("bm-buyer-one", host.config.read_text())

    def test_the_check_runs_on_the_target_when_a_grant_is_delegated_through_the_nested_roles(self):
        target = self.host("target")
        target.report("Linux aarch64")
        target.prepared_as_released(platform="linux_arm64")
        controller = self.host("controller")
        controller.report("Linux riscv64")
        before = target.snapshot()
        # A delegated task runs its module through the target's connection but takes
        # every variable, the interpreter its argv names included, from the host
        # the play runs on, which therefore names the target's paths and interpreter.
        # The architecture is read by a command run through the target's connection,
        # so the controller's own report is never reached.
        paths = {key: value for key, value in target.variables().items()
                 if key in ("relay_test_root", "frp_install_root", "relay_client_config",
                            "relay_proxy_library_path", "frp_admin_port", "ansible_python_interpreter")}
        delegated = [{"name": "Add the buyer proxy for the target", "ansible.builtin.include_role": {
            "name": "relay-proxy", "apply": {"delegate_to": "target"}},
            "vars": {"relay_proxy_action": "add", "relay_proxy_name": "bm-buyer-one",
                     "relay_proxy_local_ip": "127.0.0.1", "relay_proxy_remote_port": 7102,
                     "relay_grant": "synthetic-grant"}}]
        run = self.run_play(delegated, hosts="controller", overrides={"controller": paths})
        self.assert_ok(run)
        self.assertIn("bm-buyer-one", target.config.read_text())
        self.assertEqual(controller.calls(), [])
        self.assertEqual(len(target.property_reads()), 2)
        self.assertEqual(target.mutations(), [])
        self.assertEqual(self.releases.requests, [])
        # The same play refuses a target the controller's architecture would have passed.
        target.report("Linux riscv64")
        controller.report("Linux aarch64")
        run = self.run_play(delegated, hosts="controller", overrides={"controller": paths})
        self.assertNotEqual(run.returncode, 0, run.stdout[-3000:])
        self.assertIn("riscv64", " ".join(run.stdout.split()))
        self.assertEqual(target.mutations(), [])

    def test_a_client_whose_status_does_not_answer_fails_the_grant(self):
        host = self.host()
        host.prepared_as_released()
        host.api.unavailable = True
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_failed_changing_nothing(
            run, host, before,
            "frpc-buyers did not answer its authenticated status on 127.0.0.1 (status 503). See journalctl -u "
            "frpc-buyers and /var/log/frp/frpc-buyers.log on the host. Run host preparation for this host to "
            "recover the client, then retry. This run did not change the buyer client.")
        self.assertNotIn("bm-buyer-one", host.config.read_text())

    def test_teardown_removes_a_block_whatever_the_clients_state(self):
        host = self.host()
        host.report("Linux riscv64")
        host.prepared_as_released(mode="exec-fails")
        run = self.run_play([{"name": "Remove the other tenant's proxy",
                              "ansible.builtin.include_role": {"name": "relay-proxy"},
                              "vars": {"relay_proxy_action": "remove", "relay_proxy_name": "bm-other-tenant"}}])
        self.assert_ok(run)
        self.assertNotIn("bm-other-tenant", host.config.read_text())
        self.assertIn("/api/reload", host.api.requests)
        self.assertEqual(host.versioned().read_bytes(), binary("linux_amd64", "frpc"))
        self.assertEqual(host.calls(), [])
        self.assertEqual(self.releases.requests, [])

    def test_preparation_refuses_a_restart_of_an_installed_client_changing_nothing(self):
        host = self.host()
        host.report("Linux aarch64")
        host.prepared_as_released(mode="exec-fails")
        before = host.snapshot()
        run = self.run_play(self.entry(), overrides={"target": {"frp_server_addr": "relay-2.example.invalid"}})
        self.assert_failed_changing_nothing(
            run, host, before, WOULD_RESTART,
            f"its frpc at {host.versioned()} does not match its linux_arm64 pin; its baseline differs in serverAddr",
            "A restart cuts every buyer session the client carries, so it is made only inside a "
            "maintenance window: disable the host, then rerun host preparation with "
            "relay_maintenance_window naming it. This run did not change the buyer client.")

    def test_preparation_initializes_an_empty_host(self):
        host = self.host()
        host.report("Linux aarch64")
        run = self.run_play(self.entry())
        self.assert_ok(run)
        self.assertEqual(host.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])
        self.assertIn(f"ExecStart={host.versioned()} -c {host.config}", host.unit.read_text())
        self.assertIn(f'serverAddr = "{RELAY}"', host.config.read_text())
        verbs = [call.split(" ")[0] for call in host.mutations()]
        self.assertIn("start" if "start" in verbs else "restart", verbs)
        self.assertIn("enable", verbs)
        self.assertNotIn("stop", verbs)
        self.assertIn("/api/status", host.api.requests)
        self.assertGreaterEqual(len(host.property_reads()), 2)
        # Run again, it finds everything prepared and changes nothing.
        # daemon-reload, which restarts no unit, is the run's only systemd call.
        before = host.snapshot()
        calls = len(host.mutations())
        self.assert_ok(self.run_play(self.entry()))
        self.assertEqual(host.snapshot(), before)
        self.assertEqual(host.mutations()[calls:], ["daemon-reload"])
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])

    def test_preparation_rerun_on_a_released_host_writes_no_binary_baseline_or_unit_and_restarts_nothing(self):
        host = self.host()
        host.prepared_as_released()
        before = host.snapshot()
        self.assert_ok(self.run_play(self.entry()))
        after = host.snapshot()
        changed = sorted(path for path in after if after[path] != before.get(path))
        # Only the installed editor is replaced, with the shipped one, which the grant reads.
        self.assertEqual(changed, ["install/client_config.py"])
        self.assertEqual(host.mutations(), ["daemon-reload"])
        self.assertEqual(self.releases.requests, [])
        self.assertIn("bm-other-tenant", host.config.read_text())

    def test_the_check_playbook_reports_a_never_prepared_host_and_changes_neither(self):
        prepared, empty = self.host("prepared"), self.host("empty")
        prepared.prepared_as_released()
        before = {name: host.snapshot() for name, host in self.hosts.items()}
        run = self.run_play(None, playbook=CHECK_PLAYBOOK, extra=("-e", "relay_client_check_group=all"))
        self.assertNotEqual(run.returncode, 0, run.stdout[-4000:])
        output = " ".join(run.stdout.split())
        self.assertIn('"msg": "prepared: ready"', output)
        self.assertIn('"msg": "empty: The buyer-facing client is not prepared on this host: '
                      'a grant never prepares a host.', output)
        self.assertIn("empty is not ready for a grant: resolve the reason reported for it before "
                      "upgrading the provisioning service.", output)
        # The unit's comparison is a template in check mode, which counts a unit
        # it would write as a change, though nothing is written.
        self.assertRegex(output, r"empty +: ok=\d+ +changed=\d+ +unreachable=0 +failed=1")
        self.assertRegex(output, r"prepared +: ok=\d+ +changed=0 +unreachable=0 +failed=0")
        # Run bare, with no group named, it refuses and reads no host.
        bare = self.run_play(None, playbook=CHECK_PLAYBOOK)
        self.assertNotEqual(bare.returncode, 0)
        self.assertIn("relay_client_check_group is not set, so no host was checked",
                      " ".join((bare.stdout + bare.stderr).split()))
        # Named, but matching no host, it refuses too, rather than skipping its play.
        for group in ("no_such_group", ""):
            with self.subTest(group=group):
                none = self.run_play(None, playbook=CHECK_PLAYBOOK, extra=("-e", f"relay_client_check_group={group}"))
                self.assertNotEqual(none.returncode, 0, none.stdout[-3000:])
                text = " ".join((none.stdout + none.stderr).split())
                self.assertIn("so no host was checked and none is ready for an upgrade", text)
                self.assertIn("relay_client_check_group " + ("is empty" if group == "" else "(no_such_group) matches no host"), text)
                self.assertNotIn("is not ready for a grant", text)
                self.assertNotIn(": ready", text)
        for name, host in self.hosts.items():
            self.assertEqual(host.snapshot(), before[name], name)
            self.assertEqual(host.mutations(), [], name)
        self.assertEqual(self.releases.requests, [])

    def test_a_unit_systemd_stops_answering_for_is_reported_with_its_first_read_and_logs(self):
        host = self.host()
        host.prepared_as_released(mode="lost")
        before = host.snapshot()
        run = self.run_play(self.grant())
        self.assert_failed_changing_nothing(
            run, host, before,
            "frpc-buyers could not be read: systemctl show frpc-buyers failed: Failed to connect to bus; "
            "at the first read: ActiveState=active SubState=running NRestarts=2 Result=success ExecMainStatus=0.",
            "See journalctl -u frpc-buyers and /var/log/frp/frpc-buyers.log on the host.")

    def test_a_host_holding_another_spelling_of_the_relay_address_is_not_ready(self):
        host = self.host()
        host.prepared_as_released()
        typed = "Relay.Example.Invalid"
        overrides = {"target": {"frp_server_addr": typed}}
        self.assert_ok(self.run_play(None, playbook=CHECK_PLAYBOOK, overrides=overrides,
                                     extra=("-e", "relay_client_check_group=all")))
        host.config.write_text(host.config.read_text().replace(RELAY, typed))
        before = host.snapshot()
        run = self.run_play(None, playbook=CHECK_PLAYBOOK, overrides=overrides,
                            extra=("-e", "relay_client_check_group=all"))
        self.assert_failed_changing_nothing(run, host, before, "its baseline differs in serverAddr;")
        run = self.run_play(self.entry(), overrides=overrides)
        self.assert_failed_changing_nothing(run, host, before, WOULD_RESTART, "its baseline differs in serverAddr")

    def test_the_check_names_the_relay_inputs_it_needs_and_never_the_token(self):
        host = self.host()
        host.prepared_as_released()
        before = host.snapshot()
        for missing in ("frp_server_addr", "frp_auth_token"):
            for verbosity in ((), ("-vvv",)):
                with self.subTest(missing=missing, verbosity=verbosity):
                    run = self.run_play(None, playbook=CHECK_PLAYBOOK, overrides={"target": {missing: ""}},
                                        extra=("-e", "relay_client_check_group=all", *verbosity))
                    self.assert_failed_changing_nothing(
                        run, host, before, "The check needs a non-empty frp_server_addr and frp_auth_token")

    def test_the_check_playbook_fails_when_no_host_can_be_checked(self):
        check = ("-e", "relay_client_check_group=all")

        def refused(limit):
            run = self.run_play(None, playbook=CHECK_PLAYBOOK,
                                extra=(*check, *(("--limit", limit) if limit else ())))
            self.assertNotEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])
            self.assertNotIn(": ready", run.stdout)
            return " ".join((run.stdout + run.stderr).split())

        for limit in (None, "all:!localhost", "nomatch"):
            with self.subTest(inventory="empty", limit=limit):
                text = refused(limit)
                if limit != "nomatch":
                    self.assertIn("The inventory holds no host, so no host was checked", text)
        self.host("prepared").prepared_as_released()
        with self.subTest(inventory="populated", limit="localhost"):
            refused("localhost")

    def test_the_check_playbook_requires_every_host_of_its_group(self):
        self.host("prepared").prepared_as_released()
        self.host("other").prepared_as_released()
        before = {name: host.snapshot() for name, host in self.hosts.items()}
        refusal = "so no host was checked and none is ready for an upgrade"
        for name, group, limit in (("excluded", "prepared", "other"), ("narrowed", "all", "prepared"),
                                   ("empty", "no_such_group", "prepared")):
            with self.subTest(name):
                run = self.run_play(None, playbook=CHECK_PLAYBOOK,
                                    extra=("-e", f"relay_client_check_group={group}", "--limit", limit))
                self.assertNotEqual(run.returncode, 0, run.stdout[-4000:])
                text = " ".join((run.stdout + run.stderr).split())
                self.assertIn(refusal, text)
                self.assertNotIn(": ready", text)
        for group, extra in (("all", ()), ("prepared", ("--limit", "prepared"))):
            with self.subTest(covered=group):
                run = self.run_play(None, playbook=CHECK_PLAYBOOK,
                                    extra=("-e", f"relay_client_check_group={group}", *extra))
                self.assert_ok(run)
                self.assertIn('"msg": "prepared: ready"', " ".join(run.stdout.split()))
        for name, host in self.hosts.items():
            self.assertEqual(host.snapshot(), before[name], name)


if __name__ == "__main__":
    unittest.main()
