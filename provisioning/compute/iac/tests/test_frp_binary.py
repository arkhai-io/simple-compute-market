"""Native Ansible integration of frp-binary's selection, verified install and check.

The shipped role runs from a test-only role path whose pins file names synthetic
archives a local HTTP peer serves. The target is an inventory host on the local
connection whose interpreter puts a faked ``uname`` first on its ``PATH``, so the
platform the role selects is the one that host reports; the controller's own
faked ``uname`` reports a machine with no pin. No system path is changed. Every
address, archive and binary here is a public test fixture, never for a public
network.
"""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import threading
import unittest

import yaml

from test_frp_proxy_wait import ANSIBLE_PLAYBOOK, UNAVAILABLE, _ansible_env

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "ansible/roles/frp-binary"
VERSION = "0.61.1"
PLATFORMS = ("linux_amd64", "linux_arm64")
REAL_UNAME = shutil.which("uname")
INSTRUCTION = "frp-binary now selects the official pin for the host"
NOTHING = "No frp archive was downloaded, and no frp binary was installed, started or restarted."


def binary(platform, name):
    """A synthetic binary's bytes, distinct per platform and name."""
    return f"fixture-{name}-{platform}".encode()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def archive(platform):
    """A release archive laid out as frp lays out its own."""
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name in ("frpc", "frps"):
            content = binary(platform, name)
            info = tarfile.TarInfo(f"frp_{VERSION}_{platform}/{name}")
            info.size = len(content)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(content))
    return stream.getvalue()


class Releases:
    """Serves each platform's synthetic archive and counts the requests."""

    def __init__(self):
        self.archives = {platform: archive(platform) for platform in PLATFORMS}
        self.requests = []
        source = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                source.requests.append(self.path)
                payload = next((data for platform, data in source.archives.items()
                                if self.path == source.path(platform)), None)
                if payload is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        # shutdown() returns only at serve_forever's next poll, and the library
        # has no way to wake it, so the poll is short rather than the default 0.5s.
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    @staticmethod
    def path(platform):
        return f"/v{VERSION}/frp_{VERSION}_{platform}.tar.gz"

    def pins(self):
        """The pins file for these archives, in the shipped file's shape."""
        return {"version": VERSION, "archives": {platform: {
            "url": f"http://127.0.0.1:{self.server.server_port}{self.path(platform)}",
            "sha256": sha256(data),
            "binaries": {name: sha256(binary(platform, name)) for name in ("frpc", "frps")},
        } for platform, data in self.archives.items()}}


class Host:
    """A working directory holding a role path, an inventory and two faked unames.

    The target's interpreter prepends its own ``bin`` to ``PATH``; the controller
    runs Ansible with its ``bin`` first, reporting a machine with no pin.
    """

    def __init__(self, work, releases):
        self.work = work
        self.releases = releases
        self.root = work / "install"
        self.root.mkdir()
        self.roles = work / "roles"
        shutil.copytree(ROLE, self.roles / "frp-binary")
        self.write_pins(releases.pins())
        self.bins = {}
        for name, answer in (("controller", "Linux riscv64"), ("target", "Linux x86_64")):
            directory = work / name
            directory.mkdir()
            (directory / "answer").write_text(answer)
            fake = directory / "uname"
            fake.write_text(
                "#!/bin/sh\n"
                f'if [ "$*" = "-s -m" ]; then\n'
                f'  echo called >> "{directory}/calls"\n'
                f'  cat "{directory}/answer"\n'
                "  exit 0\n"
                "fi\n"
                f'exec "{REAL_UNAME}" "$@"\n'
            )
            fake.chmod(0o755)
            self.bins[name] = directory
        interpreter = work / "target-python"
        interpreter.write_text(
            "#!/bin/sh\n"
            f'PATH="{self.bins["target"]}:$PATH"\n'
            "export PATH\n"
            f'exec "{os.sys.executable}" "$@"\n'
        )
        interpreter.chmod(0o755)
        self.interpreter = interpreter

    def write_pins(self, pins):
        (self.roles / "frp-binary/files/frp-pins.yml").write_text(yaml.safe_dump(pins))

    def report(self, uname):
        (self.bins["target"] / "answer").write_text(uname)

    def calls(self, name):
        path = self.bins[name] / "calls"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def versioned(self, name="frpc"):
        return self.root / VERSION / name

    def run(self, includes, *, operator=None, extra=None, host="target", delegate=False):
        """Run each include of frp-binary in one play, then write what it returned.

        ``operator`` is the target's inventory variables, as a seller's inventory
        would set them; ``extra`` is passed with ``-e``.
        """
        inventory = {"all": {"hosts": {
            "controller": {"ansible_connection": "local", "ansible_python_interpreter": os.sys.executable},
            "target": {"ansible_connection": "local", "ansible_python_interpreter": str(self.interpreter),
                       **(operator or {})},
        }}}
        tasks = []
        for index, include in enumerate(includes, start=1):
            role = {"name": "frp-binary", **({"tasks_from": include["entry"]} if "entry" in include else {})}
            if delegate:
                role["apply"] = {"delegate_to": "target"}
            tasks.append({"name": f"Include frp-binary {include.get('entry', 'main')}",
                          "ansible.builtin.include_role": role,
                          "vars": {"frp_binary_name": include.get("binary", "frpc"), **include.get("vars", {})}})
            tasks.append({"name": "Write what the role returned",
                          "ansible.builtin.copy": {
                              "content": "{{ {'path': frp_binary_path, 'platform': frp_selected_platform, "
                                         "'verdict': frp_binary_verdict} | to_json }}",
                              "dest": str(self.work / f"returned-{index}.json")}})
        play = [{"hosts": host, "gather_facts": False,
                 "vars": {"frp_install_root": str(self.root)}, "tasks": tasks}]
        playbook = self.work / "play.yml"
        playbook.write_text(yaml.safe_dump(play, sort_keys=False))
        (self.work / "inventory.yml").write_text(yaml.safe_dump(inventory))
        for returned in self.work.glob("returned-*.json"):
            returned.unlink()
        command = [ANSIBLE_PLAYBOOK, "-i", str(self.work / "inventory.yml"), str(playbook)]
        if extra is not None:
            command += ["-e", json.dumps(extra)]
        # An empty configuration and the default callback fix the output the tests read.
        (self.work / "ansible.cfg").write_text("")
        env = {**_ansible_env(), "ANSIBLE_CONFIG": str(self.work / "ansible.cfg"),
               "ANSIBLE_STDOUT_CALLBACK": "default", "ANSIBLE_ROLES_PATH": str(self.roles),
               "ANSIBLE_NOCOLOR": "true", "ANSIBLE_LOCALHOST_WARNING": "false",
               "PATH": f"{self.bins['controller']}:{os.environ.get('PATH', '')}"}
        return subprocess.run(command, cwd=self.work, env=env, text=True, capture_output=True,
                              check=False, timeout=180)

    def returned(self, index=1):
        return json.loads((self.work / f"returned-{index}.json").read_text())

    def tree(self):
        """Every path under the install root with its bytes and modification time."""
        return {str(path): (path.read_bytes() if path.is_file() else None, path.stat().st_mtime_ns)
                for path in sorted(self.root.rglob("*"))}


@unittest.skipIf(ANSIBLE_PLAYBOOK is None, UNAVAILABLE)
class TestFrpBinary(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.releases = Releases().__enter__()
        self.addCleanup(self.releases.__exit__, None, None, None)
        self.host = Host(Path(directory.name), self.releases)

    def assert_ok(self, run):
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def assert_refused_before_any_request(self, run, *texts):
        self.assertNotEqual(run.returncode, 0, run.stdout)
        for text in texts:
            self.assertIn(text, run.stdout)
        self.assertEqual(self.releases.requests, [])
        self.assertEqual(list(self.host.root.iterdir()), [])

    def test_each_platform_is_selected_from_the_targets_uname(self):
        for uname, platform in (("Linux x86_64", "linux_amd64"), ("Linux amd64", "linux_amd64"),
                                ("Linux aarch64", "linux_arm64"), ("Linux arm64", "linux_arm64")):
            with self.subTest(uname):
                shutil.rmtree(self.host.versioned().parent, ignore_errors=True)
                self.releases.requests.clear()
                self.host.report(uname)
                run = self.host.run([{}])
                self.assert_ok(run)
                self.assertEqual(self.host.returned(), {
                    "path": str(self.host.versioned()), "platform": platform, "verdict": "installed"})
                self.assertEqual(self.host.versioned().read_bytes(), binary(platform, "frpc"))
                self.assertEqual(self.releases.requests, [self.releases.path(platform)])
        self.assertEqual(self.host.calls("controller"), 0)

    def test_a_binary_at_the_unversioned_path_is_left_untouched(self):
        self.host.report("Linux aarch64")
        (self.host.root / "frpc").write_text("management-fixture")
        run = self.host.run([{}])
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["path"], str(self.host.versioned()))
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual((self.host.root / "frpc").read_text(), "management-fixture")
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])

    def test_frps_is_installed_from_the_same_archive(self):
        self.host.report("Linux aarch64")
        run = self.host.run([{"binary": "frps"}])
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["path"], str(self.host.versioned("frps")))
        self.assertEqual(self.host.versioned("frps").read_bytes(), binary("linux_arm64", "frps"))

    def test_an_unsupported_machine_or_kernel_is_refused_before_any_request(self):
        for uname in ("Linux riscv64", "Darwin arm64"):
            with self.subTest(uname):
                self.host.report(uname)
                for entry in ({}, {"entry": "check"}):
                    run = self.host.run([entry])
                    self.assert_refused_before_any_request(
                        run, f"this host reports uname '{uname}'", NOTHING)

    def test_a_delegated_run_reads_the_targets_uname(self):
        self.host.report("Linux aarch64")
        run = self.host.run([{}], host="controller", delegate=True)
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["platform"], "linux_arm64")
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual((self.host.calls("target"), self.host.calls("controller")), (1, 0))

    def test_a_binary_matching_its_pin_is_reused_with_no_request(self):
        self.host.report("Linux aarch64")
        self.host.versioned().parent.mkdir()
        self.host.versioned().write_bytes(binary("linux_arm64", "frpc"))
        before = self.host.tree()
        run = self.host.run([{}])
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["verdict"], "reused")
        self.assertEqual(self.releases.requests, [])
        self.assertEqual(self.host.tree(), before)

    def test_a_mismatched_binary_is_replaced_by_the_verified_one(self):
        self.host.report("Linux aarch64")
        self.host.versioned().parent.mkdir()
        # An AMD64 frpc at the versioned path of an ARM64 host.
        self.host.versioned().write_bytes(binary("linux_amd64", "frpc"))
        run = self.host.run([{}])
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["verdict"], "replaced")
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])

    def test_a_link_at_the_versioned_path_is_replaced_and_its_target_untouched(self):
        self.host.report("Linux x86_64")
        elsewhere = self.host.work / "elsewhere-frpc"
        elsewhere.write_bytes(binary("linux_amd64", "frpc"))
        self.host.versioned().parent.mkdir()
        self.host.versioned().symlink_to(elsewhere)
        for entry, verdict in (({"entry": "check"}, "mismatch"), ({}, "replaced")):
            run = self.host.run([entry])
            self.assert_ok(run)
            self.assertEqual(self.host.returned()["verdict"], verdict)
        self.assertFalse(self.host.versioned().is_symlink())
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_amd64", "frpc"))
        self.assertEqual(elsewhere.read_bytes(), binary("linux_amd64", "frpc"))

    def test_a_bad_archive_digest_installs_nothing(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()
        pins["archives"]["linux_arm64"]["sha256"] = "0" * 64
        self.host.write_pins(pins)
        run = self.host.run([{}])
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("did not match", run.stdout)
        self.assertNotIn("TASK [frp-binary : Extract", run.stdout)
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])
        self.assertEqual(list(self.host.root.iterdir()), [])

    def test_a_bad_extracted_binary_digest_installs_nothing(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()
        pins["archives"]["linux_arm64"]["binaries"]["frpc"] = "0" * 64
        self.host.write_pins(pins)
        run = self.host.run([{}])
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("does not match its pin. Nothing was installed.", run.stdout)
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])
        self.assertEqual(list(self.host.root.iterdir()), [])

    def test_an_override_repeating_the_official_pins_changes_nothing(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()["archives"]
        amd64 = {key: pins["linux_amd64"][key] for key in ("url", "sha256")}
        arm64 = {**pins["linux_arm64"], "binaries": {"frpc": pins["linux_arm64"]["binaries"]["frpc"]}}
        run = self.host.run([{}], operator={
            "frp_version": VERSION, "frp_platform": "linux_arm64",
            "frp_archives": {"linux_amd64": amd64, "linux_arm64": arm64}})
        self.assert_ok(run)
        self.assertEqual(self.host.returned()["platform"], "linux_arm64")
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_arm64", "frpc"))
        self.assertEqual(self.releases.requests, [self.releases.path("linux_arm64")])

    def test_a_conflicting_override_is_refused_before_any_request(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()["archives"]
        other_url = {**pins["linux_amd64"], "url": pins["linux_amd64"]["url"] + "?mirror"}
        other_binary = {**pins["linux_arm64"], "binaries": {**pins["linux_arm64"]["binaries"], "frpc": "1" * 64}}
        cases = {
            "another version": ({"frp_version": "0.62.0"}, "frp_version is 0.62.0 but frp-binary pins frp 0.61.1"),
            "another platform": ({"frp_platform": "linux_amd64"},
                                 "frp_platform is linux_amd64 but this host is linux_arm64 (uname: Linux aarch64)"),
            "an entry with another url": ({"frp_archives": {"linux_amd64": other_url}},
                                          "frp_archives names linux_amd64, which differs from its official pin"),
            "an entry with another binary": ({"frp_archives": {"linux_arm64": other_binary}},
                                             "frp_archives names linux_arm64, which differs from its official pin"),
            "an entry with an unknown field": ({"frp_archives": {"linux_arm64": {**pins["linux_arm64"], "size": 1}}},
                                               "frp_archives names linux_arm64, which differs from its official pin"),
            "an entry without its sha256": ({"frp_archives": {"linux_arm64": {"url": pins["linux_arm64"]["url"]}}},
                                            "frp_archives names linux_arm64, which differs from its official pin"),
            "an entry with an unpinned binary": (
                {"frp_archives": {"linux_arm64": {**pins["linux_arm64"], "binaries": {"frpx": "1" * 64}}}},
                "frp_archives names linux_arm64, which differs from its official pin"),
            "an unpinned platform": ({"frp_archives": {"linux_riscv64": pins["linux_arm64"]}},
                                     "frp_archives names linux_riscv64, which has no official pin"),
            "a list of archives": ({"frp_archives": [pins["linux_arm64"]]},
                                   "frp_archives is not a mapping of platforms"),
        }
        for case, (operator, message) in cases.items():
            for entry in ({}, {"entry": "check"}):
                with self.subTest(case, entry=entry):
                    run = self.host.run([entry], operator=operator)
                    self.assert_refused_before_any_request(run, message, INSTRUCTION, NOTHING)

    def test_an_inventory_defining_the_entry_marker_is_refused_before_any_request(self):
        self.host.report("Linux aarch64")
        for entry in ({}, {"entry": "check"}):
            with self.subTest(entry=entry):
                run = self.host.run([entry], operator={"frp_binary_entered": True})
                self.assert_refused_before_any_request(
                    run, "frp-binary sets frp_binary_entered itself", INSTRUCTION, NOTHING)
                run = self.host.run([entry], operator={"frp_binary_entered": True, "frp_binary_verdict": "match"})
                self.assert_refused_before_any_request(
                    run, "frp-binary sets frp_binary_entered, frp_binary_verdict itself", INSTRUCTION, NOTHING)

    def test_a_forged_marker_skips_no_version_or_integrity_check(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()["archives"]
        forged = {"linux_arm64": {**pins["linux_arm64"], "sha256": "2" * 64}}
        for case, operator, message in (
            ("another version", {"frp_version": "0.62.0"}, "frp_version is 0.62.0 but frp-binary pins frp"),
            ("another archive", {"frp_archives": forged}, "frp_archives names linux_arm64, which differs from its official pin"),
        ):
            for entry in ({}, {"entry": "check"}):
                with self.subTest(case, entry=entry):
                    run = self.host.run([entry], operator={"frp_binary_entered": "frp-binary-entered", **operator})
                    self.assert_refused_before_any_request(run, message, INSTRUCTION, NOTHING)
        run = self.host.run([{}], operator={"frp_binary_entered": "frp-binary-entered"})
        self.assert_ok(run)
        self.assertEqual(self.host.versioned().read_bytes(), binary("linux_arm64", "frpc"))

    def test_pins_supplied_on_the_command_line_are_refused_before_any_request(self):
        self.host.report("Linux aarch64")
        pins = self.releases.pins()["archives"]
        forged = {"linux_arm64": {**pins["linux_arm64"], "sha256": "2" * 64,
                                  "url": pins["linux_arm64"]["url"].replace(VERSION, "9.9.9")}}
        run = self.host.run([{}], extra={"frp_pinned_archives": forged, "frp_version": "9.9.9"})
        self.assert_refused_before_any_request(
            run, "frp-binary sets frp_pinned_archives itself", INSTRUCTION, NOTHING)

    def test_a_later_entry_in_the_play_refuses_a_parameter_naming_the_roles_own_value(self):
        self.host.report("Linux aarch64")
        run = self.host.run([{}, {"entry": "check"}, {"binary": "frps"}])
        self.assert_ok(run)
        self.assertEqual([self.host.returned(index)["verdict"] for index in (1, 2, 3)],
                         ["installed", "match", "installed"])
        run = self.host.run([{}, {"binary": "frps", "vars": {"frp_binary_verdict": "reused"}}])
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("frp-binary sets frp_binary_verdict itself", run.stdout)
        self.assertEqual(self.host.returned(1)["verdict"], "reused")
        self.assertFalse((self.host.work / "returned-2.json").exists())

    def test_the_check_reports_without_a_request_or_a_write(self):
        self.host.report("Linux aarch64")
        cases = (
            ("absent", None),
            ("match", binary("linux_arm64", "frpc")),
            ("mismatch", binary("linux_amd64", "frpc")),
        )
        for verdict, content in cases:
            with self.subTest(verdict):
                shutil.rmtree(self.host.versioned().parent, ignore_errors=True)
                if content is not None:
                    self.host.versioned().parent.mkdir()
                    self.host.versioned().write_bytes(content)
                before = self.host.tree()
                run = self.host.run([{"entry": "check"}])
                self.assert_ok(run)
                self.assertEqual(self.host.returned(), {
                    "path": str(self.host.versioned()), "platform": "linux_arm64", "verdict": verdict})
                self.assertEqual(self.host.tree(), before)
                self.assertEqual(self.releases.requests, [])


if __name__ == "__main__":
    unittest.main()
