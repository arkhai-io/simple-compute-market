"""Native Ansible integration of preparation's checked maintenance window.

The shipped relay-client, relay-server and frp-binary roles run through real
``ansible-playbook`` with test_relay_client_check's and
test_relay_server_preflight's harnesses. The maintenance read is faked at the
command preparation runs on the controller: it answers fixture verdicts in turn
and records, for each read, its arguments, where it ran, and what had been done
to the watched host when it was asked. The verdict logic itself is the
provisioning client's, tested with that client.

The target's connection marks every command it runs, so a read that carries no
mark did not run through it.

Every address, token, credential, principal and binary here is a public test
fixture, never for a public network.
"""

import hashlib
import json
import shutil
import sys
import unittest
from pathlib import Path

import yaml

from test_frp_binary import binary
from test_frp_proxy_wait import ANSIBLE_PLAYBOOK, UNAVAILABLE
from test_relay_client_check import RELAY, TOKEN, WOULD_RESTART, RelayRoleTest
from test_relay_server_preflight import CHANGED, RelayServerTest

SERVICE_URL = "https://provisioning.example.invalid"
PRINCIPALS = ["ed25519:" + "ab" * 32, "ed25519:" + "cd" * 32]
CREDENTIAL = "public-fixture-operator-credential-not-a-key"
HOST_ID = "synthetic-host"
RELAY_ID = "synthetic-relay"
ON_TARGET = "ARKHAI_TEST_ON_TARGET"
THROUGH_BECOME = "ARKHAI_TEST_BECOME"

#: A local connection under another name that marks what it runs.
CONNECTION = f'''
from ansible.plugins.connection.local import Connection as Local, DOCUMENTATION as LOCAL

DOCUMENTATION = LOCAL.replace("name: local", "name: marked_local")


class Connection(Local):
    transport = "marked_local"

    def exec_command(self, cmd, in_data=None, sudoable=True):
        return super().exec_command("export {ON_TARGET}=1; " + cmd, in_data=in_data, sudoable=sudoable)
'''

#: sudo as become runs it, running the command as the same user, marked.
SUDO = f'''#!/bin/sh
printf '%s\\n' "$*" >> "$0.calls"
while [ $# -gt 0 ] && [ "$1" != /bin/sh ]; do shift; done
{THROUGH_BECOME}=1 exec "$@"
'''

READ_COMMAND = r'''#!{python}
"""The maintenance read: the next fixture answer, and a record of the read."""
import hashlib, json, os, sys
from pathlib import Path

work = Path({work!r})
plan = json.loads((work / "read-plan.json").read_text())
log = work / "reads.jsonl"
number = len(log.read_text().splitlines()) if log.exists() else 0
host = Path(plan["watched"])
calls = host / "systemd/calls"
installed = host / plan["binary"]
record = {{
    "argv": sys.argv[1:],
    "on_target": os.environ.get({on_target!r}),
    "through_become": os.environ.get({through_become!r}),
    "restarts": [c for c in (calls.read_text().splitlines() if calls.exists() else [])
                 if c.split(" ")[0] in ("start", "restart", "stop")],
    "binary": hashlib.sha256(installed.read_bytes()).hexdigest() if installed.exists() else None,
}}
with log.open("a") as stream:
    stream.write(json.dumps(record) + "\n")
if plan["leak"]:
    # A command that wrote its key where it should not.
    sys.stderr.write(Path(sys.argv[sys.argv.index("--credential-file") + 1]).read_text())
answers = plan["answers"]
if number >= len(answers):
    sys.exit(70)
sys.stdout.write(answers[number]["stdout"])
sys.exit(answers[number]["rc"])
'''


def answer(verdict, rc=None):
    """A verdict as the read command prints it, exiting 0 only when proven."""
    return {"stdout": json.dumps(verdict, sort_keys=True) + "\n",
            "rc": (0 if verdict.get("window") else 1) if rc is None else rc}


#: The read command's options and a proven verdict of each subcommand, which the
#: command's own unit suite holds to the command.
CONTRACT = json.loads((Path(__file__).parent / "maintenance_read_contract.json").read_text())


def host_answer(*reasons, **changed):
    """The ``host`` read's answer for the fixture host: proven without reasons."""
    return answer({**CONTRACT["verdicts"]["host"], "host_id": HOST_ID, "run_relay_id": RELAY_ID,
                   "installed_relay_addr": RELAY, "installed_relay_id": RELAY_ID,
                   "window": not reasons, "reasons": list(reasons), **changed})


class Window:
    """The faked read and the operator's inputs to it, for one test."""

    def __init__(self, test):
        self.test = test
        self.command = test.work / "maintenance-read"
        self.command.write_text(READ_COMMAND.format(
            python=sys.executable, work=str(test.work), on_target=ON_TARGET, through_become=THROUGH_BECOME))
        self.command.chmod(0o755)
        self.credential = test.work / "operator.key"
        self.credential.write_text(CREDENTIAL + "\n")
        self.credential.chmod(0o600)
        plugins = test.work / "connection_plugins"
        plugins.mkdir()
        (plugins / "marked_local.py").write_text(CONNECTION)
        test.environment["ANSIBLE_CONNECTION_PLUGINS"] = str(plugins)

    def inputs(self, window, **overrides):
        return {
            "ansible_connection": "marked_local",
            "relay_maintenance_window": window,
            # The id the inventory gives the host, which its window must name.
            "relay_host_id": HOST_ID,
            "relay_id": RELAY_ID,
            "relay_maintenance_read_command": str(self.command),
            "relay_maintenance_service_url": SERVICE_URL,
            "relay_maintenance_service_principals": PRINCIPALS,
            "relay_maintenance_credential_file": str(self.credential),
            **overrides,
        }

    def answers(self, host, binary_path, *answers, leak=False):
        """Answer the next reads with ``answers``, watching ``host``."""
        (self.test.work / "reads.jsonl").unlink(missing_ok=True)
        (self.test.work / "read-plan.json").write_text(json.dumps({
            "watched": str(host.root), "binary": str(binary_path.relative_to(host.root)),
            "answers": list(answers), "leak": leak}))

    def reads(self):
        log = self.test.work / "reads.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def assert_credential_stayed(self, run, *hosts):
        self.test.assertNotIn(CREDENTIAL, run.stdout + run.stderr)
        for host in hosts:
            for path in host.root.rglob("*"):
                if path.is_file():
                    self.test.assertNotIn(CREDENTIAL.encode(), path.read_bytes(), path)


def flat(run):
    return " ".join(run.stdout.split())


def common_arguments(window):
    return ["--service-url", SERVICE_URL,
            *(f"--service-principal={principal}" for principal in PRINCIPALS),
            "--credential-file", str(window.credential), "--credential-scheme", "ed25519"]


class ClientWindowTest(RelayRoleTest):
    """A host whose client was prepared by an earlier release."""

    def setUp(self):
        super().setUp()
        self.window = Window(self)
        self.target = self.host()

    def prepare(self, *answers, window=HOST_ID, extra=(), leak=False, **overrides):
        self.window.answers(self.target, self.target.versioned(), *answers, leak=leak)
        tasks = [{"name": "Prepare the client", "ansible.builtin.include_role": {"name": "relay-client"}}]
        inputs = self.window.inputs(window, **overrides)
        if window is None:
            del inputs["relay_maintenance_window"]
        return self.run_play(tasks, overrides={"target": inputs}, extra=extra)

    def pending(self):
        return self.target.config.with_name(self.target.config.name + ".restart-pending")

    def interrupt_after(self, role, before_task):
        """Make the test's copy of ``role`` fail before ``before_task``, as a run
        that loses its connection there would, when relay_test_interrupt is set."""
        path = self.roles / role / "tasks" / ("main.yml" if role == "relay-client" else "frps.yml")
        text = path.read_text()
        marker = f"    - name: {before_task}\n"
        self.assertEqual(text.count(marker), 1)
        path.write_text(text.replace(
            marker, "    - name: Interrupt the fixture run\n      ansible.builtin.fail:\n"
            "        msg: fixture interruption\n      when: relay_test_interrupt | default(false)\n\n" + marker))

    def wrong_binary(self):
        """An ARM64 host left crash-looping on the AMD64 frpc."""
        self.target.report("Linux aarch64")
        self.target.prepared_as_released(mode="exec-fails")
        path = self.target.state / "units.json"
        units = json.loads(path.read_text())
        units["frpc-buyers"]["after_restart"] = "healthy"
        path.write_text(json.dumps(units))

    def assert_refused(self, run, before, *texts):
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        for text in texts:
            self.assertIn(text, flat(run))
        self.assertEqual(self.target.snapshot(), before)
        self.assertEqual(self.target.mutations(), [])
        self.assertEqual(self.releases.requests, [])
        self.assertNotIn(TOKEN, run.stdout + run.stderr)
        self.window.assert_credential_stayed(run, self.target)

    def refusals(self, cases, **overrides):
        """Each case's first read refuses preparation, which changes nothing."""
        self.wrong_binary()
        before = self.target.snapshot()
        for name, (read, texts) in cases.items():
            with self.subTest(name):
                run = self.prepare(read, **overrides)
                self.assert_refused(run, before, *texts, "This run did not change the buyer client.")
                self.assertEqual(len(self.window.reads()), 1)


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestClientWindowRefusals(ClientWindowTest):
    """The first read, or the run's own inputs, refusing before anything changes."""

    def test_without_a_window_the_recovery_is_reported_and_nothing_is_read(self):
        self.wrong_binary()
        before = self.target.snapshot()
        run = self.prepare(host_answer(), window=None)
        self.assert_refused(run, before, WOULD_RESTART,
                            f"its frpc at {self.target.versioned()} does not match its linux_arm64 pin")
        self.assertEqual(self.window.reads(), [])

    def test_an_enabled_host_and_an_unattributed_lease_are_refused(self):
        opening = (f"Maintenance window not verified for host {HOST_ID}: its client dials relay {RELAY_ID} "
                   f"(installed baseline), the run names relay {RELAY_ID}:")
        unattributed = (f"1 active lease(s) on relay {RELAY_ID} record no host (port 7101), and the relay is not "
                        "drained; draining it would prove the window")
        self.refusals({
            "enabled host": (host_answer("the host is enabled", host_enabled=True),
                             (opening, "the host is enabled.")),
            "unattributed lease": (host_answer(unattributed), (opening, unattributed)),
        })

    def test_a_run_naming_a_relay_the_client_does_not_dial_is_bound_to_the_installed_one(self):
        lease = f"1 active lease(s) name this host: {RELAY_ID} port 7101"
        self.refusals(
            {"another relay": (host_answer(lease, run_relay_id="synthetic-relay-2"), (
                f"its client dials relay {RELAY_ID} (installed baseline), the run names relay synthetic-relay-2",
                lease))},
            relay_id="synthetic-relay-2", frp_server_addr="relay-2.example.invalid")
        # Asked of the relay the installed baseline dials, not of the run's.
        self.assertEqual(self.window.reads()[0]["argv"], [
            "host", "--host", HOST_ID, "--relay", "synthetic-relay-2",
            "--installed-relay-addr", RELAY, "--installed-relay-port", "7000",
            *common_arguments(self.window)])

    def test_a_baseline_mapping_to_no_relay_is_refused_naming_its_address(self):
        reason = (f"the installed client dials {RELAY}:7000, which must match exactly one recorded relay; "
                  "matching: none")
        self.refusals({"unmapped": (host_answer(reason, installed_relay_id=None), (
            f"its client dials relay {RELAY}:7000 (installed baseline)", reason))})

    def test_an_installed_client_with_no_baseline_is_refused_without_a_read(self):
        self.target.prepared_as_released()
        self.target.config.unlink()
        before = self.target.snapshot()
        run = self.prepare(host_answer())
        self.assert_refused(run, before, "the relay its client dials cannot be read from",
                            "This run did not change the buyer client.")
        self.assertEqual(self.window.reads(), [])

    def test_a_proven_verdict_answering_for_something_else_is_refused(self):
        self.refusals({
            key: (host_answer(**{key: value}), (f"the verdict answers for {key} {value}, not {asked}.",))
            for key, value, asked in (
                ("host_id", "synthetic-other-host", HOST_ID),
                ("run_relay_id", "synthetic-other-relay", RELAY_ID),
                ("installed_relay_addr", "other.example.invalid", RELAY),
                ("installed_relay_port", 7001, 7000),
                ("subcommand", "relay", "host"),
            )})

    def test_a_read_that_returns_no_proof_is_refused(self):
        unread = "the maintenance read returned no verdict (exit status {})."
        proven = json.loads(host_answer()["stdout"])
        self.refusals({
            "no output": ({"stdout": "", "rc": 1}, (unread.format(1),)),
            "not JSON": ({"stdout": "unexpected fixture output\n", "rc": 0}, (unread.format(0),)),
            "truncated JSON": ({"stdout": '{"window": tr', "rc": 0}, (unread.format(0),)),
            "no window": ({"stdout": "{}\n", "rc": 0}, (unread.format(0),)),
            "a window that is not true": (answer({**proven, "window": "true"}, rc=0), (
                "Maintenance window not verified",)),
            "a proven window from a failed command": (answer(proven, rc=2), (
                "Maintenance window not verified",)),
        })

    def test_a_read_command_that_cannot_run_or_lacks_its_inputs_is_refused(self):
        self.wrong_binary()
        before = self.target.snapshot()
        run = self.prepare(relay_maintenance_read_command=str(self.work / "no-such-command"))
        self.assert_refused(run, before, "the maintenance read returned no verdict (exit status 2).")
        for name, value in (("relay_maintenance_service_url", ""),
                            ("relay_maintenance_service_principals", PRINCIPALS[0]),
                            ("relay_maintenance_credential_file", "")):
            with self.subTest(name):
                run = self.prepare(host_answer(), **{name: value})
                self.assert_refused(run, before, f"host {HOST_ID}", "the maintenance read needs",
                                    "This run did not change the buyer client.")
                self.assertEqual(self.window.reads(), [])
        with self.subTest("relay_id"):
            run = self.prepare(host_answer(), relay_id="")
            self.assert_refused(run, before, "The maintenance read needs relay_id")
            self.assertEqual(self.window.reads(), [])

    def test_one_window_value_cannot_stand_for_two_hosts(self):
        other = self.host("other")
        for host in (self.target, other):
            host.prepared_as_released()
        before = {name: host.snapshot() for name, host in self.hosts.items()}
        self.window.answers(self.target, self.target.versioned(), host_answer(), host_answer())
        rotated = {"frp_auth_token": "public-fixture-rotated-token"}
        run = self.run_play(
            [{"name": "Prepare the client", "ansible.builtin.include_role": {"name": "relay-client"}}],
            overrides={name: self.window.inputs(HOST_ID, **rotated) for name in self.hosts})
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(f"relay_maintenance_window names {HOST_ID} for more than one host of this run.", flat(run))
        for name, host in self.hosts.items():
            self.assertEqual(host.snapshot(), before[name], name)
            self.assertEqual(host.mutations(), [], name)
        self.assertEqual(self.window.reads(), [])


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestClientWindowEffect(ClientWindowTest):
    """The reads around the change: before the effect, and after it."""

    @staticmethod
    def digest(platform):
        return hashlib.sha256(binary(platform, "frpc")).hexdigest()

    def test_a_crash_looping_client_is_recovered_inside_a_proven_window(self):
        self.wrong_binary()
        run = self.prepare(host_answer(), host_answer(), host_answer())
        self.assert_ok(run)
        self.assertEqual(self.target.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertIn("restart", [call.split(" ")[0] for call in self.target.mutations()])
        self.assertIn("/api/status", self.target.api.requests)
        first, before_effect, after = self.window.reads()
        self.assertEqual(
            sorted({argument.split("=")[0] for argument in first["argv"] if argument.startswith("--")}),
            sorted(CONTRACT["arguments"]["common"] + CONTRACT["arguments"]["host"]))
        self.assertIn(f"Maintenance window verified for host {HOST_ID}: installed relay {RELAY_ID}, "
                      f"run relay {RELAY_ID}.", flat(run))
        self.assertEqual(first["argv"], [
            "host", "--host", HOST_ID, "--relay", RELAY_ID,
            "--installed-relay-addr", RELAY, "--installed-relay-port", "7000",
            *common_arguments(self.window)])
        self.assertEqual(before_effect["argv"], first["argv"])
        self.assertEqual(after["argv"], first["argv"])
        # The second read follows the download and precedes the placement; the
        # third follows the restart.
        self.assertEqual((before_effect["binary"], before_effect["restarts"]), (self.digest("linux_amd64"), []))
        self.assertEqual(after["binary"], self.digest("linux_arm64"))
        self.assertTrue([call for call in after["restarts"] if call.startswith("restart ")], after)
        self.window.assert_credential_stayed(run, self.target)

    def test_a_window_closed_before_the_binary_is_placed_leaves_the_client(self):
        self.wrong_binary()
        before = self.target.snapshot()
        run = self.prepare(host_answer(), host_answer("the host is enabled", host_enabled=True), host_answer())
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn("the host is enabled. The binary was not placed, and frpc-buyers was not reconfigured "
                      "or restarted.", flat(run))
        # The archive had been fetched; nothing of the client was written after.
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])
        self.assertEqual(self.target.snapshot(), before)
        self.assertEqual(self.target.mutations(), [])
        self.assertEqual(len(self.window.reads()), 2)

    def test_a_window_closed_before_the_baseline_is_written_leaves_the_client(self):
        self.target.prepared_as_released()
        before = self.target.snapshot()
        run = self.prepare(host_answer(), host_answer("the host is enabled", host_enabled=True),
                           frp_auth_token="public-fixture-rotated-token")
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn("the host is enabled. frpc-buyers was not replaced, reconfigured or restarted.", flat(run))
        after = self.target.snapshot()
        # Only the installed editor, which restarts nothing, was replaced.
        self.assertEqual(sorted(path for path in after if after[path] != before.get(path)),
                         ["install/client_config.py"])
        self.assertEqual(self.target.mutations(), [])
        self.assertEqual(len(self.window.reads()), 2)

    def test_a_window_closed_during_the_change_is_reported(self):
        self.wrong_binary()
        run = self.prepare(host_answer(), host_answer(),
                           host_answer("the host is enabled", host_enabled=True))
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(
            f"The maintenance window for host {HOST_ID} closed during host preparation (installed relay "
            f"{RELAY_ID}, run relay {RELAY_ID}): the host is enabled. frpc-buyers had already been changed: "
            "check what was admitted on this host and its relays meanwhile.", flat(run))
        self.assertEqual(self.target.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual(len(self.window.reads()), 3)
        self.window.assert_credential_stayed(run, self.target)

    def test_a_window_closed_during_a_change_that_then_fails_is_still_reported(self):
        self.wrong_binary()
        path = self.target.state / "units.json"
        units = json.loads(path.read_text())
        del units["frpc-buyers"]["after_restart"]
        path.write_text(json.dumps(units))
        run = self.prepare(host_answer(), host_answer(),
                           host_answer("the host is enabled", host_enabled=True))
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(f"The maintenance window for host {HOST_ID} closed during host preparation", flat(run))
        self.assertEqual(len(self.window.reads()), 3)

    def test_an_interrupted_change_is_restarted_by_the_next_run_and_refused_to_grants(self):
        self.target.prepared_as_released()
        self.interrupt_after("relay-client", "Deploy the versioned buyer client unit")
        second, third = "relay-2.example.invalid", "relay-3.example.invalid"
        # Two interrupted runs, each moving the baseline on: every relay the
        # process may still dial is kept.
        run = self.prepare(host_answer(), host_answer(), frp_server_addr=second, relay_test_interrupt=True)
        self.assertIn("fixture interruption", flat(run))
        answers = [host_answer(installed_relay_addr=second), host_answer()]
        run = self.prepare(*answers, *answers, frp_server_addr=third, relay_test_interrupt=True)
        self.assertIn("fixture interruption", flat(run))
        record = json.loads(self.pending().read_text())
        self.assertEqual([entry["serverAddr"] for entry in record["endpoints"]], [RELAY, second])
        self.assertNotIn(TOKEN, self.pending().read_text())
        self.assertNotIn("restart", [call.split(" ")[0] for call in self.target.mutations()])
        before = self.target.snapshot()
        check = self.run_play([{"name": "Check the client", "ansible.builtin.include_role": {
            "name": "relay-client", "tasks_from": "check"}}], overrides={"target": {"frp_server_addr": third}})
        self.assertNotEqual(check.returncode, 0, check.stdout[-5000:])
        self.assertIn("A restart of the buyer-facing client is pending on this host", flat(check))
        run = self.prepare(window=None, frp_server_addr=third)
        self.assertIn("a restart is pending from an earlier preparation", flat(run))
        self.assertEqual(self.target.snapshot(), before)
        # A window is proven for each, the baseline's first: one refusal is enough.
        proven = [host_answer(installed_relay_addr=addr) for addr in (third, RELAY, second)]
        lease = "1 active lease(s) name this host: synthetic-relay port 7101"
        run = self.prepare(proven[0], host_answer(lease), frp_server_addr=third)
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(lease, flat(run))
        self.assertEqual(self.target.mutations(), [])
        self.assertTrue(self.pending().exists())
        run = self.prepare(*proven, *proven, *proven, frp_server_addr=third)
        self.assert_ok(run)
        self.assertEqual([read["argv"][read["argv"].index("--installed-relay-addr") + 1]
                          for read in self.window.reads()], [third, RELAY, second] * 3)
        self.assertIn("restart", [call.split(" ")[0] for call in self.target.mutations()])
        self.assertFalse(self.pending().exists())

    def test_a_damaged_pending_record_proves_no_window(self):
        self.target.prepared_as_released()
        self.pending().write_text('{"version": 1}\n')
        before = self.target.snapshot()
        run = self.prepare(host_answer())
        self.assert_refused(run, before, "pending-restart record, so which leases a restart would cut is unknown")
        self.assertEqual(self.window.reads(), [])

    def test_an_interrupted_first_preparation_is_not_taken_for_an_empty_host(self):
        self.interrupt_after("relay-client", "Deploy the versioned buyer client unit")
        run = self.prepare(window=None, relay_test_interrupt=True)
        self.assertIn("fixture interruption", flat(run))
        self.assertEqual(json.loads(self.pending().read_text()), {"version": 1, "endpoints": []})
        before = self.target.snapshot()
        run = self.prepare(window=None)
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn("a restart is pending from an earlier preparation", flat(run))
        self.assertEqual(self.target.snapshot(), before)

    def test_a_window_naming_another_host_than_the_inventory_does_is_refused(self):
        self.wrong_binary()
        before = self.target.snapshot()
        for name, window, overrides in (
                ("another host", "synthetic-other-host", {}),
                ("an empty id", HOST_ID, {"relay_host_id": ""})):
            with self.subTest(name):
                run = self.prepare(host_answer(), window=window, **overrides)
                self.assert_refused(run, before, "and the inventory gives this host the id",
                                    "This run did not change the buyer client.")
                self.assertEqual(self.window.reads(), [])

    def test_initialization_needs_no_window_and_makes_no_read(self):
        for window in (None, HOST_ID):
            with self.subTest(window=window):
                self.hosts.clear()
                shutil.rmtree(self.target.root)
                self.target = self.host()
                run = self.prepare(window=window)
                self.assert_ok(run)
                self.assertEqual(self.target.versioned().read_bytes(), binary("linux_amd64", "frpc"))
                self.assertEqual(self.window.reads(), [])

    def test_a_failed_first_preparation_is_refused_until_the_reset(self):
        self.target.api.unavailable = True
        first = self.prepare(window=None)
        self.assertNotEqual(first.returncode, 0, first.stdout[-5000:])
        self.assertIn("did not answer its authenticated status", flat(first))
        self.target.api.unavailable = False
        pending = self.pending()
        for path in (self.target.versioned(), self.target.config, self.target.unit, pending):
            self.assertTrue(path.exists(), path)
        # The same inputs do not pass either: the restart is still owed.
        again = self.prepare(window=None)
        self.assertNotEqual(again.returncode, 0, again.stdout[-5000:])
        self.assertIn("a restart is pending from an earlier preparation", flat(again))
        before = self.target.snapshot()
        mutations = self.target.mutations()
        rotated = {"frp_auth_token": "public-fixture-rotated-token"}
        # The service records no such host, so no window can be proven for it.
        unrecorded = f"the read of host {HOST_ID} was refused: HTTP 404"
        for window, text in ((None, WOULD_RESTART), (HOST_ID, unrecorded)):
            with self.subTest(window=window):
                run = self.prepare(host_answer(unrecorded), window=window, **rotated)
                self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
                self.assertIn(text, flat(run))
                if window is None:
                    self.assertIn("its baseline differs in auth.token", flat(run))
                self.assertEqual(self.target.snapshot(), before)
                self.assertEqual(self.target.mutations(), mutations)
        # The documented reset: the unit stopped and disabled, then its file, the
        # baseline, the pending-restart record and the versioned binary removed.
        (self.target.state / "units.json").write_text("{}")
        for path in (self.target.unit, self.target.config, pending, self.target.versioned()):
            path.unlink()
        run = self.prepare(window=None, **rotated)
        self.assert_ok(run)
        self.assertEqual(self.window.reads(), [])
        self.assertIn("public-fixture-rotated-token", self.target.config.read_text())

    def test_the_read_runs_on_the_controller_without_become_and_its_credential_stays_there(self):
        self.wrong_binary()
        sudo = self.work / "sudo"
        sudo.write_text(SUDO)
        sudo.chmod(0o755)
        self.window.answers(self.target, self.target.versioned(), host_answer(), host_answer(), host_answer(),
                            leak=True)
        playbook = self.work / "become.yml"
        playbook.write_text(yaml.safe_dump([{"hosts": "all", "gather_facts": False, "become": True, "tasks": [
            # The mark and become do reach a task of the target.
            {"name": "Read the target's marks", "ansible.builtin.command": f"printenv {ON_TARGET} {THROUGH_BECOME}",
             "register": "marks", "changed_when": False},
            {"name": "Require them", "ansible.builtin.assert": {"that": ["marks.stdout_lines == ['1', '1']"]}},
            {"name": "Prepare the client", "ansible.builtin.include_role": {"name": "relay-client"}},
        ]}], sort_keys=False))
        run = self.run_play(None, playbook=playbook, extra=("-vvv",), overrides={"target": self.window.inputs(
            HOST_ID, ansible_become=True, ansible_become_exe=str(sudo))})
        self.assert_ok(run)
        reads = self.window.reads()
        self.assertEqual(len(reads), 3)
        self.assertEqual([(read["on_target"], read["through_become"]) for read in reads], [(None, None)] * 3)
        self.window.assert_credential_stayed(run, self.target)


class RelayWindowTest(RelayServerTest):
    """A relay host already running frps, its window named."""

    def setUp(self):
        super().setUp()
        self.window = Window(self)
        self.listener.listen()

    def verdict(self, *reasons, **changed):
        """The ``relay`` read's answer for the fixture relay: proven without reasons."""
        return answer({**CONTRACT["verdicts"]["relay"], "relay_id": RELAY_ID, "relay_addr": RELAY,
                       "relay_port": self.port,
                       "window": not reasons, "reasons": list(reasons), **changed})

    def installed(self):
        self.assert_ok(self.prepare())
        self.releases.requests.clear()
        self.mark = len(self.relay.mutations())

    def prepare_in_window(self, *answers, **overrides):
        self.window.answers(self.relay, self.frps(), *answers)
        return self.prepare(**self.window.inputs(RELAY_ID, **overrides))


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestRelayWindow(RelayWindowTest):
    def test_a_drained_relay_that_is_not_the_one_prepared_is_refused(self):
        opening = f"Maintenance window not verified for relay {RELAY_ID}, for the frps bound to port"
        undrained = "relay synthetic-shared, recorded at the same address and port, is not drained"
        self.installed()
        self.frps().write_bytes(binary("linux_arm64", "frps"))
        before = self.relay.snapshot()
        other = self.port + 1
        cases = {
            "another bind port": (self.verdict(relay_port=other), (
                f"{opening} {self.port}: the verdict answers for relay_port {other}, not {self.port}. {CHANGED}",)),
            "another address": (self.verdict(relay_addr="other.example.invalid"), (
                f"the verdict answers for relay_addr other.example.invalid, not {RELAY}.",)),
            "another relay": (self.verdict(relay_id="synthetic-other"), (
                f"the verdict answers for relay_id synthetic-other, not {RELAY_ID}.",)),
            "a shared record not drained": (self.verdict(undrained), (
                f"{opening} {self.port}: {undrained}. {CHANGED}",)),
            "no verdict": ({"stdout": "", "rc": 1}, (
                f"the maintenance read returned no verdict (exit status 1). {CHANGED}",)),
        }
        for name, (read, texts) in cases.items():
            with self.subTest(name):
                run = self.prepare_in_window(read)
                self.assert_refused_changing_nothing(run, before, *texts)
                self.assertEqual(len(self.window.reads()), 1)
                self.window.assert_credential_stayed(run, self.relay)
        self.assertEqual(self.window.reads()[0]["argv"],
                         ["relay", "--relay", RELAY_ID, *common_arguments(self.window)])

    def test_a_relay_host_whose_inventory_states_no_address_is_refused_without_a_read(self):
        self.installed()
        self.frps().write_bytes(binary("linux_arm64", "frps"))
        before = self.relay.snapshot()
        run = self.prepare_in_window(self.verdict(), frp_server_addr="")
        self.assert_refused_changing_nothing(run, before, "needs frp_server_addr in this relay host's inventory")
        self.assertEqual(self.window.reads(), [])

    def test_an_interrupted_change_of_frps_is_restarted_by_the_next_run(self):
        self.installed()
        ClientWindowTest.interrupt_after(self, "relay-server", "Deploy the versioned relay server unit")
        pending = self.relay.root / "etc/frp/frps.toml.restart-pending"
        rotated = {"frp_auth_token": "public-fixture-rotated-token"}
        run = self.prepare_in_window(self.verdict(), self.verdict(), self.verdict(),
                                     relay_test_interrupt=True, **rotated)
        self.assertIn("fixture interruption", flat(run))
        self.assertTrue(pending.exists())
        self.assertNotIn("restart", [call.split(" ")[0] for call in self.relay.mutations()[self.mark:]])
        before = self.relay.snapshot()
        run = self.prepare(**rotated)
        self.assert_refused_changing_nothing(run, before, "a restart is pending from an earlier preparation")
        recorded = pending.read_text()
        pending.write_text("{")
        damaged = self.relay.snapshot()
        run = self.prepare_in_window(self.verdict(), **rotated)
        self.assert_refused_changing_nothing(run, damaged, "pending-restart record is damaged")
        self.assertEqual(self.window.reads(), [])
        pending.write_text(recorded)
        run = self.prepare_in_window(self.verdict(), self.verdict(), self.verdict(), **rotated)
        self.assert_ok(run)
        self.assertIn("restart", [call.split(" ")[0] for call in self.relay.mutations()[self.mark:]])
        self.assertFalse(pending.exists())

    def test_a_drain_lifted_before_the_effect_leaves_frps(self):
        lifted = f"relay {RELAY_ID} is not drained (enabled: true, active leases: 0)"
        self.installed()
        cases = {
            # The binary to be replaced, then the configuration alone.
            "binary": (binary("linux_arm64", "frps"), {}, "The binary was not placed, and frps was not"),
            "configuration": (binary("linux_amd64", "frps"), {"frp_auth_token": "public-fixture-rotated-token"},
                              "frps was not changed."),
        }
        for name, (installed, overrides, outcome) in cases.items():
            with self.subTest(name):
                self.frps().write_bytes(installed)
                config = (self.relay.root / "etc/frp/frps.toml").read_bytes()
                before = self.relay.snapshot()
                run = self.prepare_in_window(self.verdict(), self.verdict(lifted, drained=False), **overrides)
                self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
                self.assertIn(f"{lifted}. {outcome}", flat(run))
                self.assertEqual(self.relay.snapshot(), before)
                self.assertEqual((self.relay.root / "etc/frp/frps.toml").read_bytes(), config)
                self.assertEqual(self.relay.mutations()[self.mark:], [])
                self.assertEqual(len(self.window.reads()), 2)

    def test_frps_is_replaced_and_restarted_inside_a_proven_window(self):
        self.installed()
        self.frps().write_bytes(binary("linux_arm64", "frps"))
        run = self.prepare_in_window(self.verdict(), self.verdict(), self.verdict())
        self.assert_ok(run)
        self.assertEqual(self.frps().read_bytes(), binary("linux_amd64", "frps"))
        self.assertIn("restart", [call.split(" ")[0] for call in self.relay.mutations()[self.mark:]])
        first, before_effect, after = self.window.reads()
        self.assertEqual(
            sorted({argument.split("=")[0] for argument in first["argv"] if argument.startswith("--")}),
            sorted(CONTRACT["arguments"]["common"] + CONTRACT["arguments"]["relay"]))
        self.assertIn(f"Maintenance window verified for relay {RELAY_ID}.", flat(run))
        self.assertEqual(before_effect["restarts"], first["restarts"])
        self.assertNotEqual(after["restarts"], first["restarts"])
        self.assertNotEqual(after["binary"], before_effect["binary"])
        self.assertEqual({read["on_target"] for read in (first, before_effect, after)}, {None})
        self.window.assert_credential_stayed(run, self.relay)

    def test_a_drain_lifted_during_the_effect_is_reported(self):
        lifted = f"relay {RELAY_ID} is not drained (enabled: true, active leases: 1)"
        self.installed()
        run = self.prepare_in_window(self.verdict(), self.verdict(),
                                     self.verdict(lifted, drained=False, enabled=True),
                                     frp_auth_token="public-fixture-rotated-token")
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(
            f"The maintenance window for relay {RELAY_ID} closed during relay preparation: {lifted}. frps had "
            "already been changed: check what was admitted on the relay meanwhile.", flat(run))
        self.assertIn("public-fixture-rotated-token", (self.relay.root / "etc/frp/frps.toml").read_text())
        self.assertIn("restart", [call.split(" ")[0] for call in self.relay.mutations()[self.mark:]])
        self.assertEqual(len(self.window.reads()), 3)
        self.window.assert_credential_stayed(run, self.relay)

    def test_a_drain_lifted_during_a_change_that_then_fails_is_still_reported(self):
        self.installed()
        path = self.relay.state / "units.json"
        units = json.loads(path.read_text())
        units["frps"]["after_restart"] = "exec-fails"
        path.write_text(json.dumps(units))
        lifted = f"relay {RELAY_ID} is not drained (enabled: true, active leases: 1)"
        run = self.prepare_in_window(self.verdict(), self.verdict(),
                                     self.verdict(lifted, drained=False, enabled=True),
                                     frp_auth_token="public-fixture-rotated-token")
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(f"The maintenance window for relay {RELAY_ID} closed during relay preparation: {lifted}.",
                      flat(run))
        self.assertEqual(len(self.window.reads()), 3)

    def test_a_relay_host_with_no_frps_is_initialized_with_no_read(self):
        # Naming a window changes nothing: no window or read is needed.
        run = self.prepare_in_window()
        self.assert_ok(run)
        self.assertEqual(self.frps().read_bytes(), binary("linux_amd64", "frps"))
        self.assertEqual(self.window.reads(), [])

    def test_one_window_value_cannot_stand_for_two_relay_hosts(self):
        other = self.host("other")
        for host in (self.relay, other):
            (host.root / "etc/frp/frps.toml").write_text("# fixture configuration of an earlier preparation\n")
        before = {name: host.snapshot() for name, host in self.hosts.items()}
        self.window.answers(self.relay, self.frps(), self.verdict())
        inputs = {**self.variables, **self.window.inputs(RELAY_ID)}
        run = self.run_play(
            [{"name": "Run the restart gate",
              "ansible.builtin.include_role": {"name": "relay-server", "tasks_from": "frps-gate"}}],
            overrides={name: inputs for name in self.hosts})
        self.assertNotEqual(run.returncode, 0, run.stdout[-5000:])
        self.assertIn(f"relay_maintenance_window names {RELAY_ID} for more than one host of this run.", flat(run))
        for name, host in self.hosts.items():
            self.assertEqual(host.snapshot(), before[name], name)
        self.assertEqual(self.window.reads(), [])


if __name__ == "__main__":
    unittest.main()
