"""Native Ansible integration of relay preparation's refusals and its frps checks.

The shipped relay-server role runs through real ``ansible-playbook`` against a
relay host faked at its process boundaries, with test_relay_client_check's
harness: faked ``uname`` and ``systemctl``, the frp archives' local peer, and an
unprivileged copy of the roles. An ARM64 relay host runs the whole role,
which refuses before its plugin, package or binary tasks. The rest runs the
role's bind-port check, restart gate and frps tasks, ``bind_port``, ``frps-gate``
then ``frps``, without
what ``main.yml`` runs before and between them: the admission plugin, whose
check sets the listener frps's configuration names, supplied here as the
plugin would set it, and the firewall, which need root and a package manager.
``test_relay_assets`` holds ``main.yml`` to that order. frps's bind port is a
loopback listener the test opens, or leaves closed.

Every address, token and binary here is a public test fixture, never for a
public network.
"""

import json
import socket
import unittest

from test_frp_binary import binary
from test_frp_proxy_wait import ANSIBLE_PLAYBOOK, UNAVAILABLE
from test_relay_client_check import RelayRoleTest

ARCHITECTURE = ("This relay host is linux_arm64. Only linux_amd64 relays are proven; ARM64 relay "
                "preparation is not supported yet (see openspec/changes/README.md). Nothing was changed.")
CHANGED = ("frps was not changed. The admission program may have been updated and restarted earlier in this "
           "run; while it restarts, frps admits no new proxy, and no established session is cut.")
GATE = "Relay preparation would replace, reconfigure or restart frps on this relay, because"
WINDOW = ("A restart of frps ends every session through the relay, so it is made only inside a maintenance "
          "window: drain the relay, then rerun relay preparation with relay_maintenance_window naming it. "
          + CHANGED)


class RelayServerTest(RelayRoleTest):
    """One faked relay host and the role's restart gate and frps tasks."""

    ROLES_UNDER_TEST = ("frp-binary", "relay-client", "relay-server")

    def setUp(self):
        super().setUp()
        self.relay = self.host("relay")
        # frps's bind port: a listener on a free loopback port.
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.addCleanup(self.listener.close)
        self.port = self.listener.getsockname()[1]
        # frp_grant_admission_address is the listener plugin.yml's check sets.
        self.variables = {"frp_server_port": self.port, "frp_proxy_ports": [{"start": 7002, "end": 8000}],
                          "frp_grant_admission_address": "127.0.0.1:7911"}
        # systemd calls made before the run a test checks.
        self.mark = 0

    def prepare(self, **overrides):
        """Run the restart gate and the frps tasks, as main.yml runs them."""
        tasks = [{"name": f"Run relay-server {entry}",
                  "ansible.builtin.include_role": {"name": "relay-server", "tasks_from": entry}}
                 for entry in ("bind_port", "frps-gate", "frps")]
        return self.run_play(tasks, overrides={"relay": {**self.variables, **overrides}})

    def prepare_whole_role(self):
        return self.run_play([{"name": "Prepare the relay", "ansible.builtin.include_role": {"name": "relay-server"}}],
                             overrides={"relay": self.variables})

    def tasks_run(self, run):
        return [line.split("]")[0].removeprefix("TASK [") for line in run.stdout.splitlines()
                if line.startswith("TASK [")]

    def frps(self):
        return self.relay.root / "install/0.61.1/frps"

    def set_frps(self, mode):
        (self.relay.state / "units.json").write_text(json.dumps({"frps": {"mode": mode, "active": False}}))

    def assert_refused_changing_nothing(self, run, before, *texts):
        self.assertNotEqual(run.returncode, 0, run.stdout[-4000:])
        output = " ".join(run.stdout.split())
        for text in texts:
            self.assertIn(text, output)
        self.assertEqual(self.relay.snapshot(), before)
        self.assertEqual(self.relay.mutations()[self.mark:], [])
        self.assertEqual(self.releases.requests, [])
        self.assertNotIn("public-fixture-relay-token", run.stdout + run.stderr)


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestRelayPreparation(RelayServerTest):
    def test_an_arm64_relay_host_is_refused_before_any_package_plugin_or_binary_task(self):
        self.relay.report("Linux aarch64")
        before = self.relay.snapshot()
        run = self.prepare_whole_role()
        self.assert_refused_changing_nothing(run, before, ARCHITECTURE)
        tasks = self.tasks_run(run)
        self.assertEqual(tasks[-1], "relay-server : Refuse a relay host whose architecture is not proven")
        # An include_role task's banner carries no role prefix; the only one
        # before the refusal is platform.yml's detection, which only reads.
        ran = {task for task in tasks if task.startswith("relay-server : ")}
        self.assertEqual(ran, {"relay-server : " + name for name in (
            "Require the supplied relay admission token", "Require an explicit nonempty proxy window",
            "Validate each allowed proxy range", "Refuse a relay host whose architecture is not proven")})
        self.assertFalse([task for task in tasks if task.startswith(("frp-binary : Download", "frp-binary : Install"))])
        self.assertEqual(self.relay.calls(), [])

    def test_a_relay_host_with_nothing_of_frps_is_initialized_then_left_as_it_is(self):
        self.listener.listen()
        run = self.prepare()
        self.assert_ok(run)
        self.assertEqual(self.frps().read_bytes(), binary("linux_amd64", "frps"))
        self.assertIn(f"bindPort = {self.port}", (self.relay.root / "etc/frp/frps.toml").read_text())
        verbs = [call.split(" ")[0] for call in self.relay.mutations()]
        # The restart handler starts a unit that is not running.
        self.assertIn("start", verbs)
        self.assertNotIn("stop", verbs)
        self.assertIn("enable", verbs)
        self.assertGreaterEqual(len(self.relay.property_reads()), 2)
        # An unchanged AMD64 relay whose frps matches its pin: nothing fetched,
        # written or restarted, and frps reported running after the read and the
        # loopback connection.
        before = self.relay.snapshot()
        calls = len(self.relay.mutations())
        self.assert_ok(self.prepare())
        self.assertEqual(self.relay.snapshot(), before)
        self.assertEqual(self.relay.mutations()[calls:], ["daemon-reload"])
        self.assertEqual(self.releases.requests, [self.releases.path("linux_amd64")])

    def test_frps_that_does_not_stay_up_or_accept_connections_is_reported(self):
        self.set_frps("exec-fails")
        run = self.prepare()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(
            "frps did not stay running: ActiveState=activating SubState=auto-restart NRestarts=0 "
            f"Result=exit-code ExecMainStatus=203 (systemd could not execute {self.frps()}). "
            "See journalctl -u frps and /var/log/frp/frps.log on the host.", " ".join(run.stdout.split()))
        # The failed preparation's restart stays owed until the documented reset.
        run = self.prepare()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("a restart is pending from an earlier preparation", " ".join(run.stdout.split()))
        for path in ("etc/frp/frps.toml", "etc/frp/frps.toml.restart-pending",
                     "etc/systemd/system/frps.service", "install/0.61.1/frps"):
            (self.relay.root / path).unlink()
        # Running, with nothing on its bind port.
        self.set_frps("healthy")
        run = self.prepare()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(f"frps is running but does not accept connections on 127.0.0.1:{self.port}. "
                      "See journalctl -u frps and /var/log/frp/frps.log on the host.", " ".join(run.stdout.split()))

    def test_a_restart_causing_change_on_an_installed_frps_is_refused(self):
        self.listener.listen()
        self.assert_ok(self.prepare())
        self.frps().write_bytes(binary("linux_arm64", "frps"))
        before = self.relay.snapshot()
        self.releases.requests.clear()
        calls = len(self.relay.calls())
        self.mark = len(self.relay.mutations())
        causes = (f"its frps at {self.frps()} does not match its linux_amd64 pin; "
                  "its configuration differs from this run")
        run = self.prepare(frp_auth_token="public-fixture-rotated-token")
        self.assert_refused_changing_nothing(run, before, GATE, causes, WINDOW)
        tasks = self.tasks_run(run)
        self.assertTrue(tasks[-1].startswith("relay-server : Refuse "), tasks[-1])
        self.assertNotIn("public-fixture-rotated-token", run.stdout + run.stderr)
        self.assertEqual([call for call in self.relay.calls()[calls:] if not call.startswith("show ")], [])

    def test_a_pending_first_preparation_is_not_refused_for_a_bind_port(self):
        """A binary and a pending record with neither a configuration nor a unit
        name no bind port: the maintenance window refuses, not the port check."""
        self.frps().parent.mkdir(parents=True)
        self.frps().write_bytes(binary("linux_amd64", "frps"))
        (self.relay.root / "etc/frp/frps.toml.restart-pending").write_text('{"version": 1}\n')
        before = self.relay.snapshot()
        run = self.prepare()
        self.assert_refused_changing_nothing(run, before, GATE, "a restart is pending", WINDOW)
        self.assertNotIn("without a configuration", run.stdout)

    def test_an_installed_frps_keeps_its_bind_port(self):
        self.listener.listen()
        self.assert_ok(self.prepare())
        self.releases.requests.clear()
        self.mark = len(self.relay.mutations())
        config = self.relay.root / "etc/frp/frps.toml"
        written = config.read_text()
        other = self.port + 1
        cases = {
            "another port": (written, {"frp_server_port": other},
                             f"The installed frps binds port {self.port}, and this run names frp_server_port {other}."),
            "no port": (written.replace(f"bindPort = {self.port}\n", ""), {},
                        "The bind port of the installed frps cannot be read from its configuration."),
            "no configuration": (None, {},
                                 "frps is installed on this relay without a configuration"),
        }
        for name, (text, overrides, reason) in cases.items():
            with self.subTest(name):
                config.unlink(missing_ok=True) if text is None else config.write_text(text)
                before = self.relay.snapshot()
                run = self.prepare(**overrides)
                self.assert_refused_changing_nothing(
                    run, before, reason, "This run did not change frps or the admission program.")


if __name__ == "__main__":
    unittest.main()
